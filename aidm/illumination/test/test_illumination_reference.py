"""AIDM-DES-018.2.3 — lighting reference data: SQL-owned values, provenance, fail-closed reads, migration safety.

Purpose: Prove that torch, lantern and Light-spell radii and durations come from reviewed reference rows (never from
         Python defaults), that the production read path and the migration describe identical data, that provenance
         keeps source facts apart from house assumptions, that malformed or unapproved rows fail closed, and that the
         prepared migration cannot run against an unapproved target.
Usage:   python -m pytest aidm/illumination/test/test_illumination_reference.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
"""
from __future__ import annotations

import ast
from dataclasses import replace
from pathlib import Path
import re

import pytest

from aidm import catalogue
from aidm.catalogue import CatalogueError
from aidm.illumination import geometry, ledger, reference as ref, runtime
from aidm.illumination.reference import (
    LightingReference, LightingReferenceError, migration_seed_reference, migration_seed_rows, read_lighting_reference,
)

ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "Database" / "tables" / "migrations" / "LightingReference_20261222_v1_0_0.sql"
PREFLIGHT = ROOT / "Database" / "tables" / "queries" / "Inspect_Lighting_Preflight.sql"
TURN = 600          # GameClock mentzer-basic-1983-v1 exploration turn, seconds (test oracle only)


def fake_reader(gear=None, sources=None, vision=None, parameters=None):
    g, s, v, p = migration_seed_rows()
    table = {catalogue.LIGHT_GEAR_SQL: g if gear is None else gear, catalogue.LIGHT_SOURCE_SQL: s if sources is None else sources,
             catalogue.LIGHT_VISION_SQL: v if vision is None else vision, catalogue.LIGHT_PARAMETER_SQL: p if parameters is None else parameters}
    calls = []

    def reader(sql, params):
        calls.append((sql, params))
        return [dict(row) if isinstance(row, dict) else row for row in table[sql]]
    reader.calls = calls
    return reader


# ── The approved numbers ─────────────────────────────────────────────────────

def test_the_owner_approved_radii_durations_and_range_are_in_the_reference():
    reference = migration_seed_reference()
    torch, lantern, spell = (reference.light(c) for c in ("TORCH", "LANTERN", "LIGHT_SPELL_CLERIC"))
    assert (torch.radius_ft, torch.burn_turns, torch.burn_seconds) == (30, 6, 3600)
    assert (lantern.radius_ft, lantern.burn_turns, lantern.burn_seconds) == (30, 24, 14400)
    assert (spell.radius_ft, spell.burn_turns, spell.burn_seconds, spell.casting_range_ft) == (15, 12, 7200, 120)
    assert spell.radius_ft * 2 == 30, "the Light spell's 30 ft is a DIAMETER"
    assert torch.emission == lantern.emission == "PHYSICAL" and spell.emission == "MAGICAL" and spell.magical
    assert lantern.fuel_equipment_code == "OIL_FLASK" and lantern.refuelable and not torch.refuelable
    assert spell.attachable_to_object and not spell.extinguishable and torch.extinguishable
    assert torch.spent_is_permanent and not lantern.spent_is_permanent
    assert torch.relight_after_extinguish and lantern.relight_after_extinguish


def test_burn_seconds_agree_with_the_game_clocks_own_turn_length_and_no_hidden_turn_is_assumed():
    reference = migration_seed_reference()
    reference.check_clock(TURN)
    for row in reference.light_profiles:
        assert row.burn_seconds == row.burn_turns * TURN
    for bad in (300, 599, 601, 3600):
        with pytest.raises(LightingReferenceError):
            reference.check_clock(bad)
    for bad in (0, -600, 600.0, "600", True, None):
        with pytest.raises(LightingReferenceError):
            reference.check_clock(bad)


def test_the_game_clock_profile_really_uses_that_turn_length():
    from aidm.timekeeping import clock
    source = Path(clock.__file__).read_text(encoding="utf-8")
    assert re.search(r"\b600\b", source), "the GameClock exploration turn is 600 seconds"


def test_hands_come_from_the_gear_rows_and_magic_needs_none():
    reference = migration_seed_reference()
    assert (reference.hands_required("TORCH"), reference.hands_required("LANTERN"), reference.hands_required("LIGHT_SPELL_CLERIC")) == (1, 1, 0)
    assert reference.parameter("HANDS_AVAILABLE") == 2 and reference.parameter("INTERACTION_REACH_FEET") == 5


