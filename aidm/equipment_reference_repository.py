"""DES-001.6.4 approved, roster-bounded equipment and combat parameter loader.

No connection, mutable catalogue or prototype data is retained in the snapshot.
Narrative Weapons are never consumed as mechanical data.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping
import re

from aidm.catalogue import (
    CatalogueError, RowReader, EQUIPMENT_SQL, EQUIPMENT_CLASS_SQL, COMBAT_PARAMETER_SQL,
    _EQUIPMENT_COLS, _EQUIPMENT_CLASS_COLS, _COMBAT_PARAMETER_COLS,
    _date, _id, _check_reviewed_read,
)
from aidm.rule_profiles import RuleProfileSnapshot

_RULESET = "MentzerBECMI"
_CLASSES = frozenset(("cleric", "dwarf", "elf", "fighter", "halfling", "magic-user", "thief"))
_DICE = re.compile(r"1d([1-9][0-9]{0,3})\Z")


def die_sides(value):
    match = _DICE.fullmatch(value) if type(value) is str else None
    if match is None or not 2 <= int(match[1]) <= 1000:
        raise CatalogueError("Unsupported single-die damage expression")
    return int(match[1])


def _bit(value):
    if type(value) not in (int, bool) or value not in (0, 1):
        raise CatalogueError("Invalid mechanical flag")
    return bool(value)


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise CatalogueError("Invalid mechanical quantity")
    return value


def _source(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 300:
        raise CatalogueError("Missing equipment provenance")
    return value


def _exact(row, columns):
    if not isinstance(row, Mapping) or set(row) != set(columns):
        raise CatalogueError("Incompatible equipment row schema")


def _approved(row, columns, version):
    _exact(row, columns)
    if (_date(row["RecordDate"]) != version or row["RulesetCode"] != _RULESET
            or not _bit(row["Active"]) or row["SourceStatus"] != "Approved"):
        raise CatalogueError("Wrong equipment version or approval")
    _source(row["SourceReference"])


@dataclass(frozen=True, slots=True)
class EquipmentDefinition:
    code: str
    alias: str
    category: str
    attack_damage: str | None
    melee: bool
    missile: bool
    missile_type: str | None
    hands: int | None
    shield_compatible: bool | None
    ammo_code: str | None
    ranges: tuple[int, int, int] | None
    base_ac: int | None
    shield_adjustment: int | None
    magic_adjustment: int | None
    required_decision: tuple[str, str] | None
    classes: tuple[str, ...]
    source: str
    record_date: str

    def __post_init__(self):
        _id(self.code, "EquipmentCode")
        _id(self.alias, "RuntimeAlias")
        _source(self.source)
        if _date(self.record_date) != self.record_date or self.category not in ("WEAPON", "ARMOUR", "SHIELD"):
            raise CatalogueError("Invalid equipment identity")
        if type(self.melee) is not bool or type(self.missile) is not bool:
            raise CatalogueError("Invalid equipment modes")
        if self.hands is not None:
            _integer(self.hands, 1, 2)
        if self.shield_compatible is not None and type(self.shield_compatible) is not bool:
            raise CatalogueError("Invalid shield compatibility")
        if (type(self.classes) is not tuple or len(set(self.classes)) != len(self.classes)
                or any(c not in _CLASSES for c in self.classes)):
            raise CatalogueError("Invalid equipment class grants")
        if self.missile:
            if (self.missile_type not in ("PROJECTILE", "THROWN")
                    or type(self.ranges) is not tuple or len(self.ranges) != 3
                    or any(type(x) is not int or not 0 < x <= 32767 for x in self.ranges)
                    or not self.ranges[0] < self.ranges[1] < self.ranges[2]):
                raise CatalogueError("Invalid missile range or type")
            _id(self.ammo_code, "AmmoCode")
        elif any(x is not None for x in (self.missile_type, self.ranges, self.ammo_code)):
            raise CatalogueError("Unexpected missile properties")
        if self.category == "WEAPON":
            if not (self.melee or self.missile) or any(x is not None for x in (self.base_ac, self.shield_adjustment, self.magic_adjustment)):
                raise CatalogueError("Invalid weapon definition")
            if self.required_decision is None:
                die_sides(self.attack_damage)
                if not self.classes or self.hands is None or self.shield_compatible is None:
                    raise CatalogueError("Missing bounded weapon permission/handedness")
            elif (self.attack_damage is not None or self.classes
                    or type(self.required_decision) is not tuple or len(self.required_decision) != 2):
                raise CatalogueError("Overlay weapon must not invent base damage or class grants")
        else:
            if (self.attack_damage is not None or self.melee or self.missile
                    or self.required_decision is not None or self.classes or self.hands is not None
                    or self.shield_compatible is not None):
                raise CatalogueError("Unexpected attack properties on nonweapon")
            if self.category == "ARMOUR":
                _integer(self.base_ac, -6, 9)
                if self.shield_adjustment is not None or self.magic_adjustment is not None:
                    raise CatalogueError("Unexpected armour modifiers")
            else:
                if self.base_ac is not None:
                    raise CatalogueError("Shield is not base armour")
                _integer(self.shield_adjustment, -9, 0)
                _integer(self.magic_adjustment, -9, 0)


@dataclass(frozen=True, slots=True)
class CombatParameters:
    record_date: str
    standard_damage: str
    range_hits: tuple[int, int, int]
    cover_min: int
    cover_max: int
    thrown_minimum_ft: int
    source: str

    def __post_init__(self):
        if _date(self.record_date) != self.record_date:
            raise CatalogueError("Invalid combat parameter version")
        die_sides(self.standard_damage)
        if type(self.range_hits) is not tuple or len(self.range_hits) != 3:
            raise CatalogueError("Incomplete range modifiers")
        for value in (*self.range_hits, self.cover_min, self.cover_max):
            _integer(value, -20, 20)
        if not self.cover_min <= self.cover_max <= 0:
            raise CatalogueError("Invalid cover bounds")
        _integer(self.thrown_minimum_ft, 1, 32767)
        _source(self.source)


@dataclass(frozen=True, slots=True)
class EquipmentSnapshot:
    record_date: str
    definitions: Mapping[str, EquipmentDefinition]
    parameters: CombatParameters

    def __post_init__(self):
        rows = dict(self.definitions)
        if (not isinstance(self.parameters, CombatParameters)
                or self.parameters.record_date != self.record_date
                or not rows or any(not isinstance(d, EquipmentDefinition) or alias != d.alias
                         or d.record_date != self.record_date for alias, d in rows.items())
                or len({d.code for d in rows.values()}) != len(rows)):
            raise CatalogueError("Invalid equipment snapshot")
        object.__setattr__(self, "definitions", MappingProxyType(rows))

    def definition(self, alias):
        try:
            return self.definitions[alias]
        except (KeyError, TypeError):
            raise CatalogueError("Required equipment not loaded") from None


def load_equipment_snapshot(query: RowReader, *, record_date: str,
                            aliases: tuple[str, ...]) -> EquipmentSnapshot:
    if (not callable(query) or type(record_date) is not str or _date(record_date) != record_date
            or type(aliases) is not tuple or not 1 <= len(aliases) <= 100
            or any(type(a) is not str for a in aliases) or len(set(aliases)) != len(aliases)):
        raise CatalogueError("Invalid bounded equipment request")
    rows = {}
    for alias in aliases:
        params = (_RULESET, record_date, alias)
        _check_reviewed_read(EQUIPMENT_SQL, params)
        result = query(EQUIPMENT_SQL, params)
        if not isinstance(result, list) or len(result) != 1:
            raise CatalogueError("Exact equipment definition absent or ambiguous")
        row = result[0]
        _approved(row, _EQUIPMENT_COLS, record_date)
        if row["RuntimeAlias"] != alias:
            raise CatalogueError("Equipment alias mismatch")
        code = _id(row["EquipmentCode"], "EquipmentCode")
        params = (_RULESET, record_date, code)
        _check_reviewed_read(EQUIPMENT_CLASS_SQL, params)
        grants = query(EQUIPMENT_CLASS_SQL, params)
        if not isinstance(grants, list) or len(grants) > len(_CLASSES):
            raise CatalogueError("Invalid equipment class grants")
        classes = []
        for g in grants:
            _exact(g, _EQUIPMENT_CLASS_COLS)
            if (_date(g["RecordDate"]), g["RulesetCode"], g["EquipmentCode"]) != (record_date, _RULESET, code):
                raise CatalogueError("Equipment grant version mismatch")
            classes.append(g["ClassCode"])
        revision = row["RequiredDecisionRevision"]
        decision = row["RequiredDecisionId"]
        if (revision is None) != (decision is None):
            raise CatalogueError("Incomplete equipment overlay reference")
        ranges = tuple(row[k] for k in ("ShortRangeFeet", "MediumRangeFeet", "LongRangeFeet"))
        rows[alias] = EquipmentDefinition(
            code, alias, row["Category"], row["AttackDamage"], _bit(row["MeleeAllowed"]),
            _bit(row["MissileAllowed"]), row["MissileType"], row["HandsRequired"],
            None if row["ShieldCompatible"] is None else _bit(row["ShieldCompatible"]),
            row["AmmoCode"], None if all(x is None for x in ranges) else ranges,
            row["BaseAC"], row["ShieldAdjustment"], row["MagicAdjustment"],
            None if decision is None else (decision, revision), tuple(classes),
            row["SourceReference"], record_date,
        )
    params = (_RULESET, record_date)
    _check_reviewed_read(COMBAT_PARAMETER_SQL, params)
    raw = query(COMBAT_PARAMETER_SQL, params)
    if not isinstance(raw, list) or len(raw) != 1:
        raise CatalogueError("Exact combat parameters unavailable")
    p = raw[0]
    _approved(p, _COMBAT_PARAMETER_COLS, record_date)
    return EquipmentSnapshot(record_date, rows, CombatParameters(
        record_date, p["StandardDamage"], (p["ShortRangeHit"], p["MediumRangeHit"], p["LongRangeHit"]),
        p["CoverMin"], p["CoverMax"], p["ThrownMinimumFeet"], p["SourceReference"],
    ))
