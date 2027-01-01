"""AIDM-DES-006.3 — the Bookkeeper's effect desk: active effects administered from their own natural-language rules.

Purpose: Apply, change, end and query temporary effects on combatants, objects, places or the scene, in lit and unlit
         encounters. State lives in the existing ConditionStateService, time in the GameClock, places in Geometry and
         light in the Bookkeeper's light ledger; this desk joins them and owns no second copy of any of them.
Usage:   runtime = CombatConditionRuntime(definition, clock=clock, clock_authority=authority)
         desk = EffectDesk(runtime, interpreter, sources={("rule.x", "v1"): exact_text})
         engine = CombatEngine(..., condition_runtime=runtime, effects=desk)
         engine.apply_effect(EffectProposal("effect-1", "ANY-LABEL", "alho", criteria, duration_seconds=60), "event-1")
Change Log: 2026-12-28 COSTA — first version.
            2026-12-28 COSTA — AIDM-DES-001.4.2: a caller can add verified classifications and rehearse a proposal.
            2027-01-01 COSTA — AIDM-DES-001.4.2: an effect has a name for the table, and a change says which rule brought it.

Boundaries:
  * This module never names an effect, condition or spell and contains no gameplay rule of one. A label is display data.
  * The model interprets the text (aidm.combat.effect_rules). This desk validates, stores and applies the typed result.
  * Base statistics are never written. Every derived value is computed at the moment it is needed, so an effect that ends
    leaves nothing to undo.
  * One logical event changes state once: the same event id and content returns the first result, different content is
    refused. A refusal changes nothing.
  * Casting, targeting, spending prepared spells and damage from spells are not here (DES-001.4.2).
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from threading import RLock
from typing import Callable, Mapping

from aidm.combat.condition_runtime import CombatConditionRuntime
from aidm.combat.conditions import (
    ApplyCondition, ConditionCommand, ConditionError, ConditionInstance, ConditionStatus, ConsumeUse, EffectCriteria,
    EffectSubject, ExpiryReceipt, Overlap, RecordCheck, RemoveCondition, SuspendPassage,
)
from aidm.combat.calculation import in_words
from aidm.combat.effect_rules import (
    AGAINST, ANY, FACT_MEANINGS, SUBJECT, EffectError, EffectRule, EffectText, Interpretation, applicable,
)
from aidm.combat.quotation import sentence

ATTACKS = ("ATTACK_MELEE", "ATTACK_MISSILE")


@dataclass(frozen=True, slots=True)
class EffectWorld:
    """The live facts the desk may read. Supplied by the combat engine; every member only reads."""
    sides: Mapping[str, str]
    in_fight: Callable[[str], bool]
    within: Callable[[object, float], tuple[str, ...]]          # Geometry's area query
    place: Callable[[object], None]                             # raises when an entity or point is not in the scene
    environment: Callable[[], Mapping[str, bool]]


@dataclass(frozen=True, slots=True)
class EffectProposal:
    """A trusted orchestrator's request. Quantities are already rolled or read; the rule text decides the consequences."""
    effect_id: str
    label: str
    subject: str | EffectSubject
    criteria: EffectCriteria
    ruleset_ref: str
    source_actor_id: str | None = None
    duration_seconds: int | None = None
    first_check_seconds: int | None = None
    uses: int | None = None
    parameters: tuple[tuple[str, str | int | bool], ...] = ()
    overlay_refs: tuple[str, ...] = ()
    overlap: Overlap = Overlap.EXCLUSIVE
    stacking_group: str | None = None
    area_radius_ft: int | None = None
    light_radius_ft: int | None = None
    expected_version: int | None = None
    # Verbatim passages the caller carries out itself (light, a release, a killing blow). The model is told not to treat
    # them as missing; anything else it cannot express is refused with NEEDS_RULING, never dropped.
    handled_elsewhere: tuple[str, ...] = ()
    # The exact words by which the rule text means source_actor_id ("the one who spoke"). Only the caller knows this, so
    # it says so; the model may not assume that a person a text mentions created the effect.
    source_described_as: tuple[str, ...] = ()
    called: str | None = None       # what people call it, such as the spell's name; display data, like the label

    @property
    def subject_id(self) -> str:
        return self.subject if isinstance(self.subject, str) else self.subject.encounter_actor_id


@dataclass(frozen=True, slots=True)
class Instruction:
    """What an influenced combatant agreed to do. It is held with the effect and is gone with it."""
    words: str                      # as the player said it
    text: str                       # the same, with everybody named
    concerns: tuple[str, ...] = ()  # the combatants it names


