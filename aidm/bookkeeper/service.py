"""AIDM-DES-018.2.3 — the Bookkeeper: the single authority for light state across exploration, encounter and combat.

Purpose: Own the expedition's light sources (holder or place, lit state, burn budget), fuel, hands bookkeeping, ambient
         light and last-known placements as ONE state that outlives any single encounter. Combat, encounters and
         exploration all call the same typed operations here; the current game mode decides what is permitted and what
         it costs. The Bookkeeper reads the GameClock and never advances it.
Usage:   bookkeeper = Bookkeeper.open(setup, clock=game_clock, actor_sides={...}, party_side="party")
         receipt = bookkeeper.light(LightCommand(CommandKind.IGNITE, "cmd-1", "pc-1", "torch-1"), facts)   # exploration
         bookkeeper.begin_combat("enc-1", sides=..., scene=scene, equipment_hands=..., positions=...)    # combat opens
         receipt = bookkeeper.light(command, facts, combat=CombatFacts("enc-1", round_index, True))        # same call
         bookkeeper.release_fallen("enc-1", "bandit-1", round_index=2, positions=...)    # a carrier fell: light to ground
         bookkeeper.end_combat("enc-1", opposition=..., fallen=..., positions=..., equipment_hands=...)   # state stays
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: new. The light ledger left the combat engine, which now
                               calls this service. The GameClock is passed in, never re-seeded at combat start or end.
            2026-12-28 COSTA — AIDM-DES-006.3: an effect may give off light. The effect desk opens and closes it here;
                               it takes no hands, no fuel and no action, and sync() lets effects expire first.
            2026-12-23 COSTA — AIDM-DES-018.2.3 final corrections: release_fallen() puts a fallen carrier's lights on the
                               ground where it fell, still burning, the moment it falls (not only when the fight ends).

Boundaries (owner-approved 22 Dec 2026; see docs/ILLUMINATION_018_2_3.md):
  * Deterministic Python, in memory, like the GameClock. No model call, no database, no wall clock. Nothing is invented:
    every number comes from the SQL-owned LightingReference through the ledger.
  * Geometry still owns the world (positions, line of sight, who sees what). The Bookkeeper stores only the last-known
    placements the host reports, so an exploration step can reach a torch that lies where a fight ended. During
    combat the engine passes its live Geometry positions with every call.
  * The ledger knows what a source is and what an actor can physically do. WHEN an actor may act and WHAT it costs is the
    game-mode policy in aidm.bookkeeper.modes; the combat action latch exists only while a combat is open and is
    stamped with the game second, so no allowance can outlive the moment it was granted.
  * Every mutation is one atomic, validated transition under one lock: the mode policy, then the ledger's own rules, then
    the commit. A refusal changes nothing, not even a version. An exact replay of an accepted command id returns the
    original receipt without a second effect.
  * Time: advance_to() on the ledger happens only here, driven by the GameClock reading. Whoever advances the clock
    (the combat engine on round events, the exploration host on a verified exploration turn) calls sync() afterwards.
    Burn-outs are journaled once and read by cursor, so no consumer misses one and none sees it twice.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from math import dist
from threading import RLock
from typing import Any

from aidm.illumination.geometry import AMBIENTS
from aidm.illumination.ledger import (
    CommandKind, EffectLight, ExpiryReceipt, HandsContext, LightCommand, LightContext, LightingError, LightLedger, LightSeed,
    LightSource, LightState,
)
from aidm.illumination.runtime import ActorLightFacts, IlluminationRuntime, LightingScene, LightingSetup
from aidm.timekeeping.clock import GameClock

from .modes import (
    MODE_RULES, CombatFacts, GameMode, ModeRules, Permission, RoundLatch, charge, consumes_action, permit,
)

Point = tuple[float, float, float]


class BookkeeperError(ValueError):
    """Malformed trusted input or an illegal mode transition (an integration bug). Rule refusals are receipts."""


@dataclass(frozen=True, slots=True)
class LightFacts:
    """What the host knows and the Bookkeeper cannot: the live world at the moment of the command.

    Any field left as None falls back to the Bookkeeper's last-known record (placements, equipment) or to the actor's
    own side (witnesses). In combat the engine supplies all three from Geometry and its declared equipment.
    """
    positions: Mapping[str, Point] | None = None
    equipment_hands: Mapping[str, int | None] | None = None
    witness_sides: frozenset[str] | None = None


@dataclass(frozen=True, slots=True)
class LightReceipt:
    """The explicit, typed outcome of one light operation (also what a typed tool hands back to the model)."""
    accepted: bool
    code: str
    message: str
    command_id: str
    kind: str
    actor_id: str
    source_id: str | None
    mode: str
    consumed_action: bool
    time_cost_seconds: int
    clock_seconds: int
    ledger_version: int
    preview: bool = False
    replayed: bool = False
    detail: Mapping[str, object] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        """True when the authoritative light state changed, so Geometry and the GeoGraph must be refreshed."""
        return self.accepted and not self.preview and not self.replayed


@dataclass(frozen=True, slots=True)
class ExpiryEntry:
    seq: int
    clock_seconds: int
    receipt: ExpiryReceipt


@dataclass(frozen=True, slots=True)
class CombatEntry:
    encounter_id: str
    mode: str
    registered_actors: tuple[str, ...]
    admitted_sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CombatExit:
    encounter_id: str
    mode: str
    dropped_sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FallenLight:
    """One light a combatant was carrying when they fell: now on the ground where they went down, still burning."""
    source_id: str
    holder_id: str
    position: Point
    state: str
    remaining_seconds: int


@dataclass(frozen=True, slots=True)
class CombatLighting:
    """What a combat engine receives to SHARE the expedition's lighting instead of building its own."""
    bookkeeper: "Bookkeeper"
    scene: LightingScene | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.bookkeeper, Bookkeeper) or (
                self.scene is not None and not isinstance(self.scene, LightingScene)):
            raise BookkeeperError("A Bookkeeper and an optional lighting scene are required")


