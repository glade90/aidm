"""AIDM-DES-018.2.3 — deterministic illumination coverage and per-observer visibility (pure functions).

Purpose: Decide, from positions and the lighting state alone, which points are lit and which observer can see which
         target. Geometry owns this decision; the renderer and the LLM may only display or consume it.
Usage:   field = IlluminationField(emitters, AMBIENT_DARKNESS)
         sight = evaluate_sight("pc-1", "goblin-1", field=field, positions=points, los=los_lookup,
                                vision=vision_facts, observer_able=is_able)
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial illumination and visibility rules.

Rules (owner-approved 22 Dec 2026; planar first increment):
  * A point is lit by an active emitter when its straight-line distance to the emitter is <= the rule radius
    (inclusive; a one-nano-foot tolerance only absorbs floating-point rounding). Overlapping emitters form a union.
  * Illumination is evaluated at an actor's reference point, the same point the engine uses for distance.
  * Light propagation ignores walls, doors and furniture in this increment (open space); creatures and corpses never
    block light. Line of sight stays a SEPARATE fact: a target must be in geometric line of sight AND lit (or be seen
    by infravision) to be seen. An unknown line of sight or position is "not established", never "visible".
  * Daylight is an ambient environmental fact. It lights every point and is independent of torches and magic; magical
    light is never daylight, so daylight-only modifiers are driven by the ambient value alone.
  * Infravision (darkness vision) works only when the observer is NOT standing in normal, magical or day light, the
    target is warm (heat known), and the target lies within the observer's known infravision range. A cold or
    unknown heat signature is never revealed. Infravision is never enough to read (allows_reading).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from math import dist, isfinite

from .reference import EMISSION_MAGICAL, EMISSION_PHYSICAL, HEAT_COLD, HEAT_UNKNOWN, HEAT_WARM

Point = tuple[float, float, float]

AMBIENT_DAYLIGHT = "DAYLIGHT"
AMBIENT_DARKNESS = "DARKNESS"
AMBIENTS = (AMBIENT_DAYLIGHT, AMBIENT_DARKNESS)

BASIS_LIGHT = "LIGHT"
BASIS_DAYLIGHT = "DAYLIGHT"
BASIS_INFRAVISION = "INFRAVISION"

# Floating-point rounding allowance only (one nanofoot); never a rules fudge.
RADIUS_EPSILON_FT = 1e-9

# Stable reason codes (private diagnostics, UAT evidence and LLM-safe summaries).
VISIBLE_LIT = "VISIBLE_LIT"
VISIBLE_DAYLIGHT = "VISIBLE_DAYLIGHT"
VISIBLE_INFRAVISION = "VISIBLE_INFRAVISION"
NO_LINE_OF_SIGHT = "NO_LINE_OF_SIGHT"
LOS_UNKNOWN = "LOS_UNKNOWN"
POSITION_UNKNOWN = "POSITION_UNKNOWN"
OBSERVER_UNABLE = "OBSERVER_UNABLE"
DARK = "DARK"
INFRA_BLOCKED_BY_LIGHT = "INFRAVISION_BLOCKED_BY_LIGHT"
INFRA_OUT_OF_RANGE = "INFRAVISION_OUT_OF_RANGE"
INFRA_NO_CAPABILITY = "NO_INFRAVISION"
INFRA_TARGET_COLD = "TARGET_COLD"
INFRA_TARGET_HEAT_UNKNOWN = "TARGET_HEAT_UNKNOWN"
LIGHT_UNKNOWN = "LIGHT_STATE_UNKNOWN"


@dataclass(frozen=True, slots=True)
class Emitter:
    """One active light at a resolved point. radius_ft is the inclusive rule radius."""
    source_id: str
    emission: str
    point: Point
    radius_ft: float

    def __post_init__(self) -> None:
        if (self.emission not in (EMISSION_PHYSICAL, EMISSION_MAGICAL) or not isinstance(self.source_id, str)
                or not self.source_id or not isfinite(self.radius_ft) or self.radius_ft <= 0
                or len(self.point) != 3 or not all(isfinite(v) for v in self.point)):
            raise ValueError("Invalid light emitter")


@dataclass(frozen=True, slots=True)
class ActorVision:
    """Observer capability and target heat for one actor, from a vision reference profile (never inferred)."""
    actor_id: str
    profile_code: str
    infravision_known: bool
    infravision_ft: int
    heat: str
    basis_status: str

    @property
    def infravision_range(self) -> int | None:
        """Feet of usable infravision; None when absent or not established."""
        return self.infravision_ft if self.infravision_known and self.infravision_ft > 0 else None


@dataclass(frozen=True, slots=True)
class LightAt:
    physical: bool
    magical: bool
    daylight: bool
    unknown: bool
    source_ids: tuple[str, ...]

    @property
    def lit(self) -> bool:
        return self.physical or self.magical or self.daylight


@dataclass(frozen=True, slots=True)
class Sight:
    observer_id: str
    target_id: str
    visible: bool | None            # None: not established. Callers must treat None as NOT visible (fail closed).
    basis: str | None
    reason: str
    light_source_ids: tuple[str, ...] = ()

    @property
    def sees(self) -> bool:
        return self.visible is True

    @property
    def allows_reading(self) -> bool:
        """Reading needs ordinary, magical or day light; infravision never reads."""
        return self.visible is True and self.basis in (BASIS_LIGHT, BASIS_DAYLIGHT)


class IlluminationField:
    """Immutable coverage of one lighting state: a union of emitters plus an ambient condition."""

    def __init__(self, emitters: tuple[Emitter, ...], ambient: str, unresolved_source_ids: tuple[str, ...] = ()) -> None:
        if ambient not in AMBIENTS:
            raise ValueError("Unknown ambient light")
        if not isinstance(emitters, tuple) or not all(isinstance(e, Emitter) for e in emitters):
            raise ValueError("Typed emitters required")
        self.emitters = tuple(sorted(emitters, key=lambda e: e.source_id))
        self.ambient = ambient
        self.unresolved_source_ids = tuple(sorted(unresolved_source_ids))

    def at(self, point: Point) -> LightAt:
        if self.ambient == AMBIENT_DAYLIGHT:
            return LightAt(False, False, True, False, ())
        physical = magical = False
        hits = []
        for emitter in self.emitters:
            if dist(point, emitter.point) <= emitter.radius_ft + RADIUS_EPSILON_FT:
                hits.append(emitter.source_id)
                if emitter.emission == EMISSION_PHYSICAL:
                    physical = True
                else:
                    magical = True
        # A source whose position cannot be resolved might light this point: it is not known to be dark.
        return LightAt(physical, magical, False, not (physical or magical) and bool(self.unresolved_source_ids),
                       tuple(hits))


LosLookup = Callable[[str, str], "bool | None"]


def evaluate_sight(observer_id: str, target_id: str, *, field: IlluminationField,
                   positions: Mapping[str, Point], los: LosLookup,
                   vision: Mapping[str, ActorVision], observer_able: Callable[[str], bool]) -> Sight:
    """Can `observer_id` see `target_id` right now? Pure; never mutates anything.

    Order: observer able -> positions -> geometric line of sight -> illumination of the TARGET -> infravision.
    """
    if not observer_able(observer_id):
        return Sight(observer_id, target_id, False, None, OBSERVER_UNABLE)
    here, there = positions.get(observer_id), positions.get(target_id)
    if here is None or there is None:
        return Sight(observer_id, target_id, None, None, POSITION_UNKNOWN)
    line = los(observer_id, target_id)
    if line is None:
        return Sight(observer_id, target_id, None, None, LOS_UNKNOWN)
    if line is False:
        return Sight(observer_id, target_id, False, None, NO_LINE_OF_SIGHT)
    lit = field.at(there)
    if lit.daylight:
        return Sight(observer_id, target_id, True, BASIS_DAYLIGHT, VISIBLE_DAYLIGHT)
    if lit.physical or lit.magical:
        return Sight(observer_id, target_id, True, BASIS_LIGHT, VISIBLE_LIT, lit.source_ids)
    # The target stands in the dark (or in a place we cannot prove is dark). Infravision is the only other way.
    mine = vision.get(observer_id)
    reach = None if mine is None else mine.infravision_range
    if reach is None:
        return Sight(observer_id, target_id, None if lit.unknown else False, None,
                     LIGHT_UNKNOWN if lit.unknown else (INFRA_NO_CAPABILITY if mine is not None else DARK))
    own = field.at(here)
    if own.lit:
        return Sight(observer_id, target_id, False, None, INFRA_BLOCKED_BY_LIGHT)
    if own.unknown:
        return Sight(observer_id, target_id, None, None, LIGHT_UNKNOWN)
    theirs = vision.get(target_id)
    heat = HEAT_UNKNOWN if theirs is None else theirs.heat
    if heat == HEAT_COLD:
        return Sight(observer_id, target_id, False, None, INFRA_TARGET_COLD)
    if heat != HEAT_WARM:
        return Sight(observer_id, target_id, False, None, INFRA_TARGET_HEAT_UNKNOWN)
    if dist(here, there) > reach + RADIUS_EPSILON_FT:
        return Sight(observer_id, target_id, False, None, INFRA_OUT_OF_RANGE)
    return Sight(observer_id, target_id, True, BASIS_INFRAVISION, VISIBLE_INFRAVISION)


class VisibilityModel:
    """Memoised sight for ONE immutable lighting state (ledger version, game time, graph version and ambient).

    The runtime builds a new model whenever any of those change, so a cached sighting can never be stale. Whether an
    observer is currently able to see at all (alive, awake, not withdrawn) is read live from `observer_able`, so a
    combatant who falls mid-round stops seeing at once without rebuilding the lighting state.
    Collective queries (the party seeing an opponent) are built from the same per-observer answers: there is no
    second rule.
    """

    def __init__(self, field: IlluminationField, positions: Mapping[str, Point], los: LosLookup,
                 vision: Mapping[str, ActorVision], observer_able: Callable[[str], bool]) -> None:
        self.field = field
        self._positions = dict(positions)
        self._los = los
        self._vision = dict(vision)
        self._able = observer_able
        self._memo: dict[tuple[str, str], Sight] = {}
        self.evaluations = 0

    def sight(self, observer_id: str, target_id: str) -> Sight:
        if not self._able(observer_id):
            return Sight(observer_id, target_id, False, None, OBSERVER_UNABLE)
        key = (observer_id, target_id)
        found = self._memo.get(key)
        if found is None:
            self.evaluations += 1
            found = evaluate_sight(observer_id, target_id, field=self.field, positions=self._positions, los=self._los,
                                   vision=self._vision, observer_able=_always_able)
            self._memo[key] = found
        return found

    def sees(self, observer_id: str, target_id: str) -> bool:
        return self.sight(observer_id, target_id).visible is True

    def best_sight(self, observers: tuple[str, ...], target_id: str) -> Sight | None:
        """The strongest sighting of the target by any observer (light or daylight before infravision), else None."""
        best: Sight | None = None
        for observer in observers:
            if observer == target_id:
                continue
            found = self.sight(observer, target_id)
            if found.visible is True and (best is None or (best.basis == BASIS_INFRAVISION
                                                           and found.basis != BASIS_INFRAVISION)):
                best = found
        return best

    def point_lit(self, actor_id: str) -> LightAt | None:
        point = self._positions.get(actor_id)
        return None if point is None else self.field.at(point)

    def observer_vision(self, actor_id: str) -> ActorVision | None:
        return self._vision.get(actor_id)


def _always_able(_actor_id: str) -> bool:
    return True


def environment_facts(ambient: str) -> dict[str, bool]:
    """Facts for the modifier layer. FULL_DAYLIGHT depends on ambient only: torches and magic never set it."""
    if ambient not in AMBIENTS:
        raise ValueError("Unknown ambient light")
    return {"FULL_DAYLIGHT": ambient == AMBIENT_DAYLIGHT}