def test_an_unknown_code_is_an_error_never_a_default():
    reference = migration_seed_reference()
    for call in (lambda: reference.light("CANDLE"), lambda: reference.vision("OGRE"), lambda: reference.gear_item("CANDLE"),
                 lambda: reference.parameter("NIGHT_BONUS"), lambda: reference.hands_required("CANDLE")):
        with pytest.raises(LightingReferenceError):
            call()


# ── Provenance keeps source facts and house assumptions apart ────────────────

def test_physical_numbers_are_source_backed_and_vision_and_reach_are_flagged_house_assumptions():
    reference = migration_seed_reference()
    assert {r.basis_status for r in reference.light_profiles} == {"SOURCE"}
    assert {r.behaviour_status for r in reference.light_profiles} == {"OWNER_APPROVED_ASSUMPTION"}
    assert {r.basis_status for r in reference.vision_profiles} == {"HOUSE_ASSUMPTION"}
    assert {r.basis_status for r in reference.parameters} == {"HOUSE_ASSUMPTION"}
    for row in (*reference.gear, *reference.light_profiles, *reference.vision_profiles, *reference.parameters):
        text = " ".join(str(v) for v in vars_of(row))
        assert "pending" in text.lower() or "house" in text.lower() or "handoff" in text.lower() or "excerpt" in text.lower()


def vars_of(row):
    return [getattr(row, name) for name in row.__dataclass_fields__ if isinstance(getattr(row, name), str)]


def test_cost_and_encumbrance_are_never_invented_while_the_source_is_pending():
    reference = migration_seed_reference()
    assert all(item.cost_copper_pieces is None and item.encumbrance_coins is None for item in reference.gear)
    assert all("pending" in item.source_reference or "not in excerpt" in item.source_reference for item in reference.gear)


def test_vision_rows_follow_the_owner_assumptions_and_unknown_stays_unknown():
    rows = {r.profile_code: r for r in migration_seed_reference().vision_profiles}
    assert (rows["HUMAN"].infravision_ft, rows["HALFLING"].infravision_ft) == (0, 0)
    assert (rows["DWARF"].infravision_ft, rows["ELF"].infravision_ft, rows["GOBLIN"].infravision_ft) == (60, 60, 60)
    assert rows["NONHUMAN_MONSTER"].infravision_ft == 60 and rows["NONHUMAN_MONSTER"].heat_signature == "UNKNOWN"
    assert rows["DWARF"].heat_signature == "WARM"


def test_a_parsed_seed_is_labelled_test_only_and_never_passes_for_database_state():
    reference = migration_seed_reference()
    assert reference.origin == "MIGRATION_SEED_TEST_ONLY"
    assert reference.identity == "lighting-reference:2026-12-22:MIGRATION_SEED_TEST_ONLY"
    assert read_lighting_reference(fake_reader()).origin == "SQL_READBACK"


# ── The production read path and the migration describe the same data ────────

def test_the_reviewed_selects_read_back_exactly_what_the_migration_seeds():
    reader = fake_reader()
    from_sql = read_lighting_reference(reader)
    seed = migration_seed_reference()
    for name in ("gear", "light_profiles", "vision_profiles", "parameters"):
        assert getattr(from_sql, name) == getattr(seed, name), name
    assert [c[0] for c in reader.calls] == [catalogue.LIGHT_GEAR_SQL, catalogue.LIGHT_SOURCE_SQL, catalogue.LIGHT_VISION_SQL,
                                           catalogue.LIGHT_PARAMETER_SQL]
    assert all(c[1] == ("MentzerBECMI", "2026-12-22") for c in reader.calls), "parameterised, never string-built"


def test_the_reviewed_selects_are_read_only_fixed_text():
    for sql in (catalogue.LIGHT_GEAR_SQL, catalogue.LIGHT_SOURCE_SQL, catalogue.LIGHT_VISION_SQL, catalogue.LIGHT_PARAMETER_SQL):
        assert sql.lstrip().upper().startswith("SELECT") and sql.count("?") == 2
        assert not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|EXEC|MERGE|TRUNCATE|CREATE)\b", sql, re.IGNORECASE)
        assert ";" not in sql.rstrip().rstrip(";")


# ── Fail closed ──────────────────────────────────────────────────────────────

def mutate(rows, index, **changes):
    out = [dict(r) for r in rows]
    out[index].update(changes)
    return out


