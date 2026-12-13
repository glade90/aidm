"""DES-018.7.1: offline migration seed and typed persisted input contract.

No test here substitutes for isolated SQL Server execution or PEQUOD readback.
"""
from datetime import datetime
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from decimal import Decimal
import json
import re
import pytest
from aidm.catalogue import (CatalogueError, SqlServerReader, CHARACTER_OCCUPANCY_SQL,
    MONSTER_OCCUPANCY_SQL, RULE_PROFILE_SQL, RULE_SELECTION_SQL,
    _RULE_DECISION_COLS, read_character_occupancy, read_monster_occupancy)
from aidm.rule_profiles import RuleProfileRepository
from aidm.reviewed_movement import require_movement_profile
from aidm.test.test_rule_profiles import seed_rows

ROOT=Path(__file__).resolve().parents[2]/"Database/tables/migrations"
MIGRATION=ROOT/"MovementOccupancy_Profile_20261213_v1_0_0.sql"

def movement_rows():
    rows=[]
    for line in MIGRATION.read_text(encoding="utf-8").splitlines():
        if not line.startswith("(N'MentzerBECMI'"):
            continue
        values=[v.replace("''","'") for v in re.findall(r"N'((?:''|[^'])*)'",line)]
        if len(values)!=len(_RULE_DECISION_COLS):
            continue
        row=dict(zip(_RULE_DECISION_COLS,values,strict=True))
        for key in ("ApprovedOn","RecordDate"):
            row[key]=datetime.strptime(row[key],"%Y%m%d").date()
        rows.append(row)
    assert len(rows)==14
    return rows

class MovementProfileReader:
    def __init__(self):
        self.rows=[r for r in movement_rows() if (r["RuleId"],r["Revision"])!=("HR-007","v1.0")]
        self.header=dict(RulesetCode="MentzerBECMI",ProfileCode="AIDM_BASIC_APPROVED",
            ProfileRevision="v1.1",BaseEditionCode="MENTZER_BASIC_1983",
            SourcePrecedenceCode="BASIC_DMRB_OVER_PM",DamageMode="VARIABLE_DAMAGE",
            SelectedCount=13,ApprovalReference="SQL migration seed",ApprovalStatus="APPROVED")
    def __call__(self,sql,params):
        assert params==("MentzerBECMI","AIDM_BASIC_APPROVED","v1.1")
        if sql==RULE_PROFILE_SQL: return [dict(self.header)]
        if sql==RULE_SELECTION_SQL: return [dict(r) for r in self.rows]
        raise AssertionError("unexpected SQL")

def profile(reader=None):
    return RuleProfileRepository(reader or MovementProfileReader()).load("AIDM_BASIC_APPROVED","v1.1")

def test_exact_migration_rows_and_profile():
    rows=movement_rows()
    assert rows[:7]==seed_rows()
    selected=profile()
    assert len(selected.decisions)==13
    assert require_movement_profile(selected)=="MentzerBECMI:AIDM_BASIC_APPROVED:v1.1"
    assert selected.require("HR-007","v1.1").selected_value["delayed_approacher_first"] is True
    assert selected.require("HR-007","v1.1").selected_value["tied_approacher_first"] is True
    assert selected.require("HR-007","v1.1").selected_value["ordinary_lanes"]=="UNCHANGED"
    assert selected.require("RI-004","v1.0").selected_value["intervening_classes"]==["HALFLING","DWARF"]
    assert selected.require("HR-009","v1.0").selected_value["runtime_default"] is False
    assert selected.require("RI-003","v1.0").selected_value["bands"][0]=={"max_cn":400,"feet":40}
    with pytest.raises(CatalogueError): selected.require("HR-007","v1.0")

@pytest.mark.parametrize("rule,key,value",[
    ("RI-004","requires_taller_observer",1),
    ("RI-004","intervening_classes",["GOBLIN"]),
    ("HR-006","move_and_cast",True),
    ("HR-007","delayed_approacher_first",False),
    ("HR-007","ordinary_lanes","OVERRIDE"),
    ("HR-008","priority","PARTY"),
    ("HR-009","runtime_default",True),
    ("HR-009","overlap",True),
])
def test_reject_unsupported_movement_policies(rule,key,value):
    r=MovementProfileReader()
    row=next(row for row in r.rows if row["RuleId"]==rule)
    decoded=json.loads(row["SelectedValueJson"])
    decoded[key]=value
    row["SelectedValueJson"]=json.dumps(decoded)
    with pytest.raises(CatalogueError): profile(r)

def test_reject_old_defence_payload_under_new_revision_and_wrong_pins():
    r=MovementProfileReader()
    old=next(x for x in movement_rows() if x["RuleId"]=="HR-007" and x["Revision"]=="v1.0")
    idx=next(i for i,row in enumerate(r.rows) if row["RuleId"]=="HR-007")
    r.rows[idx]=dict(old,Revision="v1.1")
    with pytest.raises(CatalogueError): profile(r)
    r.rows[idx]=old
    with pytest.raises(CatalogueError): require_movement_profile(profile(r))
    r.rows.pop(idx)
    with pytest.raises(CatalogueError): profile(r)

def character(**changes):
    return dict(RecordDate="2026-12-13",CharacterName="Alho",Adventure="B1",Active=1,
        OccupiedD1Feet=Decimal("5"),OccupiedD2Feet=Decimal("5"),OccupiedZFeet=Decimal("5.5"),
        OccupancyApprovalReference="Owner approval") | changes

