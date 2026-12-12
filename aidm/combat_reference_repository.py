"""Version-pinned mechanical reference loader; no connection retained in snapshot.

DES-001.6.4 foundation only. No production combat call sites switched yet.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from aidm.catalogue import (
    CatalogueError, RowReader, ABILITY_MODIFIER_SQL, CHARACTER_HIT_SQL,
    _ABILITY_MODIFIER_COLS, _CHARACTER_HIT_COLS, _date, _check_reviewed_read,
)

_OPERATIONS = MappingProxyType({
    "MELEE_TO_HIT": "STR", "MELEE_DAMAGE": "STR",
    "MISSILE_TO_HIT": "DEX", "ARMOR_CLASS": "DEX",
})
_RULESET = "MentzerBECMI"


@dataclass(frozen=True, slots=True)
class ReferenceValue:
    amount: int
    source_reference: str
    record_date: str


@dataclass(frozen=True, slots=True)
class ClassLevelKey:
    record_date: str
    character_class: str
    level: int

    def __post_init__(self):
        if type(self.record_date) is not str or _date(self.record_date) != self.record_date:
            raise CatalogueError("Invalid class source version")
        # Reuse exact approved query parameter validation, including supported classes.
        _check_reviewed_read(CHARACTER_HIT_SQL, (
            _RULESET, self.record_date, self.record_date, self.character_class, self.level,
        ))


@dataclass(frozen=True, slots=True)
class AbilityHitSnapshot:
    record_date: str
    abilities: Mapping[tuple[str, int], ReferenceValue]
    character_hits: Mapping[tuple[ClassLevelKey, int], ReferenceValue]

    def __post_init__(self):
        if type(self.record_date) is not str or _date(self.record_date) != self.record_date:
            raise CatalogueError("Invalid mechanical reference version")
        a, h = dict(self.abilities), dict(self.character_hits)
        for (op, score), val in a.items():
            if (op not in _OPERATIONS or type(score) is not int or not 3 <= score <= 18
                    or not _valid_value(val, self.record_date, -3, 3)):
                raise CatalogueError("Malformed ability snapshot")
        for (key, ac), val in h.items():
            if (not isinstance(key, ClassLevelKey) or type(ac) is not int or not -1 <= ac <= 9
                    or not _valid_value(val, self.record_date, 2, 20)):
                raise CatalogueError("Malformed character hit snapshot")
        if any({score for o, score in a if o == op} != set(range(3, 19))
               for op in {o for o, _ in a}):
            raise CatalogueError("Incomplete ability operation")
        if any({ac for k, ac in h if k == key} != set(range(-1, 10))
               for key in {k for k, _ in h}):
            raise CatalogueError("Incomplete character hit chart")
        object.__setattr__(self, "abilities", MappingProxyType(a))
        object.__setattr__(self, "character_hits", MappingProxyType(h))

    def ability(self, operation: str, score: int) -> ReferenceValue:
        if type(score) is not int:
            raise CatalogueError("Invalid ability score")
        try:
            return self.abilities[(operation, score)]
        except (KeyError, TypeError):
            raise CatalogueError("Ability operation or score not loaded") from None

    def character_hit(self, key: ClassLevelKey, defender_ac: int) -> ReferenceValue:
        if type(defender_ac) is not int:
            raise CatalogueError("Invalid defender AC")
        try:
            return self.character_hits[(key, defender_ac)]
        except (KeyError, TypeError):
            raise CatalogueError("Character hit threshold not loaded") from None

    def derived_ac(self, base_ac: int, dexterity: int) -> int:
        """Apply to a derived equipment AC only, never an already-final AC."""
        if type(base_ac) is not int:
            raise CatalogueError("Invalid equipment AC")
        return base_ac - self.ability("ARMOR_CLASS", dexterity).amount


def _valid_value(value, version, low, high):
    return (isinstance(value, ReferenceValue) and type(value.amount) is int
            and low <= value.amount <= high and value.record_date == version
            and isinstance(value.source_reference, str)
            and bool(value.source_reference.strip()) and len(value.source_reference) <= 300)


def _common(row, columns, version, value_column, low, high):
    if not isinstance(row, Mapping) or set(row) != set(columns):
        raise CatalogueError("Incompatible mechanical reference row")
    if (_date(row["RecordDate"]) != version or row["RulesetCode"] != _RULESET
            or type(row["Active"]) not in (int, bool) or row["Active"] != 1
            or row["SourceStatus"] != "Approved"):
        raise CatalogueError("Wrong mechanical reference version or approval")
    result = ReferenceValue(row[value_column], row["SourceReference"], version)
    if not _valid_value(result, version, low, high):
        raise CatalogueError("Invalid mechanical reference value")
    return result


def load_ability_hit_snapshot(query: RowReader, *, record_date: str,
                              operations: tuple[str, ...],
                              class_levels: tuple[ClassLevelKey, ...]) -> AbilityHitSnapshot:
    """Bootstrap only; read exact required operations and roster class/levels.

    No fallback, no unbounded catalogue read, no SQL in the returned object.
    """
    if (not callable(query) or type(record_date) is not str
            or _date(record_date) != record_date
            or type(operations) is not tuple or type(class_levels) is not tuple
            or any(type(o) is not str or o not in _OPERATIONS for o in operations)
            or any(not isinstance(k, ClassLevelKey) for k in class_levels)
            or len(set(operations)) != len(operations)
            or len(set(class_levels)) != len(class_levels)
            or len(class_levels) > 21 or not (operations or class_levels)):
        raise CatalogueError("Invalid mechanical reference request")
    abilities, hits = {}, {}
    for op in operations:
        params = (_RULESET, record_date, op)
        _check_reviewed_read(ABILITY_MODIFIER_SQL, params)
        rows = query(ABILITY_MODIFIER_SQL, params)
        if not isinstance(rows, list) or len(rows) != 16:
            raise CatalogueError("Missing ability reference")
        for row in rows:
            value = _common(row, _ABILITY_MODIFIER_COLS, record_date, "Amount", -3, 3)
            score = row["Score"]
            if (row["Operation"] != op or row["AbilityCode"] != _OPERATIONS[op]
                    or type(score) is not int or not 3 <= score <= 18
                    or (op, score) in abilities):
                raise CatalogueError("Invalid or duplicate ability identity")
            abilities[(op, score)] = value
    for key in class_levels:
        params = (_RULESET, record_date, key.record_date, key.character_class, key.level)
        _check_reviewed_read(CHARACTER_HIT_SQL, params)
        rows = query(CHARACTER_HIT_SQL, params)
        if not isinstance(rows, list) or len(rows) != 11:
            raise CatalogueError("Missing character hit reference")
        for row in rows:
            value = _common(row, _CHARACTER_HIT_COLS, record_date, "RequiredRoll", 2, 20)
            ac = row["DefenderAC"]
            if ((_date(row["ClassLevelRecordDate"]), row["Class"], row["Level"]) !=
                    (key.record_date, key.character_class, key.level)
                    or type(row["Level"]) is not int or type(ac) is not int
                    or not -1 <= ac <= 9 or (key, ac) in hits):
                raise CatalogueError("Invalid or duplicate character hit identity")
            hits[(key, ac)] = value
    return AbilityHitSnapshot(record_date, abilities, hits)
