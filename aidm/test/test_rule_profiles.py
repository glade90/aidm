"""DES-003.1 offline contract tests; actual SQL requires isolated restore test."""
from dataclasses import FrozenInstanceError, replace
from datetime import datetime
import json
from pathlib import Path
import re

import pytest

from aidm.catalogue import (
    CatalogueError, RULE_PROFILE_SQL, RULE_SELECTION_SQL, SqlServerReader,
    _RULE_DECISION_COLS,
)
from aidm.rule_profiles import RuleProfileRepository

MIGRATION = Path(__file__).resolve().parents[2] / "Database/tables/migrations/RuleProfile_Decisions_v1_0_0.sql"


def seed_rows():
    # Verify the actual checked-in seed mapping, not an independent data catalogue.
    text = MIGRATION.read_text(encoding="utf-8")
    block = text.split("INSERT @Decision VALUES\n", 1)[1].split(";\n\nDECLARE @Profile", 1)[0]
    result = []
    for line in block.splitlines():
        values = [x.replace("''", "'") for x in re.findall(r"N'((?:''|[^'])*)'", line)]
        assert len(values) == len(_RULE_DECISION_COLS)
        row = dict(zip(("RulesetCode", "RuleId", "Revision", "RuleKind", "TargetCode",
                        "PropertyCode", "BaseValueJson", "SelectedValueJson",
                        "SourceReference", "ApprovalReference", "ApprovedOn", "RecordDate",
                        "LegacyRef", "ApprovalStatus"), values, strict=True))
        for key in ("ApprovedOn", "RecordDate"):
            row[key] = datetime.strptime(row[key], "%Y%m%d").date()
        result.append(row)
    assert len(result) == 7
    return result


class Reader:
    def __init__(self, code="AIDM_BASIC_APPROVED"):
        self.code = code
        self.rows = seed_rows()
        if code == "BASIC_SOURCE_ONLY":
            self.rows = [row for row in self.rows if row["RuleKind"] == "INTERPRETATION"]
        self.header = dict(
            RulesetCode="MentzerBECMI", ProfileCode=code, ProfileRevision="v1.0",
            BaseEditionCode="MENTZER_BASIC_1983", SourcePrecedenceCode="BASIC_DMRB_OVER_PM",
            DamageMode="VARIABLE_DAMAGE", SelectedCount=len(self.rows),
            ApprovalReference="Synthetic approved profile header; seed data exact", ApprovalStatus="APPROVED",
        )
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, params))
        if params != ("MentzerBECMI", self.code, "v1.0"):
            return []
        if sql == RULE_PROFILE_SQL:
            return [dict(self.header)]
        if sql == RULE_SELECTION_SQL:
            return [dict(row) for row in self.rows]
        raise AssertionError("Unexpected SQL")


def loaded(reader=None):
    reader = reader if reader is not None else Reader()
    return RuleProfileRepository(reader).load(reader.code, "v1.0")


def test_exact_seed_and_source_versus_house_rule():
    reader = Reader()
    profile = loaded(reader)
    assert len(profile.decisions) == 7
    assert len([d for d in profile.decisions if d.kind == "HOUSE_RULE"]) == 5
    assert len([d for d in profile.decisions if d.kind == "INTERPRETATION"]) == 2
    assert profile.resolve("SPELL_MU_L1_SLEEP", "AREA_SHAPE").value == {"shape": "CIRCLE", "radius_ft": 22.5}
    sleep = profile.require("HR-001", "v1.0")
    assert sleep.base_value == {"shape": "SQUARE", "width_ft": 40, "height_ft": 40}
    flail = profile.require("HR-002", "v1.1")
    assert flail.legacy_ref == "HR-WEAPON-FLAIL-001"
    assert flail.selected_value == {"allowed": True, "attack_damage": "1d8"}
    assert profile.resolve("NORMAL_MAN_RSW", "SAVE_TARGET").value == {"target": 18}
    assert profile.resolve("SPELL_MU_L1_MAGIC_MISSILE", "DURATION").value == {"turns": 1}
    lanes = profile.require("HR-003", "v1.1").selected_value
    assert lanes["phase_order"] == ["MISSILE", "MELEE"]
    assert lanes["lane_order"] == ["NORMAL", "DELAYED"]
    assert profile.require("HR-004", "v1.0").selected_value["count_started_partial_once"]
    assert profile.require("HR-005", "v1.0").selected_value["minimum_ft"] == 5
    assert len(reader.calls) == 2
    with pytest.raises(FrozenInstanceError):
        flail.rule_id = "HR-999"
    flail.selected_value["attack_damage"] = "1d2"
    assert flail.selected_value["attack_damage"] == "1d8"
    reader.rows[0]["SelectedValueJson"] = "{}"
    assert sleep.selected_value["radius_ft"] == 22.5


def test_explicit_source_only_and_no_latest_or_invented_base():
    profile = loaded(Reader("BASIC_SOURCE_ONLY"))
    assert len(profile.decisions) == 2
    assert profile.selected("FLAIL_GENERAL", "ADDED_WEAPON") == ()
    with pytest.raises(CatalogueError):
        profile.require("HR-002", "v1.1")
    with pytest.raises(CatalogueError):
        profile.resolve("FLAIL_GENERAL", "ADDED_WEAPON")
    base = profile.resolve("SPELL_MU_L1_SLEEP", "AREA_SHAPE",
                           verified_base_json='{"shape":"SQUARE","width_ft":40,"height_ft":40}',
                           source_reference="Verified caller base")
    assert base.decisions == () and base.value["width_ft"] == 40
    assert profile.resolve("NORMAL_MAN_RSW", "SAVE_TARGET").value == {"target": 18}
    repo = RuleProfileRepository(Reader())
    for revision in ("v1.2", "latest", "", "1.0", None):
        with pytest.raises(CatalogueError):
            repo.load("AIDM_BASIC_APPROVED", revision)
    with pytest.raises(CatalogueError):
        repo.load("AIDM_BASIC_APPROVED", "v1.0", ruleset="Other")
    with pytest.raises(CatalogueError):
        loaded().require("HR-002", "v1.0")


