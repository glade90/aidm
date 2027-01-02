"""AIDM-DES-001.4.2 — what casting a spell does, read from its own rule text into typed data Python can carry out.

Purpose: The model reads the printed spell, the owner's rulings and the referee guidance once and states the result as
         data: the ways the spell can be aimed, its saving throw, its dice, what it leaves behind, which creatures it can
         affect and what interrupts a casting. Python checks every quotation and number and afterwards administers the
         data. Nothing here knows the name of any spell, condition or creature.
Usage:   guidance = Guidance.from_json(fragment_text)
         reader = SpellReader(policy, instructions=..., guidance=guidance)
         reading = reader.read(SpellQuestion(definition, 1, ...))      # one bounded call; equal questions are asked once
Change Log: 2026-12-28 COSTA — first version.
            2026-12-30 COSTA — a slip in copying a quotation is mended, not refused; the text's own words are kept.
            2027-01-01 COSTA — no sentence of a state gets lost between the two readers: what casting carries out is decided
                               here and not by the model's list; a reading that others cannot use is asked for again.

Same approach as the active effects (aidm.combat.effect_rules): a reading states rules, not answers for one moment. A
move, a tick of the clock or a redraw therefore never calls the model. It reads again only when one of the texts changed.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from contextvars import copy_context
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
from threading import RLock

from aidm.provider_audit import (begin_attempt, domain_validation, independent_audit_branch, prepare_parallel_audit,
                                 provider_task)
from aidm.saving_throws import SaveCategory
from aidm.spell_catalogue import SpellDefinition

from .effect_rules import Rejection
from .live_policy import ModelResponseInvalid, ProviderResponseError
from .quotation import locate
from .rules_reference import UnsupportedRule

SELF, CREATURE, OBJECT, PLACE = "SELF", "CREATURE", "OBJECT", "PLACE"
CASTER, TARGET, BEHIND_TARGET = "CASTER", "TARGET", "BEHIND_TARGET"
ALWAYS, SAVE_FAILS, SAVE_SUCCEEDS = "ALWAYS", "SAVE_FAILS", "SAVE_SUCCEEDS"
DAMAGE, STATE, LIGHT, HOLD = "DAMAGE", "STATE", "LIGHT", "HOLD"
EVENTS = ("IS_ATTACKED", "IS_HIT", "IS_DAMAGED", "MOVES", "IN_MELEE")
INTERVALS = ("DAY", "WEEK", "MONTH")
ANY_SPELL = "*"


class SpellError(UnsupportedRule):
    """Fail closed. Nothing was cast, spent or rolled. `rejections` are for a reviewer, never for a player."""
    rejections: tuple = ()


class SpellUnavailable(SpellError):
    """The reading could not be obtained just now. Not a rules answer."""


# ---- what the model is given ------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class RuleText:
    """One approved text. With `state` it describes a lasting condition of that name; the name itself decides nothing."""
    text_id: str
    text: str
    version: str
    basis: str = ""
    state: str | None = None
    caster_words: tuple[str, ...] = ()          # how a state's text refers to the one who created it
    classes: tuple[str, ...] = ()               # classes of creature this text defines
    requests: str = ""                          # how someone in this state takes what the caster asks; not for a reading
    for_later_spells: tuple[str, ...] = ()      # a state's sentences that are settled when another spell reaches its bearer


@dataclass(frozen=True, slots=True)
class Ruling:
    """An approved decision about one property of one spell, from the rules profile. It replaces the printed value."""
    ruling_id: str
    subject: str                                # DURATION (value in turns) or AREA (value is a radius in feet)
    value: float
    text: str

    @classmethod
    def lasts(cls, ruling_id: str, turns: int) -> "Ruling":
        return cls(ruling_id, "DURATION", turns,
                   f"Owner's ruling: the spell lasts {turns} turn{'s' if turns != 1 else ''}, not the printed time.")

    @classmethod
    def circle(cls, ruling_id: str, radius_ft: float) -> "Ruling":
        return cls(ruling_id, "AREA", radius_ft,
                   f"Owner's ruling: the area is a circle with a radius of {radius_ft:g} ft, not the printed area.")


@dataclass(frozen=True, slots=True)
class CreatureKind:
    """The recorded facts about a kind of creature. For the referee side only."""
    kind_id: str
    name: str
    hit_dice: str | None
    description: str
    intelligence: int | None = None

    @property
    def counted_hit_dice(self) -> int | None:
        """The whole Hit Dice of a plain record such as 3, 3+1 or 1-1; None for anything else (for example 1/2)."""
        found = re.fullmatch(r"\s*(\d{1,2})\s*(?:[+-]\s*\d+)?\s*", self.hit_dice or "")
        return int(found[1]) if found and int(found[1]) else None


@dataclass(frozen=True, slots=True)
class Guidance:
    """The approved referee texts: which spells each serves, and in what order. Data; see the resource manifest."""
    texts: tuple[tuple[RuleText, tuple[str, ...]], ...]

    @classmethod
    def from_json(cls, raw: str) -> "Guidance":
        data = json.loads(raw)
        rows = tuple((RuleText("casting-guidance." + t["id"], t["text"], data["version"], t["basis"], t.get("state"),
                               tuple(t.get("caster_words", ())), tuple(t.get("classes", ())), t.get("requests", ""),
                               tuple(t.get("for_later_spells", ()))),
                      tuple(t["spells"]))
                     for t in data["texts"])
        if len({t.text_id for t, _ in rows}) != len(rows) or any(
                w not in t.text for t, _ in rows for w in (*t.caster_words, *t.for_later_spells)):
            raise SpellError("Invalid casting guidance")
        return cls(rows)

    def for_spell(self, code: str) -> tuple[RuleText, ...]:
        return tuple(t for t, spells in self.texts if ANY_SPELL in spells or code in spells)

    @property
    def states(self) -> tuple[RuleText, ...]:
        return tuple(t for t, _ in self.texts if t.state is not None)


@dataclass(frozen=True, slots=True)
class SpellQuestion:
    """Everything a reading depends on. Equal questions have one answer."""
    spell: SpellDefinition
    caster_level: int
    texts: tuple[RuleText, ...]
    rulings: tuple[Ruling, ...] = ()
    creatures: tuple[CreatureKind, ...] = ()
    weapons: tuple[tuple[str, str], ...] = ()
    in_force: tuple[RuleText, ...] = ()
    protections: tuple[RuleText, ...] = ()
    caster_facts: tuple[str, ...] = ()

    @property
    def states(self) -> tuple[RuleText, ...]:
        return tuple(t for t in self.texts if t.state is not None)

    @property
    def classes(self) -> tuple[tuple[str, RuleText], ...]:
        return tuple((c, t) for t in self.texts for c in t.classes)

    @property
    def judged(self) -> tuple[CreatureKind, ...]:
        """The kinds of creature the reading must judge: none when the spell reaches only its caster and defines no class."""
        return self.creatures if self.spell.range_feet or self.classes else ()

    def packet(self) -> dict:
        s = self.spell

        def rows(texts):
            return [{"text_id": t.text_id, "text": t.text} for t in texts]
        return {"spell": {"code": s.key.code, "name": s.name, "range": s.range_text, "duration": s.duration_text,
                          "effect": s.effect_text, "damage": s.damage_healing_text, "saving_throw": s.saving_throw_text,
                          "rules": s.rules_markdown, "source": s.source_reference},
                "caster_level": self.caster_level,
                "rulings": [{"ruling_id": r.ruling_id, "text": r.text} for r in self.rulings],
                "guidance": rows(t for t in self.texts if t.state is None), "states": rows(self.states),
                "creatures": [{"kind_id": k.kind_id, "name": k.name, "hit_dice": k.hit_dice, "description": k.description,
                               "intelligence": k.intelligence} for k in self.judged],
                "classes": [{"class": c, "defined_by": t.text_id} for c, t in self.classes],
                "weapons": [{"weapon_id": i, "name": n} for i, n in self.weapons],
                "in_force": rows(self.in_force), "caster_facts": list(self.caster_facts),
                "protections": rows(self.protections)}

    @property
    def key(self) -> str:
        return sha256(json.dumps([self.packet(), self.spell.key.record_date, self.spell.range_feet],
                                 sort_keys=True).encode("utf-8")).hexdigest()

    def quotable(self) -> tuple[str, ...]:
        s = self.spell
        return tuple(t for t in (s.range_text, s.duration_text, s.effect_text, s.damage_healing_text, s.saving_throw_text,
                                 s.rules_markdown, *(r.text for r in self.rulings),
                                 *(t.text for t in (*self.texts, *self.in_force, *self.protections)), *self.caster_facts) if t)


# ---- what the model answers --------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Lasts:
    amount: int
    per_level: int
    dice: int
    sides: int
    unit: str                                   # ROUND or TURN: the GameClock says how long each is


@dataclass(frozen=True, slots=True)
class Result:
    when: str
    kind: str
    on: str
    damage: tuple[int, int, int] | None = None  # dice, sides, plus
    missiles: int | None = None
    release_way: str | None = None
    state: RuleText | None = None
    light_radius_ft: float | None = None
    lasts: Lasts | None = None
    settled_here: tuple[str, ...] = ()          # sentences of the state's text that casting itself carries out
    kill_passage: str | None = None
    kill_weapons: tuple[str, ...] = ()
    later_save: str | None = None


@dataclass(frozen=True, slots=True)
class Way:
    way: str
    choose_when: str
    aim: str
    harmful: bool
    save: SaveCategory | None
    save_passage: str | None
    area_radius_ft: float | None
    pool: tuple[int, int] | None                # dice, sides: Hit Dice of creatures affected
    results: tuple[Result, ...]


@dataclass(frozen=True, slots=True)
class KindReading:
    can_be_affected: bool | None                # None: the texts do not settle it, so the referee must
    hit_dice: int | None
    saves_again: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class Protection:
    save: SaveCategory
    each_missile: bool
    passage: str


@dataclass(frozen=True, slots=True)
class SpellReading:
    code: str
    key: str
    ways: tuple[Way, ...]
    creatures: dict = field(hash=False)         # kind id -> KindReading
    classes: dict = field(hash=False)           # class -> {kind id: bool}
    spoiled_by: dict = field(hash=False)        # event -> passage
    barred: str | None                          # why this caster cannot cast now, in the model's words: referee only
    barred_by_fact: str | None                  # the caster fact that prevents it, in the host's own words, if it is one
    protections: dict = field(hash=False)       # protecting text id -> Protection

    def way(self, name: str) -> Way | None:
        return next((w for w in self.ways if w.way == name), None)


def _obj(**properties):
    return {"type": "object", "additionalProperties": False, "properties": properties, "required": list(properties)}


def _or_null(schema):
    return {"anyOf": [{"type": "null"}, schema]}


def _one_of(*values):
    return {"type": "string", "enum": list(values)}


def _maybe(*values):
    return {"type": ["string", "null"], "enum": [*values, None]}


def _list(items):
    return {"type": "array", "items": items}


_T, _I, _N, _B = {"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}
_SIZE = _or_null(_obj(size_ft=_N, measure=_one_of("RADIUS", "DIAMETER"), passage=_T))
_SAVE = _or_null(_obj(category=_one_of(*(c.value for c in SaveCategory)), passage=_T))
_RESULT = _obj(when=_one_of(ALWAYS, SAVE_FAILS, SAVE_SUCCEEDS), kind=_one_of(DAMAGE, STATE, LIGHT, HOLD),
               on=_one_of(CASTER, TARGET, PLACE, BEHIND_TARGET),
               damage=_or_null(_obj(dice=_I, sides=_I, plus=_I, passage=_T)), missiles={"type": ["integer", "null"]},
               release_way={"type": ["string", "null"]}, state_id={"type": ["string", "null"]}, light=_SIZE,
               lasts=_or_null(_obj(amount=_I, per_level=_I, dice=_I, sides=_I, unit=_one_of("ROUND", "TURN"), passage=_T)),
               settled_here=_list(_T), killing_blow=_or_null(_obj(passage=_T, weapon_ids=_list(_T))),
               later_save={"type": ["string", "null"]})
_WAY = _obj(way=_T, choose_when=_T, aim=_one_of(SELF, CREATURE, OBJECT, PLACE), harmful=_B, saving_throw=_SAVE, area=_SIZE,
            hit_dice=_or_null(_obj(dice=_I, sides=_I, passage=_T)), results=_list(_RESULT))
_ROWS = {"ways": _WAY,
         "creatures": _obj(kind_id=_T, can_be_affected={"type": ["boolean", "null"]}, hit_dice={"type": ["integer", "null"]},
                           saves_again=_maybe(*INTERVALS), reason=_T),
         "classes": _obj(**{"class": _T, "kind_ids": _list(_T), "passage": _T}),
         "spoiled_by": _obj(event=_one_of(*EVENTS), passage=_T),
         "protections": _obj(text_id=_T, saving_throw=_SAVE, each_missile=_B)}
SCHEMA = _obj(status=_one_of("OK", "NEEDS_RULING"), reason=_T, ways=_list(_WAY), creatures=_list(_ROWS["creatures"]),
              hit_dice_limit=_or_null(_obj(dice=_I, plus=_I, still_affected=_B, passage=_T)), classes=_list(_ROWS["classes"]),
              spoiled_by=_list(_ROWS["spoiled_by"]),
              cannot_cast_now=_or_null(_obj(text_id={"type": ["string", "null"]}, passage=_T, reason=_T)),
              protections=_list(_ROWS["protections"]))
_WORDS = dict(a=1, an=1, one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10, eleven=11, twelve=12)


def _shaped(value, schema) -> bool:
    """Does an untrusted value have exactly this (small) schema's shape? Strict: a bool is never a number."""
    if "anyOf" in schema:
        return any(_shaped(value, s) for s in schema["anyOf"])
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if value is None:
        return "null" in kinds
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, bool):
        return "boolean" in kinds
    if isinstance(value, dict):
        return "object" in kinds and set(value) == set(schema["properties"]) and all(
            _shaped(v, schema["properties"][k]) for k, v in value.items())
    if isinstance(value, list):
        return "array" in kinds and len(value) <= 64 and all(_shaped(v, schema["items"]) for v in value)
    if isinstance(value, int):
        return "integer" in kinds or "number" in kinds
    if isinstance(value, float):
        return "number" in kinds
    return isinstance(value, str) and "string" in kinds and len(value) <= 2000


