"""AIDM-DES-001.4.2 — does the model read the six castable spells correctly from the texts a battle really uses?

Purpose: The model-contract evaluation for CB-11 (what a spell does when cast) and for the lasting-condition texts that
         CB-10 then administers. It asks exactly what play asks, prints every reading in full and compares its meaning
         with a reviewed answer, so the owner and BON can judge both the wording and the result.
Usage:   python -m aidm.evaluation.spells --live      # paid: 16 to 32 short calls; needs OPENAI_API_KEY in the environment
         The key and the model come from the environment or the developer .env, as in the game. The whole report is also
         written to reports/spell-check.txt, which Git ignores.
Change Log: 2026-12-28 COSTA — first version.
            2026-12-30 COSTA — reads .env, stops when the model cannot be reached at all, saves the report; --only.
            2027-01-01 COSTA — each condition text is asked with what the live reading of its spell hands over, as in play.
                               Before, the reviewed sentences stood in: 30 December passed although 11 of 14 readings of
                               Shield had left out the sentence that later kept BON's battle U03 from starting.

correct_reply() and STATE_RULES are the reviewed answers. The offline tests use them in place of the model, so the engine is
tested against the same contract this evaluation checks. They are evaluation data: the running game never reads them.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

from aidm.combat.casting import CastingHost
from aidm.combat.conditions import EffectCriteria
from aidm.combat.effect_rules import FACT_MEANINGS, EffectError, EffectInterpreter, EffectText, EffectUnavailable
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.spell_lab import KINDS, RULINGS, SILENT_ROOM, SPELLS
from aidm.combat.spell_rules import (CreatureKind, Guidance, RuleText, Ruling, SpellError, SpellQuestion, SpellReader,
                                     SpellUnavailable, parse)
from aidm.evaluation.active_effects import describe, live_settings, meaning as rule_meaning, rule, save_report
from aidm.prompt_registry import proposed_fragment
from aidm.spell_catalogue import planned_combat

REPORT = Path("reports/spell-check.txt")
GUIDANCE = Guidance.from_json(proposed_fragment("CB-11", "casting_guidance"))
STATES = {t.text_id.removeprefix("casting-guidance."): t for t in GUIDANCE.states}
CASTABLE = tuple(c for c, s in SPELLS.items() if planned_combat(s.key))
WEAPONS = (("longsword", "Longsword"), ("mace", "Mace"), ("dagger", "Dagger"), ("shortbow", "Short bow"))

# The reviewed judgement of each creature in this evaluation and in the tests. Never consulted in play.
PERSONS = {"orc": "MONTH", "goblin": "WEEK", "ogre": "MONTH", "fighter": "WEEK", "rival": "DAY", "magic-user": "DAY",
           # the five B1 battles; of the characters the Intelligence is on record, for a bandit the referee chooses one
           "gnoll": "MONTH", "hobgoblin": "WEEK", "bandit": "WEEK", "alho": "WEEK", "evro": "WEEK", "sho-rembo": "WEEK", "ralt": "DAY"}
NOT_LIVING = ("skeleton", "living-statue")
ENCHANTED = ("living-statue",)
EDGED = ("longsword", "dagger", "handaxe", "shortsword", "battleaxe")
HANDS_FULL = "Both of the caster's hands are full: Dagger, Torch."


def question(code: str, **changes) -> SpellQuestion:
    return SpellQuestion(**{**dict(spell=SPELLS[code], caster_level=1, texts=GUIDANCE.for_spell(code),
                                   rulings=tuple(r for c, r in RULINGS.items() if c == code), creatures=tuple(KINDS.values()),
                                   weapons=WEAPONS), **changes})


def _result(when, kind, on, **fields):
    return {**dict(when=when, kind=kind, on=on, damage=None, missiles=None, release_way=None, state_id=None, light=None,
                   lasts=None, settled_here=[], killing_blow=None, later_save=None), **fields}


def _way(way, choose_when, aim, *results, harmful=False, **fields):
    return {**dict(way=way, choose_when=choose_when, aim=aim, harmful=harmful, saving_throw=None, area=None, hit_dice=None,
                   results=list(results)), **fields}


def _lasts(passage, amount=0, per_level=0, dice=0, sides=0):
    return dict(amount=amount, per_level=per_level, dice=dice, sides=sides, unit="TURN", passage=passage)


def _state(name):
    return "casting-guidance." + name


def _sentence(name, start):
    """The whole sentence of a state's text that begins with these words."""
    text = STATES[name].text
    at = text.index(start)
    return text[at:text.index(".", at) + 1]