@dataclass(frozen=True, slots=True)
class Influence:
    """An active effect whose approved text lets the one who caused it ask things of the affected combatant."""
    effect_id: str
    label: str
    subject_id: str
    source_id: str
    rule_text: str
    takes_requests: str             # the approved text on how such a combatant takes a request
    instruction: Instruction | None


@dataclass(frozen=True, slots=True)
class EffectChange:
    """One committed change, for the journal and the caller."""
    kind: str                       # APPLIED, ENDED, EXPIRED, USE_SPENT, CHECK_RECORDED, PASSAGE_SUSPENDED, INSTRUCTED
    effect_id: str
    subject_id: str
    label: str
    reason: str
    game_seconds: int
    remaining_uses: int | None = None
    because: str | None = None      # the sentence of its own rule that brought the change, when a rule did


@dataclass(frozen=True, slots=True)
class Adjustment:
    roll: str
    amount: int
    effect_id: str
    source_ref: str
    passage: str


@dataclass(frozen=True, slots=True)
class Denial:
    action: str
    effect_id: str
    label: str
    passage: str


class EffectDesk:
    def __init__(self, runtime: CombatConditionRuntime, interpreter, *,
                 sources: Mapping[tuple[str, str], str],
                 requests: Mapping[tuple[str, str], str] | None = None,
                 classifications: Mapping[str, Mapping[str, bool]] | None = None) -> None:
        if not isinstance(runtime, CombatConditionRuntime) or not callable(getattr(interpreter, "interpret", None)):
            raise EffectError("The shared condition runtime and an effect interpreter are required")
        self.runtime, self.conditions = runtime, runtime.conditions
        self._interpreter = interpreter
        self._sources = dict(sources)
        self._requests = dict(requests or {})       # by source and version: only these effects let anybody be asked
        if not set(self._requests) <= set(self._sources):
            raise EffectError("A text on requests belongs to an approved rule text")
        self._classes = {a: dict(v) for a, v in (classifications or {}).items()}
        self._world: EffectWorld | None = None
        self._bookkeeper = None
        self._lock = RLock()
        self._readings: dict[str, Interpretation] = {}
        self._cache: dict[str, Interpretation] = {}
        self._events: dict[str, tuple[object, tuple[EffectChange, ...]]] = {}
        self._lights: dict[str, str] = {}
        self._instructions: dict[str, Instruction] = {}         # by effect id
        self._expiries: list[EffectChange] = []
        self._declared: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}     # handled elsewhere, source's words
        self._called: dict[str, str] = {}                       # by effect id, also after it has ended

    # ---- composition ---------------------------------------------------------------------------------------------
    def attach(self, world: EffectWorld, *, bookkeeper=None) -> None:
        """Join one combat. With a Bookkeeper the desk can also give effects light; without one everything else works."""
        with self._lock:
            if self._world is not None:
                raise EffectError("This effect desk already serves a combat")
            self._world, self._bookkeeper = world, bookkeeper
            if bookkeeper is not None:
                bookkeeper.effects = self

    @property
    def now(self) -> int:
        return self.runtime.clock.read_clock().elapsed_game_seconds

    def name_of(self, effect_id: str) -> str:
        """What people call this effect; without a name of its own, its label in ordinary letters."""
        return self._called.get(effect_id) or in_words(self.conditions.find(effect_id).code)

    # ---- facts ---------------------------------------------------------------------------------------------------
    def classify(self, name: str, members: Mapping[str, bool]) -> None:
        """Establish one verified classification for every combatant. It may be stated again but never changed."""
        with self._lock:
            if self._world is None or set(members) != set(self._world.sides) or any(type(v) is not bool for v in members.values()):
                raise EffectError("A classification covers every combatant of the open combat")
            if any(self._classes.get(a, {}).get(name, v) != v for a, v in members.items()):
                raise EffectError("That classification is already established differently")
            for actor_id, value in members.items():
                self._classes.setdefault(actor_id, {})[name] = value

    def vocabulary(self) -> dict[str, str]:
        """The facts a rule may depend on: only those established for every combatant, so none can be unknown later."""
        actors = tuple(self._world.sides)
        names = set.intersection(*(set(self._classes.get(a, {})) for a in actors)) if actors else set()
        return {**FACT_MEANINGS,
                **{f"ENVIRONMENT.{n}": f"the surroundings are: {n}" for n in self._world.environment()},
                **{f"SELF.{n}": f"the affected party is: {n}" for n in names},
                **{f"OTHER.{n}": f"the other party in this event is: {n}" for n in names}}

    def _facts(self, effect: ConditionInstance, affected: str, other: str | None, *, attack: str | None = None,
               save: str | None = None) -> dict[str, bool | None]:
        sides = self._world.sides
        source = effect.source_actor_id
        facts: dict[str, bool | None] = {
            "ATTACK.MELEE": None if attack is None else attack == "ATTACK_MELEE",
            "ATTACK.MISSILE": None if attack is None else attack == "ATTACK_MISSILE",
            "OTHER.IS_EFFECT_SOURCE": None if other is None else other == source,
            "OTHER.IS_OPPONENT": None if other is None else sides[other] != sides[affected],
            "SOURCE.IS_ACTIVE": None if source is None else self._world.in_fight(source)}
        facts.update({n: None if save is None else n == f"SAVE.{save}" for n in FACT_MEANINGS if n.startswith("SAVE.")})
        facts.update({f"ENVIRONMENT.{n}": v for n, v in self._world.environment().items()})
        facts.update({f"SELF.{n}": v for n, v in self._classes.get(affected, {}).items()})
        for name in {n for row in self._classes.values() for n in row}:
            facts[f"OTHER.{name}"] = None if other is None else self._classes.get(other, {}).get(name)
        return facts

    def _on(self, actor_id: str) -> tuple[ConditionInstance, ...]:
        """Active effects this combatant is under: its own, those whose area it stands in, and those on the scene."""
        found = []
        for effect in self.conditions.active_effects():
            subject = self.conditions.subject(effect.actor_id)
            kind = subject.kind if isinstance(subject, EffectSubject) else None
            if kind == "SCENE":
                found.append(effect)
            elif effect.area_radius_ft is not None:
                centre = effect.actor_id if kind is None else subject.anchor_id or subject.position
                if actor_id in self._world.within(centre, effect.area_radius_ft):
                    found.append(effect)
            elif kind is None and effect.actor_id == actor_id:
                found.append(effect)
        return tuple(found)

    def _rules(self, affected: str, other: str | None, role: str, kinds: tuple[str, ...], **event):
        """Engaged rules, one contribution per source passage however many copies of that source are active."""
        found: list[tuple[ConditionInstance, EffectRule]] = []
        for effect in self._on(affected):
            reading = self._readings[effect.instance_id]
            for rule in applicable((r for r in reading.rules if r.role == role and r.kind in kinds),
                                   self._facts(effect, affected, other, **event), effect.suspended_passages):
                if not any(effect.criteria.source_ref == e.criteria.source_ref
                           and (rule.kind, rule.action, rule.roll, rule.amount, rule.event, rule.outcome)
                           == (r.kind, r.action, r.roll, r.amount, r.event, r.outcome)
                           and (rule.passage in r.passage or r.passage in rule.passage)
                           and (kinds != ("WHEN",) or e.instance_id == effect.instance_id) for e, r in found):
                    found.append((effect, rule))
        return found

    # ---- derived mechanics (reads only) ---------------------------------------------------------------------------
    def denial(self, actor_id: str, action: str, other_id: str | None = None) -> Denial | None:
        """Why this combatant may not take this action now, or None. Any prevention wins."""
        with self._lock:
            event = {"attack": action} if action in ATTACKS else {}
            sides = [(actor_id, other_id, SUBJECT)] + ([(other_id, actor_id, AGAINST)] if other_id else [])
            for affected, other, role in sides:
                for effect, rule in self._rules(affected, other, role, ("PREVENT",), **event):
                    if rule.action == action or (rule.action == ANY and action != "OBSERVE"):
                        return Denial(action, effect.instance_id, effect.code, rule.passage)
            return None

    def armour_class(self, defender_id: str, attacker_id: str | None, attack: str) -> tuple[int, Adjustment] | None:
        """The best armour class an effect gives against this attack. The caller keeps the better of it and the base."""
        with self._lock:
            rows = [(rule.amount, Adjustment("ARMOUR_CLASS", rule.amount, effect.instance_id,
                                             effect.criteria.source_ref, rule.passage))
                    for effect, rule in self._rules(defender_id, attacker_id, SUBJECT, ("ARMOUR_CLASS",), attack=attack)]
            return min(rows, key=lambda r: (r[0], r[1].effect_id)) if rows else None

    def adjustments(self, attacker_id: str, defender_id: str, attack: str) -> tuple[Adjustment, ...]:
        with self._lock:
            found = (self._rules(attacker_id, defender_id, SUBJECT, ("ADJUST",), attack=attack)
                     + self._rules(defender_id, attacker_id, AGAINST, ("ADJUST",), attack=attack))
            return tuple(Adjustment(r.roll, r.amount, e.instance_id, e.criteria.source_ref, r.passage)
                         for e, r in found if r.roll != "SAVING_THROW")

    def save_adjustments(self, actor_id: str, category: str, against_id: str | None = None) -> tuple[Adjustment, ...]:
        with self._lock:
            return tuple(Adjustment(r.roll, r.amount, e.instance_id, e.criteria.source_ref, r.passage)
                         for e, r in self._rules(actor_id, against_id, SUBJECT, ("ADJUST",), save=category)
                         if r.roll == "SAVING_THROW")

    def governing_text(self, actor_id: str) -> tuple[EffectCriteria, ...]:
        """The exact rule texts in force for a combatant, one per source."""
        with self._lock:
            return tuple({e.criteria.source_ref: e.criteria for e in self._on(actor_id)}.values())

    def briefing(self, actor_id: str) -> list[dict]:
        """What whoever plans this combatant's actions needs: the rule text, its conduct and what it prevents now.

        `created_by` is private to the caller, which must drop it when the combatant could not know who that is.
        """
        with self._lock:
            rows = []
            for effect in self._on(actor_id):
                facts = self._facts(effect, actor_id, None)
                rules = [r for r in self._readings[effect.instance_id].rules if r.role == SUBJECT
                         and not any(r.passage in s or s in r.passage for s in effect.suspended_passages)]
                rows.append({"effect": effect.code, "rule_text": effect.criteria.text,
                             "passages_no_longer_in_force": list(effect.suspended_passages),
                             "prevented_actions": sorted({r.action for r in rules if r.kind == "PREVENT"
                                                          and not r.requires}),
                             "created_by": effect.source_actor_id,
                             "source_described_as": list(self._declared[effect.instance_id][1]),
                             "conduct_to_follow": [r.passage for r in applicable(
                                 (r for r in rules if r.kind == "BEHAVIOUR"), facts)],
                             "seconds_remaining": (None if effect.expiry_at_game_seconds is None
                                                   else effect.expiry_at_game_seconds - self.now),
                             "uses_remaining": effect.remaining_uses})
            return rows

    def influences(self, actor_id: str) -> tuple[Influence, ...]:
        """The effects through which somebody else may ask things of this combatant now, oldest first."""
        with self._lock:
            return tuple(Influence(e.instance_id, e.code, actor_id, e.source_actor_id, e.criteria.text, text,
                                   self._instructions.get(e.instance_id))
                         for e in self.conditions.active_effects()
                         if e.actor_id == actor_id and e.source_actor_id not in (None, actor_id)
                         and (text := self._requests.get((e.criteria.source_ref, e.criteria.source_version))))

    def instruct(self, effect_id: str, instruction: Instruction | None, event_id: str) -> tuple[EffectChange, ...]:
        """Keep what the affected combatant agreed to do, in place of anything earlier; None ends it. The effect is unchanged.

        Whether it agrees is for whoever plays that combatant. This only records it: nothing here makes it act.
        """
        def work():
            effect = self._held(effect_id)
            if effect_id not in {i.effect_id for i in self.influences(effect.actor_id)}:
                raise EffectError("Nobody may ask anything of a combatant through this effect")
            if instruction is None:
                self._instructions.pop(effect_id, None)
            elif not isinstance(instruction, Instruction) or not instruction.text.strip() or not instruction.words.strip() \
                    or not set(instruction.concerns) <= set(self._world.sides):
                raise EffectError("Typed instruction about combatants of this battle required")
            else:
                self._instructions[effect_id] = instruction
            return (self._change("INSTRUCTED", effect, "ENDED" if instruction is None else "AGREED"),)
        return self._once(event_id, ("INSTRUCT", effect_id, instruction), work)

    # ---- interpretation --------------------------------------------------------------------------------------------
    def _text(self, effect_id, label, criteria, subject, parameters, overlays, uses, check, area, elsewhere,
              described) -> EffectText:
        rests = subject.kind if isinstance(subject, EffectSubject) else "COMBATANT"
        return EffectText(effect_id, label, criteria, rests, parameters, overlays, uses is not None, check is not None,
                          area is not None, elsewhere, described)

    def _key(self, text: EffectText, vocabulary) -> str:
        packet = {**text.packet(), "effect_id": None, "digest": text.criteria.digest, "facts": sorted(vocabulary)}
        return sha256(json.dumps(packet, sort_keys=True).encode("utf-8")).hexdigest()

    def _dependencies(self, names, subject_id: str, effect_id: str) -> str:
        parts = {"ENVIRONMENT": lambda: dict(self._world.environment()),
                 "SUBJECT_FACTS": lambda: self._classes.get(subject_id, {}),
                 "OTHER_EFFECTS": lambda: sorted(
                     (e.criteria.digest, e.suspended_passages) for e in self.conditions.active_effects()
                     if e.actor_id == subject_id and e.instance_id != effect_id)}
        return json.dumps({n: parts[n]() for n in names}, sort_keys=True)

    def _interpret(self, wanted: list[tuple[EffectText, str]]) -> dict[str, Interpretation]:
        """Read every text that is not already read for the present facts: one call for all of them, or none."""
        vocabulary, found, pending = self.vocabulary(), {}, []
        for text, subject_id in wanted:
            key = self._key(text, vocabulary)
            held = self._cache.get(key)
            if held is not None and held.dependencies == self._dependencies(held.reassess_on, subject_id, text.effect_id):
                found[text.effect_id] = held
            elif not any(k == key for _, _, k in pending):
                pending.append((text, subject_id, key))
        if pending:
            answer = self._interpreter.interpret(tuple(t for t, _, _ in pending), vocabulary, self._circumstances(wanted))
            for text, subject_id, key in pending:
                rules, reassess = answer[text.effect_id]
                self._cache[key] = Interpretation(key, rules, reassess,
                                                  self._dependencies(reassess, subject_id, text.effect_id))
            for text, _ in wanted:
                found.setdefault(text.effect_id, self._cache[self._key(text, vocabulary)])
        return found

    def _circumstances(self, wanted) -> dict:
        return {"game_seconds": self.now, "environment": dict(self._world.environment()),
                "combatants": [{"id": a, "side": s, "in_the_fight": self._world.in_fight(a),
                                "established_facts": self._classes.get(a, {}),
                                "other_effects": [{"label": e.code, "rule_text": e.criteria.text} for e in self._on(a)]}
                               for a, s in self._world.sides.items()],
                "affected": {t.effect_id: subject for t, subject in wanted}}

    def refresh(self) -> int:
        """Read again only the effects whose declared dependencies changed. Returns how many were read; usually none."""
        with self._lock:
            stale = []
            for e in self.conditions.active_effects():
                held = self._readings[e.instance_id]
                if held.dependencies != self._dependencies(held.reassess_on, e.actor_id, e.instance_id):
                    stale.append((self._text(e.instance_id, e.code, e.criteria, self.conditions.subject(e.actor_id),
                                             e.parameters, e.house_overlay_refs, e.remaining_uses,
                                             e.next_check_at_game_seconds, e.area_radius_ft,
                                             *self._declared[e.instance_id]), e.actor_id))
            if stale:
                self._readings.update(self._interpret(stale))
            return len(stale)

    # ---- changes ----------------------------------------------------------------------------------------------------
    def _once(self, event_id: str, content: object, work) -> tuple[EffectChange, ...]:
        with self._lock:
            if self._world is None:
                raise EffectError("The effect desk is not serving a combat")
            held = self._events.get(event_id)
            if held is not None:
                if held[0] != content:
                    raise EffectError("That event was already used for something else")
                return held[1]
            try:
                done = tuple(work())
            except ConditionError as exc:
                raise EffectError(f"{exc.code.value}: {exc}") from None
            self._events[event_id] = (content, done)
            return done

    def _command(self, operation: str, subject_id: str, event_id: str, rule_ref: str) -> ConditionCommand:
        proof = self.runtime.condition_authority.verified(event_id, subject_id, operation, rule_ref)
        return ConditionCommand(event_id, event_id, subject_id, self.conditions.get_active(subject_id).condition_version,
                                event_id, proof)

    def _change(self, kind: str, effect: ConditionInstance, reason: str, rule: EffectRule | None = None) -> EffectChange:
        current = self.conditions.find(effect.instance_id)
        return EffectChange(kind, effect.instance_id, effect.actor_id, effect.code, reason, self.now,
                            current.remaining_uses, rule and sentence(rule.passage, effect.criteria.text))

    def _held(self, effect_id: str) -> ConditionInstance:
        effect = self.conditions.find(effect_id)
        if effect is None or effect.criteria is None or effect.status is not ConditionStatus.ACTIVE:
            raise EffectError("That effect is not active")
        return effect

    def apply(self, proposals: EffectProposal | tuple[EffectProposal, ...], event_id: str) -> tuple[EffectChange, ...]:
        """Validate and interpret everything first, then commit. One refusal leaves all of them unapplied."""
        batch = proposals if isinstance(proposals, tuple) else (proposals,)

        def work():
            readings, requests = self._prepare(batch, event_id)
            changes = []
            for p, request in requests:
                if isinstance(p.subject, EffectSubject):
                    self.conditions.admit_subject(p.subject)
                self._readings[p.effect_id] = readings[p.effect_id]
                self._declared[p.effect_id] = (p.handled_elsewhere, p.source_described_as)
                if p.called:
                    self._called[p.effect_id] = p.called
                self.conditions.apply(request())
                if p.light_radius_ft is not None:
                    self._lights[p.effect_id] = self._bookkeeper.open_effect_light(**self._light(p))
                changes.append(self._change("APPLIED", self.conditions.find(p.effect_id), "APPLIED"))
            self._drop_what_ended()
            return changes
        return self._once(event_id, ("APPLY", batch), work)

    def rehearse(self, proposals: tuple[EffectProposal, ...]) -> None:
        """Raise whatever apply() would raise. The texts are read (and remembered); no effect begins and nothing changes."""
        with self._lock:
            if self._world is None:
                raise EffectError("The effect desk is not serving a combat")
            try:
                self._prepare(proposals, "rehearsal")
            except ConditionError as exc:
                raise EffectError(f"{exc.code.value}: {exc}") from None

    def _prepare(self, batch: tuple[EffectProposal, ...], event_id: str):
        """(readings, requests) for a batch that has passed every check, tried on a scratch copy of the ledger."""
        self.reconcile()
        wanted, seen = [], set()
        for p in batch:
            self._validate(p)
            if p.effect_id in seen or self.conditions.find(p.effect_id) is not None:
                raise EffectError("That effect id is already in use")
            rivals = [q for q in batch if q is not p and q.subject_id == p.subject_id
                      and (q.stacking_group or q.label) == (p.stacking_group or p.label)]
            if rivals and p.overlap is not Overlap.INDEPENDENT:
                raise EffectError("Two effects of one group in one step need an independent overlap policy")
            seen.add(p.effect_id)
            wanted.append((self._text(p.effect_id, p.label, p.criteria, p.subject, p.parameters, p.overlay_refs,
                                      p.uses, p.first_check_seconds, p.area_radius_ft, p.handled_elsewhere,
                                      p.source_described_as),
                           p.subject_id))
        readings = self._interpret(wanted)
        now, requests = self.now, []
        for i, p in enumerate(batch):
            at = event_id if len(batch) == 1 else f"{event_id}:{i}"
            request = (lambda p=p, at=at: ApplyCondition(
                self._command("APPLY", p.subject_id, at, p.criteria.source_ref), p.effect_id, p.label,
                p.source_actor_id, p.ruleset_ref, p.criteria.source_ref, p.overlay_refs, now,
                None if p.duration_seconds is None else now + p.duration_seconds, p.parameters, p.criteria,
                p.overlap, p.stacking_group, p.uses,
                None if p.first_check_seconds is None else now + p.first_check_seconds, p.area_radius_ft))
            requests.append((p, request))
        self._rehearse(requests)
        return readings, requests

    def _validate(self, p: EffectProposal) -> None:
        if not isinstance(p, EffectProposal) or not isinstance(p.criteria, EffectCriteria):
            raise EffectError("Typed effect proposal required")
        if self._sources.get((p.criteria.source_ref, p.criteria.source_version)) != p.criteria.text:
            raise EffectError("The rule text is not the approved text of that source and version")
        if not isinstance(p.handled_elsewhere, tuple) or any(
                not isinstance(t, str) or len(t) < 12 or t not in p.criteria.text for t in p.handled_elsewhere):
            raise EffectError("What the caller handles must be quoted exactly from the rule text")
        if not isinstance(p.source_described_as, tuple) or any(
                not isinstance(t, str) or len(t.strip()) < 3 or t not in p.criteria.text for t in p.source_described_as):
            raise EffectError("The words for the effect's source must be quoted exactly from the rule text")
        if p.source_described_as and p.source_actor_id is None:
            raise EffectError("The rule text cannot describe a source that the effect does not have")
        sides = self._world.sides
        if isinstance(p.subject, EffectSubject):
            if p.subject.kind != "SCENE":
                self._world.place(p.subject.anchor_id or p.subject.position)
        elif p.subject not in sides:
            raise EffectError("Unknown affected combatant")
        if p.source_actor_id is not None and p.source_actor_id not in sides:
            raise EffectError("Unknown source combatant")
        for value in (p.duration_seconds, p.first_check_seconds):
            if value is not None and (type(value) is not int or not 1 <= value <= 10_000_000):
                raise EffectError("Durations and checks are positive whole game seconds")
        if p.expected_version is not None and isinstance(p.subject, str) and (
                self.conditions.get_active(p.subject).condition_version != p.expected_version):
            raise EffectError("The affected combatant has changed since this was proposed")
        if p.light_radius_ft is not None:
            if self._bookkeeper is None:
                raise EffectError("This encounter does not model light")
            if p.duration_seconds is None:
                raise EffectError("A light needs the effect's duration")
            if isinstance(p.subject, EffectSubject) and p.subject.kind == "SCENE":
                raise EffectError("A light needs a place")
            self._bookkeeper.preview_effect_light(**self._light(p))

    def _light(self, p: EffectProposal) -> dict:
        subject = p.subject
        anchor = subject if isinstance(subject, str) else subject.anchor_id
        sides = self._world.sides
        return dict(effect_id=p.effect_id, label=p.label, radius_ft=p.light_radius_ft, seconds=p.duration_seconds,
                    source_reference=p.criteria.source_ref, anchor_id=anchor,
                    position=None if anchor else subject.position,
                    known_to_sides=frozenset({sides[p.source_actor_id]} if p.source_actor_id else ()))

    def _rehearse(self, requests) -> None:
        """Every ledger rule on a scratch copy, so a batch is all or nothing."""
        from aidm.combat.conditions import ConditionStateService, EncounterActorIndex
        members = tuple(self.conditions.subject(i) for i in self.conditions.snapshot_ids())
        live, scratch = self.conditions, ConditionStateService.restore(
            self.conditions.snapshot(), EncounterActorIndex(members), self.runtime.condition_authority)
        self.conditions = scratch
        try:
            for p, request in requests:
                if isinstance(p.subject, EffectSubject):
                    scratch.admit_subject(p.subject)
                scratch.apply(request())
        finally:
            self.conditions = live

    def end(self, effect_id: str, reason: str, event_id: str) -> tuple[EffectChange, ...]:
        """End exactly this effect. Its light goes with it; everything else stands."""
        def work():
            effect = self._held(effect_id)
            self.conditions.remove(RemoveCondition(self._command(
                "REMOVE", effect.actor_id, event_id, effect.source_rule_ref), effect_id, effect.source_rule_ref))
            self._drop_what_ended()
            return (self._change("ENDED", effect, reason),)
        return self._once(event_id, ("END", effect_id, reason), work)

    def spend_use(self, effect_id: str, quantity: int, event_id: str) -> tuple[EffectChange, ...]:
        def work():
            self.reconcile()
            effect = self._held(effect_id)
            self.conditions.consume(ConsumeUse(self._command(
                "CONSUME", effect.actor_id, event_id, effect.source_rule_ref), effect_id, effect.source_rule_ref, quantity))
            self._drop_what_ended()
            return (self._change("USE_SPENT", effect, "USE_SPENT"),)
        return self._once(event_id, ("SPEND", effect_id, quantity), work)

    def checks_due(self) -> tuple[tuple[str, str, int], ...]:
        """(affected, effect id, due second). Falling due ends nothing: the caller rolls, then records the outcome."""
        with self._lock:
            self.reconcile()
            return self.conditions.get_checks_due()

    def record_check(self, effect_id: str, due_at: int, succeeded: bool, event_id: str, *,
                     next_check_seconds: int | None = None) -> tuple[EffectChange, ...]:
        """Record one due check once, then apply whatever the effect's own text says follows from its outcome."""
        def work():
            effect = self._held(effect_id)
            following = None if next_check_seconds is None else due_at + next_check_seconds
            self.conditions.record_check(RecordCheck(self._command(
                "CHECK", effect.actor_id, event_id, effect.source_rule_ref), effect_id, effect.source_rule_ref,
                due_at, following))
            first = self._change("CHECK_RECORDED", effect, "CHECK_SUCCEEDED" if succeeded else "CHECK_FAILED")
            return (first, *self._react("CHECK_SUCCEEDS" if succeeded else "CHECK_FAILS", effect.actor_id, None,
                                        event_id, only=effect_id))
        return self._once(event_id, ("CHECK", effect_id, due_at, succeeded, next_check_seconds), work)

    def react(self, event: str, actor_id: str, other_id: str | None, event_id: str, *,
              attack: str | None = None) -> tuple[EffectChange, ...]:
        """A verified event happened to or by this combatant: carry out what its effects say follows."""
        return self._once(f"{event_id}:{event}:{actor_id}", (event, actor_id, other_id, attack),
                          lambda: self._react(event, actor_id, other_id, event_id, attack=attack))

    def _react(self, event, actor_id, other_id, event_id, *, attack=None, only=None):
        subject = self.conditions.subject(actor_id)
        if isinstance(subject, EffectSubject):          # a check on an object, a place or the scene
            effect = self._held(only)
            matches = [(effect, r) for r in self._readings[only].rules if r.kind == "WHEN"
                       and not {f.split(".")[0] for f, _ in r.requires} - {"ENVIRONMENT", "SOURCE"}
                       and applicable((r,), {"SOURCE.IS_ACTIVE": None if effect.source_actor_id is None else
                                             self._world.in_fight(effect.source_actor_id),
                                             **{f"ENVIRONMENT.{n}": v for n, v in self._world.environment().items()}},
                                      effect.suspended_passages)]
        else:
            matches = self._rules(actor_id, other_id, SUBJECT, ("WHEN",), attack=attack)
        matches = [(e, r) for e, r in matches if r.event == event and only in (None, e.instance_id)]
        ending = {e.instance_id for e, r in matches if r.outcome == "END_EFFECT"}
        changes = []
        for n, (effect, rule) in enumerate(matches):
            if effect.instance_id in ending and rule.outcome != "END_EFFECT":
                continue
            current = self.conditions.find(effect.instance_id)
            if current.status is not ConditionStatus.ACTIVE:
                continue
            step, ref = f"{event_id}:{event}:{actor_id}:{n}", effect.source_rule_ref
            if rule.outcome == "END_EFFECT":
                self.conditions.remove(RemoveCondition(self._command("REMOVE", effect.actor_id, step, ref),
                                                       effect.instance_id, ref))
                changes.append(self._change("ENDED", effect, event, rule))
            elif rule.outcome == "SPEND_USE":
                self.conditions.consume(ConsumeUse(self._command("CONSUME", effect.actor_id, step, ref),
                                                   effect.instance_id, ref))
                changes.append(self._change("USE_SPENT", effect, event, rule))
            elif rule.outcome_passage not in current.suspended_passages:
                self.conditions.suspend(SuspendPassage(self._command("SUSPEND", effect.actor_id, step, ref),
                                                       effect.instance_id, ref, rule.outcome_passage))
                changes.append(self._change("PASSAGE_SUSPENDED", effect, event, rule))
        self._drop_what_ended()
        return tuple(changes)

    # ---- time and light ------------------------------------------------------------------------------------------------
    def reconcile(self) -> tuple[ExpiryReceipt, ...]:
        """Follow the GameClock: expire what has reached its deadline, once. Reads the clock; never advances it."""
        with self._lock:
            expired = tuple(r for result in self.runtime.bridge.reconcile_clock() for r in result.receipts)
            self._expiries.extend(self.expired(expired))
            self._drop_what_ended()
            return expired

    def expired(self, receipts: tuple[ExpiryReceipt, ...]) -> tuple[EffectChange, ...]:
        """The committed ends of these deadlines, for the journal."""
        with self._lock:
            return tuple(self._change("EXPIRED", self.conditions.find(r.instance_id), "DEADLINE") for r in receipts)

    def expiries_since(self, cursor: int) -> tuple[EffectChange, ...]:
        """Effects found expired while catching up with time that passed outside the combat's own clock events."""
        with self._lock:
            return tuple(self._expiries[cursor:])

    def _drop_what_ended(self) -> None:
        """An ended effect takes its light and whatever was agreed under it along."""
        for effect_id in tuple(self._instructions):
            if self.conditions.find(effect_id).status is not ConditionStatus.ACTIVE:
                del self._instructions[effect_id]
        for effect_id, light_id in tuple(self._lights.items()):
            if self.conditions.find(effect_id).status is not ConditionStatus.ACTIVE:
                self._bookkeeper.close_effect_light(light_id)
                del self._lights[effect_id]

    def open_effects(self) -> tuple[dict, ...]:
        """What is still active and when something is next due. Reported when a combat closes; nothing is ended by that."""
        with self._lock:
            return tuple({"effect_id": e.instance_id, "label": e.code, "subject_id": e.actor_id,
                          "expires_at": e.expiry_at_game_seconds, "next_check_at": e.next_check_at_game_seconds,
                          "remaining_uses": e.remaining_uses,
                          **({"agreed_instruction": self._instructions[e.instance_id].text}
                             if e.instance_id in self._instructions else {})} for e in self.conditions.active_effects())