def _unique(pairs):
    found = {}
    for key, value in pairs:
        if key in found:
            raise SpellError("Duplicate key in the reading")
        found[key] = value
    return found


def _says(passage: str, number: float) -> bool:
    """Is this number, as digits or as a small number word, in the passage?"""
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", passage)}
    return float(number) in found | {float(_WORDS[w]) for w in re.findall(r"[a-z]+", passage.lower()) if w in _WORDS}


class _Check:
    """Collects every fault of a reply, so that one correction can mend them all."""

    def __init__(self, question: SpellQuestion) -> None:
        self.q, self.faults, self._texts = question, [], question.quotable()

    def need(self, ok, fault: str) -> bool:
        if not ok:
            self.faults.append(fault)
        return bool(ok)

    def quoted(self, passage: str, where: str, text: str | None = None) -> str:
        """The text's own words that this passage quotes. A slip in copying is mended here; anything else is a fault."""
        found = locate(passage, self._texts if text is None else (text,))
        self.need(found is not None, f"{where}: the passage is not copied exactly from "
                  + ("one supplied text" if text is None else "the state's text"))
        return passage if found is None else found

    def numbers(self, passage: str, where: str, *numbers: float, dice: tuple[int, int] | None = None, also: str = "") -> None:
        """Every number stated must stand in the quoted words, or in the column that is printed for exactly this purpose."""
        passage = f"{self.quoted(passage, where)} {also}"
        for n in numbers:
            self.need(n == 0 or _says(passage, n), f"{where}: the passage does not contain the number {n:g}")
        if dice is not None and dice != (0, 0):
            self.need(f"{dice[0]}d{dice[1]}" in passage and 1 <= dice[0] <= 20 and 2 <= dice[1] <= 100,
                      f"{where}: the passage does not contain the dice {dice[0]}d{dice[1]}")

    def size(self, raw, where: str) -> float | None:
        if raw is None:
            return None
        self.numbers(raw["passage"], where, raw["size_ft"])
        self.need(0 < raw["size_ft"] <= 1000, f"{where}: not a usable size")
        return raw["size_ft"] / (2 if raw["measure"] == "DIAMETER" else 1)

    def save(self, raw, where: str) -> SaveCategory | None:
        if raw is None:
            return None
        raw["passage"] = self.quoted(raw["passage"], where)
        return SaveCategory(raw["category"])

    def lasts(self, raw, where: str) -> Lasts | None:
        """The printed or ruled number columns, where they exist, must agree with the reading."""
        spell, ruled = self.q.spell, next((r for r in self.q.rulings if r.subject == "DURATION"), None)
        value = None
        if raw is not None:
            value = Lasts(raw["amount"], raw["per_level"], raw["dice"], raw["sides"], raw["unit"])
            self.numbers(raw["passage"], where, value.amount, value.per_level, dice=(value.dice, value.sides),
                         also=ruled.text if ruled else spell.duration_text or "")
            self.need(min(value.amount, value.per_level, value.dice, value.sides) >= 0
                      and value.amount + value.per_level + value.dice > 0, f"{where}: not a usable duration")
        known = ((ruled.value, "TURN") if ruled else (spell.duration_turns, "TURN") if spell.duration_turns is not None
                 else (spell.duration_rounds, "ROUND") if spell.duration_rounds is not None else None)
        if known is not None:
            self.need(value == Lasts(int(known[0]), 0, 0, 0, known[1]),
                      f"{where}: the duration in force is {known[0]:g} {known[1].lower()}(s)")
        return value

    def result(self, raw, way, aim: str, area: bool, saves: bool, where: str) -> Result:
        need, kind, on = self.need, raw["kind"], raw["on"]
        used = {k for k in ("damage", "missiles", "release_way", "state_id", "light") if raw[k] is not None}
        wanted = {DAMAGE: {"damage", "missiles"}, STATE: {"state_id"}, LIGHT: {"state_id", "light"},
                  HOLD: {"state_id", "missiles", "release_way"}}[kind]
        need(used == wanted, f"{where}: {kind} uses exactly these fields: {', '.join(sorted(wanted))}")
        need(on in {SELF: (CASTER,), CREATURE: (TARGET, BEHIND_TARGET), OBJECT: (TARGET,),
                    PLACE: (TARGET, PLACE) if area else (PLACE,)}[aim], f"{where}: {on} does not fit the aim {aim}")
        need(kind != DAMAGE or on == TARGET, f"{where}: damage falls on the target")
        need(kind != HOLD or on == CASTER, f"{where}: what is held stays with the caster")
        need(on != BEHIND_TARGET or kind == LIGHT, f"{where}: only a light can be behind the target")
        need(raw["when"] == ALWAYS or saves, f"{where}: without a saving throw every result is ALWAYS")
        damage = None
        if raw["damage"] is not None:
            d = raw["damage"]
            damage = (d["dice"], d["sides"], d["plus"])
            self.numbers(d["passage"], f"{where} damage", abs(d["plus"]), dice=(d["dice"], d["sides"]))
        need(raw["missiles"] is None or 1 <= raw["missiles"] <= 20, f"{where}: not a usable number of missiles")
        state = next((t for t in self.q.states if t.text_id == raw["state_id"]), None)
        need(raw["state_id"] is None or state is not None, f"{where}: unknown state_id")
        lasts = self.lasts(raw["lasts"], f"{where} lasts") if kind != DAMAGE else None
        need(kind != DAMAGE or raw["lasts"] is None, f"{where}: damage does not last")
        need(kind not in (LIGHT, HOLD) or raw["lasts"] is not None, f"{where}: a {kind} needs its duration")
        text = state.text if state else ""
        settled = tuple(dict.fromkeys(self.quoted(s, where, text) for s in raw["settled_here"]))
        kill = raw["killing_blow"] and {**raw["killing_blow"], "passage": self.quoted(raw["killing_blow"]["passage"], where, text)}
        later_save = raw["later_save"] and self.quoted(raw["later_save"], where, text)
        for passage in (*settled, *filter(None, (kill and kill["passage"], later_save))):
            need(len(passage) >= 12, f"{where}: quote the whole sentence of the state")
        need(kind != LIGHT or settled, f"{where}: settled_here must list what the state says about the light it gives")
        if kill is not None:
            need(set(kill["weapon_ids"]) <= {i for i, _ in self.q.weapons}, f"{where}: unknown weapon_id")
        # Of the state's text casting carries out the light it gives, a blow that kills outright and what is marked for later
        # spells. Whoever keeps the ongoing rules is told that these are seen to. Anything else the model lists stays with him:
        # a sentence that each of the two leaves to the other would be lost without a word.
        carried_out = dict.fromkeys((*(settled if kind == LIGHT else ()), *((kill["passage"],) if kill else ()),
                                     *(state.for_later_spells if state else ())))
        light = self.size(raw["light"], f"{where} light")
        need(light is None or light == int(light), f"{where}: the light desk counts whole feet")
        return Result(raw["when"], kind, on, damage, raw["missiles"], raw["release_way"], state, light, lasts, tuple(carried_out),
                      kill and kill["passage"], tuple(sorted(set(kill["weapon_ids"]))) if kill else (), later_save)

    def way(self, raw) -> Way:
        need, name = self.need, raw["way"]
        where = f"way {name!r}"
        need(re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+){0,5}", name), f"{where}: a way is named in small letters and hyphens")
        need(raw["choose_when"].strip(), f"{where}: say when to choose it")
        aim, reach, ruled = raw["aim"], self.q.spell.range_feet, next((r for r in self.q.rulings if r.subject == "AREA"), None)
        need(aim == SELF or (reach or 0) > 0, f"{where}: this spell reaches nothing beyond the caster")
        need(aim != SELF or not raw["harmful"], f"{where}: a spell on the caster alone harms no other creature")
        area = self.size(raw["area"], f"{where} area")
        if ruled is None and raw["hit_dice"] is None and raw["saving_throw"] is None and raw["results"] and all(
                r["kind"] == LIGHT and r["on"] == PLACE for r in raw["results"]):
            area = None                     # the size of the light, given twice: nobody is affected in it
        need(area is None or aim == PLACE, f"{where}: an area is aimed at a PLACE")
        need(ruled is None or area == ruled.value, f"{where}: the area in force is a circle with a radius of "
             + (f"{ruled.value:g} ft" if ruled else ""))
        save = self.save(raw["saving_throw"], f"{where} saving_throw")
        need(save is None or aim == CREATURE or area is not None, f"{where}: only a creature makes a saving throw")
        pool = None
        if raw["hit_dice"] is not None:
            pool = (raw["hit_dice"]["dice"], raw["hit_dice"]["sides"])
            self.numbers(raw["hit_dice"]["passage"], f"{where} hit_dice", dice=pool)
            need(area is not None, f"{where}: hit_dice needs an area")
        need(raw["results"], f"{where}: a way does something")
        need(save is None or any(r["when"] != ALWAYS for r in raw["results"]), f"{where}: say what the saving throw decides")
        return Way(name, raw["choose_when"].strip()[:300], aim, raw["harmful"], save,
                   raw["saving_throw"] and raw["saving_throw"]["passage"], area, pool,
                   tuple(self.result(r, name, aim, area is not None, save is not None, f"{where} result {n}")
                         for n, r in enumerate(raw["results"], 1)))