@pytest.mark.parametrize("which,index,change", [
    ("gear", 0, {"RecordDate": "2026-12-21"}), ("gear", 0, {"Active": 0}), ("gear", 0, {"SourceStatus": "Proposed"}),
    ("gear", 0, {"RulesetCode": "OtherRules"}), ("gear", 0, {"Category": "WEAPON"}), ("gear", 0, {"HandsRequired": None}),
    ("gear", 0, {"HandsRequired": 3}), ("gear", 0, {"CostCopperPieces": -1}),
    ("sources", 0, {"RadiusFeet": 0}), ("sources", 0, {"RadiusFeet": "30"}), ("sources", 0, {"RadiusFeet": 301}),
    ("sources", 0, {"BurnSeconds": -3600}), ("sources", 0, {"Emission": "FIRE"}), ("sources", 0, {"Emission": "MAGICAL"}),
    ("sources", 0, {"EquipmentCode": "OIL_FLASK"}), ("sources", 0, {"EquipmentCode": None}),
    ("sources", 0, {"Extinguishable": 2}), ("sources", 0, {"BasisStatus": "GUESS"}), ("sources", 0, {"SourceReference": ""}),
    ("sources", 1, {"FuelEquipmentCode": "TORCH"}), ("sources", 1, {"FuelEquipmentCode": None}),
    ("sources", 2, {"CastingRangeFeet": None}), ("sources", 2, {"SpellCode": None}), ("sources", 2, {"EquipmentCode": "TORCH"}),
    ("vision", 0, {"InfravisionKnown": 0, "InfravisionFeet": 5}), ("vision", 2, {"InfravisionKnown": 0}), ("vision", 2, {"HeatSignature": "HOT"}),
    ("vision", 2, {"InfravisionFeet": -5}), ("vision", 2, {"BasisStatus": "TRUST_ME"}),
    ("parameters", 0, {"IntegerValue": -1}), ("parameters", 0, {"ParameterCode": ""}),
])
def test_a_malformed_or_unapproved_row_is_refused_and_nothing_is_guessed(which, index, change):
    g, s, v, p = migration_seed_rows()
    rows = {"gear": g, "sources": s, "vision": v, "parameters": p}
    rows[which] = mutate(rows[which], index, **change)
    with pytest.raises(CatalogueError):
        read_lighting_reference(fake_reader(**rows))


@pytest.mark.parametrize("which", ["gear", "sources", "vision", "parameters"])
def test_an_empty_result_a_missing_column_or_an_extra_column_is_a_schema_failure(which):
    g, s, v, p = migration_seed_rows()
    rows = {"gear": g, "sources": s, "vision": v, "parameters": p}
    for broken in ([], [{k: x for k, x in rows[which][0].items() if k != "RecordDate"}, *rows[which][1:]],
                   [{**rows[which][0], "Surprise": 1}, *rows[which][1:]], ["not a row"], [None]):
        with pytest.raises(CatalogueError):
            read_lighting_reference(fake_reader(**{which: broken}))


def test_duplicate_rows_and_broken_cross_references_are_refused():
    g, s, v, p = migration_seed_rows()
    with pytest.raises(CatalogueError):
        read_lighting_reference(fake_reader(gear=g + [dict(g[0])]))
    with pytest.raises(CatalogueError):
        read_lighting_reference(fake_reader(gear=[r for r in g if r["EquipmentCode"] != "OIL_FLASK"]))   # lantern fuel missing
    with pytest.raises(CatalogueError):
        read_lighting_reference(fake_reader(gear=[r for r in g if r["EquipmentCode"] != "TORCH"]))
    with pytest.raises(CatalogueError):
        read_lighting_reference(fake_reader(vision=v + [dict(v[0])]))


def test_a_wrong_record_date_request_is_refused_before_any_query():
    reader = fake_reader()
    for bad in ("2026-13-01", "22 Dec 2026", "", None):
        with pytest.raises(Exception):
            read_lighting_reference(reader, record_date=bad)
    assert reader.calls == []


def test_reference_objects_are_immutable_and_cross_checked():
    reference = migration_seed_reference()
    with pytest.raises(Exception):
        reference.light_profiles[0].radius_ft = 99
    with pytest.raises(Exception):
        replace(reference, origin="HEARSAY")
    with pytest.raises(Exception):
        replace(reference, light_profiles=reference.light_profiles + (reference.light_profiles[0],))
    with pytest.raises(Exception):
        replace(reference, light_profiles=list(reference.light_profiles))


