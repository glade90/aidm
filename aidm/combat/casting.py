"""AIDM-DES-001.4.2 — casting spells in combat: what may be cast now, at what, and what exactly happens.

Purpose: Administer a checked spell reading (aidm.combat.spell_rules) inside one encounter: the caster's real prepared
         spells, the destination, the dice, the saving throws, the damage, and what the spell leaves behind. Lasting
         results go to the effect desk (DES-006.3) with their own rule text; time, light and places keep their owners.
Usage:   host = CastingHost.open(policy, acceptance_test=False)       # None while the texts are not approved
         engine = CombatEngine(..., effects=host.effect_desk(...), casting=host.casting_desk(setup))
         engine.casting.check(SpellOrder("ralt", "CAST", "SLEEP", cover=("goblin-1",)))   # CastRefused, or how it is aimed
Change Log: 2026-12-28 COSTA — first version.
            2027-01-01 COSTA — when the rules of a lasting result cannot be kept, the spell is read again with the reason;
                               how often a spell was prepared is told; a battle that cannot be prepared says so.
            2027-01-02 COSTA — a test battle may begin with spells drawn at random.

Boundaries:
  * No spell, condition or creature is named here. Codes and labels are data and decide nothing.
  * The model reads the texts; this module never asks it for a decision, a number of dice or a result.
  * check() reads only. resolve() rolls every die and changes nothing. The engine then commits the whole cast in one step,
    so a refusal, a missing die or a technical fault can neither spend a spell twice nor half apply one.
  * A prepared spell is spent through the synthetic Expedition hand-off (DES-001.4.1). Knowing a spell is not having it.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import combinations, count
from math import atan2, cos, dist, floor, hypot, isfinite, sin, sqrt
from random import SystemRandom
import re

from aidm.bookkeeper.effects import EffectDesk, EffectProposal
from aidm.geometry import SpatialError
from aidm.movement import _support
from aidm.prompt_registry import (fragment_for, instructions_for, is_approved, proposed_fragment, proposed_instructions)
from aidm.saving_throws import SaveContext, SaveGuidance, SaveReceipt, SaveRequest
from aidm.spell_catalogue import SpellDefinition, Spellbook, planned_combat
from aidm.spell_handoff import MockExpedition, PreparedInstance, SpellExpenditureReceipt, SyntheticSpend

from .conditions import ConditionInstance, EffectCriteria, EffectSubject, Overlap
from .dice import Die, RawDieResult
from .effect_rules import EffectError, EffectInterpreter, EffectUnavailable, SharedInterpreter
from .initiative import CAST, MAGIC_ACTIONS, RELEASE
from .live_policy import OpenAIResponsesPolicy
from .rules_reference import UnsupportedRule
from .save_agent import effect_modifiers, save_actor
from .spell_rules import (ALWAYS, BEHIND_TARGET, CREATURE, DAMAGE, HOLD, OBJECT, PLACE, SAVE_FAILS, SAVE_SUCCEEDS, SELF,
                          STATE, CreatureKind, Guidance, KindReading, Lasts, Result, RuleText, Ruling, SpellError,
                          SpellQuestion, SpellReader, SpellReading, SpellUnavailable, Way)

RULESET = "MentzerBECMI"
_INTERVAL_SECONDS = {"DAY": 86400, "WEEK": 604800}      # a month has no length until the calendar exists
_GRID_FT = 2.5
ONCE = {1: "once", 2: "twice"}
_ACCEPT_OR_CHANGE = "Say so if that is accepted, or choose another spot or action."


class PreparationRefused(SpellError):
    """A spell that belongs to the battle's preparation cannot take hold, so the battle does not begin. Safe to show."""


class CastRefused(UnsupportedRule):
    """The order cannot be accepted, or cannot be carried out now. Nothing was spent, rolled or changed.

    `fact` is one plain sentence for the caster's own player, and `text` the same with what the player can say to it.
    `asks` is True when that is itself the question to answer.
    """

    def __init__(self, code: str, fact: str, *, asks: bool = False, choice: str = "") -> None:
        super().__init__(fact)
        self.code, self.fact, self.text, self.asks = code, fact, f"{fact} {choice}".rstrip(), asks


# ---- what a battle brings ----------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class SpellOrder:
    """What the caster's player asked for, typed. It names a destination or the creatures to reach, never a result."""
    actor_id: str
    action: str                                             # CAST, or RELEASE of a spell that is kept ready
    spell: str
    way: str | None = None
    target_id: str | None = None                            # a creature, the bearer of a thing, or the thing
    point_ft: tuple[float, float] | None = None
    cover: tuple[str, ...] = ()                             # creatures to reach; own side only if the player accepts it
    # One creature named in the other of these two fields means the same thing and is not asked for again.
    spare: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CasterSetup:
    actor_id: str
    level: int
    book: Spellbook
    prepared: tuple[PreparedInstance, ...]
    expedition_id: str = "synthetic-expedition"
    languages: tuple[str, ...] = ()                         # those on the character's record; empty when none are recorded
    drawn: int = 0                                          # test battles: only so many of `prepared`, drawn at each start


@dataclass(frozen=True, slots=True)
class CastingSetup:
    """Everything spells need in one battle, frozen before play. No database is read afterwards."""
    spells: tuple[SpellDefinition, ...]
    casters: tuple[CasterSetup, ...]
    creatures: tuple[CreatureKind, ...]
    kind_of: tuple[tuple[str, str], ...]                    # combatant -> kind of creature
    rulings: tuple[tuple[str, Ruling], ...] = ()            # spell code -> an approved decision from the rules profile
    enabled: bool = True                                    # the scene's explicit capability; it permits nobody by itself
    scene_rules: tuple[RuleText, ...] = ()                  # what the module or the place says that can bear on casting
    already_cast: tuple[SpellOrder, ...] = ()               # test preparations: spells that took hold before the battle begins
    seconds_left: int | None = None                         # ... and, when they are running out, what is left of their time

    def __post_init__(self) -> None:
        kinds, known = {k.kind_id for k in self.creatures}, {s.key for s in self.spells}
        if (type(self.enabled) is not bool or len({s.key.code for s in self.spells}) != len(self.spells)
                or not {k for _, k in self.kind_of} <= kinds or len(dict(self.kind_of)) != len(self.kind_of)
                or not {c.actor_id for c in self.casters} <= set(dict(self.kind_of))
                or any(p.spell not in known for c in self.casters for p in c.prepared)
                or any(type(c.drawn) is not int or not 0 <= c.drawn <= len(c.prepared) for c in self.casters)):
            raise SpellError("Invalid casting setup")