def parse(raw: str, q: SpellQuestion) -> SpellReading:
    """The checked reading, or a SpellError that names every fault. Unknown or unproven content is never used."""
    try:
        row = json.loads(raw, object_pairs_hook=_unique)
    except (TypeError, ValueError):
        raise SpellError("The reply is not the requested object") from None
    if not _shaped(row, SCHEMA):
        raise SpellError("The reply does not have the requested fields")
    if row["status"] != "OK":
        raise SpellError("NEEDS_RULING: " + row["reason"].strip()[:300])
    c = _Check(q)
    ways = tuple(c.way(w) for w in row["ways"])
    c.need(ways and len({w.way for w in ways}) == len(ways), "ways: list each way once")
    held = [(w, r) for w in ways for r in w.results if r.kind == HOLD]
    for w, r in held:
        later = next((x for x in ways if x.way == r.release_way), None)
        c.need(later is not None and later is not w and later.aim == CREATURE and not any(x.kind == HOLD for x in later.results),
               f"way {w.way!r}: release_way must name the way that is carried out on release")
    c.need([k["kind_id"] for k in row["creatures"]] == [k.kind_id for k in q.judged],
           "creatures: answer for every supplied kind, in order")
    reaches = any(w.aim != SELF for w in ways)
    counted = any(w.pool for w in ways)
    again = any(r.later_save for w in ways for r in w.results)
    limit = row["hit_dice_limit"]
    if limit is not None:
        c.numbers(limit["passage"], "hit_dice_limit", limit["dice"], limit["plus"])
    creatures = {}
    for kind, k in zip(q.judged, row["creatures"]):
        where, can = f"creature {kind.kind_id!r}", k["can_be_affected"] if reaches else None
        whole = kind.counted_hit_dice
        if can and counted and whole is None:
            can = None                                   # the record cannot be counted: the referee must settle it
        elif can and counted:
            c.need(k["hit_dice"] == whole, f"{where}: its recorded Hit Dice count as {whole}")
        if can and limit is not None and whole is not None:
            plus = int(re.sub(r"\s", "", (kind.hit_dice or "")[len(str(whole)):].strip()) or 0)
            edge = (limit["dice"], limit["plus"])
            c.need((whole, plus) < edge or (limit["still_affected"] and (whole, plus) == edge),
                   f"{where}: it has more Hit Dice than the limit")
        c.need(not (can and again) or k["saves_again"] is not None, f"{where}: say when it saves again")
        creatures[kind.kind_id] = KindReading(can, whole if counted else None, k["saves_again"] if again else None,
                                              k["reason"].strip()[:300])
    c.need([x["class"] for x in row["classes"]] == [n for n, _ in q.classes], "classes: answer for every supplied class, in order")
    known = {k.kind_id for k in q.judged}
    classes = {}
    for (name, text), x in zip(q.classes, row["classes"]):
        c.need(set(x["kind_ids"]) <= known, f"class {name}: unknown kind_id")
        c.quoted(x["passage"], f"class {name}")
        classes[name] = {k: k in x["kind_ids"] for k in known}
    c.need(row["spoiled_by"] and len({e["event"] for e in row["spoiled_by"]}) == len(row["spoiled_by"]),
           "spoiled_by: say, once each, which event interrupts a casting")
    spoiled = {e["event"]: c.quoted(e["passage"], f"spoiled_by {e['event']}") for e in row["spoiled_by"]}
    barred, by_fact = row["cannot_cast_now"], None
    if barred is not None:
        # A fact is one short sentence without an id, so the rule that it meets may be named and quoted instead of it.
        source, rules = [t.text for t in q.in_force if t.text_id == barred["text_id"]], {None, *(t.text_id for t in q.texts)}
        if not source and q.caster_facts and barred["text_id"] in rules:
            source = q.quotable()
            by_fact = locate(barred["passage"], q.caster_facts) or (q.caster_facts[0] if len(q.caster_facts) == 1 else None)
        c.need(locate(barred["passage"], source) is not None,
               "cannot_cast_now: name the text in in_force, or the caster fact, that prevents the casting, and quote it")
    c.need([p["text_id"] for p in row["protections"]] == [t.text_id for t in q.protections],
           "protections: answer for every supplied protection, in order")
    protections = {}
    for text, p in zip(q.protections, row["protections"]):
        if p["saving_throw"] is not None:
            words = c.quoted(p["saving_throw"]["passage"], f"protection {text.text_id!r}", text.text)
            protections[text.text_id] = Protection(SaveCategory(p["saving_throw"]["category"]), p["each_missile"], words)
    if c.faults:
        raise SpellError("; ".join(dict.fromkeys(c.faults)))
    return SpellReading(q.spell.key.code, q.key, ways, creatures, classes,
                        spoiled,
                        None if barred is None else barred["reason"].strip()[:200] or "The rules prevent it",
                        by_fact, protections)


