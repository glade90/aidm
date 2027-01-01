"""AIDM-DES-018.2.2 — allowlisted HTTP view of the GeoViewer scene.

Purpose: Make the browser's only battlefield input a validated, versioned,
         extra-forbidden contract. Anything the scene builder adds that is not
         listed here is rejected before it can reach a player.
Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial contract.
            2026-12-22 COSTA — AIDM-DES-018.2.3 illumination block, NOT_SEEN / UNKNOWN_SIGHT, sight basis.

No game logic. The values are produced by aidm.combat.geoviewer under the
engine lock; this module only constrains their shape and size.
"""
from __future__ import annotations

from math import isfinite
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer

_COORD = Annotated[float, Field(ge=-1_000_000, le=1_000_000)]
_Los = Literal["CLEAR", "BLOCKED", "UNKNOWN"]
_State = Literal[
    "MELEE_IN_REACH", "MELEE_BLOCKED", "MISSILE_CLEAR", "MISSILE_BLOCKED",
    "OUT_OF_RANGE", "UNKNOWN_RANGE", "UNKNOWN_LOS", "UNKNOWN_WEAPON", "NOT_DISCLOSED",
    "NOT_SEEN", "UNKNOWN_SIGHT",
]
_Sight = Literal["LIGHT", "DAYLIGHT", "INFRAVISION"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GeoPosition(_Strict):
    x_ft: _COORD
    y_ft: _COORD
    z_ft: _COORD

    @field_validator("x_ft", "y_ft", "z_ft")
    @classmethod
    def finite(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("Coordinates must be finite")
        return value


class GeoAmmunition(_Strict):
    weapon: str = Field(min_length=1, max_length=160)
    remaining: int = Field(ge=0)


class GeoDetails(_Strict):
    """Authoritative party-side facts only; never projected for an opponent."""
    race: str | None = Field(default=None, max_length=60)
    character_class: str | None = Field(default=None, max_length=60)
    level: int | None = Field(default=None, ge=0, le=1000)
    hp_current: int = Field(ge=0)
    hp_max: int = Field(ge=0)
    armor_class: int | None = Field(default=None, ge=-100, le=100)
    armor_class_now: str | None = Field(default=None, max_length=400)   # what an effect makes of it, in words
    weapon: str | None = Field(default=None, max_length=160)
    weapon_mode: Literal["MELEE", "MISSILE", "MELEE_OR_MISSILE"] | None = None
    conditions: list[str] = Field(default_factory=list, max_length=32)
    # DES-001.3.2: what is left to shoot or throw, and which visible opponents hold this combatant in melee.
    ammunition: list[GeoAmmunition] | None = Field(default=None, max_length=16)
    engaged_with: list[str] | None = Field(default=None, max_length=32)


class GeoCombatant(_Strict):
    actor_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=160)
    role: Literal["PLAYER_CHARACTER", "ALLIED_NPC", "HOSTILE"]
    status: Literal["ACTIVE", "DOWN"]
    position: GeoPosition | None = None
    counter: str | None = Field(default=None, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    details: GeoDetails | None = None


class GeoTarget(_Strict):
    actor_id: str = Field(min_length=1, max_length=128)
    distance_ft: Annotated[float, Field(ge=0, le=2_000_000)] | None = None
    los: _Los | None = None
    state: _State
    sight: _Sight | None = None      # how the attacker sees the target (only when it does)

    @model_serializer(mode="wrap")
    def _omit_absent_sight(self, handler):
        """Scenes without lighting keep their exact v1 shape: no "sight" key unless the attacker sees by some basis."""
        data = handler(self)
        if data.get("sight") is None:
            data.pop("sight", None)
        return data


class GeoRelations(_Strict):
    actor_id: str = Field(min_length=1, max_length=128)
    targets: list[GeoTarget] = Field(max_length=200)


class GeoLightSource(_Strict):
    """One active light the party carries, sees or learned of. Radius and position are exact rule values."""
    source_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=80)
    emission: Literal["PHYSICAL", "MAGICAL"]
    radius_ft: Annotated[float, Field(gt=0, le=10_000)]
    position: GeoPosition
    bearer_id: str | None = Field(default=None, max_length=128)
    grounded: bool
    own_side: bool
    remaining_seconds: Annotated[float, Field(ge=0, le=100_000_000)] | None = None


class GeoIlluminationUnavailable(_Strict):
    """The encounter does not model light: nothing is ever shown as lit or dark."""
    status: Literal["UNAVAILABLE"]
    source: str = Field(max_length=40)


class GeoIlluminationAvailable(_Strict):
    """Authoritative lighting for this scene version: ambient light plus the party-safe active sources."""
    status: Literal["AVAILABLE"]
    source: str = Field(max_length=40)
    ambient: Literal["DARKNESS", "DAYLIGHT"]
    clock_seconds: Annotated[float, Field(ge=0, le=100_000_000_000)]
    ledger_version: int = Field(ge=0)
    sources: list[GeoLightSource] = Field(max_length=64)


GeoIllumination = Annotated[Union[GeoIlluminationUnavailable, GeoIlluminationAvailable],
                            Field(discriminator="status")]


class GeoViewerView(_Strict):
    contract: Literal["aidm.geoviewer.v1"]
    status: Literal["AVAILABLE", "UNAVAILABLE"]
    reason: str | None = Field(default=None, max_length=120)
    encounter_id: str = Field(min_length=1, max_length=128)
    state_version: int = Field(ge=0)
    graph_snapshot_version: int | None = Field(default=None, ge=1)
    round: int | None = Field(default=None, ge=1)
    provenance: str | None = Field(default=None, max_length=80)
    distance_basis: Literal["COMPUTED_GEOMETRY", "AUTHORED_RELATION"] | None = None
    unit: Literal["ft"] | None = None
    combatants: list[GeoCombatant] = Field(default_factory=list, max_length=120)
    relations: list[GeoRelations] = Field(default_factory=list, max_length=120)
    illumination: GeoIllumination | None = None