def test_the_seed_parser_refuses_a_damaged_migration_file(tmp_path):
    good = MIGRATION.read_text(encoding="utf-8")
    cases = {"missing.sql": None, "no_seed.sql": "SELECT 1;", "short_row.sql": good.replace("(N'TORCH',N'torch'", "(N'TORCH'", 1)}
    for name, text in cases.items():
        path = tmp_path / name
        if text is not None:
            path.write_text(text, encoding="utf-8")
        with pytest.raises(LightingReferenceError):
            migration_seed_reference(path)


# ── Python holds no values of its own ────────────────────────────────────────

FORBIDDEN = {3600, 14400, 7200, 600, 30, 15, 120, 24, 12}


@pytest.mark.parametrize("module", [ledger, geometry, runtime])
def test_no_radius_duration_or_range_is_hardcoded_in_the_rules_modules(module):
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    found = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
             and not isinstance(n.value, bool)}
    assert not (found & FORBIDDEN), found & FORBIDDEN


def test_the_catalogue_allowlist_knows_exactly_these_reads():
    shapes = catalogue._reviewed_read_contracts()
    for sql in (catalogue.LIGHT_GEAR_SQL, catalogue.LIGHT_SOURCE_SQL, catalogue.LIGHT_VISION_SQL, catalogue.LIGHT_PARAMETER_SQL):
        assert sql in shapes


# ── The migration: prepared, gated, transactional, never run here ────────────

def migration_text():
    return MIGRATION.read_text(encoding="utf-8")


def test_the_migration_only_runs_against_an_approved_database_and_says_it_was_not_applied():
    text = migration_text()
    assert "NOT applied" in text.splitlines()[1] or "NOT applied" in text[:300]
    gate = text.index("THROW 58300")
    assert "DB_NAME() NOT IN(N'DnD',N'DnD_01823_Test')" in text[:gate]
    assert "DB_NAME()<>N'$(ApprovedTarget)'" in text[:gate]
    assert gate < text.index("BEGIN TRAN"), "the target check comes before any change"
    assert "$(ApprovedTarget)" in text and not re.search(r"^\s*USE\s", text, re.IGNORECASE | re.MULTILINE)


def test_the_migration_is_one_locked_transaction_that_rolls_back_and_rethrows():
    text = migration_text()
    assert "SET XACT_ABORT ON" in text
    assert text.count("BEGIN TRAN") == 1 and text.count("COMMIT") == 1
    assert "sp_getapplock" in text and "@LockOwner='Transaction'" in text
    tail = text[text.index("BEGIN CATCH"):]
    assert "ROLLBACK" in tail and "THROW;" in tail
    assert text.index("COMMIT") < text.index("BEGIN CATCH")


def test_the_migration_verifies_every_seed_and_destroys_no_data():
    text = migration_text()
    for code in range(58300, 58314):
        assert f"THROW {code}" in text, code
    assert not re.search(r"\b(DROP\s+TABLE|TRUNCATE|DELETE\s+FROM|UPDATE\s+Rules\.)", text, re.IGNORECASE)
    assert all(n in text for n in ("Rules.LightSourceDefinition", "Rules.LightVisionProfile", "Rules.LightingRuleParameter"))
    assert not re.search(r"(password|pwd|secret|token|api[_-]?key)\s*=", text, re.IGNORECASE)


def test_the_migration_seeds_match_the_reference_values_the_rules_use():
    text = migration_text()
    assert "(N'TORCH',N'TORCH',N'PHYSICAL',30,6,3600" in text
    assert "(N'LANTERN',N'LANTERN',N'PHYSICAL',30,24,14400" in text
    assert "(N'LIGHT_SPELL_CLERIC',N'LIGHT_SPELL',N'MAGICAL',15,12,7200" in text


def code_only(sql):
    """The statements without comments or string literals (so a permission name like 'CREATE TABLE' is not DDL)."""
    no_comments = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"N?'(?:''|[^'])*'", "''", no_comments)


def test_the_preflight_is_read_only():
    text = PREFLIGHT.read_text(encoding="utf-8")
    assert "58390" in text and "DB_NAME()" in text
    code = code_only(text)
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|MERGE|EXEC|EXECUTE|GRANT|REVOKE)\b", code, re.IGNORECASE)
    assert re.findall(r"\bSELECT\b", code), "it only reads"