@contextmanager
def _reading(reader, questions):
    def read(question):
        try:
            reader.read(question)
        except SpellError:
            pass
    if not getattr(reader._policy, "allows_parallel_planning", False):      # an injected model answers one call at a time
        yield
        for question in questions:
            read(question)
        return
    parent = prepare_parallel_audit(reader._policy._audit)      # every call is recorded under the turn that started it

    def branch(question):
        with independent_audit_branch(parent):
            read(question)
    with ThreadPoolExecutor(max_workers=len(questions), thread_name_prefix="spell-reading") as pool:
        for question in questions:
            pool.submit(copy_context().run, branch, question)
        yield


class SpellReader:
    """CB-11. One bounded call for each spell and set of circumstances that is new; never one per round or redraw."""

    MAX_OUTPUT_TOKENS = 4096            # the ceiling CB-06 and CB-10 already have
    EFFORT = "low"                      # part of what the owner approves: the reply is long and must arrive in 15 seconds

    def __init__(self, policy, *, instructions: str, guidance: Guidance, max_attempts: int = 2) -> None:
        self._policy, self._instructions, self.guidance, self._max = policy, instructions, guidance, max_attempts
        self._readings: dict[str, SpellReading] = {}
        self._replies: dict[str, str] = {}                  # what the model sent for each of them
        self._refused: dict[str, str] = {}
        self._reconsidered: set[str] = set()
        self._asking: dict[str, RLock] = {}
        self._lock = RLock()
        self.calls = 0
        self.rejections: tuple[Rejection, ...] = ()         # of the latest reading, for a reviewer

    def known(self, question: SpellQuestion) -> SpellReading | None:
        return self._readings.get(question.key)

    def answered(self, question: SpellQuestion) -> bool:
        """Read, or refused: either way it is not asked again in this battle."""
        return question.key in self._readings or question.key in self._refused

    def read_all(self, questions: list[SpellQuestion]):
        """A context in which these questions are answered while the caller does something else; leaving it waits for all.

        Whatever cannot be read is left for the moment it is needed; only then is there a failure to report.
        """
        return _reading(self, questions) if questions else nullcontext()

    def read(self, question: SpellQuestion) -> SpellReading:
        key = question.key
        with self._one_at_a_time(key):  # the same question waits for its answer instead of being asked twice
            if key in self._refused:
                raise SpellError(self._refused[key])
            if key not in self._readings:
                try:
                    self._readings[key] = self._ask(question)
                except SpellUnavailable:
                    raise
                except SpellError as exc:
                    self._refused[key] = str(exc)
                    raise
            return self._readings[key]

    def _one_at_a_time(self, key: str):
        with self._lock:
            return self._asking.setdefault(key, RLock())

    def reconsider(self, question: SpellQuestion, fault: str) -> bool:
        """An accepted reading turned out to be of no use to those who work with it: ask once more, with the reason.

        True when there is another reading to try. One that cannot be used the second time either is refused for the rest of
        this battle, like any other faulty reading.
        """
        key = question.key
        with self._one_at_a_time(key):
            if key not in self._readings:
                return False
            held, reply = self._readings.pop(key), self._replies.pop(key)
            if key in self._reconsidered:
                self._refused[key] = fault
                return False
            try:
                self._readings[key] = self._ask(question, fault, reply)
            except SpellUnavailable:
                self._readings[key], self._replies[key] = held, reply           # nothing was answered: everything stays as it was
                raise
            except SpellError as exc:
                self._refused[key] = str(exc)
                return False
            self._reconsidered.add(key)
            return True

    def ask_refused_again(self) -> None:
        """A spell whose reading was refused is not asked for again in the same battle; a new battle may try once more."""
        self._refused.clear()
        self._reconsidered.clear()

    def _ask(self, question: SpellQuestion, fault: str = "", refused: str | None = None) -> SpellReading:
        rejections = ()
        for attempt in range(1, self._max + 1):
            packet = {"task": "READ_SPELL", **question.packet(), "corrections_needed": fault, "refused_reading": refused}
            begin_attempt(attempt)
            self.calls += 1
            with provider_task("READ_SPELL"):
                try:
                    raw = self._policy._invoke(instructions=self._instructions,
                        input_text=json.dumps(packet, separators=(",", ":")), response_schema=SCHEMA,
                        response_schema_name="spell_reading", max_output_tokens=self.MAX_OUTPUT_TOKENS, max_text_chars=32000,
                        reasoning_effort=self.EFFORT)
                except (ProviderResponseError, ModelResponseInvalid):
                    domain_validation("REJECTED", "SPELL_READING", reason="NOT_READABLE")
                    fault, refused = "The reply could not be read", None
                    rejections += (Rejection(attempt, {question.spell.key.code: fault}, None),)
                    continue
                except Exception:
                    domain_validation("ERROR", "SPELL_READING")
                    raise SpellUnavailable("The spell could not be read just now") from None
                try:
                    reading = parse(raw, question)
                except SpellError as exc:
                    fault = str(exc)
                    open_question = fault.startswith("NEEDS_RULING")
                    domain_validation("REJECTED", "SPELL_READING", reason="NEEDS_RULING" if open_question else "NOT_ACCEPTED")
                    rejections += (Rejection(attempt, {question.spell.key.code: fault}, raw),)
                    if open_question:
                        break           # asking again does not create a missing rule
                    refused = raw
                    continue
                domain_validation("PASSED", "SPELL_READING")
                self.rejections, self._replies[question.key] = rejections, raw
                return reading
        error = SpellError(fault)
        error.rejections = self.rejections = rejections
        raise error
