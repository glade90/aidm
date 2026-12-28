"""AIDM-DES-018.2.3 — Bookkeeper light-source ledger (authoritative individual light state).

Purpose: Own every distinct light-source INSTANCE: who holds it or where it lies, lit / unlit / exhausted, the unburnt
         burn budget, ignition and expiry on the GameClock, fuel flasks, and the hands a held source occupies.
Usage:   ledger = LightLedger(reference, now=clock_elapsed_seconds)
         ledger.add_source(LightSeed("torch-1", "TORCH", "Torch", LightState.LIT, holder_id="pc-1"))
         ledger.advance_to(clock_elapsed_seconds)            # expiry follows the GameClock, never wall time
         result = ledger.execute(context, LightCommand(CommandKind.EXTINGUISH, "cmd-1", "pc-1", "torch-1"))
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial in-memory ledger.
            2026-12-22 COSTA — AIDM-DES-018.2.3 integration: the ledger is game-mode agnostic. The combat round latch and
                               the declaration boundary left it for aidm.bookkeeper.modes; the Bookkeeper owns the ledger.

Boundaries (owner-approved design, 22 Dec 2026):
  * SQL owns the static definitions (radius, burn budget, hands) through LightingReference; nothing is defaulted here.
  * This ledger decides nothing about geometry, visibility, combat legality, game mode or narrative. Geometry reads it.
    It knows what a SOURCE is and what an ACTOR can physically do (reach, free hands, fuel); WHEN an actor may act and
    what the action costs (a combat round action, nothing in exploration) belongs to the game-mode policy in
    aidm.bookkeeper.modes, which the Bookkeeper applies before it calls execute().
  * Time is the GameClock's elapsed game seconds. advance_to() is the only clock input; there is no wall clock.
  * Rule rejections are RESULTS (code + safe message), never exceptions. Only malformed trusted input raises.
  * Pure in-memory, like GameClock: snapshot()/restore() exist, durable persistence is out of scope (the full
    inventory subsystem is a separate story).

No tinderbox or ignition source is modelled: lighting is assumed possible (documented limitation).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import Enum
from math import dist, isfinite
from threading import RLock

from .reference import EMISSION_MAGICAL, LightingReference, LightProfile

Point = tuple[float, float, float]


class LightingError(ValueError):
    """Malformed trusted input (fixture or integration bug). Rule rejections are results, not this."""


class LightState(str, Enum):
    LIT = "LIT"
    UNLIT = "UNLIT"
    EXHAUSTED = "EXHAUSTED"


class CommandKind(str, Enum):
    IGNITE = "IGNITE"
    EXTINGUISH = "EXTINGUISH"
    DROP = "DROP"
    PICK_UP = "PICK_UP"
    TRANSFER = "TRANSFER"
    REFUEL = "REFUEL"


def _point(value: object, label: str) -> Point:
    if (not isinstance(value, tuple) or len(value) != 3
            or any(type(v) not in (int, float) or not isfinite(v) for v in value)):
        raise LightingError(f"Invalid {label}")
    return (float(value[0]), float(value[1]), float(value[2]))


def _ident(value: object, label: str) -> str:
    import re
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9][\w.:-]{0,127}", value) is None:
        raise LightingError(f"Invalid {label}")
    return value


@dataclass(frozen=True, slots=True)
class LightSource:
    """One individual source. Exactly one of holder_id / anchor_id / position says where it is."""
    source_id: str
    profile_code: str
    label: str
    state: LightState
    remaining_seconds: int          # unburnt budget; for a LIT source use LightLedger.remaining_at()
    holder_id: str | None = None    # actor carrying it (occupies hands); physical sources only
    anchor_id: str | None = None    # spatial entity it follows without being carried (attached magical light)
    position: Point | None = None   # fixed world point when neither held nor anchored
    lit_since: int | None = None
    expires_at: int | None = None
    ever_extinguished: bool = False
    known_to_sides: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        _ident(self.source_id, "source id")
        _ident(self.profile_code, "profile code")
        if not isinstance(self.label, str) or not 0 < len(self.label.strip()) <= 60:
            raise LightingError("Invalid source label")
        if not isinstance(self.state, LightState):
            raise LightingError("Invalid light state")
        if type(self.remaining_seconds) is not int or self.remaining_seconds < 0:
            raise LightingError("Invalid remaining burn budget")
        places = [self.holder_id is not None, self.anchor_id is not None, self.position is not None]
        if sum(places) != 1:
            raise LightingError("A source is held, anchored or at a fixed position, exactly one")
        for ident, label in ((self.holder_id, "holder"), (self.anchor_id, "anchor")):
            if ident is not None:
                _ident(ident, label)
        if self.position is not None:
            object.__setattr__(self, "position", _point(self.position, "position"))
        if self.state is LightState.LIT:
            if (type(self.lit_since) is not int or type(self.expires_at) is not int
                    or self.expires_at <= self.lit_since or self.remaining_seconds != self.expires_at - self.lit_since):
                raise LightingError("A lit source needs a consistent ignition and expiry")
        elif self.lit_since is not None or self.expires_at is not None:
            raise LightingError("Only a lit source has ignition and expiry times")
        if self.state is LightState.EXHAUSTED and self.remaining_seconds != 0:
            raise LightingError("An exhausted source has no burn budget")
        if (not isinstance(self.known_to_sides, frozenset)
                or any(not isinstance(s, str) or not s for s in self.known_to_sides)):
            raise LightingError("Invalid known sides")

    @property
    def grounded(self) -> bool:
        return self.position is not None


@dataclass(frozen=True, slots=True)
class EffectLight:
    """DES-006.3: the light one administered effect gives off. Its numbers come from that effect, never from a SQL light
    profile, and nobody can carry, douse, relight or refuel it. Magical, so it is never daylight."""
    profile_code: str
    radius_ft: int
    burn_seconds: int
    source_reference: str
    emission: str = field(default=EMISSION_MAGICAL, init=False)
    magical: bool = field(default=True, init=False)
    equipment_code: None = field(default=None, init=False)
    extinguishable: bool = field(default=False, init=False)
    relight_after_extinguish: bool = field(default=False, init=False)
    refuelable: bool = field(default=False, init=False)
    spent_is_permanent: bool = field(default=True, init=False)

    def __post_init__(self) -> None:
        _ident(self.profile_code, "effect light code")
        if (type(self.radius_ft) is not int or not 1 <= self.radius_ft <= 300
                or type(self.burn_seconds) is not int or not 1 <= self.burn_seconds <= 10_000_000
                or not isinstance(self.source_reference, str) or not self.source_reference.strip()):
            raise LightingError("Invalid effect light")


@dataclass(frozen=True, slots=True)
class LightSeed:
    """Trusted fixture description of a source at the start of an encounter (reviewed fixture state)."""
    source_id: str
    profile_code: str
    label: str
    state: LightState = LightState.UNLIT
    remaining_seconds: int | None = None      # None = the profile's full burn budget
    holder_id: str | None = None
    anchor_id: str | None = None
    position: Point | None = None
    known_to_sides: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class HandsContext:
    """Hands an actor has and the hands already taken by the wielded weapon and any shield.

    equipment_hands is None when the combat equipment cannot be established: the ledger then fails closed.
    Worn armour is not a held item and is never counted.
    """
    hands_available: int
    equipment_hands: int | None

    def __post_init__(self) -> None:
        if type(self.hands_available) is not int or not 0 <= self.hands_available <= 8:
            raise LightingError("Invalid hands available")
        if self.equipment_hands is not None and (type(self.equipment_hands) is not int
                                                 or not 0 <= self.equipment_hands <= 8):
            raise LightingError("Invalid equipment hands")


@dataclass(frozen=True, slots=True)
class LightContext:
    """Everything a command may need from the outside world, supplied by the trusted integration."""
    now: int
    positions: Mapping[str, Point]
    reach_ft: float
    hands: Mapping[str, HandsContext]
    sides: Mapping[str, str]
    witness_sides: frozenset[str] = frozenset()    # sides that can see the actor, so they learn of the source


@dataclass(frozen=True, slots=True)
class LightCommand:
    kind: CommandKind
    command_id: str
    actor_id: str
    source_id: str
    to_actor_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, CommandKind):
            raise LightingError("Invalid command kind")
        for value, label in ((self.command_id, "command id"), (self.actor_id, "actor id"),
                             (self.source_id, "source id")):
            _ident(value, label)
        if (self.kind is CommandKind.TRANSFER) != (self.to_actor_id is not None):
            raise LightingError("Only a transfer names a receiving actor")
        if self.to_actor_id is not None:
            _ident(self.to_actor_id, "receiving actor id")


@dataclass(frozen=True, slots=True)
class LightCommandResult:
    accepted: bool
    code: str
    message: str
    command_id: str
    kind: str
    source_id: str | None
    version: int
    detail: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExpiryReceipt:
    source_id: str
    expired_at: int
    holder_id: str | None
    label: str


@dataclass(frozen=True, slots=True)
class LedgerSnapshot:
    reference_identity: str
    version: int
    now: int
    sources: tuple[LightSource, ...]
    fuel: tuple[tuple[str, int], ...]
    processed: tuple[str, ...]
    effect_lights: tuple[EffectLight, ...] = ()


class LightLedger:
    """Authoritative, thread-safe, in-memory light-source state for one expedition (owned by the Bookkeeper)."""

    def __init__(self, reference: LightingReference, *, now: int) -> None:
        if not isinstance(reference, LightingReference):
            raise LightingError("Lighting reference required")
        if type(now) is not int or now < 0:
            raise LightingError("Invalid starting game time")
        self._reference = reference
        self._now = now
        self._version = 0
        self._sources: dict[str, LightSource] = {}
        self._fuel: dict[str, int] = {}
        self._processed: set[str] = set()
        self._effect_lights: dict[str, EffectLight] = {}
        self._lock = RLock()

    # ---- read side -------------------------------------------------------------------------------------------
    @property
    def reference(self) -> LightingReference:
        return self._reference

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    @property
    def now(self) -> int:
        with self._lock:
            return self._now

    def profile(self, source: LightSource) -> LightProfile | EffectLight:
        return self._light(source.profile_code)

    def _light(self, code: str) -> LightProfile | EffectLight:
        return self._effect_lights.get(code) or self._reference.light(code)

    def hands_required(self, source: LightSource) -> int:
        return 0 if source.profile_code in self._effect_lights else self._reference.hands_required(source.profile_code)

    def sources(self) -> tuple[LightSource, ...]:
        with self._lock:
            return tuple(self._sources[k] for k in sorted(self._sources))

    def get(self, source_id: str) -> LightSource | None:
        with self._lock:
            return self._sources.get(source_id)

    def held_by(self, actor_id: str) -> tuple[LightSource, ...]:
        with self._lock:
            return tuple(s for k, s in sorted(self._sources.items()) if s.holder_id == actor_id)

    def hands_used_by_lights(self, actor_id: str) -> int:
        with self._lock:
            return sum(self.hands_required(s) for s in self._sources.values()
                       if s.holder_id == actor_id)

    def fuel_flasks(self, actor_id: str) -> int:
        with self._lock:
            return self._fuel.get(actor_id, 0)

    def remaining_at(self, source: LightSource, now: int | None = None) -> int:
        """Unburnt seconds as of `now` (default the ledger's synchronised time)."""
        at = self._now if now is None else now
        if source.state is LightState.LIT:
            return max(0, source.expires_at - at)  # type: ignore[operator]
        return source.remaining_seconds

    def lit_sources(self) -> tuple[LightSource, ...]:
        with self._lock:
            return tuple(s for k, s in sorted(self._sources.items()) if s.state is LightState.LIT)

    # ---- trusted setup ---------------------------------------------------------------------------------------
    def add_source(self, seed: LightSeed) -> LightSource:
        if not isinstance(seed, LightSeed):
            raise LightingError("Typed light seed required")
        with self._lock:
            if seed.source_id in self._sources:
                raise LightingError("Duplicate light source id")
            profile = self._light(seed.profile_code)
            remaining = profile.burn_seconds if seed.remaining_seconds is None else seed.remaining_seconds
            if type(remaining) is not int or not 0 <= remaining <= profile.burn_seconds:
                raise LightingError("Burn budget outside the profile limit")
            if profile.magical and seed.holder_id is not None:
                raise LightingError("A magical source is anchored or placed, never carried in hands")
            state = seed.state
            if state is LightState.LIT and remaining == 0:
                raise LightingError("A lit source needs burn budget")
            if state is LightState.EXHAUSTED:
                remaining = 0
            if state is LightState.UNLIT and remaining == 0:
                raise LightingError("An unlit source with no budget is exhausted")
            if profile.magical and state is LightState.UNLIT:
                raise LightingError("A magical source is active or expired, never unlit")
            lit_since = self._now if state is LightState.LIT else None
            expires = self._now + remaining if state is LightState.LIT else None
            source = LightSource(seed.source_id, seed.profile_code, seed.label, state, remaining,
                                 seed.holder_id, seed.anchor_id,
                                 None if seed.position is None else _point(seed.position, "position"),
                                 lit_since, expires, False, frozenset(seed.known_to_sides))
            self._sources[seed.source_id] = source
            self._version += 1
            return source

    # ---- lights that belong to an administered effect (DES-006.3; the Bookkeeper's effect desk only) -------------
    def add_effect_light(self, light: EffectLight, seed: LightSeed) -> LightSource:
        if not isinstance(light, EffectLight) or not isinstance(seed, LightSeed) or seed.profile_code != light.profile_code:
            raise LightingError("Typed effect light and matching seed required")
        with self._lock:
            if light.profile_code in self._effect_lights:
                raise LightingError("Duplicate effect light")
            self._effect_lights[light.profile_code] = light
            try:
                return self.add_source(seed)
            except LightingError:
                del self._effect_lights[light.profile_code]
                raise

    def remove_effect_light(self, source_id: str) -> bool:
        """The effect ended: its light is gone. False when it is already gone. Never touches an ordinary light."""
        with self._lock:
            source = self._sources.get(source_id)
            if source is None:
                return False
            if source.profile_code not in self._effect_lights:
                raise LightingError("Not an effect light")
            del self._sources[source_id], self._effect_lights[source.profile_code]
            self._version += 1
            return True

    def add_fuel(self, actor_id: str, flasks: int) -> None:
        _ident(actor_id, "actor id")
        if type(flasks) is not int or not 0 <= flasks <= 100:
            raise LightingError("Invalid flask count")
        with self._lock:
            self._fuel[actor_id] = flasks
            self._version += 1

    # ---- GameClock input -------------------------------------------------------------------------------------
    def advance_to(self, now: int) -> tuple[ExpiryReceipt, ...]:
        """Synchronise to the GameClock's elapsed game seconds; burn out every source whose budget is spent.

        Idempotent for equal time; time cannot run backwards. A source whose last burning second falls inside a
        combat round still lights that whole round: the engine synchronises at round boundaries.
        """
        if type(now) is not int or now < 0:
            raise LightingError("Invalid game time")
        with self._lock:
            if now < self._now:
                raise LightingError("Game time cannot run backwards")
            receipts = []
            for source_id in sorted(self._sources):
                source = self._sources[source_id]
                if source.state is LightState.LIT and source.expires_at <= now:  # type: ignore[operator]
                    receipts.append(ExpiryReceipt(source_id, source.expires_at, source.holder_id, source.label))  # type: ignore[arg-type]
                    self._sources[source_id] = replace(source, state=LightState.EXHAUSTED, remaining_seconds=0,
                                                       lit_since=None, expires_at=None)
            self._now = now
            if receipts:
                self._version += 1
            return tuple(receipts)

    # ---- commands --------------------------------------------------------------------------------------------
    def execute(self, ctx: LightContext, command: LightCommand) -> LightCommandResult:
        """Validate and apply one command atomically; a rejection changes nothing (not even the version).

        The ledger knows nothing about rounds, boundaries or action budgets: the Bookkeeper applies the game-mode
        policy before it calls this.
        """
        if not isinstance(ctx, LightContext) or not isinstance(command, LightCommand):
            raise LightingError("Typed light command and context required")
        with self._lock:
            return self._execute(ctx, command)

    def has_processed(self, command_id: str) -> bool:
        with self._lock:
            return command_id in self._processed

    def rejection(self, command: LightCommand, code: str, message: str) -> LightCommandResult:
        """A rejection decided by the caller (for example the actor cannot act); nothing changes."""
        with self._lock:
            return self._reject(command, code, message)

    def _reject(self, command: LightCommand, code: str, message: str) -> LightCommandResult:
        return LightCommandResult(False, code, message, command.command_id, command.kind.value,
                                  command.source_id, self._version, {})

    def _accept(self, command: LightCommand, source: LightSource, message: str,
                detail: Mapping[str, object]) -> LightCommandResult:
        self._sources[source.source_id] = source
        self._processed.add(command.command_id)
        self._version += 1
        return LightCommandResult(True, "OK", message, command.command_id, command.kind.value, source.source_id,
                                  self._version, dict(detail))

    def _reach(self, ctx: LightContext, actor_id: str, target: Point) -> bool | None:
        """True/False when both points are known, None when the actor's position is not established."""
        here = ctx.positions.get(actor_id)
        if here is None:
            return None
        return dist(_point(here, "actor position"), target) <= ctx.reach_ft

    def _hands_ok(self, ctx: LightContext, actor_id: str, extra: int) -> tuple[bool, str, str]:
        hands = ctx.hands.get(actor_id)
        if hands is None or hands.equipment_hands is None:
            return False, "HANDS_UNKNOWN", "The hands already occupied by equipment are not established"
        lights = self.hands_used_by_lights(actor_id)
        if hands.equipment_hands + lights + extra > hands.hands_available:
            return False, "HANDS_FULL", (f"Needs {extra} free hand(s); {hands.equipment_hands} are taken by the wielded "
                                         f"weapon and shield and {lights} by lights, of {hands.hands_available}")
        return True, "OK", ""

    def _holds_or_reaches(self, ctx: LightContext, actor_id: str, source: LightSource) -> tuple[bool, str, str]:
        """Access to act on a source in place: carried by the actor, or lying within the actor's reach."""
        if source.holder_id == actor_id:
            return True, "OK", ""
        if source.grounded:
            near = self._reach(ctx, actor_id, source.position)  # type: ignore[arg-type]
            if near is None:
                return False, "UNKNOWN_POSITION", "The actor's position is not established"
            if near:
                return True, "OK", ""
        return False, "NO_ACCESS", "The source is neither held by the actor nor within its reach"

    def _execute(self, ctx: LightContext, command: LightCommand) -> LightCommandResult:
        if command.command_id in self._processed:
            return self._reject(command, "DUPLICATE_COMMAND", "Command already processed")
        if type(ctx.now) is not int or ctx.now != self._now:
            return self._reject(command, "STALE_TIME", "Command time differs from the synchronised game time")
        source = self._sources.get(command.source_id)
        if source is None:
            return self._reject(command, "UNKNOWN_SOURCE", "No such light source")
        actor, kind = command.actor_id, command.kind
        if actor not in ctx.sides:
            return self._reject(command, "UNKNOWN_ACTOR", "Acting combatant is not established")
        profile = self.profile(source)
        side = ctx.sides[actor]
        known = source.known_to_sides | {side} | ctx.witness_sides

        # Capability and state first (what the source IS), then access and hands (what the actor can DO).
        if kind is CommandKind.DROP:
            if source.holder_id != actor:
                return self._reject(command, "NOT_HELD", "The actor is not holding that source")
            here = ctx.positions.get(actor)
            if here is None:
                return self._reject(command, "UNKNOWN_POSITION", "The actor's position is not established")
            moved = replace(source, holder_id=None, anchor_id=None, position=_point(here, "actor position"),
                            known_to_sides=known)
            return self._accept(command, moved, f"{source.label} put down", {"position": list(moved.position)})  # type: ignore[arg-type]

        if kind is CommandKind.IGNITE:
            if profile.magical:
                return self._reject(command, "NOT_IGNITABLE", "A magical light cannot be lit or relit by an actor")
            if source.state is LightState.LIT:
                return self._reject(command, "ALREADY_LIT", "Already lit")
            if source.state is LightState.EXHAUSTED or source.remaining_seconds <= 0:
                return self._reject(command, "SOURCE_EXHAUSTED",
                                    "Out of oil; refuel it" if profile.refuelable else "Burnt out; cannot be relit")
            if source.ever_extinguished and not profile.relight_after_extinguish:
                return self._reject(command, "CANNOT_RELIGHT", "This source cannot be relit")
            ok, code, why = self._holds_or_reaches(ctx, actor, source)
            if not ok:
                return self._reject(command, code, why)
            lit = replace(source, state=LightState.LIT, lit_since=self._now,
                          expires_at=self._now + source.remaining_seconds, known_to_sides=known)
            return self._accept(command, lit, f"{source.label} lit",
                                {"expires_at": lit.expires_at, "remaining_seconds": lit.remaining_seconds})

        if kind is CommandKind.EXTINGUISH:
            if not profile.extinguishable:
                return self._reject(command, "NOT_EXTINGUISHABLE", "This source cannot be put out by an actor")
            if source.state is not LightState.LIT:
                return self._reject(command, "NOT_LIT", "Not lit")
            ok, code, why = self._holds_or_reaches(ctx, actor, source)
            if not ok:
                return self._reject(command, code, why)
            left = self.remaining_at(source)
            out = replace(source, state=LightState.UNLIT, remaining_seconds=left, lit_since=None, expires_at=None,
                          ever_extinguished=True, known_to_sides=known)
            return self._accept(command, out, f"{source.label} put out", {"remaining_seconds": left})

        if kind is CommandKind.PICK_UP:
            if profile.magical or profile.equipment_code is None:
                return self._reject(command, "NOT_PORTABLE", "A magical light cannot be picked up")
            if not source.grounded:
                return self._reject(command, "NOT_GROUNDED", "The source is not lying free")
            if source.state is LightState.EXHAUSTED and profile.spent_is_permanent:
                return self._reject(command, "SOURCE_EXHAUSTED", "A spent source is not picked up")
            near = self._reach(ctx, actor, source.position)  # type: ignore[arg-type]
            if near is None:
                return self._reject(command, "UNKNOWN_POSITION", "The actor's position is not established")
            if not near:
                return self._reject(command, "NO_ACCESS", "The source is out of reach")
            ok, code, why = self._hands_ok(ctx, actor, self._reference.hands_required(source.profile_code))
            if not ok:
                return self._reject(command, code, why)
            held = replace(source, holder_id=actor, position=None, known_to_sides=known)
            return self._accept(command, held, f"{source.label} picked up", {"holder_id": actor})

        if kind is CommandKind.TRANSFER:
            to_actor = command.to_actor_id
            if profile.magical or source.holder_id != actor:
                return self._reject(command, "NOT_HELD", "The actor is not holding that source")
            if to_actor == actor or to_actor not in ctx.sides or ctx.sides[to_actor] != side:  # type: ignore[index]
                return self._reject(command, "RECEIVER_INVALID", "The receiver must be another member of the same side")
            there = ctx.positions.get(to_actor)  # type: ignore[arg-type]
            near = None if there is None else self._reach(ctx, actor, _point(there, "receiver position"))
            if near is None:
                return self._reject(command, "UNKNOWN_POSITION", "A position is not established")
            if not near:
                return self._reject(command, "NO_ACCESS", "The receiver is out of reach")
            ok, code, why = self._hands_ok(ctx, to_actor, self._reference.hands_required(source.profile_code))  # type: ignore[arg-type]
            if not ok:
                return self._reject(command, code, "Receiver: " + why)
            handed = replace(source, holder_id=to_actor, known_to_sides=known)
            return self._accept(command, handed, f"{source.label} handed over", {"holder_id": to_actor})

        if kind is CommandKind.REFUEL:
            if not profile.refuelable:
                return self._reject(command, "NOT_REFUELABLE", "This source takes no fuel")
            if source.state is LightState.LIT:
                return self._reject(command, "SOURCE_LIT", "Put the source out before refuelling")
            if source.remaining_seconds >= profile.burn_seconds:
                return self._reject(command, "ALREADY_FULL", "Already full; no fuel is wasted")
            ok, code, why = self._holds_or_reaches(ctx, actor, source)
            if not ok:
                return self._reject(command, code, why)
            if self._fuel.get(actor, 0) < 1:
                return self._reject(command, "NO_FUEL_STOCK", "The actor has no flask of oil")
            self._fuel[actor] -= 1
            full = replace(source, state=LightState.UNLIT, remaining_seconds=profile.burn_seconds, known_to_sides=known)
            return self._accept(command, full, f"{source.label} refuelled",
                                {"remaining_seconds": full.remaining_seconds, "flasks_left": self._fuel[actor]})
        raise LightingError("Unhandled command kind")  # pragma: no cover

    def preview(self, ctx: LightContext, command: LightCommand) -> LightCommandResult:
        """What `execute` would answer, on a scratch copy: nothing in this ledger changes (not even its version)."""
        with self._lock:
            scratch = LightLedger.restore(self.snapshot(), self._reference)
        return scratch.execute(ctx, command)

    # ---- persistence of the in-memory state (restart-safe handoff, no database) -----------------------------
    def snapshot(self) -> LedgerSnapshot:
        with self._lock:
            return LedgerSnapshot(self._reference.identity, self._version, self._now,
                                  tuple(self._sources[k] for k in sorted(self._sources)),
                                  tuple(sorted(self._fuel.items())), tuple(sorted(self._processed)),
                                  tuple(self._effect_lights[k] for k in sorted(self._effect_lights)))

    @classmethod
    def restore(cls, snapshot: LedgerSnapshot, reference: LightingReference) -> "LightLedger":
        if not isinstance(snapshot, LedgerSnapshot) or snapshot.reference_identity != reference.identity:
            raise LightingError("Snapshot does not match the lighting reference")
        ledger = cls(reference, now=snapshot.now)
        ledger._version = snapshot.version
        ledger._effect_lights = {light.profile_code: light for light in snapshot.effect_lights}
        for source in snapshot.sources:
            if not isinstance(source, LightSource):
                raise LightingError("Corrupt snapshot")
            ledger.profile(source)
            ledger._sources[source.source_id] = source
        ledger._fuel = dict(snapshot.fuel)
        ledger._processed = set(snapshot.processed)
        return ledger