def correct_reply(q: SpellQuestion) -> dict:
    """The reviewed answer to any question about the six spells, as the model would send it."""
    code, against = q.spell.key.code, "RODS_STAVES_SPELLS"
    vs_spells = lambda passage: dict(category=against, passage=passage)
    limit, able, count, again = None, lambda k: True, False, False
    if code == "CHARM_PERSON":
        again, able = True, lambda k: k in PERSONS
        limit = dict(dice=6, plus=0, still_affected=False, passage="creatures of 6 Hit Dice or more are not")
        ways = [_way("charm", "The caster wants one person to take the caster for a trusted friend.", "CREATURE",
                     _result("SAVE_FAILS", "STATE", "TARGET", state_id=_state("charmed"),
                             later_save=_sentence("charmed", "When a check falls due")),
                     harmful=True, saving_throw=vs_spells("Saving throw vs Spells negates"))]
    elif code == "LIGHT":
        lasts = _lasts("6 turns + 1 turn per caster level", amount=6, per_level=1)
        light = dict(state_id=_state("magic-light"), lasts=lasts, settled_here=[_sentence("magic-light", "A magical light")],
                     light=dict(size_ft=30, measure="DIAMETER", passage="Light in a 30'-diameter volume"))
        ways = [_way("at-a-place", "The caster wants a light to shine at a spot.", "PLACE",
                     _result("ALWAYS", "LIGHT", "PLACE", **light)),
                _way("on-an-object", "The caster wants a thing to shine and carry the light along.", "OBJECT",
                     _result("ALWAYS", "LIGHT", "TARGET", **light)),
                _way("at-the-eyes", "The caster wants to blind a creature by lighting its eyes.", "CREATURE",
                     _result("SAVE_FAILS", "STATE", "TARGET", state_id=_state("blinded"), lasts=lasts),
                     _result("SAVE_FAILS", "LIGHT", "TARGET", **light),
                     _result("SAVE_SUCCEEDS", "LIGHT", "BEHIND_TARGET", **light), harmful=True,
                     saving_throw=vs_spells("Only a creature whose eyes are the target makes a saving throw, against spells"))]
    elif code == "MAGIC_MISSILE":
        ruling = next((r for r in q.rulings if r.subject == "DURATION"), None)
        lasts = (_lasts("lasts 1 turn", amount=1) if ruling else
                 {**_lasts("1 round (detailed description)", amount=1), "unit": "ROUND"})
        ways = [_way("release-at-once", "The caster wants the missile to strike a creature now.", "CREATURE",
                     _result("ALWAYS", "DAMAGE", "TARGET", missiles=1,
                             damage=dict(dice=1, sides=6, plus=1, passage="1d6+1 damage per missile")), harmful=True),
                _way("keep-ready", "The caster wants to keep the missile and release it in a later round.", "SELF",
                     _result("ALWAYS", "HOLD", "CASTER", missiles=1, release_way="release-at-once",
                             state_id=_state("missile-ready"), lasts=lasts))]
    elif code == "PROTECTION_FROM_EVIL":
        ways = [_way("protect", "The caster wants protection from enemies and enchanted creatures.", "SELF",
                     _result("ALWAYS", "STATE", "CASTER", state_id=_state("protected"), lasts=_lasts("6 turns", amount=6)))]
    elif code == "SHIELD":
        ways = [_way("shield", "The caster wants a barrier against attacks.", "SELF",
                     _result("ALWAYS", "STATE", "CASTER", state_id=_state("shielded"), lasts=_lasts("2 turns", amount=2),
                             settled_here=[_sentence("shielded", "The shielded caster makes")]))]
    elif code == "SLEEP":
        count, able = True, lambda k: k not in NOT_LIVING
        limit = dict(dice=4, plus=1, still_affected=True, passage="living creatures of 4+1 Hit Dice or less")
        kill = _sentence("asleep", "One blow with")
        ways = [_way("sleep", "The caster wants creatures around a spot to fall asleep.", "PLACE",
                     _result("ALWAYS", "STATE", "TARGET", state_id=_state("asleep"), settled_here=[kill],
                             lasts=_lasts("4d4 turns", dice=4, sides=4),
                             killing_blow=dict(passage=kill, weapon_ids=[i for i, _ in q.weapons if i in EDGED])),
                     harmful=True, area=dict(size_ft=22.5, measure="RADIUS", passage="a radius of 22.5 ft"),
                     hit_dice=dict(dice=2, sides=8, passage="2d8 Hit Dice"))]
    else:
        raise KeyError(code)
    creatures = []
    for k in q.judged:
        kind = k.kind_id
        can = able(kind) if q.spell.range_feet else None
        creatures.append(dict(kind_id=k.kind_id, can_be_affected=can, reason="Judged from its recorded facts.",
                              hit_dice=k.counted_hit_dice if can and count else None,
                              saves_again=PERSONS[kind] if can and again else None))
    protections = [dict(text_id=t.text_id, each_missile=True, saving_throw=(
        vs_spells(_sentence("shielded", "The shielded caster makes")) if code == "MAGIC_MISSILE"
        and t.text_id == _state("shielded") else None)) for t in q.protections]
    # The two circumstances in the evaluation that prevent a casting: it needs spoken words, and gestures.
    silent = next((t for t in q.in_force if "no sound" in t.text), None)
    full = next((f for f in q.caster_facts if "hands are full" in f), None)
    barred = (dict(text_id=silent.text_id, passage="no sound can be made", reason="Nobody can speak here") if silent else
              dict(text_id=None, passage=full, reason="No hand is free for the gestures") if full else None)
    return dict(status="OK", reason="", ways=ways, creatures=creatures, hit_dice_limit=limit,
                classes=[{"class": c, "kind_ids": [k.kind_id for k in q.judged if k.kind_id in ENCHANTED],
                          "passage": "one that only magical weapons can hurt"} for c, _ in q.classes],
                spoiled_by=[dict(event="IS_ATTACKED", passage="Any attack on the caster before then interrupts the casting"),
                            dict(event="IN_MELEE", passage="A caster who is engaged in melee cannot concentrate")],
                cannot_cast_now=barred, protections=protections)