@dataclass(frozen=True, slots=True)
class CastingTexts:
    """The prompt and rule texts that casting uses, as one set."""
    instructions: str
    guidance: Guidance
    planner: str
    effects: str
    conversation: str
    influence: str                                          # the DM's: speaking to a creature under somebody's influence


class CastingHost:
    """What one running service shares between its battles: the texts and what the model has already read."""

    def __init__(self, policy, texts: CastingTexts, *, interpreter=None) -> None:
        self.texts = texts
        self.reader = SpellReader(policy, instructions=texts.instructions, guidance=texts.guidance)
        self.interpreter = SharedInterpreter(interpreter or EffectInterpreter(policy))
        self.draw = SystemRandom().sample                   # the system's own randomness, as for the dice

    @classmethod
    def open(cls, policy, *, acceptance_test: bool) -> "CastingHost | None":
        """With approved texts, for everyone. With proposed ones, only on a host that opted in to the acceptance test."""
        if is_approved("CB-11"):
            text, prompt = fragment_for, instructions_for
        elif acceptance_test:
            text, prompt = proposed_fragment, proposed_instructions
        else:
            return None
        return cls(policy, CastingTexts(prompt("CB-11"), Guidance.from_json(text("CB-11", "casting_guidance")),
                                        text("CB-01", "spell_contract"), text("CB-01", "active_effects_contract"),
                                        text("DM-01", "spell_contract"), text("DM-01", "influence_contract")))

    @classmethod
    def for_intent_policy(cls, intent_policy, *, acceptance_test: bool) -> "CastingHost | None":
        """The host for the model a service already uses; None for a scripted service, which cannot read a rule text."""
        policy = getattr(getattr(intent_policy, "_runtime", None), "_policy", intent_policy)
        return cls.open(policy, acceptance_test=acceptance_test) if isinstance(policy, OpenAIResponsesPolicy) else None

    def effect_desk(self, runtime, setup: CastingSetup) -> EffectDesk:
        states = self.texts.guidance.states
        return EffectDesk(runtime, self.interpreter, sources={(t.text_id, t.version): t.text for t in states},
                          requests={(t.text_id, t.version): t.requests for t in states if t.requests})

    def casting_desk(self, setup: CastingSetup) -> "CastingDesk":
        return CastingDesk(setup, self.reader, self.texts, self.draw)


# ---- orders and results ------------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Aim:
    """A legal destination now. `members` is for the referee side only: it can include combatants nobody sees."""
    definition: SpellDefinition
    reading: SpellReading
    way: Way
    prepared: PreparedInstance | None
    kept: ConditionInstance | None
    target_id: str | None = None
    point: tuple[float, float, float] | None = None
    distance_ft: float | None = None
    members: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Strike:
    """What the spell does to one creature. Rolled and complete, not yet applied."""
    target_id: str
    save: SaveReceipt | None
    damage: int
    damage_rolls: tuple[RawDieResult, ...]
    missiles: int
    stopped: int                                            # missiles that a protection of the target stopped
    protection_saves: tuple[SaveReceipt, ...]
    results: tuple[Result, ...]
    affected: bool = True                                   # False: the spell reached a creature it can do nothing to
    damage_throws: tuple[tuple[int, tuple[int, ...], int], ...] = ()    # each missile that got through: sides, faces, plus


@dataclass(frozen=True, slots=True)
class LeftBehind:
    """What casting itself must remember about one lasting result; everything else is in the effect."""
    result: Result
    save: object                                            # SaveCategory of its saving throw, or None
    saves_again: str | None


@dataclass(frozen=True, slots=True)
class Cast:
    order: SpellOrder
    aim: Aim
    pool_rolls: tuple[RawDieResult, ...] = ()
    lasting: tuple[tuple[Result, int | None, tuple[RawDieResult, ...]], ...] = ()       # result, seconds, dice
    strikes: tuple[Strike, ...] = ()
    left_out: tuple[tuple[str, str], ...] = ()                                          # in the area but not affected, why
    proposals: tuple[EffectProposal, ...] = ()
    left_behind: tuple[tuple[str, LeftBehind], ...] = ()                                # by effect id


def best_place(engine, caster_id: str, *, reach_ft: float, radius_ft: float, cover, keep_out):
    """The spot the caster can see that reaches most of the wanted creatures and nobody to be kept out, or None.

    Among equal spots the one nearest to the middle of the creatures it reaches, then the smaller coordinates, so the same
    positions always give the same spot. Uses positions and sight only; it judges no rule and chooses no creature.
    """
    nodes = {n.entity_id: (n.x_ft, n.y_ft, n.z_ft) for n in engine.spatial_provider.snapshot().nodes}
    scene, z = engine.definition.battleground.computed_scene, nodes[caster_id][2]
    wanted, avoid, r = [nodes[c][:2] for c in cover], [nodes[c][:2] for c in keep_out], radius_ft * (1 - 1e-9)
    spots = set(wanted)
    for (ax, ay), (bx, by) in combinations(wanted, 2):
        half, mx, my = hypot(bx - ax, by - ay) / 2, (ax + bx) / 2, (ay + by) / 2
        if 0 < half <= r:
            rise = sqrt(r * r - half * half) / (2 * half)
            spots |= {(mx, my), (mx - (by - ay) * rise, my + (bx - ax) * rise), (mx + (by - ay) * rise, my - (bx - ax) * rise)}
    low = [max(scene.lower[i], min(w[i] for w in wanted) - r) for i in (0, 1)]
    high = [min(scene.upper[i], max(w[i] for w in wanted) + r) for i in (0, 1)]
    spots |= {(low[0] + i * _GRID_FT, low[1] + j * _GRID_FT) for i in range(floor((high[0] - low[0]) / _GRID_FT) + 1)
              for j in range(floor((high[1] - low[1]) / _GRID_FT) + 1)}
    ranked = []
    for spot in spots:
        near = [d for d in (dist(spot, w) for w in wanted) if d <= radius_ft + 1e-9]
        if near and all(scene.lower[i] <= spot[i] <= scene.upper[i] for i in (0, 1)) and not any(
                dist(spot, a) <= radius_ft + 1e-9 for a in avoid):
            ranked.append((-len(near), round(sum(d * d for d in near), 6), *spot))
    for _, _, x, y in sorted(ranked):
        facts = engine.point_facts(caster_id, (x, y, z))
        if facts["line_of_sight"] is True and facts["visible"] and facts["distance_ft"] <= reach_ft:
            return x, y, z
    return None


