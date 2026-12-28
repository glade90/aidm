"""AIDM-DES-006.4 — deterministic, typed actor condition transition service.

Purpose: Keep independently tracked conditions beside the existing immutable
         DES-006.2 Combatant definitions, without copying/updating actor HP,
         making spell/rules decisions, or creating a second clock.
Usage: registry = EncounterActorIndex(canonical_three_vs_three().encounter.members)
       authority = ConditionEventAuthority()    # trusted Python orchestrators only
       service = ConditionStateService(registry, authority, clock_id='campaign-clock')
       proof = authority.verified('event-1', 'alho', 'APPLY', 'mentzer-or-overlay')
       result = service.apply(ApplyCondition(..., evidence=proof))
Change Log: 2026-11-25 COSTA — first technical generic state-engine slice.
            2026-12-28 COSTA — AIDM-DES-006.3: instances may carry the exact natural-language rule that governs them
                               (EffectCriteria), an explicit overlap policy, remaining uses, a scheduled check, an area
                               and suspended passages. Subjects may be objects, places or the scene. Same ledger, same
                               receipts. An instance with criteria is never judged by its name.
            2026-12-28 COSTA — AIDM-DES-017.3: DISEASED registered as a status flag.

SECURITY: ConditionEventAuthority is a private in-process capability. It must
never be given to an LLM, browser or network-exposed tool. Verified mechanics
are owned by the calling Combat/Rules Orchestrator (DES-006.5), not here.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from hashlib import sha256
from math import isfinite
from threading import RLock
from typing import Protocol


class ConditionErrorCode(str, Enum):
    INVALID = "INVALID"
    UNKNOWN_ACTOR = "UNKNOWN_ACTOR"
    UNKNOWN_CONDITION = "UNKNOWN_CONDITION"
    UNAUTHORISED = "UNAUTHORISED"
    STALE_VERSION = "STALE_VERSION"
    DUPLICATE_EVENT = "DUPLICATE_EVENT"
    REPLAY_CONFLICT = "REPLAY_CONFLICT"
    UNSUPPORTED_STACKING = "UNSUPPORTED_STACKING"
    NOT_ACTIVE = "NOT_ACTIVE"
    CLOCK_REPLAY = "CLOCK_REPLAY"
    INVALID_DEADLINE = "INVALID_DEADLINE"
    CORRUPT_SNAPSHOT = "CORRUPT_SNAPSHOT"


class ConditionError(ValueError):
    """Typed, player-safe failure; state is unchanged on rejection."""
    def __init__(self, code: ConditionErrorCode, message: str) -> None:
        self.code = code
        super().__init__(message)


def _id(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ConditionError(ConditionErrorCode.INVALID, f"Invalid {name}")
    return value


def _seconds(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ConditionError(ConditionErrorCode.INVALID, f"Invalid {name}")
    return value


class ConditionStatus(str, Enum):
    ACTIVE = "ACTIVE"
    REMOVED = "REMOVED"
    EXPIRED = "EXPIRED"
    CONSUMED = "CONSUMED"           # DES-006.3: the last use of a limited effect was spent


class Overlap(str, Enum):
    """DES-006.3: what happens when an effect meets an active one of its own stacking group on the same subject."""
    EXCLUSIVE = "EXCLUSIVE"         # refused
    INDEPENDENT = "INDEPENDENT"     # both stand; each expires on its own (one source still contributes once)
    REPLACE = "REPLACE"             # the earlier one ends as the new one begins, in one transition


@dataclass(frozen=True, slots=True)
class EffectCriteria:
    """The exact approved rule text that governs one effect. Immutable; kept with the instance for its whole life."""
    source_ref: str
    source_version: str
    text: str

    def __post_init__(self) -> None:
        _id(self.source_ref, "criteria source")
        _id(self.source_version, "criteria version")
        if not isinstance(self.text, str) or not 12 <= len(self.text.strip()) <= 8000:
            raise ConditionError(ConditionErrorCode.INVALID, "Invalid effect criteria")

    @property
    def digest(self) -> str:
        return sha256("\0".join((self.source_ref, self.source_version, self.text)).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class EffectSubject:
    """Something other than a combatant that an effect rests on. Never public by itself."""
    encounter_actor_id: str         # the same identity space as combatants, so one ledger holds both
    kind: str                       # OBJECT, POINT or SCENE
    anchor_id: str | None = None    # the entity an object is with
    position: tuple[float, float, float] | None = None
    publicly_visible: bool = False

    def __post_init__(self) -> None:
        _id(self.encounter_actor_id, "effect subject")
        placed = (self.anchor_id is not None) + (self.position is not None)
        if (self.kind not in ("OBJECT", "POINT", "SCENE") or placed != (self.kind != "SCENE")
                or (self.kind == "POINT" and self.position is None) or self.publicly_visible is not False):
            raise ConditionError(ConditionErrorCode.INVALID, "Invalid effect subject")
        if self.anchor_id is not None:
            _id(self.anchor_id, "anchor")
        if self.position is not None and (not isinstance(self.position, tuple) or len(self.position) != 3
                or any(type(v) not in (int, float) or not isfinite(v) for v in self.position)):
            raise ConditionError(ConditionErrorCode.INVALID, "Invalid effect position")


@dataclass(frozen=True, slots=True)
class ConditionDefinition:
    code: str
    independent_instances: bool = False
    """True only if an explicit rules-policy allows simultaneous same-code instances."""

    def __post_init__(self) -> None:
        _id(self.code, "condition code")
        if type(self.independent_instances) is not bool:
            raise ConditionError(ConditionErrorCode.INVALID, "Invalid stacking policy")


DEFAULT_CONDITIONS = (
    ConditionDefinition("POISONED"),
    ConditionDefinition("NAUSEATED"),
    ConditionDefinition("ASLEEP"),
    ConditionDefinition("DISEASED"),    # DES-017.3: a flag only; cause, course and cure are not decided here
)


class CombatantRef(Protocol):
    encounter_actor_id: str
    publicly_visible: bool
    # Origin/side/source/HP remain owned by existing DES-006.2 Combatant.


class EncounterActorIndex:
    """Read-only references to existing Combatant objects; no duplicate HP state."""
    def __init__(self, actors: tuple[CombatantRef, ...]) -> None:
        if not isinstance(actors, tuple) or not actors:
            raise ConditionError(ConditionErrorCode.INVALID, "Actors must be a nonempty tuple")
        index: dict[str, CombatantRef] = {}
        for actor in actors:
            name = _id(getattr(actor, "encounter_actor_id", None), "actor ID")
            if name in index or type(getattr(actor, "publicly_visible", None)) is not bool:
                raise ConditionError(ConditionErrorCode.INVALID, "Invalid or duplicated actor reference")
            index[name] = actor
        self._actors = index

    def get(self, actor_id: str) -> CombatantRef:
        _id(actor_id, "actor ID")
        if actor_id not in self._actors:
            raise ConditionError(ConditionErrorCode.UNKNOWN_ACTOR, "Unknown actor")
        return self._actors[actor_id]

    def admit(self, subject: EffectSubject) -> None:
        """Add an object, place or scene. Admitting the same subject again changes nothing."""
        if not isinstance(subject, EffectSubject):
            raise ConditionError(ConditionErrorCode.INVALID, "Typed effect subject required")
        known = self._actors.get(subject.encounter_actor_id)
        if known is not None and known != subject:
            raise ConditionError(ConditionErrorCode.INVALID, "Subject identity already in use")
        self._actors[subject.encounter_actor_id] = subject

    @property
    def actor_ids(self) -> tuple[str, ...]:
        return tuple(self._actors)


@dataclass(frozen=True, slots=True)
class VerifiedConditionEvent:
    source_event_id: str
    target_actor_id: str
    operation: str
    source_rule_ref: str
    _seal: object


class ConditionEventAuthority:
    """Mint evidence only after trusted domain rule validation has succeeded."""
    def __init__(self) -> None:
        self._seal = object()

    def verified(self, source_event_id: str, target_actor_id: str,
                 operation: str, source_rule_ref: str) -> VerifiedConditionEvent:
        for val, name in ((source_event_id, "event"), (target_actor_id, "target"),
                          (source_rule_ref, "source rule")):
            _id(val, name)
        if operation not in ("APPLY", "REMOVE", "CONSUME", "CHECK", "SUSPEND"):
            raise ConditionError(ConditionErrorCode.INVALID, "Invalid operation")
        return VerifiedConditionEvent(source_event_id, target_actor_id,
                                      operation, source_rule_ref, self._seal)


@dataclass(frozen=True, slots=True)
class ConditionCommand:
    action_id: str
    cause_event_id: str
    actor_id: str
    expected_actor_version: int
    correlation_id: str
    evidence: VerifiedConditionEvent


@dataclass(frozen=True, slots=True)
class ApplyCondition:
    command: ConditionCommand
    instance_id: str
    code: str
    source_actor_id: str | None
    ruleset_ref: str
    source_rule_ref: str
    house_overlay_refs: tuple[str, ...] = ()
    applied_at_game_seconds: int | None = None
    expiry_at_game_seconds: int | None = None
    parameters: tuple[tuple[str, str | int | bool], ...] = ()
    # DES-006.3. With criteria the code is only a label: it needs no registration and drives no behaviour.
    criteria: EffectCriteria | None = None
    overlap: Overlap | None = None
    stacking_group: str | None = None
    uses: int | None = None
    next_check_at_game_seconds: int | None = None
    area_radius_ft: int | None = None


@dataclass(frozen=True, slots=True)
class RemoveCondition:
    command: ConditionCommand
    instance_id: str
    source_rule_ref: str


@dataclass(frozen=True, slots=True)
class ConsumeUse:
    command: ConditionCommand
    instance_id: str
    source_rule_ref: str
    quantity: int = 1


@dataclass(frozen=True, slots=True)
class RecordCheck:
    """The scheduled check that was due has been made. Its outcome is a separate event, never implied here."""
    command: ConditionCommand
    instance_id: str
    source_rule_ref: str
    due_at_game_seconds: int
    next_check_at_game_seconds: int | None = None


@dataclass(frozen=True, slots=True)
class SuspendPassage:
    """One verbatim passage of the criteria stops applying; the rest of the effect stands."""
    command: ConditionCommand
    instance_id: str
    source_rule_ref: str
    passage: str


@dataclass(frozen=True, slots=True)
class ConditionInstance:
    instance_id: str
    actor_id: str
    code: str
    source_actor_id: str | None
    cause_event_id: str
    ruleset_ref: str
    source_rule_ref: str
    house_overlay_refs: tuple[str, ...]
    applied_at_game_seconds: int | None
    expiry_at_game_seconds: int | None
    parameters: tuple[tuple[str, str | int | bool], ...]
    status: ConditionStatus
    removed_by_event_id: str | None = None
    criteria: EffectCriteria | None = None
    overlap: Overlap | None = None
    stacking_group: str | None = None
    remaining_uses: int | None = None
    next_check_at_game_seconds: int | None = None
    area_radius_ft: int | None = None
    suspended_passages: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ActorConditionSnapshot:
    actor_id: str
    condition_version: int
    instances: tuple[ConditionInstance, ...]

    @property
    def active(self) -> tuple[ConditionInstance, ...]:
        return tuple(c for c in self.instances if c.status is ConditionStatus.ACTIVE)


@dataclass(frozen=True, slots=True)
class ConditionReceipt:
    action_id: str
    cause_event_id: str
    actor_id: str
    instance_id: str
    operation: str
    prior_version: int
    new_version: int
    status: ConditionStatus
    correlation_id: str


@dataclass(frozen=True, slots=True)
class ExpiryReceipt:
    clock_receipt_id: str
    actor_id: str
    instance_id: str
    condition_version_before: int
    condition_version_after: int
    expiry_at_game_seconds: int


@dataclass(frozen=True, slots=True)
class ConditionLedgerSnapshot:
    clock_id: str
    actors: tuple[ActorConditionSnapshot, ...]
    receipts: tuple[ConditionReceipt, ...]
    fingerprints: tuple[tuple[str, object], ...]
    source_event_ids: tuple[str, ...]
    processed_clock_receipts: tuple[tuple[str, tuple[object, ...], tuple[ExpiryReceipt, ...]], ...]
    latest_clock_seconds: int
    latest_clock_version: int


class ConditionStateService:
    """Condition-only authority attached to pre-existing Combatant identity refs.

    It is not a second mutable HP/equipment/actor store. A future Bookkeeper
    provider can replace this ledger; live Combat bridge belongs to DES-006.5.
    """

    def __init__(self, actors: EncounterActorIndex, authority: ConditionEventAuthority,
                 *, clock_id: str, definitions: tuple[ConditionDefinition, ...] = DEFAULT_CONDITIONS,
                 initial_game_seconds: int = 0):
        if not isinstance(actors, EncounterActorIndex):
            raise ConditionError(ConditionErrorCode.INVALID, "Actor registry required")
        if not isinstance(authority, ConditionEventAuthority):
            raise ConditionError(ConditionErrorCode.UNAUTHORISED, "Trusted authority required")
        self.clock_id = _id(clock_id, "campaign clock")
        if not isinstance(definitions, tuple) or not definitions:
            raise ConditionError(ConditionErrorCode.INVALID, "Condition registry required")
        registry: dict[str, ConditionDefinition] = {}
        for definition in definitions:
            if not isinstance(definition, ConditionDefinition) or definition.code in registry:
                raise ConditionError(ConditionErrorCode.INVALID, "Duplicate or invalid condition definition")
            registry[definition.code] = definition
        self._definitions = registry
        self._actors = actors
        self._authority = authority
        self._lock = RLock()
        self._rows = {actor_id: ActorConditionSnapshot(actor_id, 0, ())
                      for actor_id in actors.actor_ids}
        self._receipts: dict[str, ConditionReceipt] = {}
        self._fingerprints: dict[str, object] = {}
        self._source_events: set[str] = set()
        self._clock_receipts: dict[str, tuple[tuple[object, ...], tuple[ExpiryReceipt, ...]]] = {}
        if type(initial_game_seconds) is not int or initial_game_seconds < 0:
            raise ConditionError(ConditionErrorCode.INVALID, "Invalid initial clock time")
        self._latest_seconds = initial_game_seconds
        self._latest_clock_version = 0

    def admit_subject(self, subject: EffectSubject) -> None:
        """DES-006.3: let this ledger hold effects on an object, a place or the scene."""
        with self._lock:
            self._actors.admit(subject)
            self._rows.setdefault(subject.encounter_actor_id,
                                  ActorConditionSnapshot(subject.encounter_actor_id, 0, ()))

    def snapshot_ids(self) -> tuple[str, ...]:
        with self._lock:
            return self._actors.actor_ids

    def subject(self, subject_id: str) -> CombatantRef:
        with self._lock:
            return self._actors.get(subject_id)

    def active_effects(self) -> tuple[ConditionInstance, ...]:
        """Every active instance that carries its own rule text, in a stable order."""
        with self._lock:
            return tuple(c for row in self._rows.values() for c in row.active if c.criteria is not None)

    def find(self, instance_id: str) -> ConditionInstance | None:
        with self._lock:
            return next((c for row in self._rows.values() for c in row.instances if c.instance_id == instance_id), None)

    def named(self, actor_id: str, *codes: str) -> tuple[str, ...]:
        """Active registered conditions with these names. An effect with criteria is never judged by its name."""
        return tuple(c.code for c in self.get_active(actor_id).active if c.criteria is None and c.code in codes)

    def get_active(self, actor_id: str) -> ActorConditionSnapshot:
        """Trusted controller view; immutable full instance history (no HP)."""
        with self._lock:
            self._actors.get(actor_id)
            return self._rows[actor_id]

    def get_player_safe(self, actor_id: str, *, visible_actor_ids: tuple[str, ...]) -> tuple[str, ...]:
        """No hidden enemy statuses or rules/source/expiry/parameter disclosure."""
        with self._lock:
            actor = self._actors.get(actor_id)
            if not isinstance(visible_actor_ids, tuple) or actor_id not in visible_actor_ids:
                return ()
            # A supplied display allowlist is insufficient to disclose an
            # undiscovered opponent. Party character visibility is independent
            # of the generic monster's public-visibility flag.
            is_character = getattr(getattr(actor, "origin", None), "value", None) == "CHARACTER"
            if not actor.publicly_visible and not is_character:
                return ()
            return tuple(sorted({inst.code for inst in self._rows[actor_id].active}))

    def read_action_receipt(self, action_id: str) -> ConditionReceipt | None:
        _id(action_id, "action ID")
        with self._lock:
            return self._receipts.get(action_id)

    def _validate_command(self, command: ConditionCommand, operation: str,
                          source_rule_ref: str) -> None:
        if not isinstance(command, ConditionCommand) or not isinstance(command.evidence, VerifiedConditionEvent):
            raise ConditionError(ConditionErrorCode.UNAUTHORISED, "Typed trusted event required")
        for value, name in ((command.action_id, "action"),
                            (command.cause_event_id, "source event"),
                            (command.actor_id, "actor"),
                            (command.correlation_id, "correlation"),
                            (source_rule_ref, "rules source")):
            _id(value, name)
        _seconds(command.expected_actor_version, "expected actor version")
        proof = command.evidence
        if (proof._seal is not self._authority._seal or
                proof.source_event_id != command.cause_event_id or
                proof.target_actor_id != command.actor_id or
                proof.operation != operation or proof.source_rule_ref != source_rule_ref):
            raise ConditionError(ConditionErrorCode.UNAUTHORISED, "Unverified source event")
        self._actors.get(command.actor_id)

    def _mutate(self, command: ConditionCommand, operation: str,
                source_rule_ref: str, payload: object, change) -> ConditionReceipt:
        with self._lock:
            self._validate_command(command, operation, source_rule_ref)
            fingerprint = (operation, command, payload)
            previous = self._fingerprints.get(command.action_id)
            if previous is not None:
                if previous != fingerprint:
                    raise ConditionError(ConditionErrorCode.REPLAY_CONFLICT, "Conflicting action replay")
                return self._receipts[command.action_id]
            before = self._rows[command.actor_id]
            if before.condition_version != command.expected_actor_version:
                raise ConditionError(ConditionErrorCode.STALE_VERSION, "Stale actor conditions")
            if command.cause_event_id in self._source_events:
                raise ConditionError(ConditionErrorCode.DUPLICATE_EVENT, "Source event already applied")
            after, target_id, status = change(before)
            receipt = ConditionReceipt(command.action_id, command.cause_event_id,
                                       command.actor_id, target_id, operation,
                                       before.condition_version, after.condition_version,
                                       status, command.correlation_id)
            self._rows[command.actor_id] = after
            self._fingerprints[command.action_id] = fingerprint
            self._source_events.add(command.cause_event_id)
            self._receipts[command.action_id] = receipt
            return receipt

    def apply(self, request: ApplyCondition) -> ConditionReceipt:
        if not isinstance(request, ApplyCondition):
            raise ConditionError(ConditionErrorCode.INVALID, "Typed apply required")
        _id(request.instance_id, "condition instance")
        _id(request.code, "condition code")
        _id(request.ruleset_ref, "ruleset")
        _id(request.source_rule_ref, "source rule")
        if request.source_actor_id is not None:
            self._actors.get(request.source_actor_id)
        if not isinstance(request.house_overlay_refs, tuple) or not isinstance(request.parameters, tuple):
            raise ConditionError(ConditionErrorCode.INVALID, "Immutable tuple values required")
        for ref in request.house_overlay_refs:
            _id(ref, "overlay rule")
        keys: set[str] = set()
        for pair in request.parameters:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ConditionError(ConditionErrorCode.INVALID, "Invalid typed parameters")
            key, value = pair
            _id(key, "parameter key")
            if key in keys or type(value) not in (str, int, bool):
                raise ConditionError(ConditionErrorCode.INVALID, "Invalid or duplicate parameter")
            keys.add(key)
        if request.applied_at_game_seconds is not None:
            _seconds(request.applied_at_game_seconds, "applied at")
        if request.expiry_at_game_seconds is not None:
            _seconds(request.expiry_at_game_seconds, "expiry")
            if (request.applied_at_game_seconds is None or
                    request.expiry_at_game_seconds <= request.applied_at_game_seconds):
                raise ConditionError(ConditionErrorCode.INVALID_DEADLINE,
                                     "Expiry must follow a verified application time")
        definition = self._definitions.get(request.code)
        self._validate_effect(request)
        if definition is None and request.criteria is None:
            raise ConditionError(ConditionErrorCode.UNKNOWN_CONDITION, "Condition not registered")
        group = request.stacking_group or request.code

        def change(old: ActorConditionSnapshot):
            # Enforce current clock only for a NEW application. An identical
            # action replay must return the original immutable receipt even
            # after the authoritative GameClock has moved forward. _mutate
            # first validates authority and the exact action fingerprint.
            if (request.applied_at_game_seconds is not None and
                    request.applied_at_game_seconds != self._latest_seconds):
                raise ConditionError(ConditionErrorCode.INVALID_DEADLINE,
                                     "Application time must match verified clock projection")
            if any(inst.instance_id == request.instance_id for row in self._rows.values()
                   for inst in row.instances):
                raise ConditionError(ConditionErrorCode.DUPLICATE_EVENT, "Instance ID already exists")
            rivals = {c.instance_id for c in old.active if (c.stacking_group or c.code) == group}
            overlap = request.overlap or (Overlap.INDEPENDENT if definition is not None
                                          and definition.independent_instances else Overlap.EXCLUSIVE)
            if rivals and (overlap is Overlap.EXCLUSIVE or any(
                    c.overlap is Overlap.EXCLUSIVE for c in old.active if c.instance_id in rivals)):
                raise ConditionError(ConditionErrorCode.UNSUPPORTED_STACKING,
                                     "Same condition requires explicit stacking policy")
            earlier = tuple(replace(c, status=ConditionStatus.REMOVED,
                                    removed_by_event_id=request.command.cause_event_id)
                            if overlap is Overlap.REPLACE and c.instance_id in rivals else c for c in old.instances)
            inst = ConditionInstance(request.instance_id, request.command.actor_id,
                                     request.code, request.source_actor_id,
                                     request.command.cause_event_id, request.ruleset_ref,
                                     request.source_rule_ref, request.house_overlay_refs,
                                     request.applied_at_game_seconds,
                                     request.expiry_at_game_seconds,
                                     request.parameters, ConditionStatus.ACTIVE,
                                     criteria=request.criteria, overlap=request.overlap,
                                     stacking_group=request.stacking_group, remaining_uses=request.uses,
                                     next_check_at_game_seconds=request.next_check_at_game_seconds,
                                     area_radius_ft=request.area_radius_ft)
            return (replace(old, condition_version=old.condition_version + 1,
                            instances=earlier + (inst,)), request.instance_id,
                    ConditionStatus.ACTIVE)

        return self._mutate(request.command, "APPLY", request.source_rule_ref, request, change)

    def remove(self, request: RemoveCondition) -> ConditionReceipt:
        if not isinstance(request, RemoveCondition):
            raise ConditionError(ConditionErrorCode.INVALID, "Typed remove required")
        _id(request.instance_id, "condition instance")
        _id(request.source_rule_ref, "source rule")

        def change(old: ActorConditionSnapshot):
            found = next((inst for inst in old.instances
                          if inst.instance_id == request.instance_id), None)
            if found is None or found.status is not ConditionStatus.ACTIVE:
                raise ConditionError(ConditionErrorCode.NOT_ACTIVE, "Condition is not active")
            updated = tuple(replace(inst, status=ConditionStatus.REMOVED,
                                    removed_by_event_id=request.command.cause_event_id)
                            if inst.instance_id == request.instance_id else inst
                            for inst in old.instances)
            return (replace(old, condition_version=old.condition_version + 1,
                            instances=updated), request.instance_id, ConditionStatus.REMOVED)

        return self._mutate(request.command, "REMOVE", request.source_rule_ref,
                            request, change)

    @staticmethod
    def _validate_effect(request: ApplyCondition) -> None:
        extras = (request.overlap, request.stacking_group, request.uses, request.next_check_at_game_seconds,
                  request.area_radius_ft)
        if request.criteria is None:
            if any(v is not None for v in extras):
                raise ConditionError(ConditionErrorCode.INVALID, "Effect terms need their governing criteria")
            return
        if not isinstance(request.criteria, EffectCriteria) or not isinstance(request.overlap, Overlap):
            raise ConditionError(ConditionErrorCode.INVALID, "Typed criteria and an overlap policy are required")
        if request.applied_at_game_seconds is None:
            raise ConditionError(ConditionErrorCode.INVALID_DEADLINE, "An effect needs its activation time")
        if request.stacking_group is not None:
            _id(request.stacking_group, "stacking group")
        for value, name in ((request.uses, "uses"), (request.area_radius_ft, "area")):
            if value is not None and (type(value) is not int or not 1 <= value <= 1000):
                raise ConditionError(ConditionErrorCode.INVALID, f"Invalid {name}")
        check = request.next_check_at_game_seconds
        if check is not None and _seconds(check, "check time") <= request.applied_at_game_seconds:
            raise ConditionError(ConditionErrorCode.INVALID_DEADLINE, "A check must follow the application")

    def _change_one(self, request, operation: str, edit) -> ConditionReceipt:
        """One verified change to one active effect. `edit` returns the new instance; the others are untouched."""
        _id(request.instance_id, "condition instance")
        _id(request.source_rule_ref, "source rule")

        def change(old: ActorConditionSnapshot):
            found = next((c for c in old.active if c.instance_id == request.instance_id), None)
            if found is None or found.criteria is None:
                raise ConditionError(ConditionErrorCode.NOT_ACTIVE, "Effect is not active")
            new = edit(found)
            return (replace(old, condition_version=old.condition_version + 1,
                            instances=tuple(new if c.instance_id == new.instance_id else c for c in old.instances)),
                    new.instance_id, new.status)

        return self._mutate(request.command, operation, request.source_rule_ref, request, change)

    def consume(self, request: ConsumeUse) -> ConditionReceipt:
        """Spend uses. The last one ends the effect; more than remain is refused and nothing changes."""
        if not isinstance(request, ConsumeUse) or type(request.quantity) is not int or request.quantity < 1:
            raise ConditionError(ConditionErrorCode.INVALID, "Typed positive use required")

        def edit(found):
            if found.remaining_uses is None or found.remaining_uses < request.quantity:
                raise ConditionError(ConditionErrorCode.NOT_ACTIVE, "Not enough uses remain")
            left = found.remaining_uses - request.quantity
            return replace(found, remaining_uses=left, **({} if left else {
                "status": ConditionStatus.CONSUMED, "removed_by_event_id": request.command.cause_event_id}))
        return self._change_one(request, "CONSUME", edit)

    def record_check(self, request: RecordCheck) -> ConditionReceipt:
        if not isinstance(request, RecordCheck):
            raise ConditionError(ConditionErrorCode.INVALID, "Typed check required")

        def edit(found):
            due, following = found.next_check_at_game_seconds, request.next_check_at_game_seconds
            if due is None or due != request.due_at_game_seconds or due > self._latest_seconds:
                raise ConditionError(ConditionErrorCode.INVALID_DEADLINE, "That check is not due")
            if following is not None and _seconds(following, "check time") <= due:
                raise ConditionError(ConditionErrorCode.INVALID_DEADLINE, "The next check must be later")
            return replace(found, next_check_at_game_seconds=following)
        return self._change_one(request, "CHECK", edit)

    def suspend(self, request: SuspendPassage) -> ConditionReceipt:
        if not isinstance(request, SuspendPassage) or not isinstance(request.passage, str):
            raise ConditionError(ConditionErrorCode.INVALID, "Typed passage required")

        def edit(found):
            if (len(request.passage) < 12 or request.passage not in found.criteria.text
                    or request.passage in found.suspended_passages):
                raise ConditionError(ConditionErrorCode.INVALID, "Not an applicable passage of this effect's rule")
            return replace(found, suspended_passages=(*found.suspended_passages, request.passage))
        return self._change_one(request, "SUSPEND", edit)

    def get_checks_due(self) -> tuple[tuple[str, str, int], ...]:
        """(subject, instance, due second) of scheduled checks that have fallen due and were not yet made."""
        with self._lock:
            return tuple(sorted((c.actor_id, c.instance_id, c.next_check_at_game_seconds)
                                for c in self.active_effects() if c.next_check_at_game_seconds is not None
                                and c.next_check_at_game_seconds <= self._latest_seconds))

    def get_due(self, now_game_seconds: int) -> tuple[tuple[str, str], ...]:
        """Read-only projection of rule-validated deadlines; no automatic cure."""
        _seconds(now_game_seconds, "game time")
        with self._lock:
            return tuple(sorted((actor_id, c.instance_id) for actor_id, row in self._rows.items()
                                for c in row.active if c.expiry_at_game_seconds is not None
                                and c.expiry_at_game_seconds <= now_game_seconds))

    def process_due(self, clock_receipt: object, *, authority: ConditionEventAuthority) -> tuple[ExpiryReceipt, ...]:
        """Consume injected verified GameClock receipt; integration in DES-006.5.

        In-process trusted caller must supply the ORIGINAL authority object.
        No wall clock, effects, saving throws or independent scheduler.
        """
        from aidm.timekeeping.clock import ClockAdvanceReceipt

        if authority is not self._authority:
            raise ConditionError(ConditionErrorCode.UNAUTHORISED, "Trusted expiry caller required")
        if not isinstance(clock_receipt, ClockAdvanceReceipt):
            raise ConditionError(ConditionErrorCode.UNAUTHORISED, "Actual clock receipt required")
        if (clock_receipt.clock_id != self.clock_id or
                type(clock_receipt.elapsed_before) is not int or
                type(clock_receipt.elapsed_after) is not int or
                clock_receipt.elapsed_before < 0 or
                clock_receipt.elapsed_after < clock_receipt.elapsed_before or
                clock_receipt.delta_seconds != clock_receipt.elapsed_after - clock_receipt.elapsed_before or
                clock_receipt.new_version != clock_receipt.prior_version + 1):
            raise ConditionError(ConditionErrorCode.INVALID, "Invalid clock advance")
        with self._lock:
            fingerprint = (
                clock_receipt.clock_id, clock_receipt.action_id,
                clock_receipt.source_event_id, clock_receipt.kind,
                clock_receipt.elapsed_before, clock_receipt.elapsed_after,
                clock_receipt.delta_seconds, clock_receipt.prior_version,
                clock_receipt.new_version, clock_receipt.rules_profile_ref,
                clock_receipt.correlation_id, clock_receipt.caller_service,
                clock_receipt.encounter_id,
            )
            previous = self._clock_receipts.get(clock_receipt.receipt_id)
            if previous is not None:
                if previous[0] != fingerprint:
                    raise ConditionError(ConditionErrorCode.CLOCK_REPLAY, "Conflicting clock replay")
                return previous[1]
            if (clock_receipt.elapsed_before != self._latest_seconds or
                    clock_receipt.prior_version != self._latest_clock_version):
                raise ConditionError(ConditionErrorCode.CLOCK_REPLAY,
                                     "Stale or skipped clock advance")
            updates: dict[str, ActorConditionSnapshot] = {}
            emitted: list[ExpiryReceipt] = []
            for actor_id, row in self._rows.items():
                due = tuple(c for c in row.active if c.expiry_at_game_seconds is not None
                            and c.expiry_at_game_seconds <= clock_receipt.elapsed_after)
                if not due:
                    continue
                prior_version = row.condition_version
                new_instances = tuple(
                    replace(c, status=ConditionStatus.EXPIRED,
                            removed_by_event_id=f"clock:{clock_receipt.receipt_id}:{c.instance_id}")
                    if c in due else c for c in row.instances)
                for offset, c in enumerate(due):
                    emitted.append(ExpiryReceipt(clock_receipt.receipt_id, actor_id,
                                                 c.instance_id, prior_version + offset,
                                                 prior_version + offset + 1,
                                                 c.expiry_at_game_seconds))
                updates[actor_id] = replace(row, instances=new_instances,
                                            condition_version=prior_version + len(due))
            # Atomic commit after all due transitions have been planned.
            self._rows.update(updates)
            self._latest_seconds = clock_receipt.elapsed_after
            self._latest_clock_version = clock_receipt.new_version
            self._clock_receipts[clock_receipt.receipt_id] = (
                fingerprint, tuple(emitted))
            return tuple(emitted)

    def snapshot(self) -> ConditionLedgerSnapshot:
        with self._lock:
            return ConditionLedgerSnapshot(
                self.clock_id, tuple(self._rows.values()), tuple(self._receipts.values()),
                tuple(self._fingerprints.items()), tuple(sorted(self._source_events)),
                tuple((key, value[0], value[1]) for key, value in self._clock_receipts.items()),
                self._latest_seconds, self._latest_clock_version)

    @classmethod
    def restore(cls, snapshot: ConditionLedgerSnapshot, actors: EncounterActorIndex,
                authority: ConditionEventAuthority,
                *, definitions: tuple[ConditionDefinition, ...] = DEFAULT_CONDITIONS
                ) -> ConditionStateService:
        if not isinstance(snapshot, ConditionLedgerSnapshot):
            raise ConditionError(ConditionErrorCode.CORRUPT_SNAPSHOT, "Invalid ledger snapshot")
        service = cls(actors, authority, clock_id=snapshot.clock_id, definitions=definitions)
        try:
            rows = {r.actor_id: r for r in snapshot.actors}
            receipts = {r.action_id: r for r in snapshot.receipts}
            fingerprints = dict(snapshot.fingerprints)
            source_ids = set(snapshot.source_event_ids)
            seen_clock = {k: (fingerprint, entries) for k, fingerprint, entries
                          in snapshot.processed_clock_receipts}
            if (len(rows) != len(snapshot.actors) or
                    set(rows) != set(actors.actor_ids) or
                    len(receipts) != len(snapshot.receipts) or
                    len(fingerprints) != len(snapshot.fingerprints) or
                    set(receipts) != set(fingerprints) or
                    len(source_ids) != len(snapshot.source_event_ids) or
                    {r.cause_event_id for r in receipts.values()} != source_ids or
                    len(seen_clock) != len(snapshot.processed_clock_receipts) or
                    type(snapshot.latest_clock_seconds) is not int or
                    snapshot.latest_clock_seconds < 0 or
                    type(snapshot.latest_clock_version) is not int or
                    snapshot.latest_clock_version < 0 or
                    (seen_clock and max(fingerprint[8] for fingerprint, _ in seen_clock.values())
                     != snapshot.latest_clock_version) or
                    (not seen_clock and snapshot.latest_clock_version != 0) or
                    (seen_clock and max(fingerprint[5] for fingerprint, _ in seen_clock.values())
                     != snapshot.latest_clock_seconds) or
                    any(row.condition_version != len([r for r in receipts.values()
                                if r.actor_id == row.actor_id]) +
                                sum(e.actor_id == row.actor_id for _, entries in seen_clock.values()
                                    for e in entries)
                        for row in rows.values()) or
                    any(inst.actor_id != row.actor_id for row in rows.values()
                        for inst in row.instances)):
                raise ValueError("Ledger not internally consistent")
        except (TypeError, ValueError, AttributeError):
            raise ConditionError(ConditionErrorCode.CORRUPT_SNAPSHOT,
                                 "Inconsistent condition ledger") from None
        service._rows = rows
        service._receipts = receipts
        service._fingerprints = fingerprints
        service._source_events = source_ids
        service._clock_receipts = seen_clock
        service._latest_seconds = snapshot.latest_clock_seconds
        service._latest_clock_version = snapshot.latest_clock_version
        return service