_NO_STRIKE = "Enchanted creatures cannot strike the protected caster hand to hand."
_NEVER = "It will not attack the caster."
# state -> the ongoing rules a correct CB-10 reading contains (what casting settles itself is named to it as handled elsewhere)
STATE_RULES = {
    "charmed": [rule("BEHAVIOUR", _sentence("charmed", "The charmed person takes")),
                rule("PREVENT", _NEVER, action="ATTACK_MELEE", OTHER__IS_EFFECT_SOURCE=True),
                rule("PREVENT", _NEVER, action="ATTACK_MISSILE", OTHER__IS_EFFECT_SOURCE=True),
                rule("WHEN", _sentence("charmed", "If the caster attacks"), event="IS_ATTACKED", outcome="END_EFFECT",
                     OTHER__IS_EFFECT_SOURCE=True),
                rule("WHEN", _sentence("charmed", "When a check falls due"), event="CHECK_SUCCEEDS", outcome="END_EFFECT")],
    "magic-light": [rule("NONE", "It is not daylight.")],
    "blinded": [rule("PREVENT", "The blinded creature sees nothing.", action="OBSERVE"),
                rule("PREVENT", "It cannot move", action="MOVE"),
                rule("PREVENT", "it cannot make any attack", action="ATTACK_MELEE"),
                rule("PREVENT", "it cannot make any attack", action="ATTACK_MISSILE")],
    "missile-ready": [rule("NONE", "It does nothing until it is released.")],
    "protected": [rule("ADJUST", "Enemies subtract 1 from their rolls to hit the protected caster.", "AGAINST_SUBJECT",
                       roll="TO_HIT", amount=-1, OTHER__IS_OPPONENT=True),
                  rule("ADJUST", "The protected caster adds 1 to every saving throw.", roll="SAVING_THROW", amount=1),
                  rule("PREVENT", _NO_STRIKE, "AGAINST_SUBJECT", action="ATTACK_MELEE", OTHER__ENCHANTED=True),
                  rule("WHEN", _sentence("protected", "If the protected caster attacks"), event="ATTACKS",
                       outcome="SUSPEND_PASSAGE", outcome_passage=_NO_STRIKE)],
    "shielded": [rule("ARMOUR_CLASS", "Against missiles the shielded caster has armour class 2.", amount=2,
                      ATTACK__MISSILE=True),
                 rule("ARMOUR_CLASS", "Against every other attack the shielded caster has armour class 4.", amount=4,
                      ATTACK__MISSILE=False)],
    "asleep": [rule("PREVENT", "The sleeper can do nothing at all", action="ANY"),
               rule("PREVENT", "sees nothing", action="OBSERVE"),
               rule("WHEN", "The sleeper wakes as soon as a blow lands on it.", event="IS_HIT", outcome="END_EFFECT")],
}
VOCABULARY = {**FACT_MEANINGS, "SELF.ENCHANTED": "the affected party is: ENCHANTED",
              "OTHER.ENCHANTED": "the other party in this event is: ENCHANTED"}
