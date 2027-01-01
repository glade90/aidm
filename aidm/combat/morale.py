"""AIDM-DES-001.5.1 — deterministic Mentzer Basic (1983) morale.

Source: Dungeon Masters Rulebook p.19, "Morale (Optional)".
No LLM, SQL, movement, pursuit, surrender or autonomous danger judgement.
An Encounter/Combat trusted caller supplies verified HP/status/death facts and
selected 2d6; raw provider payloads and player requests are never authorities.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Sequence

from .dice import Die, DiceRoller


RULE_REF = "MENTZER_BASIC_1983_DMRB_P19"
_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_.:\-]{0,79}\Z")
_INCAPACITATING = frozenset({"ASLEEP", "CONTROLLED", "DEAD"})


class MoraleError(ValueError):
    """A source/fixture/authority error must fail closed without morale dice."""


class MoraleSubjectType(str, Enum):
    SINGLE_MONSTER = "SINGLE_MONSTER"
    MONSTER_GROUP = "MONSTER_GROUP"
    RETAINER = "RETAINER"


class MoraleTrigger(str, Enum):
    FIRST_DAMAGE = "FIRST_DAMAGE"
    QUARTER_HP = "QUARTER_HP"
    FIRST_DEATH_EITHER_SIDE = "FIRST_DEATH_EITHER_SIDE"
    HALF_GROUP_UNAVAILABLE = "HALF_GROUP_UNAVAILABLE"
    DANGEROUS_ORDER = "DANGEROUS_ORDER"


@dataclass(frozen=True, slots=True)
class MoraleActor:
    """Trusted authoritative snapshot; HP zero is NOT proof of death."""
    actor_id: str
    origin: str  # CHARACTER, CREATURE, NPC
    starting_hp: int
    current_hp: int
    statuses: tuple[str, ...] = ()
    dead_verified: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.actor_id, str) or not _IDENT.fullmatch(self.actor_id):
            raise MoraleError("Invalid morale actor ID")
        if self.origin not in ("CHARACTER", "CREATURE", "NPC"):
            raise MoraleError("Invalid morale actor origin")
        if (type(self.starting_hp) is not int or not 1 <= self.starting_hp <= 1_000_000
                or type(self.current_hp) is not int or not 0 <= self.current_hp <= self.starting_hp):
            raise MoraleError("Invalid starting/current HP")
        if (type(self.statuses) is not tuple or len(set(self.statuses)) != len(self.statuses)
                or any(s not in _INCAPACITATING for s in self.statuses)
                or type(self.dead_verified) is not bool):
            raise MoraleError("Unverified or unsupported morale status")
        if self.dead_verified and (self.current_hp != 0 or "DEAD" not in self.statuses):
            raise MoraleError("Death requires a verified DEAD status and zero HP")
        if "DEAD" in self.statuses and not self.dead_verified:
            raise MoraleError("DEAD must be explicitly verified")
        if self.dead_verified and len(self.statuses) > 1:
            raise MoraleError("DEAD cannot coexist with a temporary status")

    @property
    def unavailable(self) -> bool:
        return self.current_hp == 0 or bool(_INCAPACITATING.intersection(self.statuses))


@dataclass(frozen=True, slots=True)
class MoraleSubject:
    subject_id: str
    kind: MoraleSubjectType
    actor_ids: tuple[str, ...]
    morale_score: int
    source_ref: str
    escape_available: bool = True
    pursuit_allowed: bool = False

    def __post_init__(self) -> None:
        if (not isinstance(self.subject_id, str) or not _IDENT.fullmatch(self.subject_id)
                or not isinstance(self.kind, MoraleSubjectType)
                or type(self.actor_ids) is not tuple or not self.actor_ids
                or any(not isinstance(x, str) or not _IDENT.fullmatch(x) for x in self.actor_ids)
                or len(set(self.actor_ids)) != len(self.actor_ids)):
            raise MoraleError("Invalid morale subject/roster")
        if self.kind is not MoraleSubjectType.MONSTER_GROUP and len(self.actor_ids) != 1:
            raise MoraleError("Single monster and retainer must have one actor")
        if self.kind is MoraleSubjectType.MONSTER_GROUP and len(self.actor_ids) < 2:
            raise MoraleError("Monster groups must have at least two actors")
        if type(self.morale_score) is not int or not 2 <= self.morale_score <= 12:
            raise MoraleError("Morale score must be 2..12")
        if not isinstance(self.source_ref, str) or not self.source_ref.strip():
            raise MoraleError("Morale rating lacks source provenance")
        if type(self.escape_available) is not bool or type(self.pursuit_allowed) is not bool:
            raise MoraleError("Invalid escape fixture flags")
        if not self.escape_available or self.pursuit_allowed:
            raise MoraleError("Only mock escape_available=True, pursuit_allowed=False supported")


@dataclass(frozen=True, slots=True)
class MoraleEvent:
    seq: int
    source_event_id: str
    kind: str
    subject_id: str
    trigger_id: str | None
    details: dict[str, Any]


BECAUSE = {"PC_DEAD_NO_MONSTERS_KILLED": "a character died and no monster did",
           "PC_DEAD_AND_MONSTERS_KILLED": "a character and a monster died"}


def format_morale_roll(event: MoraleEvent) -> str:
    """Format an authoritative MORALE_CHECK receipt for the simulator log only."""
    first, second = event.details["dice"]
    raw = event.details["raw_total"]
    adjusted = event.details["adjusted_total"]
    display = f"2d6 = {first['face']} + {second['face']} = {raw}"
    for m in event.details["modifiers"]:
        display += f" {'+' if m['amount'] > 0 else '-'} {abs(m['amount'])} ({BECAUSE[m['reason']]})"
    if event.details["modifiers"]:
        display += f" = {adjusted}"
    return f"{display} vs morale {event.details['morale_score']}"


def evaluate_retainer_order_danger() -> tuple[bool, str]:
    """DES-001.5.4 owns real order/danger interpretation; NEVER guess here."""
    return False, "MOCKED_FALSE"


class MoraleProcessor:
    """Exactly-once first/second checks over verified combat facts.

    Separate, typed morale state; neither changes authoritative HP nor creates
    a death or state-condition event. Only a trusted combat orchestrator should
    call observe(). Duplicate event IDs return a defensive copy, not fresh dice.
    """

    def __init__(self, subjects: Sequence[MoraleSubject], actors: Sequence[MoraleActor],
                 *, roller: DiceRoller, dice: tuple[Die, Die]) -> None:
        if (not isinstance(roller, DiceRoller) or type(dice) is not tuple or len(dice) != 2
                or any(not isinstance(d, Die) or d.sides != 6 for d in dice)):
            raise MoraleError("Morale needs an injected roller and exactly two selected d6")
        self._subjects = tuple(subjects)
        self._initial = {a.actor_id: a for a in actors}
        if (not self._subjects or not self._initial
                or len(self._initial) != len(tuple(actors))
                or len({s.subject_id for s in self._subjects}) != len(self._subjects)):
            raise MoraleError("Duplicate or missing morale authority")
        for a in actors:
            if a.current_hp != a.starting_hp or a.statuses or a.dead_verified:
                raise MoraleError("Morale baseline must be the original active combat state")
        used: set[str] = set()
        for subject in self._subjects:
            for ident in subject.actor_ids:
                if ident not in self._initial or ident in used:
                    raise MoraleError("Morale subject contains missing/duplicate actor")
                used.add(ident)
                origin = self._initial[ident].origin
                if subject.kind is MoraleSubjectType.RETAINER:
                    if origin != "NPC":
                        raise MoraleError("Retainer cannot be inferred from a PC/creature")
                elif origin != "CREATURE":
                    raise MoraleError("Monster subject must reference a creature")
        self._roller = roller
        self._dice = dice
        self._last = dict(self._initial)
        self._checked: set[tuple[str, str]] = set()
        # A leader's verified death may alter the SCORE, not the two-check
        # schedule. Previous dice or HP are never recalculated.
        self._score_overrides: dict[str, int] = {}
        self._score_receipts: dict[tuple[str,str], MoraleEvent] = {}
        self._processed: dict[str, tuple[tuple[MoraleActor, ...], tuple[MoraleEvent, ...]]] = {}
        self._escaped: set[str] = set()
        self._events: list[MoraleEvent] = []
        # A printed ML of 2 means no willingness to fight; do not roll.
        for subject in self._subjects:
            if subject.morale_score == 2:
                self._escaped.update(subject.actor_ids)
                self._add("MORALE_NO_FIGHT", subject, None, "INITIAL_MORALE",
                          {"score": 2, "source": RULE_REF, "no_roll_performed": True,
                           "resolution": "MOCKED_IMMEDIATE_ESCAPED",
                           "escape_available": True, "pursuit_allowed": False,
                           "escaped_actor_ids": list(subject.actor_ids)})

    @property
    def escaped_actor_ids(self) -> frozenset[str]:
        return frozenset(self._escaped)

    def unavailable_members_of_broken_groups(self) -> frozenset[str]:
        """Existing mocked group resolution, distinct from actual escape."""
        return frozenset(a for s in self._subjects if any(x in self._escaped for x in s.actor_ids)
                         for a in s.actor_ids if self._last[a].unavailable)

    def journal(self) -> tuple[MoraleEvent, ...]:
        return tuple(deepcopy(self._events))

    def check_count(self, subject_id: str) -> int:
        return sum(1 for sid, _ in self._checked if sid == subject_id)

    def current_score(self, subject_id: str) -> int:
        subject = next((x for x in self._subjects if x.subject_id == subject_id), None)
        if subject is None:
            raise MoraleError("Unknown morale subject")
        return self._score_overrides.get(subject_id, subject.morale_score)

    def set_verified_score(self, subject_id: str, new_score: int,
                           source_event_id: str, source_ref: str) -> MoraleEvent:
        """Trusted Combat caller owns the independently verified death source."""
        subject = next((s for s in self._subjects if s.subject_id == subject_id), None)
        if subject is None or subject.kind is not MoraleSubjectType.MONSTER_GROUP:
            raise MoraleError("Sourced score change requires a known monster group")
        if (type(new_score) is not int or not 3 <= new_score <= 11
                or not isinstance(source_event_id,str) or not _IDENT.fullmatch(source_event_id)
                or not isinstance(source_ref,str) or not source_ref.strip()):
            raise MoraleError("Invalid verified morale rating source")
        key = (subject_id, source_event_id)
        previous = self._score_receipts.get(key)
        if previous is not None:
            if (previous.details["new_score"] != new_score or
                    previous.details["source_ref"] != source_ref):
                raise MoraleError("Conflicting morale source replay")
            return deepcopy(previous)
        old = self.current_score(subject_id)
        if old == new_score:
            raise MoraleError("No changed morale rating")
        self._score_overrides[subject_id] = new_score
        event = self._add("MORALE_SCORE_UPDATED",subject,None,source_event_id,
                          {"previous_score":old,"new_score":new_score,
                           "source_ref":source_ref,"dice_rolled":False,
                           "check_created":False,"source":RULE_REF})
        self._score_receipts[key] = deepcopy(event)
        return deepcopy(event)

    def _add(self, kind: str, subject: MoraleSubject, trigger: str | None,
             source_id: str, details: dict[str, Any]) -> MoraleEvent:
        event = MoraleEvent(len(self._events) + 1, source_id, kind, subject.subject_id,
                            trigger, deepcopy(details))
        self._events.append(event)
        return event

    def observe(self, source_event_id: str, actors: Sequence[MoraleActor]) -> tuple[MoraleEvent, ...]:
        if not isinstance(source_event_id, str) or not _IDENT.fullmatch(source_event_id):
            raise MoraleError("Missing trusted source event provenance")
        facts = tuple(actors)
        previous_receipt = self._processed.get(source_event_id)
        if previous_receipt is not None:
            if previous_receipt[0] != facts:
                raise MoraleError("Conflicting replay for one source event ID")
            return deepcopy(previous_receipt[1])
        current = {a.actor_id: a for a in facts}
        if len(current) != len(facts) or set(current) != set(self._initial):
            raise MoraleError("Incomplete or duplicated verified actor facts")
        for actor_id, actor in current.items():
            baseline = self._initial[actor_id]
            prior = self._last[actor_id]
            if actor.origin != baseline.origin or actor.starting_hp != baseline.starting_hp:
                raise MoraleError("Morale cannot alter authoritative actor baseline")
            if prior.dead_verified and not actor.dead_verified:
                raise MoraleError("No unverified resurrection of dead actor")

        new_death = any(a.dead_verified and not self._last[a.actor_id].dead_verified
                        and a.origin in ("CHARACTER", "CREATURE") for a in facts)
        pc_dead = any(a.origin == "CHARACTER" and a.dead_verified for a in facts)
        monster_dead = any(a.origin == "CREATURE" and a.dead_verified for a in facts)
        emitted: list[MoraleEvent] = []
        for subject in self._subjects:
            if any(x in self._escaped for x in subject.actor_ids):
                continue
            members = tuple(current[x] for x in subject.actor_ids)
            active = any(not m.unavailable for m in members)
            if not active:  # A dead/unconscious solo creature cannot decide to flee.
                continue
            if subject.kind is MoraleSubjectType.MONSTER_GROUP:
                triggers = (
                    (MoraleTrigger.FIRST_DEATH_EITHER_SIDE, new_death),
                    (MoraleTrigger.HALF_GROUP_UNAVAILABLE,
                     2 * sum(m.unavailable for m in members) >= len(subject.actor_ids)),
                )
            else:
                actor = members[0]
                triggers = (
                    ((MoraleTrigger.FIRST_DAMAGE, actor.current_hp < actor.starting_hp)
                     if subject.kind is MoraleSubjectType.SINGLE_MONSTER else
                     (MoraleTrigger.DANGEROUS_ORDER, False)),
                    (MoraleTrigger.QUARTER_HP, 4 * actor.current_hp <= actor.starting_hp),
                )
            for trigger, due in triggers:
                key = subject.subject_id, trigger.value
                if not due or key in self._checked or any(
                        x in self._escaped for x in subject.actor_ids):
                    continue
                if trigger is MoraleTrigger.DANGEROUS_ORDER:
                    continue  # explicit typed MOCKED_FALSE only in inspect_order().
                score = self.current_score(subject.subject_id)
                if score == 12:
                    self._checked.add(key)
                    emitted.append(self._add("MORALE_AUTO_STEADFAST", subject,
                        trigger.value, source_event_id,
                        {"score": 12, "source": RULE_REF, "no_roll_performed": True}))
                    continue
                # The selected two d6 are preflighted as one atomic physical draw
                # in FixedRollSource; an unavailable pair mutates no morale state.
                rolls = self._roller.roll_many(
                    self._dice, roll_group_id=f"morale.{subject.subject_id}.{trigger.value}",
                    correlation_id=source_event_id,
                )
                raw = sum(r.face for r in rolls)
                mods: list[dict[str, Any]] = []
                if (subject.kind is MoraleSubjectType.MONSTER_GROUP
                        and pc_dead):
                    amount = -1 if monster_dead else -2
                    mods.append({"source": RULE_REF,
                                 "reason": ("PC_DEAD_AND_MONSTERS_KILLED" if monster_dead
                                            else "PC_DEAD_NO_MONSTERS_KILLED"),
                                 "amount": amount})
                adjusted = raw + sum(m["amount"] for m in mods)
                passed = adjusted <= score
                self._checked.add(key)
                event = self._add("MORALE_CHECK", subject, trigger.value, source_event_id,
                    {"subject_type": subject.kind.value, "actor_ids": list(subject.actor_ids),
                     "original_actor_count": len(subject.actor_ids),
                     "starting_hp": {m.actor_id: m.starting_hp for m in members},
                     "morale_score": score, "source_ref": subject.source_ref,
                     "rule_ref": RULE_REF,
                     "dice": [
                         {"die_id": r.die_id, "face": r.face, "sides": r.sides,
                          "roll_id": r.roll_id, "source": r.source.value,
                          "queue_position": r.queue_position}
                         for r in rolls],
                     "raw_total": raw, "modifiers": mods, "adjusted_total": adjusted,
                     "passed": passed, "check_number": 1 if trigger in (
                         MoraleTrigger.FIRST_DAMAGE, MoraleTrigger.FIRST_DEATH_EITHER_SIDE,
                         MoraleTrigger.DANGEROUS_ORDER) else 2})
                emitted.append(event)
                if not passed:
                    emitted.append(self._add("WITHDRAWAL_INTENT", subject, trigger.value,
                        source_event_id, {"rule_ref": RULE_REF, "outcome": "WITHDRAW"}))
                    escaped = tuple(m.actor_id for m in members if not m.unavailable)
                    self._escaped.update(escaped)
                    emitted.append(self._add("ESCAPED", subject, trigger.value,
                        source_event_id,
                        {"escaped_actor_ids": list(escaped),
                         "resolution": "MOCKED_IMMEDIATE_ESCAPED",
                         "escape_available": subject.escape_available,
                         "pursuit_allowed": subject.pursuit_allowed,
                         "no_geometry_or_pursuit": True}))
                    break
        self._last = current
        receipt = tuple(emitted)
        self._processed[source_event_id] = (facts, deepcopy(receipt))
        return deepcopy(receipt)

    def inspect_retainer_order(self, source_event_id: str, subject_id: str) -> MoraleEvent:
        if not isinstance(source_event_id, str) or not _IDENT.fullmatch(source_event_id):
            raise MoraleError("Missing retainer order provenance")
        if not isinstance(subject_id, str) or not _IDENT.fullmatch(subject_id):
            raise MoraleError("Invalid retainer ID")
        subject = next((s for s in self._subjects if s.subject_id == subject_id
                        and s.kind is MoraleSubjectType.RETAINER), None)
        if subject is None:
            raise MoraleError("Unknown retainer morale subject")
        if any(e.source_event_id == source_event_id for e in self._events):
            prior = next(e for e in self._events if e.source_event_id == source_event_id)
            if prior.kind != "RETAINER_DANGER_PREDICATE" or prior.subject_id != subject_id:
                raise MoraleError("Conflicting retainer danger replay")
            return deepcopy(prior)
        fired, source = evaluate_retainer_order_danger()
        return deepcopy(self._add("RETAINER_DANGER_PREDICATE", subject,
            MoraleTrigger.DANGEROUS_ORDER.value, source_event_id,
            {"predicate_source": source, "fires": fired,
             "no_roll_performed": True, "first_check_consumed": False,
             "deferred_story": "AIDM-DES-001.5.4"}))
