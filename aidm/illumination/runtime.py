"""AIDM-DES-018.2.3 — illumination runtime (composition of ledger, vision facts and visibility), owned by the Bookkeeper.

Purpose: Bind the Bookkeeper light ledger to the actors of the expedition, resolve where each active source actually
         is, and hand the readers (combat, exploration, encounters) a cached, immutable visibility model for the
         current lighting state.
Usage:   runtime = IlluminationRuntime(scene, reference, now=clock_seconds, actor_sides=..., party_side="party")
         model = runtime.model(graph_version=v, positions=lambda: points, los=lookup, able=is_able)
         model.sees("pc-1", "goblin-1")
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial composition.
            2026-12-22 COSTA — AIDM-DES-018.2.3 integration: one runtime lives as long as the expedition (the Bookkeeper
                               builds it); encounters register their actors instead of building a new runtime.

The runtime decides nothing new: values come from SQL (LightingReference), state from the ledger, rules from geometry.
It exists so that there is ONE place that answers "what is lit and who sees what" and one cache that is rebuilt
whenever the ledger version, game time, graph version, roster or ambient light changes. Only the Bookkeeper mutates
the ledger; readers use the read side.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from threading import RLock
from time import perf_counter_ns

from .geometry import (AMBIENT_DARKNESS, AMBIENTS, ActorVision, Emitter, IlluminationField, LosLookup, Point,
                       VisibilityModel, environment_facts)
from .ledger import LedgerSnapshot, LightingError, LightLedger, LightSeed, LightSource, LightState
from .reference import LightingReference

PARAM_REACH = "INTERACTION_REACH_FEET"


@dataclass(frozen=True, slots=True)
class ActorLightFacts:
    """Reviewed per-actor facts: which vision profile applies and how many hands it has (None = not established)."""
    actor_id: str
    vision_profile: str
    hands_available: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.actor_id, str) or not self.actor_id or not isinstance(self.vision_profile, str) \
                or not self.vision_profile:
            raise LightingError("Invalid actor light facts")
        if self.hands_available is not None and (type(self.hands_available) is not int
                                                 or not 0 <= self.hands_available <= 8):
            raise LightingError("Invalid hands available")


@dataclass(frozen=True, slots=True)
class LightingScene:
    """Trusted, reviewed fixture description of the light in one encounter (never player or model supplied)."""
    scene_ref: str
    ambient: str = AMBIENT_DARKNESS
    sources: tuple[LightSeed, ...] = ()
    fuel_flasks: tuple[tuple[str, int], ...] = ()
    actors: tuple[ActorLightFacts, ...] = ()
    provenance: str = "REVIEWED_FIXTURE"
    # HOUSE_ASSUMPTION, reviewed per scene: hands a weapon takes (1 or 2) ONLY where the rules reference leaves them
    # unestablished (the owner-approved flail rule gives damage and allowance only). Never overrides an established value.
    weapon_hands_assumed: tuple[tuple[str, int], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.scene_ref, str) or not self.scene_ref.strip():
            raise LightingError("Lighting scene reference required")
        if self.ambient not in AMBIENTS:
            raise LightingError("Unknown ambient light")
        if (not isinstance(self.sources, tuple) or any(not isinstance(s, LightSeed) for s in self.sources)
                or len({s.source_id for s in self.sources}) != len(self.sources)):
            raise LightingError("Typed unique light seeds required")
        if (not isinstance(self.actors, tuple) or any(not isinstance(a, ActorLightFacts) for a in self.actors)
                or len({a.actor_id for a in self.actors}) != len(self.actors)):
            raise LightingError("Typed unique actor light facts required")
        if (not isinstance(self.fuel_flasks, tuple)
                or any(not (isinstance(row, tuple) and len(row) == 2) for row in self.fuel_flasks)
                or len({row[0] for row in self.fuel_flasks}) != len(self.fuel_flasks)):
            raise LightingError("Unique fuel stock rows required")
        if self.provenance not in ("REVIEWED_FIXTURE", "UAT_FIXTURE", "TEST_FIXTURE"):
            raise LightingError("Unknown lighting scene provenance")
        if (not isinstance(self.weapon_hands_assumed, tuple)
                or any(not (isinstance(row, tuple) and len(row) == 2 and isinstance(row[0], str) and row[0]
                            and type(row[1]) is int and row[1] in (1, 2)) for row in self.weapon_hands_assumed)
                or len({row[0] for row in self.weapon_hands_assumed}) != len(self.weapon_hands_assumed)):
            raise LightingError("Unique weapon hand assumptions of 1 or 2 hands required")


@dataclass(frozen=True, slots=True)
class LightingSetup:
    """What the combat engine needs to enable illumination: the reviewed scene and the SQL-owned reference data."""
    scene: LightingScene
    reference: LightingReference

    def __post_init__(self) -> None:
        if not isinstance(self.scene, LightingScene) or not isinstance(self.reference, LightingReference):
            raise LightingError("Typed lighting scene and reference required")


@dataclass(frozen=True, slots=True)
class RuntimeSnapshot:
    scene_ref: str
    ledger: LedgerSnapshot
    ambient: str
    ambient_version: int


@dataclass(slots=True)
class Metrics:
    """Cheap counters for the performance record (visibility recomputation)."""
    model_builds: int = 0
    build_ns_total: int = 0
    build_ns_max: int = 0
    cache_hits: int = 0
    evaluations: int = 0


class IlluminationRuntime:
    """One encounter's lighting: ledger + per-actor vision + ambient light + cached visibility model."""

    def __init__(self, scene: LightingScene, reference: LightingReference, *, now: int,
                 actor_sides: Mapping[str, str], party_side: str) -> None:
        if not isinstance(scene, LightingScene) or not isinstance(reference, LightingReference):
            raise LightingError("Typed lighting scene and reference required")
        if party_side not in set(actor_sides.values()):
            raise LightingError("Party side is not part of the encounter")
        self.scene = scene
        self.reference = reference
        self.party_side = party_side
        self._actor_sides = dict(actor_sides)
        self._lock = RLock()
        self.ledger = LightLedger(reference, now=now)
        for seed in scene.sources:
            for place in (seed.holder_id,):
                if place is not None and place not in self._actor_sides:
                    raise LightingError("Light holder is not an encounter actor")
            self.ledger.add_source(seed)
        for actor_id, flasks in scene.fuel_flasks:
            if actor_id not in self._actor_sides:
                raise LightingError("Fuel stock holder is not an encounter actor")
            self.ledger.add_fuel(actor_id, flasks)
        self._facts = {a.actor_id: a for a in scene.actors}
        unknown = set(self._facts) - set(self._actor_sides)
        if unknown:
            raise LightingError("Actor light facts name unknown actors")
        missing = set(self._actor_sides) - set(self._facts)
        if missing:
            # A combatant whose vision profile is not reviewed would silently see (or be seen) by default; refuse it.
            raise LightingError("Light facts are missing for encounter actors: " + ", ".join(sorted(missing)))
        self._vision: dict[str, ActorVision] = {}
        for facts in scene.actors:
            profile = reference.vision(facts.vision_profile)
            self._vision[facts.actor_id] = ActorVision(facts.actor_id, profile.profile_code,
                                                       profile.infravision_known, profile.infravision_ft,
                                                       profile.heat_signature, profile.basis_status)
        self._ambient = scene.ambient
        self._ambient_version = 0
        self._roster_version = 0
        self._cache_key: tuple | None = None
        self._cache: VisibilityModel | None = None
        self.metrics = Metrics()

    # ---- ambient light ---------------------------------------------------------------------------------------
    @property
    def ambient(self) -> str:
        with self._lock:
            return self._ambient

    @property
    def ambient_version(self) -> int:
        with self._lock:
            return self._ambient_version

    def set_ambient(self, ambient: str) -> bool:
        """Trusted environment change (fixture or lab control). True when it actually changed."""
        if ambient not in AMBIENTS:
            raise LightingError("Unknown ambient light")
        with self._lock:
            if ambient == self._ambient:
                return False
            self._ambient = ambient
            self._ambient_version += 1
            return True

    def environment_facts(self) -> dict[str, bool]:
        return environment_facts(self.ambient)

    # ---- roster (an expedition outlives any one encounter) --------------------------------------------------
    @property
    def actor_sides(self) -> Mapping[str, str]:
        with self._lock:
            return dict(self._actor_sides)

    def register_actors(self, sides: Mapping[str, str], facts: tuple[ActorLightFacts, ...]) -> tuple[str, ...]:
        """Admit actors of a new encounter. Re-registering a known actor is accepted only when nothing differs.

        Every admitted actor needs reviewed vision facts (a combatant without them would silently see or be seen by
        default), and the facts must name exactly the actors being admitted. Returns the ids that were new.
        """
        if not isinstance(facts, tuple) or any(not isinstance(f, ActorLightFacts) for f in facts):
            raise LightingError("Typed actor light facts required")
        by_id = {f.actor_id: f for f in facts}
        if len(by_id) != len(facts) or set(by_id) != set(sides):
            raise LightingError("Light facts must name exactly the registered actors")
        with self._lock:
            for ident, side in sides.items():
                if not isinstance(side, str) or not side:
                    raise LightingError("Invalid actor side")
                known = self._actor_sides.get(ident)
                if known is not None and (known != side or self._facts[ident] != by_id[ident]):
                    raise LightingError("A registered actor cannot change side or light facts")
            vision = {}
            for ident, fact in by_id.items():
                if ident not in self._actor_sides:
                    profile = self.reference.vision(fact.vision_profile)
                    vision[ident] = ActorVision(ident, profile.profile_code, profile.infravision_known,
                                                profile.infravision_ft, profile.heat_signature, profile.basis_status)
            added = tuple(sorted(vision))
            for ident in added:
                self._actor_sides[ident] = sides[ident]
                self._facts[ident] = by_id[ident]
                self._vision[ident] = vision[ident]
            if added:
                self._roster_version += 1
                self._cache_key = self._cache = None
            return added

    # ---- per-actor facts -------------------------------------------------------------------------------------
    def vision_for(self, actor_id: str) -> ActorVision | None:
        return self._vision.get(actor_id)

    def hands_available(self, actor_id: str) -> int | None:
        facts = self._facts.get(actor_id)
        return None if facts is None else facts.hands_available

    def reach_ft(self) -> float:
        return float(self.reference.parameter(PARAM_REACH))

    # ---- positions of active sources -------------------------------------------------------------------------
    def source_point(self, source: LightSource, positions: Mapping[str, Point]) -> Point | None:
        """Where the source actually is now: with its bearer, on its anchor, or at its fixed point."""
        if source.holder_id is not None:
            return positions.get(source.holder_id)
        if source.anchor_id is not None:
            return positions.get(source.anchor_id)
        return source.position

    def emitters(self, positions: Mapping[str, Point]) -> tuple[tuple[Emitter, ...], tuple[str, ...]]:
        found, unresolved = [], []
        for source in self.ledger.lit_sources():
            point = self.source_point(source, positions)
            if point is None:
                unresolved.append(source.source_id)
                continue
            profile = self.reference.light(source.profile_code)
            found.append(Emitter(source.source_id, profile.emission, point, float(profile.radius_ft)))
        return tuple(found), tuple(unresolved)

    # ---- the cached model ------------------------------------------------------------------------------------
    def model(self, *, graph_version: int, positions: Callable[[], Mapping[str, Point]], los: LosLookup,
              able: Callable[[str], bool]) -> VisibilityModel:
        """The visibility model for the current state; rebuilt only when ledger, time, graph or ambient changed."""
        with self._lock:
            key = (self.ledger.version, self.ledger.now, graph_version, self._ambient_version, self._ambient,
                   self._roster_version)
            if key == self._cache_key and self._cache is not None:
                self.metrics.cache_hits += 1
                return self._cache
            started = perf_counter_ns()
            points = dict(positions())
            emitters, unresolved = self.emitters(points)
            model = VisibilityModel(IlluminationField(emitters, self._ambient, unresolved), points, los,
                                    dict(self._vision), able)
            elapsed = perf_counter_ns() - started
            self.metrics.model_builds += 1
            self.metrics.build_ns_total += elapsed
            self.metrics.build_ns_max = max(self.metrics.build_ns_max, elapsed)
            self._cache_key, self._cache = key, model
            return model

    def note_evaluations(self, model: VisibilityModel) -> None:
        self.metrics.evaluations = max(self.metrics.evaluations, model.evaluations)

    # ---- persistence of the in-memory state -----------------------------------------------------------------
    def snapshot(self) -> RuntimeSnapshot:
        with self._lock:
            return RuntimeSnapshot(self.scene.scene_ref, self.ledger.snapshot(), self._ambient, self._ambient_version)

    def restore(self, snapshot: RuntimeSnapshot) -> None:
        with self._lock:
            if not isinstance(snapshot, RuntimeSnapshot) or snapshot.scene_ref != self.scene.scene_ref:
                raise LightingError("Snapshot does not belong to this lighting scene")
            self.ledger = LightLedger.restore(snapshot.ledger, self.reference)
            self._ambient = snapshot.ambient
            self._ambient_version = snapshot.ambient_version
            self._roster_version += 1
            self._cache_key = self._cache = None

    # ---- side-facing source selection (data, never CSS) -----------------------------------------------------
    def sources_for_side(self, side_id: str, *, side_sees_actor: Callable[[str], bool]) -> tuple[LightSource, ...]:
        """Active sources a side may be told about: carried by its own members, or by an opponent it currently sees,
        or lying where the side learned of it. Everything else is omitted from the payload, not hidden by styling."""
        shown = []
        for source in self.ledger.lit_sources():
            bearer = source.holder_id if source.holder_id is not None else source.anchor_id
            if bearer is not None and bearer in self._actor_sides:
                if self._actor_sides[bearer] == side_id or side_sees_actor(bearer):
                    shown.append(source)
            elif side_id in source.known_to_sides:
                shown.append(source)
        return tuple(shown)

    def player_sources(self, *, party_actor_sees: Callable[[str], bool]) -> tuple[LightSource, ...]:
        """The player-facing selection: what the party carries, sees or learned of."""
        return self.sources_for_side(self.party_side, side_sees_actor=party_actor_sees)