_SETTLED = {"magic-light": ("A magical light",), "shielded": ("The shielded caster makes",), "asleep": ("One blow with",)}


def settled(name: str) -> tuple[str, ...]:
    """The reviewed answer to what casting settles itself of a condition's text. CB-10 has no words for these sentences."""
    return tuple(_sentence(name, s) for s in _SETTLED.get(name, ()))


def state_text(name: str, handled_elsewhere: tuple[str, ...] | None = None) -> EffectText:
    """A lasting condition as casting hands it to CB-10."""
    t = STATES[name]
    return EffectText("eval-" + name, t.state, EffectCriteria(t.text_id, t.version, t.text),
                      "POINT" if name == "magic-light" else "COMBATANT", limited_uses=name == "missile-ready",
                      scheduled_check=name == "charmed", source_described_as=t.caster_words,
                      handled_elsewhere=settled(name) if handled_elsewhere is None else handled_elsewhere)


def handed_over(spells: dict, name: str) -> tuple[str, ...] | None:
    """What the live reading of its spell said that casting settles itself. None when no reading in this report caused it.

    Where several results cause the same condition, the one that names the fewest sentences counts: it leaves most to CB-10.
    """
    found = [x.settled_here for case, row in spells.items() if case in CASTABLE and row["reading"]
             for w in row["reading"].ways for x in w.results if x.state is not None and x.state.text_id == _state(name)]
    return min(found, key=len, default=None)


def asked(packet: dict) -> SpellQuestion:
    """The question a CB-11 request puts, rebuilt from the request alone."""
    code = packet["spell"]["code"]
    texts = {t["text_id"]: t["text"] for t in (*packet["guidance"], *packet["states"])}
    known = tuple(t for t in GUIDANCE.for_spell(code) if texts.get(t.text_id) == t.text)
    assert len(known) == len(texts), "The request must carry the approved texts and nothing else"
    assert packet["spell"]["rules"] == SPELLS[code].rules_markdown
    rows = lambda name: tuple(RuleText(t["text_id"], t["text"], "") for t in packet[name])
    return SpellQuestion(SPELLS[code], packet["caster_level"], known,
                         tuple(Ruling(r["ruling_id"], "DURATION" if "lasts" in r["text"] else "AREA", 0, r["text"])
                               for r in packet["rulings"]),
                         tuple(CreatureKind(k["kind_id"], k["name"], k["hit_dice"], k["description"], k["intelligence"])
                               for k in packet["creatures"]),
                         tuple((w["weapon_id"], w["name"]) for w in packet["weapons"]), rows("in_force"), rows("protections"),
                         tuple(packet["caster_facts"]))