@pytest.mark.parametrize("header", [
    {"RulesetCode": "Other"}, {"ProfileCode": "other"}, {"ProfileRevision": "v2.0"},
    {"BaseEditionCode": "EXPERT"}, {"DamageMode": "UNKNOWN"}, {"SourcePrecedenceCode": "PM_FIRST"},
    {"SelectedCount": 6}, {"SelectedCount": True}, {"ApprovalReference": ""}, {"ApprovalStatus": "DRAFT"},
])
def test_header_rejects_incompatible_or_missing_selection(header):
    reader = Reader()
    reader.header.update(header)
    with pytest.raises(CatalogueError):
        loaded(reader)


@pytest.mark.parametrize("changes", [
    {"Revision": "latest"}, {"RuleKind": "BASE"}, {"RulesetCode": "Other"}, {"ApprovalStatus": "DRAFT"},
    {"SourceReference": ""}, {"ApprovalReference": None}, {"LegacyRef": ""},
    {"RecordDate": "2026-11-01"}, {"TargetCode": "WRONG"},
    {"SelectedValueJson": '{"shape":"CIRCLE","radius_ft":true}'},
    {"SelectedValueJson": '{"shape":"CIRCLE","radius_ft":NaN}'},
    {"SelectedValueJson": '{"shape":"CIRCLE","radius_ft":1,"radius_ft":2}'},
    {"SelectedValueJson": '{"shape":"CIRCLE","radius_ft":-1}'},
    {"SelectedValueJson": '{"shape":"CIRCLE","radius_ft":22.5,"execute":"bad"}'},
    {"SelectedValueJson": 'not json'}, {"BaseValueJson": '{"shape":"SQUARE","width_ft":40,"height_ft":20}'},
])
def test_bad_rule_row_rejected(changes):
    reader = Reader()
    reader.rows[0].update(changes)
    with pytest.raises(CatalogueError):
        loaded(reader)


def test_conflict_and_missing_required_interpretation():
    for changes in ({"Revision": "v2.0"}, {"RuleId": "HR-099", "LegacyRef": "NEW"}):
        reader = Reader()
        reader.rows.append(dict(reader.rows[0], **changes))
        reader.header["SelectedCount"] += 1
        with pytest.raises(CatalogueError):
            loaded(reader)
    reader = Reader()
    reader.rows = [r for r in reader.rows if r["RuleId"] != "RI-001"]
    reader.header["SelectedCount"] = len(reader.rows)
    with pytest.raises(CatalogueError):
        loaded(reader)


@pytest.mark.parametrize("rule_id,value", [
    ("HR-002", {"allowed":True,"attack_damage":"1d0"}),
    ("HR-002", {"allowed":True,"attack_damage":"1d8+3"}),
    ("HR-002", {"allowed":False,"attack_damage":"1d8"}),
    ("HR-003", {"phase_order":["MELEE","MISSILE"],"lane_order":["NORMAL","DELAYED"],
                "side_order":"ORIGINAL_D6","tie":"SIMULTANEOUS"}),
    ("HR-004", {"round_seconds":1,"minimum_combat_seconds":600,"count_started_partial_once":True}),
    ("HR-005", {"minimum_ft":5,"mobile_action":"AUTO_MISS","immobile_exception":True}),
    ("RI-001", {"target":17}),
    ("RI-002", {"turns":2}),
])
def test_unsupported_policy_and_bad_typed_values(rule_id,value):
    reader = Reader()
    next(row for row in reader.rows if row["RuleId"] == rule_id)["SelectedValueJson"] = json.dumps(value)
    with pytest.raises(CatalogueError):
        loaded(reader)


def test_value_is_read_from_pinned_data_not_python_constant():
    reader = Reader()
    next(row for row in reader.rows if row["RuleId"] == "HR-002")["SelectedValueJson"] = '{"allowed":true,"attack_damage":"1d10"}'
    # Synthetic alternate input; NOT an approved game change.
    assert loaded(reader).require("HR-002","v1.1").selected_value["attack_damage"] == "1d10"


@pytest.mark.parametrize("sql,params", [
    (RULE_PROFILE_SQL,("MentzerBECMI","AIDM_BASIC_APPROVED","latest")),
    (RULE_PROFILE_SQL,("MentzerBECMI","AIDM_BASIC_APPROVED",True)),
    (RULE_SELECTION_SQL,("MentzerBECMI","X'; DELETE FROM Rules.RuleDecision;--","v1.0")),
    (RULE_SELECTION_SQL+"; UPDATE Rules.RuleDecision SET Revision='v9.0'",("MentzerBECMI","AIDM_BASIC_APPROVED","v1.0")),
    ("SELECT * FROM Rules.RuleDecision",()),
])
def test_allowlist_blocks_before_connect(sql,params):
    def forbidden():
        pytest.fail("Unauthorized SQL must not connect")
    with pytest.raises(CatalogueError):
        SqlServerReader(forbidden)(sql,params)


def test_misc_boundaries():
    with pytest.raises(CatalogueError):
        RuleProfileRepository(None)
    with pytest.raises(CatalogueError):
        replace(loaded(), decisions=[])
    with pytest.raises(CatalogueError):
        loaded().resolve("UNKNOWN", "RULE", verified_base_json="NaN", source_reference="Test")
