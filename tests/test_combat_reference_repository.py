"""Isolated deterministic reference loader tests. No PEQUOD connection."""
from dataclasses import FrozenInstanceError
import pytest
from aidm.catalogue import CatalogueError, ABILITY_MODIFIER_SQL, CHARACTER_HIT_SQL
from aidm.combat_reference_repository import (
    ClassLevelKey, load_ability_hit_snapshot, AbilityHitSnapshot,
)
VERSION = "2026-12-12"
CLASS = ClassLevelKey("2026-10-18", "Fighter", 1)
OPS = ("MELEE_TO_HIT", "MELEE_DAMAGE", "MISSILE_TO_HIT", "ARMOR_CLASS")
# Explicit synthetic fixtures, not a runtime fallback.
AMOUNTS = (-3, -2, -2, -1, -1, -1, 0, 0, 0, 0, 1, 1, 1, 2, 2, 3)


def fake_rows(sql, params):
    common = dict(RecordDate=VERSION, RulesetCode="MentzerBECMI",
                  Active=1, SourceStatus="Approved", SourceReference="TEST_ONLY")
    if sql == ABILITY_MODIFIER_SQL:
        assert params[:2] == ("MentzerBECMI", VERSION)
        op = params[2]
        return [dict(common, Operation=op, AbilityCode="STR" if op.startswith("MELEE") else "DEX",
                     Score=s, Amount=a) for s, a in zip(range(3, 19), AMOUNTS, strict=True)]
    assert sql == CHARACTER_HIT_SQL
    assert params == ("MentzerBECMI", VERSION, CLASS.record_date, CLASS.character_class, CLASS.level)
    return [dict(common, ClassLevelRecordDate=CLASS.record_date, Class=CLASS.character_class,
                 Level=CLASS.level, DefenderAC=ac, RequiredRoll=roll)
            for ac, roll in zip(range(9, -2, -1), range(10, 21), strict=True)]


def load(reader=fake_rows, **kwargs):
    return load_ability_hit_snapshot(reader, record_date=VERSION,
                                     operations=kwargs.get("operations", OPS),
                                     class_levels=kwargs.get("class_levels", (CLASS,)))


def test_pm51_and_dex_lookup_and_no_runtime_reads():
    calls = []
    def reader(sql, params):
        calls.append((sql, params))
        return fake_rows(sql, params)
    s = load(reader)
    assert len(calls) == 5
    assert [s.character_hit(CLASS, ac).amount for ac in (9, 6, 3, 0, -1)] == [10, 13, 16, 19, 20]
    assert [s.derived_ac(2, dex) for dex in (3, 10, 16, 18)] == [5, 2, 0, -1]
    assert s.ability("MELEE_TO_HIT", 18).amount == 3
    assert s.ability("MELEE_DAMAGE", 3).amount == -3
    assert s.ability("MISSILE_TO_HIT", 16).amount == 2
    assert len(calls) == 5
    with pytest.raises(TypeError):
        s.abilities[("ARMOR_CLASS", 18)] = None
    with pytest.raises(FrozenInstanceError):
        s.record_date = "2026-12-13"


@pytest.mark.parametrize("sql", (ABILITY_MODIFIER_SQL, CHARACTER_HIT_SQL))
@pytest.mark.parametrize("defect", ("missing", "duplicate", "inactive", "wrong_version", "unapproved", "bad_source", "bad_value", "wrong_identity", "extra_column"))
def test_bad_rows_fail_closed(sql, defect):
    def reader(q, params):
        rows = fake_rows(q, params)
        if q != sql:
            return rows
        if defect == "missing":
            return rows[:-1]
        if defect == "duplicate":
            rows[-1] = rows[0].copy()
        elif defect == "inactive":
            rows[0]["Active"] = 0
        elif defect == "wrong_version":
            rows[0]["RecordDate"] = "2026-12-13"
        elif defect == "unapproved":
            rows[0]["SourceStatus"] = "Draft"
        elif defect == "bad_source":
            rows[0]["SourceReference"] = ""
        elif defect == "bad_value":
            rows[0]["Amount" if q == ABILITY_MODIFIER_SQL else "RequiredRoll"] = 99
        elif defect == "wrong_identity":
            rows[0]["Operation" if q == ABILITY_MODIFIER_SQL else "Class"] = "WRONG"
        elif defect == "extra_column":
            rows[0]["Unreviewed"] = 1
        return rows
    with pytest.raises(CatalogueError):
        load(reader)


def test_roster_bounded_reads_and_missing_values():
    s = load(operations=("ARMOR_CLASS",), class_levels=())
    assert len(s.abilities) == 16 and not s.character_hits
    for op, score in (("MELEE_TO_HIT", 18), ("ARMOR_CLASS", 2), ("ARMOR_CLASS", True)):
        with pytest.raises(CatalogueError):
            s.ability(op, score)
    with pytest.raises(CatalogueError):
        s.character_hit(CLASS, 9)
    s = load()
    for ac in (-2, 10, True):
        with pytest.raises(CatalogueError):
            s.character_hit(CLASS, ac)
    with pytest.raises(CatalogueError):
        s.derived_ac("2", 12)


def test_data_change_without_python_edit():
    def reader(q, params):
        rows = fake_rows(q, params)
        if q == ABILITY_MODIFIER_SQL and params[2] == "ARMOR_CLASS":
            rows[-1]["Amount"] = 2
        return rows
    assert load().derived_ac(2, 18) == -1
    assert load(reader).derived_ac(2, 18) == 0


@pytest.mark.parametrize("ops,classes", [
    ((), ()), (("NOPE",), (CLASS,)), (("ARMOR_CLASS", "ARMOR_CLASS"), (CLASS,)),
    (OPS, (CLASS, CLASS)), (OPS, ("fighter",)),
])
def test_invalid_requests(ops, classes):
    with pytest.raises(CatalogueError):
        load(operations=ops, class_levels=classes)


def test_direct_snapshot_requires_complete_lookup():
    s = load()
    a = dict(s.abilities)
    del a[("ARMOR_CLASS", 3)]
    with pytest.raises(CatalogueError):
        AbilityHitSnapshot(VERSION, a, s.character_hits)
    h = dict(s.character_hits)
    del h[(CLASS, 9)]
    with pytest.raises(CatalogueError):
        AbilityHitSnapshot(VERSION, s.abilities, h)