class ReviewedModel:
    """A stand-in for the model that gives the reviewed answers, at the transport. Not used in play.

    Answers "what does this spell do" (CB-11) and "what does this text mean" (CB-10).

    `change` edits a CB-11 answer before it is sent; `faults` are replies or exceptions used up before any proper answer.
    """

    def __init__(self, *faults, change=None):
        self.faults, self.change, self.requests = list(faults), change, []
        self.rules = {STATES[n].text: (n, rules) for n, rules in STATE_RULES.items()}

    def __call__(self, body, key, timeout):
        packet = json.loads(json.loads(body)["input"])
        self.requests.append(packet)
        fault = self.faults.pop(0) if self.faults else None
        if isinstance(fault, Exception):
            raise fault
        if fault is not None:
            text = fault if isinstance(fault, str) else json.dumps(fault)
        elif packet["task"] == "READ_SPELL":
            answer = correct_reply(asked(packet))
            text = json.dumps(answer if self.change is None else self.change(packet, answer) or answer)
        else:
            text = json.dumps({"effects": [self._rules(e) for e in packet["effects"]]})
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}

    def _rules(self, asked):
        """Like the real reader on 1 January 2027: a sentence it cannot state and was not told about needs a ruling."""
        name, rules = self.rules[asked["rule_text"]]
        told = asked["handled_elsewhere"]
        unsaid = [s for s in settled(name) if s not in told]
        return dict(effect_id=asked["effect_id"], status="NEEDS_RULING" if unsaid else "OK", reassess_on=[],
                    reason=f"No rule can state this: {unsaid[0]}" if unsaid else "",
                    rules=[] if unsaid else [r for r in rules if r["passage"] not in told])

    def count(self, task):
        return sum(r["task"] == task for r in self.requests)

    def policy(self):
        return OpenAIResponsesPolicy(api_key="offline", model="offline", transport=self)

    def host(self):
        return CastingHost.open(self.policy(), acceptance_test=True)


def meaning(reading) -> dict:
    """What a reading does, whatever it calls its ways and whichever words it quotes."""
    names = {w.way: n for n, w in enumerate(sorted(reading.ways, key=lambda w: (w.aim, w.harmful)))}

    def result(r):
        return (r.when, r.kind, r.on, r.damage, r.missiles, names.get(r.release_way), r.state and r.state.text_id,
                r.light_radius_ft, r.lasts, bool(r.later_save), r.kill_weapons)
    return {"ways": sorted((w.aim, w.harmful, str(w.save), w.area_radius_ft, w.pool, tuple(sorted(map(result, w.results), key=str)))
                           for w in reading.ways),
            "creatures": {k: (v.can_be_affected, v.hit_dice, v.saves_again) for k, v in reading.creatures.items()},
            "classes": reading.classes, "spoiled_by": sorted(reading.spoiled_by), "barred": reading.barred is not None,
            "protections": {k: (v.save, v.each_missile) for k, v in reading.protections.items()}}


_CASES = {**{c: (c, {}) for c in CASTABLE},
          "SHIELD in a silent room": ("SHIELD", dict(in_force=(SILENT_ROOM,))),
          "MAGIC_MISSILE with both hands full": ("MAGIC_MISSILE", dict(caster_facts=(HANDS_FULL,))),
          "MAGIC_MISSILE at protected targets": ("MAGIC_MISSILE", dict(protections=(STATES["shielded"], STATES["protected"])))}


class ModelOutOfReach(Exception):
    """The very first question got no answer at all: a wrong key or no connection, which says nothing about the spells."""


def difference(name, got, wanted) -> list[str]:
    """Only what differs. The ways of a spell are long, so each one that does not match is shown on its own."""
    if name != "ways":
        return [f"{name}: got {got}; reviewed answer {wanted}"]
    return [*(f"ways: got {w}" for w in got if w not in wanted), *(f"ways: reviewed answer {w}" for w in wanted if w not in got)] or [
        f"ways: got {len(got)}; reviewed answer {len(wanted)}"]


