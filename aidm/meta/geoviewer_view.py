"""AIDM-DES-018.2.2 — allowlisted HTTP view of the GeoViewer scene.

Purpose: Make the browser's only battlefield input a validated, versioned,
         extra-forbidden contract. Anything the scene builder adds that is not
         listed here is rejected before it can reach a player.
Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial contract.

No game logic. The values are produced by aidm.combat.geoviewer under the
engine lock; this module only constrains their shape and size.
"""
from __future__ import annotations

from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_COORD = Annotated[float, Field(ge=-1_000_000, le=1_000_000)]
_Los = Literal["CLEAR", "BLOCKED", "UNKNOWN"]
_State = Literal[
    "MELEE_IN_REACH", "MELEE_BLOCKED", "MISSILE_CLEAR", "MISSILE_BLOCKED",
    "OUT_OF_RANGE", "UNKNOWN_RANGE", "UNKNOWN_LOS", "UNKNOWN_WEAPON", "NOT_DISCLOSED",
]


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


class GeoDetails(_Strict):
    """Authoritative party-side facts only; never projected for an opponent."""
    race: str | None = Field(default=None, max_length=60)
    character_class: str | None = Field(default=None, max_length=60)
    level: int | None = Field(default=None, ge=0, le=1000)
    hp_current: int = Field(ge=0)
    hp_max: int = Field(ge=0)
    armor_class: int | None = Field(default=None, ge=-100, le=100)
    weapon: str | None = Field(default=None, max_length=160)
    weapon_mode: Literal["MELEE", "MISSILE", "MELEE_OR_MISSILE"] | None = None
    conditions: list[str] = Field(default_factory=list, max_length=32)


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


class GeoRelations(_Strict):
    actor_id: str = Field(min_length=1, max_length=128)
    targets: list[GeoTarget] = Field(max_length=200)


class GeoIllumination(_Strict):
    """Extension point for DES-018.2.3. v1 never reports lit or dark."""
    status: Literal["UNAVAILABLE"]
    source: str = Field(max_length=40)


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