def monster(**changes):
    return dict(RecordDate="2026-11-22",RulesetCode="MentzerBECMI",MonsterCode="GOBLIN",
        Active=1,SourceStatus="Approved",D1Feet=Decimal("5"),D2Feet=Decimal("5"),
        ZFeet=Decimal("4"),MovementRoundFeet=Decimal("30"),
        OccupancyApprovalReference="Owner approval",OccupancyShortException=0) | changes

def read_character(rows):
    def query(sql,args):
        assert sql==CHARACTER_OCCUPANCY_SQL and args==("Alho","B1","2026-12-13")
        return rows
    return read_character_occupancy(query,"Alho","B1",record_date="2026-12-13")

def read_monster(rows):
    def query(sql,args):
        assert sql==MONSTER_OCCUPANCY_SQL and args==("MentzerBECMI","GOBLIN","2026-11-22")
        return rows
    return read_monster_occupancy(query,"MentzerBECMI","GOBLIN",record_date="2026-11-22")

def test_exact_persisted_occupancy_and_rates():
    a=read_character([character()])
    assert a.dimensions.source_ref=="characters.CharacterAppearance:Alho:B1:2026-12-13"
    assert a.dimensions.height_ft==Decimal("5.5")
    g=read_monster([monster()])
    assert g.identity==("MentzerBECMI","GOBLIN","2026-11-22")
    assert g.dimensions.height_ft==4 and g.movement_round_ft==30 and g.short_exception is False
    with pytest.raises(FrozenInstanceError): g.short_exception=True

@pytest.mark.parametrize("change",[
    {"RecordDate":"2026-10-18"},{"Active":0},{"Adventure":"B2"},{"CharacterName":"Evro"},
    {"OccupiedD1Feet":None},{"OccupiedD2Feet":True},{"OccupiedZFeet":0},
    {"OccupiedD1Feet":4},{"OccupancyApprovalReference":""},{"OccupancyApprovalReference":None},
])
def test_reject_bad_appearance(change):
    with pytest.raises(CatalogueError): read_character([character(**change)])

@pytest.mark.parametrize("change",[
    {"RecordDate":"2026-11-21"},{"Active":0},{"SourceStatus":"Draft"},{"RulesetCode":"Other"},
    {"MonsterCode":"GNOLL"},{"D1Feet":None},{"ZFeet":0},{"MovementRoundFeet":None},
    {"MovementRoundFeet":-1},{"OccupancyShortException":None},{"OccupancyShortException":2},
    {"OccupancyApprovalReference":None},
])
def test_reject_bad_monster_occupancy(change):
    with pytest.raises(CatalogueError): read_monster([monster(**change)])

def test_missing_duplicate_and_unsafe_query_rejected():
    for reader,row in ((read_character,character()),(read_monster,monster())):
        for rows in ([],[row,row]):
            with pytest.raises(CatalogueError): reader(rows)
    def forbidden():
        pytest.fail("invalid SQL must fail before connection")
    for sql,args in ((CHARACTER_OCCUPANCY_SQL+"; DELETE FROM characters.CharacterAppearance",("Alho","B1","2026-12-13")),
                    (MONSTER_OCCUPANCY_SQL,("MentzerBECMI","GOBLIN","latest"))):
        with pytest.raises(CatalogueError): SqlServerReader(forbidden)(sql,args)


from aidm import movement_occupancy_readback as receipt
from aidm.test.test_rule_profiles import Reader as OldReader

def receipt_reader(*,wrong=False):
    old={code:OldReader(code) for code in ("BASIC_SOURCE_ONLY","AIDM_BASIC_APPROVED")}
    new=MovementProfileReader()
    calls=[]
    def query(sql,params):
        calls.append((sql,params))
        if sql in (RULE_PROFILE_SQL,RULE_SELECTION_SQL):
            return new(sql,params) if params[-1]=="v1.1" else old[params[1]](sql,params)
        if sql==CHARACTER_OCCUPANCY_SQL:
            height=dict(receipt._CHARACTERS)[params[0]]
            return [character(CharacterName=params[0],OccupiedZFeet=Decimal(str(height)),
                OccupancyApprovalReference=receipt._APPROVAL if not wrong else "Wrong")]
        if sql==MONSTER_OCCUPANCY_SQL:
            height=dict(receipt._MONSTERS)[params[1]]
            return [monster(MonsterCode=params[1],ZFeet=Decimal(str(height)),
                OccupancyApprovalReference=receipt._APPROVAL)]
        raise AssertionError("unexpected SQL")
    return query,calls

def test_readback_receipt_preserves_historical_and_exact_new_profile():
    query,calls=receipt_reader()
    result=receipt.readback(query)
    assert [x["count"] for x in result["historical_profiles"]]==[2,7]
    assert len(result["profile"]["decisions"])==13
    assert len(result["characters"])==3 and len(result["monsters"])==4
    assert len(calls)==13
    query,_=receipt_reader(wrong=True)
    with pytest.raises(CatalogueError): receipt.readback(query)

def test_readback_cli_rejects_other_host(monkeypatch,capsys):
    monkeypatch.setenv("COMPUTERNAME","OTHER")
    assert receipt.main(["--database","DnD_0031_Test"])==1
    assert "local PEQUOD" in capsys.readouterr().out