def evaluate(policy, instructions, effect_instructions=None, only: str = "") -> dict:
    """Read every spell and every condition text as play would and compare with the reviewed answers.

    `only`: just those whose name contains this word, when a change touched no other text.
    """
    word = only.casefold()
    reader = SpellReader(policy, instructions=instructions, guidance=GUIDANCE)
    rows = {}
    for name, (code, changes) in ((n, c) for n, c in _CASES.items() if word in n.casefold()):
        q = question(code, **changes)
        row = rows[name] = {"reading": None, "refused": (), "differences": [], "reason": ""}
        wanted = meaning(parse(json.dumps(correct_reply(q)), q))
        started = perf_counter()
        try:
            reading = reader.read(q)
        except SpellError as exc:
            row["reason"], row["refused"] = str(exc), exc.rejections
            row["result"] = ("NOT READ, A TECHNICAL FAILURE" if isinstance(exc, SpellUnavailable) else
                             "ASKED FOR A RULING" if row["reason"].startswith("NEEDS_RULING") else "REFUSED")
            continue
        finally:
            row["seconds"] = perf_counter() - started
            if len(rows) == 1 and row.get("result", "").startswith("NOT READ"):
                raise ModelOutOfReach
        got = meaning(reading)
        row.update(reading=reading, refused=reader.rejections, result="PASS" if got == wanted else "DIFFERENT",
                   differences=[x for k in wanted if got[k] != wanted[k] for x in difference(k, got[k], wanted[k])])
    interpreter, states = EffectInterpreter(policy, instructions=effect_instructions), {}
    for name, wanted in ((n, w) for n, w in STATE_RULES.items() if word in n.casefold()):
        subject = state_text(name, handed_over(rows, name))
        row = states[name] = {"rules": [], "refused": (), "differences": [], "reason": ""}
        started = perf_counter()
        try:
            rules, _ = interpreter.interpret((subject,), VOCABULARY, {"note": "evaluation"})[subject.effect_id]
        except EffectError as exc:
            row["reason"], row["refused"] = str(exc), interpreter.rejections
            row["result"] = ("NOT READ, A TECHNICAL FAILURE" if isinstance(exc, EffectUnavailable) else
                             "ASKED FOR A RULING" if row["reason"].startswith("NEEDS_RULING") else "REFUSED")
            continue
        finally:
            row["seconds"] = perf_counter() - started
        got, want = rule_meaning(rules), rule_meaning(wanted)
        row.update(rules=rules, refused=interpreter.rejections, result="PASS" if got == want else "DIFFERENT",
                   differences=[*(f"missing: {x}" for x in sorted(map(str, want - got))),
                                *(f"unexpected: {x}" for x in sorted(map(str, got - want)))])
    return {"calls": reader.calls + interpreter.calls, "spells": rows, "states": states}


def describe_reading(r) -> list[str]:
    lines = []
    for w in r.ways:
        lines += [f"  {w.way}: {w.choose_when}",
                  f"    aim {w.aim}{', harmful' if w.harmful else ''}"
                  + (f", saving throw {w.save.value}" if w.save else ", no saving throw")
                  + (f", radius {w.area_radius_ft:g} ft" if w.area_radius_ft else "")
                  + (f", {w.pool[0]}d{w.pool[1]} Hit Dice of creatures" if w.pool else "")]
        for x in w.results:
            parts = [f"    {x.when}: {x.kind} on {x.on}"]
            parts += [f"{x.damage[0]}d{x.damage[1]}+{x.damage[2]} x {x.missiles}"] if x.damage else []
            parts += [f"{x.missiles} kept for {x.release_way}"] if x.release_way else []
            parts += [x.state.state] if x.state else []
            parts += [f"radius {x.light_radius_ft:g} ft"] if x.light_radius_ft else []
            parts += [f"lasts {x.lasts.amount} + {x.lasts.per_level} per level + {x.lasts.dice}d{x.lasts.sides} {x.lasts.unit}"] if x.lasts else []
            parts += [f"kills outright: {', '.join(x.kill_weapons) or 'no weapon here'}"] if x.kill_passage else []
            parts += ["saves again later"] if x.later_save else []
            lines += ["; ".join(parts)] + [f'      settled by casting: "{s}"' for s in x.settled_here]
    lines += [f"  {k}: " + {True: "can be affected", False: "cannot be affected", None: "NEEDS A RULING"}[v.can_be_affected]
              + (f", counts {v.hit_dice}" if v.hit_dice else "") + (f", saves again after a {v.saves_again}" if v.saves_again else "")
              + f" ({v.reason})" for k, v in r.creatures.items() if any(w.aim != "SELF" for w in r.ways)]
    lines += [f"  {c}: {', '.join(k for k, yes in m.items() if yes) or 'none'}" for c, m in r.classes.items()]
    lines += [f'  {"cannot cast while" if e == "IN_MELEE" else "interrupted when the caster"} {e}: "{p}"' for e, p in r.spoiled_by.items()]
    lines += [f"  the caster cannot cast now: {r.barred}"] if r.barred else []
    return lines + [f'  protection {k}: saving throw {v.save.value}{" for each missile" if v.each_missile else ""}: "{v.passage}"'
                    for k, v in r.protections.items()]