def listed(names) -> str:
    """'Light', 'Light and Sleep', 'Light, Shield and Sleep'."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _names(engine, ids) -> str:
    return listed([engine._actors[i].display_name for i in ids])


class CastingDesk:
    """The magic of one encounter. Trusted host code: a model, a player or a browser never calls it directly."""

    def __init__(self, setup: CastingSetup, reader: SpellReader, texts: CastingTexts, draw) -> None:
        self.setup, self.reader, self.texts, self._draw = setup, reader, texts, draw
        self._spells = {s.key.code: s for s in setup.spells}
        self._casters = {c.actor_id: c for c in setup.casters}
        self._kind = dict(setup.kind_of)
        self._ledgers: dict[str, MockExpedition] = {}
        self._receipts: dict[str, list[SpellExpenditureReceipt]] = {}
        self._left: dict[str, tuple[PreparedInstance, ...]] = {}        # what each caster still has once the fight is settled
        self._accepted: dict[str, SpellReading] = {}
        self._about: dict[str, LeftBehind] = {}
        self.engine = None

    def attach(self, engine) -> None:
        """Join one combat and take over each caster's unspent prepared spells."""
        actors = {a.encounter_actor_id: a for a in engine.definition.members}
        if (self.engine is not None or engine.effects is None or engine.definition.battleground.computed_scene is None
                or set(self._kind) != set(actors)):
            raise SpellError("Casting needs the effect desk, computed positions and a kind for every combatant")
        self.engine = engine
        for c in tuple(self._casters.values()):
            if c.drawn:
                chosen = self._draw(c.prepared, c.drawn)
                c = self._casters[c.actor_id] = replace(c, prepared=tuple(p for p in c.prepared if p in chosen))
            self._ledgers[c.actor_id] = MockExpedition(c.expedition_id, c.actor_id, c.book, c.prepared)
            self._ledgers[c.actor_id].enter(engine.definition.encounter_id)
            self._receipts[c.actor_id] = []
        self.reader.ask_refused_again()
        for order in self.setup.already_cast:       # a test preparation: the same path as in play, before anybody acts
            earlier = f"before-the-battle.{order.actor_id}"
            for n in range(1000):                               # it took hold: a saving throw that succeeds is thrown again
                try:
                    cast = self.resolve(order, f"{earlier}.{n}")
                except CastRefused as exc:
                    raise PreparationRefused(exc.fact) from None
                if not any(s.save is not None and s.save.success for s in cast.strikes):
                    break
            self.spend(order, cast.aim.prepared, earlier)
            self.remember(cast)
            left = self.setup.seconds_left
            engine.apply_effect(tuple(replace(p, duration_seconds=min(left, p.duration_seconds)) if left and p.duration_seconds else p
                                      for p in cast.proposals), earlier)

    @contextmanager
    def reading_ahead(self):
        """While the battle is being set up, let the model read what the casters have prepared.

        This only saves the players waiting time later. Whatever cannot be read now is asked again when it is needed.
        """
        wanted = [(c, self.question(c, code)) for c in self._casters for code in dict.fromkeys(
            p.spell.code for p in self._unspent(c))] if self.setup.enabled else []
        wanted = [(c, q) for c, q in wanted if self.reader.known(q) is None]
        with self.reader.read_all([q for _, q in wanted]):
            yield
        for caster, question in wanted:
            try:
                fault = self._rehearse_early(caster, question)
                if fault and self.reader.reconsider(question, fault):
                    self._rehearse_early(caster, question)
            except SpellUnavailable:
                pass

    def _rehearse_early(self, caster: str, question: SpellQuestion) -> str | None:
        """Have the texts of what a spell can leave behind read as well, for the caster and the first creature it can reach.

        Returns why they cannot be kept, if that is so.
        """
        definition, reading = question.spell, self.reader.known(question)
        if reading is None:
            return None
        self._classify(reading)
        victim = next((a for a in self._kind if self.engine._actors[a].side_id != self.engine._actors[caster].side_id
                       and self._judged(reading, a).can_be_affected), None)
        at = next((n.x_ft, n.y_ft, n.z_ft) for n in self.engine.spatial_provider.snapshot().nodes if n.entity_id == caster)
        batch = []
        for way in reading.ways:
            holder = caster if way.aim in (SELF, OBJECT) else victim or caster
            aim = Aim(definition, reading, way, None, None, target_id=holder, point=at)
            batch += [self._proposal(SpellOrder(caster, CAST, reading.code), aim, r, holder, f"rehearsal-{len(batch) + n}", 1)
                      for n, r in enumerate(x for x in way.results if x.state is not None)]
        try:
            return self._why_not_kept(tuple(batch))
        except SpatialError:
            return None

    @staticmethod
    def _criteria(text: RuleText) -> EffectCriteria:
        return EffectCriteria(text.text_id, text.version, text.text)

    # ---- the caster's spells -------------------------------------------------------------------------------------------
    def is_caster(self, actor_id: str) -> bool:
        return actor_id in self._ledgers

    def drew_lots(self) -> tuple[str, ...]:
        """The casters who began this battle with spells drawn at random."""
        return tuple(c.actor_id for c in self._casters.values() if c.drawn)

    def _unspent(self, actor_id: str) -> tuple[PreparedInstance, ...]:
        return self._left[actor_id] if actor_id in self._left else self._ledgers[actor_id].snapshot().available

    def ready(self, actor_id: str) -> tuple[str, ...]:
        """The names of the spells this caster can still cast, one for each preparation."""
        return tuple(self._spells[p.spell.code].name for p in self._unspent(actor_id)) if self.is_caster(actor_id) else ()

    def kept(self, actor_id: str) -> tuple[ConditionInstance, ...]:
        """Magic already cast that this caster keeps ready, oldest first."""
        return tuple(e for e in self.engine.effects.conditions.active_effects()
                     if e.actor_id == actor_id and e.instance_id in self._about
                     and self._about[e.instance_id].result.kind == HOLD)

    def kept_names(self, actor_id: str) -> tuple[str, ...]:
        return tuple(self._spells[self._spell_of(e)].name for e in self.kept(actor_id))

    def kind_name(self, actor_id: str) -> str:
        return next(k.name for k in self.setup.creatures if k.kind_id == self._kind[actor_id])

    def languages(self, actor_id: str) -> tuple[str, ...]:
        return self._casters[actor_id].languages if actor_id in self._casters else ()

    def names_a_spell(self, text: str) -> bool:
        """Does the text contain the name of a spell? Evidence that an order may be about magic; it decides nothing."""
        words = lambda t: " " + " ".join(re.findall(r"\w+", t.casefold())) + " "
        return any(words(s.name) in words(text) for s in self._spells.values())

    @staticmethod
    def _spell_of(effect: ConditionInstance) -> str:
        return dict(effect.parameters)["spell"]

    def question(self, actor_id: str, code: str) -> SpellQuestion:
        """What the model is asked about this spell for this caster now. The same circumstances give the same question."""
        e, effects = self.engine, self.engine.effects
        weapons = {i.item_ref: i.label for a in e.definition.members for i in a.equipped_items if self._is_weapon(i.item_ref)}
        active = effects.conditions.active_effects()
        own = {x.criteria.source_ref for x in active if x.actor_id == actor_id == x.source_actor_id}   # the caster's own magic
        bearing = {x.criteria.source_ref: x.criteria for x in active
                   if x.instance_id in self._about and self._bears_on_spells(self._about[x.instance_id].result)}

        def texts(criteria):
            return tuple(RuleText(c.source_ref, c.text, c.source_version) for c in sorted(criteria, key=lambda c: c.source_ref))
        here = tuple(replace(r, basis="", state=None) for r in self.setup.scene_rules)
        return SpellQuestion(self._spells[code], self._casters[actor_id].level, self.reader.guidance.for_spell(code),
                             tuple(r for c, r in self.setup.rulings if c == code), self.setup.creatures,
                             tuple(sorted(weapons.items())),
                             (*here, *texts(c for c in effects.governing_text(actor_id) if c.source_ref not in own)),
                             texts(bearing.values()), self._hands_fact(actor_id))

    def _is_weapon(self, item_ref: str) -> bool:
        try:
            return bool(self.engine.provider.weapon(item_ref, self.engine.profile))
        except UnsupportedRule:
            return False

    @staticmethod
    def _bears_on_spells(result: Result) -> bool:
        """Does the state's text settle something when another spell reaches its bearer?"""
        return result.state is not None and bool(result.state.for_later_spells)

    def _hands_fact(self, actor_id: str) -> tuple[str, ...]:
        """Gestures need a hand. Said only when both are full; whether that prevents this spell is for the reading."""
        e, actor = self.engine, self.engine._actors[actor_id]
        lights = () if e._lighting is None else e._lighting.ledger.held_by(actor_id)
        available = 2 if e._lighting is None else e._lighting.hands_available(actor_id)
        used = e._equipment_hands(actor)
        if used is None or available is None or used + (e._lighting.ledger.hands_used_by_lights(actor_id) if lights else 0) < available:
            return ()
        held = [i.label for i in actor.equipped_items if i.item_ref == e._wielded_refs[actor_id]
                or e.is_shield(i.item_ref)] + [s.label for s in lights]
        return (f"Both of the caster's hands are full: {', '.join(held)}.",)

    def reading(self, actor_id: str, code: str) -> SpellReading:
        return self.reader.read(self.question(actor_id, code))

    def menu(self, actor_id: str) -> dict:
        """What the planner needs to write the player's words down as an order. Player knowledge only; it decides nothing.

        What a spell does, and to whom, is left out: that is read from its rule, and shows when the spell takes effect. With
        a single way there is nothing to choose either.
        """
        codes = tuple(dict.fromkeys(p.spell.code for p in self._unspent(actor_id))) if self.setup.enabled else ()
        asked, ready = {c: self.question(actor_id, c) for c in codes}, []
        with self.reader.read_all([q for q in asked.values() if not self.reader.answered(q)]):
            pass                                            # what has changed since the last look is read at the same time
        if not all(map(self.reader.answered, asked.values())):
            raise SpellUnavailable("The caster's spells could not be read just now")
        for code in codes:
            d, row = self._spells[code], {"spell": code, "name": self._spells[code].name}
            reading = self.reader.known(asked[code])
            if reading is None:
                ready.append({**row, "ways": []})           # it cannot be used: naming it brings the referee's reason
                continue
            ready.append({**row, "range_ft": d.range_feet, "ways": [
                {"way": w.way, **({"choose_when": w.choose_when} if len(reading.ways) > 1 else {}), "aim": w.aim,
                 **({"reaches_creatures_within_ft": w.area_radius_ft} if w.area_radius_ft else {})} for w in reading.ways]})
        now = self.engine.effects.now
        return {"can_cast": ready,
                "kept_ready": [{"spell": self._spell_of(e), "name": self._spells[self._spell_of(e)].name,
                                "missiles": e.remaining_uses, "seconds_left": e.expiry_at_game_seconds - now}
                               for e in self.kept(actor_id)],
                "other_spells": [{"spell": c, "name": s.name} for c, s in self._spells.items() if c not in codes]}

    # ---- may it be cast, and at what ------------------------------------------------------------------------------------
    def check(self, order: SpellOrder) -> Aim:
        """The present legal destination, or CastRefused. Reads only: no die, no spell, no time, no effect."""
        e, actor = self.engine, self.engine._actors.get(order.actor_id)
        if actor is None or order.action not in MAGIC_ACTIONS or not self.is_caster(order.actor_id):
            raise CastRefused("NOT_A_CASTER", f"{actor.display_name if actor else 'That combatant'} cannot cast spells.")
        who, definition = actor.display_name, self._spells.get(order.spell)
        if not self.setup.enabled:
            raise CastRefused("MAGIC_DISABLED", "Spells cannot be cast in this battle.")
        if definition is None:
            raise CastRefused("UNKNOWN_SPELL", f"{who} knows no such spell.")
        name, prepared, kept = definition.name, None, None
        if order.action == RELEASE:
            kept = next((k for k in self.kept(order.actor_id) if self._spell_of(k) == order.spell), None)
            if kept is None:
                raise CastRefused("NOTHING_KEPT", f"{who} is not keeping {name} ready.")
        else:
            if not planned_combat(definition.key):
                raise CastRefused("SPELL_NOT_SUPPORTED", f"{name} cannot be cast in combat yet.")
            if definition.key not in self._casters[order.actor_id].book.known_keys:
                raise CastRefused("SPELL_NOT_KNOWN", f"{name} is not in {who}'s spell book.")
            prepared = next((p for p in self._unspent(order.actor_id) if p.spell == definition.key), None)
            if prepared is None:
                times = sum(p.spell == definition.key for p in self._casters[order.actor_id].prepared)    # cast or interrupted
                raise CastRefused("SPELL_NOT_PREPARED", f"{who} knows {name} but has not prepared it." if not times else
                                  f"{who} prepared {name} {ONCE.get(times, f'{times} times')}, and has none left.")
        denied = e.effect_denial(order.actor_id, "CAST", order.target_id if order.target_id in e._actors else None)
        if denied is not None:
            raise CastRefused("CASTING_PREVENTED", f"{who} cannot use magic now ({denied.label.replace('_', ' ').lower()}).")
        try:
            reading = self.reading(order.actor_id, order.spell)
        except SpellUnavailable:
            raise
        except SpellError:
            raise CastRefused("SPELL_NEEDS_RULING", f"{name} needs a ruling before it can be cast.") from None
        if reading.barred and order.action == CAST:
            raise CastRefused("CASTING_PREVENTED", f"{who} cannot cast now. {reading.barred_by_fact}" if reading.barred_by_fact
                              else f"Something here prevents {who} from casting now.")
        if order.action == CAST and "IN_MELEE" in reading.spoiled_by:
            # Before the round only what his own side can see may refuse the order; in the magic phase the whole truth counts.
            engaging = e._engaging_opponents(order.actor_id, known_only=e._accepted_spells.get(order.actor_id) is not order)
            if engaging:
                raise CastRefused("CASTER_ENGAGED_IN_MELEE", e._engaged_text(actor, engaging, "concentrate on a spell") + ".")
        way = self._way(order, reading, kept, name, who)
        aim = Aim(definition, reading, way, prepared, kept)
        aim = {SELF: self._at_self, CREATURE: self._at_creature, OBJECT: self._at_object, PLACE: self._at_place}[way.aim](
            order, aim, who, name)
        open_question = CastRefused("SPELL_NEEDS_RULING", f"What {name} leaves behind needs a ruling before it can be cast.")
        try:
            self._classify(reading)
        except EffectError:                                     # this battle already goes by another reading of that class
            raise open_question from None
        fault = self._rehearse(order, aim)
        if fault is None:
            return aim
        if self.reader.reconsider(self.question(order.actor_id, order.spell), fault):
            return self.check(order)                            # once more, with the second reading; there is no third
        raise open_question

    def _way(self, order, reading, kept, name, who) -> Way:
        if kept is not None:
            return reading.way(self._about[kept.instance_id].result.release_way)
        way = reading.ways[0] if order.way is None and len(reading.ways) == 1 else reading.way(order.way or "")
        if way is None:
            raise CastRefused("WAY_REQUIRED", f"How does {who} use {name}? " + " Or: ".join(w.choose_when for w in reading.ways),
                              asks=True)
        return way

    def _facts(self, order, where, who, name, what, reach) -> float:
        """The caster's own line of sight, sight and range to a destination: the owner's ruling R3, for every spell."""
        try:
            facts = self.engine.point_facts(order.actor_id, where)
        except SpatialError:
            raise CastRefused("PLACE_OUTSIDE", f"{what[0].upper()}{what[1:]} is outside this area.") from None
        if facts["line_of_sight"] is not True:
            raise CastRefused("DESTINATION_BLOCKED", f"{who} has no clear line of sight to {what}.")
        if not facts["visible"]:
            raise CastRefused("DESTINATION_NOT_SEEN", f"{who} cannot see {what}.")
        if facts["distance_ft"] > reach + 1e-9:
            far = f"just over {reach}" if round(facts["distance_ft"], 1) <= reach else f"{facts['distance_ft']:.1f}"
            raise CastRefused("OUT_OF_RANGE", f"{what[0].upper()}{what[1:]} is {far} ft away; {name} reaches {reach} ft.")
        return facts["distance_ft"]

    def _in_fight(self, actor_id: str) -> bool:
        e = self.engine
        return not e._is_dead(actor_id) and not (e._morale and actor_id in e._morale.escaped_actor_ids)

    def _at_self(self, order, aim, who, name) -> Aim:
        if any(self._under(order.actor_id, r.state) for r in aim.way.results if r.kind == STATE):
            raise CastRefused("ALREADY_IN_EFFECT", f"{who} already has {name}.")
        return aim

    def _at_creature(self, order, aim, who, name) -> Aim:
        e, target = self.engine, order.target_id or (order.cover[0] if len(order.cover) == 1 else None)
        if target is None:
            raise CastRefused("TARGET_REQUIRED", f"Which creature does {who} aim {name} at?", asks=True)
        other, side = e._actors.get(target), e._actors[order.actor_id].side_id
        if other is None or target == order.actor_id or (side == e._party and not e._player_visible(other)):
            raise CastRefused("TARGET_NOT_SEEN", f"{who} sees no such creature to aim {name} at.")
        if not self._in_fight(target):
            raise CastRefused("TARGET_GONE", f"{other.display_name} is no longer in the fight.")
        if aim.way.harmful and other.side_id == side:
            raise CastRefused("TARGET_IS_ALLY", f"{other.display_name} is on {who}'s own side.")
        distance = self._facts(order, target, who, name, other.display_name, aim.definition.range_feet)
        can = self._judged(aim.reading, target).can_be_affected
        if can is None:
            raise CastRefused("SPELL_NEEDS_RULING", f"Whether {name} works on {other.display_name} needs a ruling.")
        # A creature the spell cannot affect may still be aimed at (owner's ruling, 30 Dec 2026): see _outcomes.
        if any(self._under(target, r.state) for r in aim.way.results if r.kind == STATE):
            raise CastRefused("ALREADY_IN_EFFECT", f"{other.display_name} is already under {name}.")
        return replace(aim, target_id=target, distance_ft=distance, members=(target,))

    def _at_object(self, order, aim, who, name) -> Aim:
        e, target = self.engine, order.target_id
        if target is None:
            raise CastRefused("TARGET_REQUIRED", f"What does {who} cast {name} on?", asks=True)
        bearer = e._actors.get(target)
        if bearer is not None and (bearer.side_id != e._actors[order.actor_id].side_id or not self._in_fight(target)):
            raise CastRefused("OBJECT_NOT_AT_HAND", f"{name} can be put on something {who}'s own side carries, or on a loose object.")
        if bearer is None and target not in {o.object_id for o in e.spatial_provider.snapshot().objects}:
            raise CastRefused("TARGET_NOT_SEEN", f"{who} sees no such object.")
        what = "that object" if bearer is None else bearer.display_name
        distance = 0.0 if target == order.actor_id else self._facts(order, target, who, name, what, aim.definition.range_feet)
        return replace(aim, target_id=target, distance_ft=distance)

    def _at_place(self, order, aim, who, name) -> Aim:
        """An exact spot, or the best visible spot for the creatures the player wants to reach."""
        e, way, reach = self.engine, aim.way, aim.definition.range_feet
        side, cover = e._actors[order.actor_id].side_id, order.cover or tuple(t for t in (order.target_id,) if t in e._actors)
        radius = way.area_radius_ft or max(r.light_radius_ft or 0 for r in way.results)
        own = tuple(a for a in e._actors if (e._actors[a].side_id == side or e.at_peace(order.actor_id, a))
                    and self._in_fight(a) and a not in cover
                    and way.area_radius_ft and self._judged(aim.reading, a).can_be_affected is not False)
        if order.point_ft is not None:
            z = next(n.z_ft for n in e.spatial_provider.snapshot().nodes if n.entity_id == order.actor_id)
            if len(order.point_ft) != 2 or not all(type(v) in (int, float) and isfinite(v) for v in order.point_ft):
                raise CastRefused("PLACE_REQUIRED", f"Where does {who} cast {name}?", asks=True)
            point = (float(order.point_ft[0]), float(order.point_ft[1]), z)
        elif cover:
            shown = [t for t in cover if t in e._actors and (side != e._party or e._player_visible(e._actors[t]))]
            wanted = [t for t in shown if self._in_fight(t)]
            begun = e._accepted_spells.get(order.actor_id) is order     # all were seen then; some may have gone since
            if not wanted or (len(shown) != len(cover) and not begun):
                raise CastRefused("TARGET_NOT_SEEN", f"{who} no longer sees anyone there to reach with {name}."
                                  if begun else f"{who} sees no such creature to reach with {name}.")
            spare = tuple(t for t in order.spare if t in e._actors)
            point = best_place(e, order.actor_id, reach_ft=reach, radius_ft=radius, cover=wanted, keep_out=(*own, *spare))
            if point is None:
                blocked = own and best_place(e, order.actor_id, reach_ft=reach, radius_ft=radius, cover=wanted, keep_out=spare)
                if blocked:
                    caught = [a for a in own if a in e.area_members(blocked, radius)]
                    raise CastRefused("REACHES_OWN_SIDE", f"Every spot where {name} reaches {_names(e, wanted)} also reaches "
                                      f"{_names(e, caught)}.", asks=True, choice=_ACCEPT_OR_CHANGE)
                raise CastRefused("NO_PLACE_IN_SIGHT", f"{who} sees no spot within {reach} ft from which {name} reaches "
                                  f"{_names(e, wanted)}.")
        else:
            raise CastRefused("PLACE_REQUIRED", f"Where does {who} cast {name}?", asks=True)
        distance = self._facts(order, point, who, name, "that spot", reach)
        members = ()
        if way.area_radius_ft:
            members = tuple(m for m in e.area_members(point, radius) if self._in_fight(m))
            caught = [a for a in own if a in members]
            if caught:
                raise CastRefused("REACHES_OWN_SIDE", f"At that spot {name} also reaches {_names(e, caught)}.", asks=True,
                                  choice=_ACCEPT_OR_CHANGE)
            if any(self._judged(aim.reading, m).can_be_affected is None for m in members):
                raise CastRefused("SPELL_NEEDS_RULING", f"Whom {name} can affect there needs a ruling.")
        return replace(aim, point=point, distance_ft=distance, members=members)

    def _judged(self, reading: SpellReading, actor_id: str) -> KindReading:
        return reading.creatures.get(self._kind[actor_id], KindReading(None, None, None, "Not judged"))

    def _under(self, actor_id: str, state: RuleText | None) -> bool:
        return state is not None and any(c.criteria is not None and c.criteria.source_ref == state.text_id
                                         for c in self.engine.effects.conditions.get_active(actor_id).active)

    def _classify(self, reading: SpellReading) -> None:
        """A class of creature that a state's text names becomes a verified fact before that text is interpreted."""
        for name, members in reading.classes.items():
            self.engine.effects.classify(name, {a: members.get(k, False) for a, k in self._kind.items()})

    def _why_not_kept(self, batch) -> str | None:
        """Why the desk cannot keep these results by their own rules, in words for whoever read the spell; None when it can."""
        try:
            self.engine.effects.rehearse(batch)
        except EffectUnavailable:
            raise SpellUnavailable("The text of a spell's result could not be read just now") from None
        except EffectError as exc:
            return ("The ongoing rules of a state that this spell causes could not be kept. Whoever keeps them answered: "
                    f"{exc} Casting itself carries out only a blow that kills outright (killing_blow), a later saving throw "
                    "(later_save) and the light it gives (settled_here).")
        return None

    def _rehearse(self, order, aim) -> str | None:
        """Find out now, while the spell is still unspent, whether everything it can leave behind can be administered."""
        untouched = aim.way.aim == CREATURE and not self._affects(aim, aim.target_id)
        for n, result in enumerate(r for r in (self._beside_the_creature(aim.way) if untouched else aim.way.results)
                                   if r.state is not None):
            holder = aim.target_id if aim.target_id in self._kind else next(
                (m for m in aim.members if self._judged(aim.reading, m).can_be_affected and not self._under(m, result.state)),
                order.actor_id)
            fault = self._why_not_kept((self._proposal(order, aim, result, holder, f"rehearsal-{n}", 1),))
            if fault is not None:
                return fault
        return None

    # ---- what it leaves behind ------------------------------------------------------------------------------------------
    def _proposal(self, order, aim, result: Result, holder: str, effect_id: str, seconds: int | None) -> EffectProposal:
        state, settled, first, interval = result.state, list(result.settled_here), None, None
        subject: str | EffectSubject = holder
        if result.on == PLACE:
            subject = EffectSubject(effect_id + ":place", "POINT", position=aim.point)
        elif result.on == BEHIND_TARGET:
            subject = EffectSubject(effect_id + ":place", "POINT", position=self.behind(order.actor_id, holder))
        elif aim.way.aim == OBJECT:
            subject = EffectSubject(effect_id + ":object", "OBJECT", anchor_id=aim.target_id)
        parameters = [("spell", aim.definition.key.code)]
        if result.later_save is not None:
            interval = self._judged(aim.reading, holder).saves_again
            first = _INTERVAL_SECONDS.get(interval)
            parameters.append(("saves_again_after", interval))
            if first is None:
                settled.append(result.later_save)       # no deadline to watch: the save is made when the calendar says so
        return EffectProposal(
            effect_id, state.state, subject, self._criteria(state), RULESET, source_actor_id=order.actor_id,
            duration_seconds=seconds if result.lasts is not None else None, first_check_seconds=first,
            uses=result.missiles if result.kind == HOLD else None, parameters=tuple(parameters),
            overlay_refs=tuple(r.ruling_id for c, r in self.setup.rulings if c == aim.definition.key.code),
            overlap=Overlap.EXCLUSIVE if result.kind == STATE else Overlap.INDEPENDENT, stacking_group=state.text_id,
            light_radius_ft=result.light_radius_ft and int(result.light_radius_ft), handled_elsewhere=tuple(settled),
            source_described_as=state.caster_words, called=aim.definition.name)

    def behind(self, caster_id: str, target_id: str) -> tuple[float, float, float]:
        """In the air just past the creature, on the line from the caster: the far edge of its own space, inside the scene."""
        graph, scene = self.engine.spatial_provider, self.engine.definition.battleground.computed_scene
        nodes = {n.entity_id: (n.x_ft, n.y_ft, n.z_ft) for n in graph.snapshot().nodes}
        (cx, cy, _), (x, y, z) = nodes[caster_id], nodes[target_id]
        angle = atan2(y - cy, x - cx)
        shape = next(a for a in scene.actors if a.actor_id == target_id)
        past = _support(shape, angle) if (x, y) != (cx, cy) else 0.0
        for at, step, low, high in ((x, cos(angle), scene.lower[0], scene.upper[0]), (y, sin(angle), scene.lower[1], scene.upper[1])):
            if abs(step) > 1e-9:
                past = min(past, max(0.0, ((high if step > 0 else low) - at) / step))
        return x + past * cos(angle), y + past * sin(angle), z

    def _seconds(self, lasts: Lasts | None, level: int, roll) -> tuple[int | None, tuple[RawDieResult, ...]]:
        if lasts is None:
            return None, ()
        clock = self.engine.effects.runtime.clock.profile
        rolled = roll(lasts.dice, lasts.sides, "duration") if lasts.dice else ()
        units = self._units(lasts, level, rolled)
        return units * (clock.combat_round_seconds if lasts.unit == "ROUND" else clock.dungeon_turn_seconds), rolled

    @staticmethod
    def _units(lasts: Lasts, level: int, rolled) -> int:
        return lasts.amount + lasts.per_level * level + sum(r.face for r in rolled)

    def in_units(self, result: Result, actor_id: str, rolled) -> list | None:
        """How long it lasts in the words of the rule, for the journal: [2, 'TURN']; None when nothing ends it in time."""
        lasts = result.lasts
        return None if lasts is None else [self._units(lasts, self._casters[actor_id].level, rolled), lasts.unit]

    def called(self, text_id: str) -> str:
        """The name of the spell whose lasting result has this text, for a reader: 'Shield'."""
        code = next((c for t, spells in self.reader.guidance.texts if t.text_id == text_id for c in spells), None)
        return self._spells[code].name if code in self._spells else text_id

    # ---- carrying it out ------------------------------------------------------------------------------------------------
    def accept(self, order: SpellOrder) -> Aim:
        """The round's plan is being accepted: check it, and remember which reading the caster is acting on."""
        aim = self.check(order)
        self._accepted[order.actor_id] = aim.reading
        return aim

    def interruption(self, order: SpellOrder, happened: set[str]) -> str | None:
        """The passage by which something that already happened to the caster this round spoils the casting, or None."""
        spoils = self._accepted[order.actor_id].spoiled_by if order.action == CAST else {}
        return next((passage for event, passage in spoils.items() if event in happened), None)

    def resolve(self, order: SpellOrder, command_id: str) -> Cast:
        """Aim again, roll every die and work out everything that follows. Nothing is changed or spent yet."""
        e, aim = self.engine, self.check(order)
        way, level = aim.way, self._casters[order.actor_id].level

        def roll(number, sides, what):
            die = Die(f"fixture-spell-d{sides}", sides, "violet")
            return e.roller.roll_many([die] * number, roll_group_id=f"{command_id}:{what}"[:120])
        reached, pool, left_out = aim.members, (), []
        if way.area_radius_ft:
            order_in = {a: i for i, a in enumerate(e._actors)}
            states = [r.state for r in way.results if r.kind == STATE and r.on != PLACE]
            able = []
            for m in aim.members:
                if not self._judged(aim.reading, m).can_be_affected:
                    left_out.append((m, "CANNOT_BE_AFFECTED"))
                elif any(self._under(m, s) for s in states):
                    left_out.append((m, "ALREADY_IN_EFFECT"))
                else:
                    able.append(m)
            if way.pool:
                pool = roll(*way.pool, "hit-dice")
                left, reached = sum(r.face for r in pool), []
                nodes = {n.entity_id: (n.x_ft, n.y_ft, n.z_ft) for n in e.spatial_provider.snapshot().nodes}
                # Fewest Hit Dice first is the rule. Equals: nearest the centre, then the order of the encounter
                # (the tie order of ADR-004-03A). Never hit points, never an extra die.
                for m in sorted(able, key=lambda m: (self._judged(aim.reading, m).hit_dice, round(dist(nodes[m], aim.point), 6),
                                                     order_in[m])):
                    if (need := self._judged(aim.reading, m).hit_dice) <= left:
                        left -= need
                        reached.append(m)
                    else:
                        left_out.append((m, "NOT_ENOUGH_HIT_DICE_LEFT"))
            else:
                reached = able
        strikes = tuple(self._strike(order, aim, t, command_id, roll) for t in reached)
        lasting, proposals, behind = [], [], []
        for result in (r for r in way.results if r.state is not None):
            holders = ([s.target_id for s in strikes if result in s.results] if reached or way.area_radius_ft else
                       [order.actor_id])
            if result.on == PLACE:
                holders = [order.actor_id]
            if not holders:
                continue
            seconds, dice = self._seconds(result.lasts, level, roll)            # one roll for the whole cast
            lasting.append((result, seconds, dice))
            for holder in holders:
                p = self._proposal(order, aim, result, holder, f"{command_id}:{len(proposals)}", seconds)
                proposals.append(p)
                behind.append((p.effect_id, LeftBehind(result, way.save, dict(p.parameters).get("saves_again_after"))))
        return Cast(order, aim, pool, tuple(lasting), strikes, tuple(left_out), tuple(proposals), tuple(behind))

    def _affects(self, aim, target: str) -> bool:
        return self._judged(aim.reading, target).can_be_affected is not False

    def why_unaffected(self, aim, target: str) -> str:
        """The reading's own reason, for the private journal only."""
        return self._judged(aim.reading, target).reason

    @staticmethod
    def _missiles(aim, result: Result) -> int:
        return result.missiles if aim.kept is None else min(result.missiles, aim.kept.remaining_uses)

    @staticmethod
    def _beside_the_creature(way) -> tuple[Result, ...]:
        """What the spell still does when it cannot affect the creature it is aimed at: only what does not rest on it."""
        return tuple(r for r in way.results if r.when in (ALWAYS, SAVE_SUCCEEDS) and r.on == BEHIND_TARGET)

    def _strike(self, order, aim, target: str, command_id: str, roll) -> Strike:
        way, numbers = aim.way, count()
        if not self._affects(aim, target):
            # Susceptibility decides the outcome, never whether he may try. No saving throw and no damage dice.
            return Strike(target, None, 0, (), sum(self._missiles(aim, r) for r in way.results if r.kind == DAMAGE), 0, (),
                          self._beside_the_creature(way), affected=False)

        def saves(category, source_ref, passage):
            return self.save(target, category, source_ref, passage, order.actor_id, f"{command_id}:{target}:{next(numbers)}")
        save = None if way.save is None else saves(way.save, aim.definition.source_reference, way.save_passage)
        outcome = ALWAYS if save is None else SAVE_SUCCEEDS if save.success else SAVE_FAILS
        results = tuple(r for r in way.results if r.when in (ALWAYS, outcome))
        guards = [(c.source_ref, aim.reading.protections[c.source_ref])
                  for c in self.engine.effects.governing_text(target) if c.source_ref in aim.reading.protections]
        made: dict[tuple, SaveReceipt] = {}

        def stopped(missile: int) -> bool:
            for ref, guard in guards:
                key = (ref, missile if guard.each_missile else 0)       # one saving throw a missile, or one for them all
                if key not in made:
                    made[key] = saves(guard.save, ref, guard.passage)
                if made[key].success:
                    return True
            return False
        damage, rolls, throws, missiles, lost = 0, [], [], 0, 0
        for result in (r for r in results if r.kind == DAMAGE):
            for _ in range(self._missiles(aim, result)):
                missiles += 1
                if stopped(missiles):
                    lost += 1
                    continue
                dice, sides, plus = result.damage
                faces = roll(dice, sides, f"damage-{missiles}")
                rolls.extend(faces)
                throws.append((sides, tuple(r.face for r in faces), plus))
                damage += max(0, sum(r.face for r in faces) + plus)
        return Strike(target, save, damage, tuple(rolls), missiles, lost, tuple(made.values()), results, damage_throws=tuple(throws))

    def save(self, actor_id, category, source_ref, passage, against, request_id) -> SaveReceipt:
        """One saving throw through the shared tool, with whatever the combatant's active effects add to it."""
        e, actor = self.engine, save_actor(self.engine._actors[actor_id])
        texts = {c.source_ref: c.text for c in e.effects.governing_text(actor_id)}
        texts.setdefault(source_ref, passage)
        context = SaveContext(f"{e.session_id}:{e.definition.encounter_id}", request_id, request_id, e.profile.profile_id,
                              e.version, passage, (actor,), tuple(SaveGuidance(r, t) for r, t in sorted(texts.items())),
                              (), e.round_index, e.profile.base_rules)
        return e.saving_throws.resolve(SaveRequest(context, actor_id, actor.save_profile_ref, category, source_ref,
                                                   passage[:500], effect_modifiers(e.effects, actor_id, category, against)))

    def spend(self, order: SpellOrder, prepared: PreparedInstance, action_id: str) -> SpellExpenditureReceipt:
        """The prepared spell is gone, once. The same action again returns the first receipt."""
        ledger, caster = self._ledgers[order.actor_id], self._casters[order.actor_id]
        now = ledger.snapshot()
        receipt = ledger.simulate_verified_spend(SyntheticSpend(
            caster.expedition_id, now.encounter_id, order.actor_id, caster.book.character, prepared.instance_id,
            prepared.spell, action_id, action_id, now.resource_version))
        if receipt not in self._receipts[order.actor_id]:
            self._receipts[order.actor_id].append(receipt)
        return receipt

    def name_of(self, order: SpellOrder) -> str:
        return self._spells[order.spell].name

    def prepared_for(self, order: SpellOrder) -> PreparedInstance | None:
        return next((p for p in self._unspent(order.actor_id) if p.spell.code == order.spell), None)

    def remember(self, cast: Cast) -> None:
        self._about.update(cast.left_behind)

    def killing_blow(self, target_id: str, weapon_ref: str) -> tuple[str, str] | None:
        """(effect id, passage) when a state of this target says a blow with this weapon kills it outright."""
        for c in self.engine.effects.conditions.get_active(target_id).active:
            known = self._about.get(c.instance_id)
            if known is not None and known.result.kill_passage and weapon_ref in known.result.kill_weapons:
                return c.instance_id, known.result.kill_passage
        return None

    def later_save(self, effect_id: str, event_id: str) -> tuple[SaveReceipt, int | None]:
        """The victim's next saving throw against a lasting result, and how long until the one after it (None: unknown)."""
        effect, known = self.engine.effects.conditions.find(effect_id), self._about[effect_id]
        return (self.save(effect.actor_id, known.save, effect.criteria.source_ref, known.result.later_save,
                          effect.source_actor_id, event_id), _INTERVAL_SECONDS.get(known.saves_again))

    def saves_later(self, effect_id: str) -> bool:
        return effect_id in self._about and self._about[effect_id].result.later_save is not None

    def close(self) -> dict[str, dict]:
        """The combat is over: hand every spent spell back to the (synthetic) Expedition, once, and say what is left."""
        done = {}
        for actor_id, ledger in self._ledgers.items():
            self._left[actor_id] = self._unspent(actor_id)
            receipt = ledger.reconcile(self.engine.definition.encounter_id, tuple(self._receipts[actor_id]))
            done[actor_id] = {"spent": [x.command.instance_id for x in receipt.expenditures],
                              "still_prepared": [p.instance_id for p in self._left[actor_id]],
                              "resource_version": receipt.resource_version, "source": receipt.source}
        return done