class Bookkeeper:
    """Session-level light-state owner. Thread-safe; one lock covers every transition."""

    def __init__(self, runtime: IlluminationRuntime, clock: GameClock, *, mode: GameMode = GameMode.EXPLORATION,
                 placements: Mapping[str, Point] | None = None,
                 equipment_hands: Mapping[str, int | None] | None = None) -> None:
        if not isinstance(runtime, IlluminationRuntime) or not isinstance(clock, GameClock):
            raise BookkeeperError("A lighting runtime and the GameClock are required")
        if not isinstance(mode, GameMode) or mode is GameMode.COMBAT:
            raise BookkeeperError("A Bookkeeper opens in exploration or encounter mode; combat begins explicitly")
        self._lock = RLock()
        self.runtime = runtime
        self.clock = clock
        self._mode = mode
        self._latch: RoundLatch | None = None
        self._combat: str | None = None
        self._placements: dict[str, Point] = dict(placements or {})
        self._equipment: dict[str, int | None] = dict(equipment_hands or {})
        self._receipts: dict[str, tuple[LightCommand, LightReceipt]] = {}
        self._journal: list[ExpiryEntry] = []
        self.effects = None                 # DES-006.3: the effect desk serving the open combat, when there is one
        self._fuel_seeded: set[str] = {actor for actor, _ in runtime.scene.fuel_flasks}
        self._munitions: dict[tuple[str, str], int] = {}
        self.sync()

    # ---- construction ----------------------------------------------------------------------------------------
    @classmethod
    def open(cls, setup: LightingSetup, *, clock: GameClock, actor_sides: Mapping[str, str], party_side: str,
             mode: GameMode = GameMode.EXPLORATION, placements: Mapping[str, Point] | None = None,
             equipment_hands: Mapping[str, int | None] | None = None) -> "Bookkeeper":
        """Open the expedition's lighting from the reviewed scene, at the GameClock's current reading."""
        if not isinstance(setup, LightingSetup) or not isinstance(clock, GameClock):
            raise BookkeeperError("Typed lighting setup and the GameClock are required")
        try:
            setup.reference.check_clock(clock.profile.dungeon_turn_seconds)
            runtime = IlluminationRuntime(setup.scene, setup.reference, now=clock.read_clock().elapsed_game_seconds,
                                          actor_sides=dict(actor_sides), party_side=party_side)
        except ValueError as exc:  # LightingError and LightingReferenceError are ValueErrors
            raise BookkeeperError(f"Invalid lighting setup: {exc}") from None
        return cls(runtime, clock, mode=mode, placements=placements, equipment_hands=equipment_hands)

    # ---- read side --------------------------------------------------------------------------------------------
    @property
    def mode(self) -> GameMode:
        with self._lock:
            return self._mode

    @property
    def rules(self) -> ModeRules:
        with self._lock:
            return MODE_RULES[self._mode]

    @property
    def ledger(self) -> LightLedger:
        return self.runtime.ledger

    @property
    def encounter_id(self) -> str | None:
        with self._lock:
            return self._combat

    @property
    def clock_seconds(self) -> int:
        return self.clock.read_clock().elapsed_game_seconds

    @property
    def time_may_pass(self) -> bool:
        """May the host pass an exploration turn now? Only in exploration mode (the GameClock has the last word)."""
        with self._lock:
            return MODE_RULES[self._mode].time_may_pass

    def placements(self) -> dict[str, Point]:
        with self._lock:
            return dict(self._placements)

    def equipment_hands(self) -> dict[str, int | None]:
        with self._lock:
            return dict(self._equipment)

    def action_used(self, round_index: int, actor_id: str) -> str | None:
        """The light action the actor took in this combat round at this game second, or None (None outside combat)."""
        with self._lock:
            if self._latch is None:
                return None
            return self._latch.used(round_index, actor_id, self.runtime.ledger.now)

    def actions_used(self, round_index: int) -> dict[str, str]:
        with self._lock:
            return {} if self._latch is None else self._latch.used_in_round(round_index, self.runtime.ledger.now)

    # ---- time ---------------------------------------------------------------------------------------------------
    def sync(self) -> tuple[ExpiryEntry, ...]:
        """Bring the ledger up to the GameClock. Returns the burn-outs this call found (also journaled)."""
        with self._lock:
            if self.effects is not None:
                self.effects.reconcile()
            now = self.clock_seconds
            ledger = self.runtime.ledger
            if now == ledger.now:
                return ()
            try:
                receipts = ledger.advance_to(now)
            except LightingError as exc:
                raise BookkeeperError(f"The ledger cannot follow the GameClock: {exc}") from None
            entries = tuple(ExpiryEntry(len(self._journal) + i + 1, now, receipt) for i, receipt in enumerate(receipts))
            self._journal.extend(entries)
            return entries

    @property
    def expiry_cursor(self) -> int:
        with self._lock:
            return len(self._journal)

    def expiries_since(self, cursor: int) -> tuple[ExpiryEntry, ...]:
        """Burn-outs journaled after the cursor (an earlier expiry_cursor value)."""
        if type(cursor) is not int or not 0 <= cursor <= len(self._journal):
            raise BookkeeperError("Invalid expiry cursor")
        with self._lock:
            return tuple(self._journal[cursor:])

    # ---- the light of an administered effect (DES-006.3) ------------------------------------------------------------
    def _effect_light(self, ledger: LightLedger, effect_id: str, label: str, radius_ft: int, seconds: int,
                      source_reference: str, anchor_id: str | None, position: Point | None,
                      known_to_sides: frozenset[str]) -> str:
        code = "effect-" + effect_id
        ledger.add_effect_light(
            EffectLight(code, radius_ft, seconds, source_reference),
            LightSeed(code, code, label[:60], LightState.LIT, None, None, anchor_id, position, known_to_sides))
        return code

    def preview_effect_light(self, **light) -> None:
        """Raise if this light could not be opened; nothing changes."""
        with self._lock:
            self._effect_light(LightLedger.restore(self.ledger.snapshot(), self.runtime.reference), **light)

    def open_effect_light(self, **light) -> str:
        """Open the light of a committed effect, from the present game second. Not an action, no hands, no fuel."""
        with self._lock:
            self.sync()
            return self._effect_light(self.ledger, **light)

    def close_effect_light(self, source_id: str) -> bool:
        with self._lock:
            return self.ledger.remove_effect_light(source_id)

    # ---- mode transitions ---------------------------------------------------------------------------------------
    def begin_encounter(self) -> GameMode:
        with self._lock:
            if self._mode is not GameMode.EXPLORATION or self._combat is not None:
                raise BookkeeperError("An encounter can only begin while exploring")
            self._mode = GameMode.ENCOUNTER
            return self._mode

    def end_encounter(self) -> GameMode:
        with self._lock:
            if self._mode is not GameMode.ENCOUNTER:
                raise BookkeeperError("No encounter is open")
            self._mode = GameMode.EXPLORATION
            return self._mode

    def switch_mode(self, target: GameMode, *, encounter_id: str) -> GameMode:
        """Referee or host control: choose which mode's rules apply while an encounter is open but not yet fought.

        The combat engine only allows this before the first round is accepted, and forces combat mode when that round
        is. Nothing else changes: the roster, the latch and every light stay exactly as they are, and a latch entry is
        valid only for the game second it was made at, so time passed in between voids it.
        """
        if not isinstance(target, GameMode):
            raise BookkeeperError("Unknown game mode")
        with self._lock:
            if self._combat is None or self._combat != encounter_id:
                raise BookkeeperError("That encounter is not open")
            self._mode = target
            return self._mode

    def begin_combat(self, encounter_id: str, *, sides: Mapping[str, str], scene: LightingScene | None = None,
                     equipment_hands: Mapping[str, int | None] | None = None,
                     positions: Mapping[str, Point] | None = None) -> CombatEntry:
        """Open a combat on the SAME ledger, clock and fuel. Only what is new to the expedition is admitted.

        Nothing the Bookkeeper already knows is re-seeded: a torch burning since the exploration phase keeps its
        remaining budget, a dropped light stays where it lies, fuel is not refilled. The scene supplies the vision facts
        of combatants not yet registered and the lights and fuel that belong to this encounter.
        """
        if not isinstance(encounter_id, str) or not encounter_id:
            raise BookkeeperError("Invalid encounter id")
        with self._lock:
            if self._combat is not None:
                if self._combat != encounter_id:
                    raise BookkeeperError("Another combat is already open")
                return CombatEntry(encounter_id, self._mode.value, (), ())      # idempotent for the same encounter
            if self._mode is GameMode.COMBAT:
                raise BookkeeperError("Combat mode without an open combat")
            runtime = self.runtime
            known = runtime.actor_sides
            if runtime.party_side not in set(sides.values()):
                raise BookkeeperError("The party is not part of this combat")
            new_sides = {a: s for a, s in sides.items() if a not in known}
            for actor, side in sides.items():
                if actor in known and known[actor] != side:
                    raise BookkeeperError("A registered combatant cannot change side")
            facts: tuple[ActorLightFacts, ...] = ()
            if new_sides:
                if scene is None:
                    raise BookkeeperError("Light facts are required for combatants new to the expedition")
                wanted = {f.actor_id: f for f in scene.actors}
                if not set(new_sides) <= set(wanted):
                    raise BookkeeperError("Light facts are missing for combatants: "
                                          + ", ".join(sorted(set(new_sides) - set(wanted))))
                facts = tuple(wanted[a] for a in sorted(new_sides))
            ledger = runtime.ledger
            holders = set(known) | set(new_sides)
            seeds, fuel_rows = [], []
            try:
                if scene is not None:
                    for seed in scene.sources:
                        if ledger.get(seed.source_id) is not None:
                            continue                       # already part of the expedition: never re-seeded
                        if seed.holder_id is not None and seed.holder_id not in holders:
                            raise LightingError("Light holder is not a registered actor")
                        seeds.append(seed)
                    for actor, flasks in scene.fuel_flasks:
                        if actor in self._fuel_seeded:
                            continue                       # never refilled by a new encounter
                        if actor not in holders:
                            raise LightingError("Fuel stock holder is not a registered actor")
                        fuel_rows.append((actor, flasks))
                # Prove the admission on a scratch copy first, so a refusal leaves the expedition untouched.
                scratch = LightLedger.restore(ledger.snapshot(), runtime.reference)
                for seed in seeds:
                    scratch.add_source(seed)
                for actor, flasks in fuel_rows:
                    scratch.add_fuel(actor, flasks)
                registered = runtime.register_actors(new_sides, facts) if new_sides else ()
            except ValueError as exc:
                raise BookkeeperError(f"Invalid combat lighting: {exc}") from None
            for seed in seeds:
                ledger.add_source(seed)
            for actor, flasks in fuel_rows:
                ledger.add_fuel(actor, flasks)
                self._fuel_seeded.add(actor)
            admitted = [seed.source_id for seed in seeds]
            if positions:
                self._placements.update({a: tuple(p) for a, p in positions.items()})   # type: ignore[misc]
            if equipment_hands:
                self._equipment.update(equipment_hands)
            self._mode, self._combat = GameMode.COMBAT, encounter_id
            self._latch = RoundLatch(encounter_id)
            return CombatEntry(encounter_id, self._mode.value, tuple(registered), tuple(admitted))

    def end_combat(self, encounter_id: str, *, opposition: tuple[str, ...], fallen: tuple[str, ...],
                   positions: Mapping[str, Point], equipment_hands: Mapping[str, int | None]) -> CombatExit:
        """Close the combat and keep everything: the party's lights stay with the party, burning on.

        Lights held by the opposition or by a fallen combatant are put down where that combatant stood (they keep
        burning there, and the party knows of them: it was there). The latch is discarded, so no combat allowance can
        reach exploration. HOUSE_ASSUMPTION: a fleeing opponent's light is left where it was last seen.
        """
        with self._lock:
            if self._combat is None or self._combat != encounter_id:
                raise BookkeeperError("That combat is not open")
            self.sync()
            runtime, ledger = self.runtime, self.runtime.ledger
            self._placements.update({a: tuple(p) for a, p in positions.items()})   # type: ignore[misc]
            self._equipment.update(equipment_hands)
            sides = runtime.actor_sides
            dropped: list[str] = []
            context = LightContext(ledger.now, dict(self._placements), runtime.reach_ft(), {}, sides,
                                   frozenset({runtime.party_side}))
            for actor in sorted(set(opposition) | set(fallen)):
                for source in ledger.held_by(actor):
                    command = LightCommand(CommandKind.DROP, f"end-combat:{encounter_id}:{source.source_id}", actor,
                                           source.source_id)
                    result = ledger.execute(context, command)
                    if not result.accepted:
                        raise BookkeeperError(f"A light could not be put down at the end of combat: {result.code}")
                    dropped.append(source.source_id)
            self._mode, self._combat, self._latch = GameMode.EXPLORATION, None, None
            return CombatExit(encounter_id, self._mode.value, tuple(dropped))

    def release_fallen(self, encounter_id: str, actor_id: str, *, round_index: int, positions: Mapping[str, Point],
                       witness_sides: Iterable[str] | None = None) -> tuple[FallenLight, ...]:
        """A combatant has fallen: every light it carried goes to the ground where it went down, still burning.

        Nobody chose this, so it is not a light action: no allowance is spent, no declaration boundary is needed and no
        game time passes. The source keeps its identity and its burn deadline (the same record, put down, so nothing is
        duplicated and nothing is lost); only its holder and place change. The sides that saw it fall, and the fallen's
        own side, know where it lies. Idempotent: a combatant that carries nothing releases nothing, so a second call
        changes nothing. Refusal of any kind raises and leaves the ledger as it was.
        """
        if type(round_index) is not int or round_index < 1:
            raise BookkeeperError("A positive round index is required")
        with self._lock:
            if self._combat is None or self._combat != encounter_id:
                raise BookkeeperError("That combat is not open")
            runtime, ledger = self.runtime, self.runtime.ledger
            if actor_id not in runtime.actor_sides:
                raise BookkeeperError("That combatant is not established")
            self.sync()
            self._placements.update({a: (float(p[0]), float(p[1]), float(p[2])) for a, p in positions.items()})
            carried = ledger.held_by(actor_id)
            if not carried:
                return ()
            context = self._context(actor_id, LightFacts(dict(self._placements), None,
                                                         None if witness_sides is None else frozenset(witness_sides)),
                                    ledger.now)
            if actor_id not in context.positions:
                raise BookkeeperError("The fallen combatant's place is not established")
            released: list[FallenLight] = []
            for source in carried:
                command = LightCommand(CommandKind.DROP, f"fall:{encounter_id}:{round_index}:{actor_id}:{source.source_id}",
                                       actor_id, source.source_id)
                result = ledger.execute(context, command)
                if not result.accepted:
                    raise BookkeeperError(f"A fallen combatant's light could not be put down: {result.code}")
                down = ledger.get(source.source_id)
                released.append(FallenLight(source.source_id, actor_id, down.position,  # type: ignore[arg-type]
                                            down.state.value, ledger.remaining_at(down)))
            return tuple(released)

    # ---- the light operations -----------------------------------------------------------------------------------
    def light(self, command: LightCommand, facts: LightFacts | None = None, *,
              combat: CombatFacts | None = None) -> LightReceipt:
        """Apply one light command under the current mode. Atomic: a refusal changes nothing."""
        return self._run(command, facts, combat, preview=False)

    def preview_light(self, command: LightCommand, facts: LightFacts | None = None, *,
                      combat: CombatFacts | None = None) -> LightReceipt:
        """What light() would answer: same rules, same refusal codes, nothing changes (not even a version)."""
        return self._run(command, facts, combat, preview=True)

    def _run(self, command: LightCommand, facts: LightFacts | None, combat: CombatFacts | None,
             *, preview: bool) -> LightReceipt:
        if not isinstance(command, LightCommand):
            raise BookkeeperError("Typed light command required")
        if facts is not None and not isinstance(facts, LightFacts):
            raise BookkeeperError("Typed light facts required")
        if combat is not None and not isinstance(combat, CombatFacts):
            raise BookkeeperError("Typed combat facts required")
        with self._lock:
            if not preview:
                held = self._receipts.get(command.command_id)
                if held is not None:
                    original, receipt = held
                    if original == command:
                        return replace(receipt, replayed=True)          # exact replay: no second effect
                    return self._refusal(command, preview, "COMMAND_ID_REUSED",
                                         "That command id was already used for a different command")
            self.sync()
            rules = MODE_RULES[self._mode]
            now = self.runtime.ledger.now
            if rules.requires_declaration_boundary:
                if self._mode is GameMode.COMBAT and combat is None:
                    return self._refusal(command, preview, "COMBAT_CONTEXT_MISSING",
                                         "A combat is open: light handling needs the combat round context")
                allowed = permit(rules, combat, self._latch)
                if not allowed.allowed:
                    return self._refusal(command, preview, allowed.code, allowed.message)
                owed = charge(rules, combat, self._latch, command.kind, command.actor_id, now)
                if not owed.allowed:
                    return self._refusal(command, preview, owed.code, owed.message)
            context = self._context(command.actor_id, facts, now)
            ledger = self.runtime.ledger
            result = ledger.preview(context, command) if preview else ledger.execute(context, command)
            spend = result.accepted and consumes_action(rules, command.kind)
            if result.accepted and not preview and spend:
                assert self._latch is not None and combat is not None
                self._latch.spend(combat.round_index, command.actor_id, command.kind.value, now)
            receipt = LightReceipt(
                result.accepted, result.code, result.message, command.command_id, command.kind.value,
                command.actor_id, result.source_id, self._mode.value, bool(spend),
                rules.time_cost_seconds if result.accepted else 0, now, result.version, preview, False,
                dict(result.detail))
            if result.accepted and not preview:
                self._receipts[command.command_id] = (command, receipt)
            return receipt

    def legal_actions(self, actor_id: str, facts: LightFacts | None = None, *, combat: CombatFacts | None = None,
                      allies: Iterable[str] | None = None, limit: int = 12) -> list[dict[str, Any]]:
        """Light commands this actor could legally issue right now: dry runs through the same rules, nothing changes.

        This is the menu a typed tool or a model prompt is offered, so it can never disagree with what light() accepts.
        Only lights the actor holds or that lie within reach are considered, and a hand-over is offered to the
        actor's own side. `allies` fixes the receivers and their order (the combat engine passes its roster order).
        """
        if type(limit) is not int or limit < 1:
            raise BookkeeperError("Invalid limit")
        with self._lock:
            runtime = self.runtime
            sides = runtime.actor_sides
            if actor_id not in sides:
                raise BookkeeperError("Unknown actor")
            ledger = runtime.ledger
            positions = facts.positions if facts is not None and facts.positions is not None else self._placements
            here = positions.get(actor_id)
            receivers = tuple(allies) if allies is not None else tuple(
                sorted(a for a, side in sides.items() if side == sides[actor_id]))
            found: list[dict[str, Any]] = []

            def consider(kind: CommandKind, source, to_actor: str | None = None) -> None:
                command = LightCommand(kind, f"preview-{kind.value}-{source.source_id}-{to_actor or 'self'}",
                                       actor_id, source.source_id, to_actor)
                result = self.preview_light(command, facts, combat=combat)
                if result.accepted:
                    found.append({"command": kind.value, "source_id": source.source_id, "label": source.label,
                                  "consumes_action": result.consumed_action,
                                  **({"to_actor_id": to_actor} if to_actor else {})})
            for source in ledger.sources():
                near = source.holder_id == actor_id or (source.grounded and here is not None
                                                        and dist(here, source.position) <= runtime.reach_ft())
                if not near:
                    continue
                for kind in (CommandKind.IGNITE, CommandKind.EXTINGUISH, CommandKind.DROP, CommandKind.PICK_UP,
                             CommandKind.REFUEL):
                    consider(kind, source)
                if source.holder_id == actor_id:
                    for other in receivers:
                        if other != actor_id and sides.get(other) == sides[actor_id]:
                            consider(CommandKind.TRANSFER, source, other)
            return found[:limit]

    def refuse(self, command: LightCommand, code: str, message: str, *, preview: bool = False) -> LightReceipt:
        """A refusal the HOST decided (for example the actor cannot act): a typed receipt, and nothing changes."""
        if not isinstance(command, LightCommand) or not isinstance(code, str) or not isinstance(message, str):
            raise BookkeeperError("Typed light command, refusal code and message required")
        with self._lock:
            return self._refusal(command, preview, code, message)

    def _refusal(self, command: LightCommand, preview: bool, code: str, message: str) -> LightReceipt:
        ledger = self.runtime.ledger
        return LightReceipt(False, code, message, command.command_id, command.kind.value, command.actor_id,
                            command.source_id, self._mode.value, False, 0, ledger.now, ledger.version, preview, False, {})

    def _context(self, actor_id: str, facts: LightFacts | None, now: int) -> LightContext:
        runtime = self.runtime
        facts = facts if facts is not None else LightFacts()
        positions = dict(facts.positions) if facts.positions is not None else dict(self._placements)
        equipment = facts.equipment_hands if facts.equipment_hands is not None else self._equipment
        hands = {}
        for ident in runtime.actor_sides:
            available = runtime.hands_available(ident)
            if available is not None:
                hands[ident] = HandsContext(available, equipment.get(ident))
        sides = runtime.actor_sides
        witnesses = facts.witness_sides if facts.witness_sides is not None else (
            frozenset({sides[actor_id]}) if actor_id in sides else frozenset())
        return LightContext(now, positions, runtime.reach_ft(), hands, sides, witnesses)

    # ---- environment ---------------------------------------------------------------------------------------------
    def set_ambient(self, ambient: str, *, combat: CombatFacts | None = None) -> bool:
        """Trusted environment change (a reviewed scene, a referee). In combat only at the declaration boundary."""
        if ambient not in AMBIENTS:
            raise BookkeeperError("Unknown ambient light")
        with self._lock:
            rules = MODE_RULES[self._mode]
            if rules.requires_declaration_boundary:
                allowed: Permission = (permit(rules, combat, self._latch) if combat is not None else
                                       Permission(False, "COMBAT_CONTEXT_MISSING",
                                                  "A combat is open: ambient light needs the combat round context"))
                if not allowed.allowed:
                    raise BookkeeperError(f"Ambient light cannot change now: {allowed.message}")
            return self.runtime.set_ambient(ambient)

    def record_positions(self, positions: Mapping[str, Point]) -> None:
        """The host (the exploration step or, at the end of combat, the engine) reports where actors stand."""
        with self._lock:
            self._placements.update({a: (float(p[0]), float(p[1]), float(p[2])) for a, p in positions.items()})

    def munitions(self) -> dict[tuple[str, str], int]:
        """What each expedition member still carries to shoot or throw, by (actor, weapon), as last reported."""
        with self._lock:
            return dict(self._munitions)

    def record_munitions(self, stock: Mapping[tuple[str, str], int]) -> None:
        """The combat engine reports what is left (DES-001.3.2), so a later fight of the same expedition continues with it.

        The engine decides whether a shot is legal and spends it; this only keeps the count. It can never go up here:
        nothing in the expedition refills it.
        """
        with self._lock:
            for key, left in stock.items():
                if type(left) is not int or left < 0 or left > self._munitions.get(key, left):
                    raise BookkeeperError("Munitions cannot be negative or increase")
            self._munitions.update(stock)

    def record_equipment(self, equipment_hands: Mapping[str, int | None]) -> None:
        with self._lock:
            self._equipment.update(equipment_hands)