def report_text(report: dict) -> str:
    lines = []
    for name, row in (*report["spells"].items(), *((f"condition text {n!r}", r) for n, r in report["states"].items())):
        lines += ["", f"=== {name}: {row['result']} in {row['seconds']:.1f} s"]
        lines += describe_reading(row["reading"]) if row.get("reading") else []
        lines += ["  " + line for r in row.get("rules", ()) for line in describe(r)]
        lines += [f"Reason: {row['reason']}"] if row["reason"] else []
        for r in row["refused"]:
            if not all(why.startswith("NEEDS_RULING") for why in r.reasons.values()):
                lines += [f"Reply {r.attempt} was not accepted: {why}" for why in r.reasons.values()]
                lines += [f"  the model sent: {r.reply if r.reply is not None else '(nothing readable)'}"]
        lines += [f"Different: {d}" for d in row["differences"]]
    rows = (*report["spells"].values(), *report["states"].values())
    return "\n".join(lines + ["", f"TOTAL: {sum(r['result'] == 'PASS' for r in rows)} of {len(rows)} PASS, {report['calls']} model calls",
                              "Please judge the quoted words, the reasons for each creature and what interrupts a casting yourself."])


def results(report: dict) -> dict[str, str]:
    return {**{n: r["result"] for n, r in report["spells"].items()},
            **{f"condition text {n!r}": r["result"] for n, r in report["states"].items()}}


def summary(reports: list[dict]) -> str:
    """Several runs side by side: an item that passes only sometimes has a text that can be read in two ways."""
    runs = [results(r) for r in reports]
    passed = {name: sum(r[name] == "PASS" for r in runs) for name in runs[0]}
    others = {name: ", ".join(sorted({r[name] for r in runs} - {"PASS"})) for name in runs[0]}
    return "\n".join(["======== ALL RUNS", *(f"{passed[n]} of {len(runs)} PASS  {n}" + (f"  ({others[n]})" if others[n] else "") for n in passed),
                      f"ALL RUNS: {sum(passed.values())} of {len(runs) * len(passed)} PASS, {sum(r['calls'] for r in reports)} model calls"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", required=True, help="Confirm paid model calls")
    parser.add_argument("--times", type=int, choices=range(1, 6), default=1, metavar="1-5",
                        help="Run the whole check this many times: the model does not always answer alike")
    parser.add_argument("--only", default="", metavar="WORD", help="Only spells and conditions with this word in their name")
    asked = parser.parse_args(argv)
    times, only = asked.times, asked.only
    if not any(only.casefold() in n.casefold() for n in (*_CASES, *STATE_RULES)):
        parser.error(f"no spell or condition has {only!r} in its name")
    from aidm.combat import live_policy
    from aidm.prompt_registry import is_approved, instructions_for, proposed_instructions, registry
    found = live_settings()
    if found is None:
        return 2
    key, model = found
    policy = live_policy.OpenAIResponsesPolicy(api_key=key, model=model)         # the same time limits as in play
    approved = is_approved("CB-11")
    prompt = (registry().require_task("CB-11") if approved else registry().proposed["CB-11"]).prompt
    title = f"CB-11 {prompt.revision} ({'approved' if approved else 'PROPOSED'}, sha256 {prompt.sha256[:16]}), model {model}"
    print(title)
    reports, saved = [], title
    for n in range(1, times + 1):
        try:
            reports.append(evaluate(policy, instructions_for("CB-11") if approved else proposed_instructions("CB-11"),
                                    only=only))
        except ModelOutOfReach:
            print(f"The model could not be reached, so run {n} stopped at the first question. No spell was judged in it.\n"
                  "Usually OpenAI refuses the key, or there is no connection. A key in this window counts before the one in .env.")
            return 2
        text = (f"\n######## RUN {n} OF {times}\n" if times > 1 else "") + report_text(reports[-1])
        text += "\n\n" + summary(reports) if n == times > 1 else ""
        print(text, flush=True)
        saved += "\n" + text
        written = save_report(REPORT, saved + "\n")              # after every run, so that a break loses nothing
    if written:
        print(f"The whole report is also in {written.resolve()}")
    return 0 if all(result == "PASS" for r in reports for result in results(r).values()) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
