"""DES-001.6.4/.4.1/.4.2: offline authoritative rules and joint integration tests.

SQL reads are doubles built from candidate seed rows. No live SQL or model calls.
"""
from dataclasses import replace, FrozenInstanceError
from pathlib import Path
import re
import json

import pytest

from aidm.catalogue import (
    CatalogueError, EQUIPMENT_SQL, EQUIPMENT_CLASS_SQL, COMBAT_PARAMETER_SQL,
    ABILITY_MODIFIER_SQL, CHARACTER_HIT_SQL, MONSTER_HIT_CHART_SQL,
    RULE_PROFILE_SQL, RULE_SELECTION_SQL,
)
from aidm.combat.pequod_rules import load_combat_rules_snapshot
from aidm.combat.rules_reference import RuleProfile, UnsupportedRule, FLAIL_RULE
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.state import EquipmentRef, AbilityValue, ScenarioOverride
from aidm.combat.session import CombatSessionService, APPROVED_TEST_FIXTURE_ID
from aidm.combat.party_plan import plan_context
from aidm.b1_live import prepare_reviewed_battles
from aidm.equipment_reference_repository import load_equipment_snapshot, die_sides
from aidm.test.test_rule_profiles import Reader as ProfileReader
from aidm.test.test_b1_live import setup as b1_setup
from aidm.test.test_monster_hit_chart import approved_rows

VERSION = "2026-12-12"
CLASS_VERSION = "2026-10-18"
MIGRATION = Path(__file__).resolve().parents[2] / "Database/tables/migrations/CombatEquipmentReference_v1_0_0.sql"
COLS = ("EquipmentCode", "RuntimeAlias", "Category", "AttackDamage", "MeleeAllowed",
        "MissileAllowed", "MissileType", "HandsRequired", "ShieldCompatible", "AmmoCode",
        "ShortRangeFeet", "MediumRangeFeet", "LongRangeFeet", "BaseAC", "ShieldAdjustment",
        "MagicAdjustment", "RequiredDecisionId", "RequiredDecisionRevision", "SourceReference")
PROFILE = RuleProfile(house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True)
# Synthetic fixture reader; values checked against the checked-in SQL seeds.
BANDS = (-3,-2,-2,-1,-1,-1,0,0,0,0,1,1,1,2,2,3)


def sql_values(line):
    def decode(s):
        if s == "NULL":
            return None
        if s.startswith("N'"):
            return s[2:-1].replace("''", "'")
        return int(s)
    tokens = re.findall(r"N'(?:''|[^'])*'|NULL|-?\d+", line)
    return [decode(s) for s in tokens]


def seeds():
    text = MIGRATION.read_text(encoding="utf-8")
    block = text.split("INSERT @e VALUES\n", 1)[1].split(";\nDECLARE @g", 1)[0]
    definitions = [dict(zip(COLS, sql_values(line), strict=True))
                   for line in block.splitlines() if line.startswith("(N'")]
    assert len(definitions) == 14
    block = text.split("ClassCode FROM (VALUES\n", 1)[1].split(") v(EquipmentCode,ClassList)", 1)[0]
    grants = dict(tuple(sql_values(line)) for line in block.splitlines() if line.startswith("(N'"))
    return {d["RuntimeAlias"]: d for d in definitions}, grants


class Reader:
    def __init__(self, b1=None, profile="AIDM_BASIC_APPROVED"):
        self.definitions, self.grants = seeds()
        self.profile = ProfileReader(profile)
        self.b1 = b1
        self.calls = []
        self.closed = False
        self.defect = None

    def __call__(self, sql, params):
        assert not self.closed, "SQL after bootstrap"
        self.calls.append((sql, params))
        common = dict(RecordDate=VERSION, RulesetCode="MentzerBECMI",
                      Active=1, SourceStatus="Approved", SourceReference="TEST_ONLY")
        if sql in (RULE_PROFILE_SQL, RULE_SELECTION_SQL):
            return self.profile(sql, params)
        if sql == MONSTER_HIT_CHART_SQL:
            return approved_rows()
        if sql == EQUIPMENT_SQL:
            assert params[:2] == ("MentzerBECMI", VERSION)
            if params[-1] not in self.definitions:
                return []
            rows = [common | self.definitions[params[-1]]]
        elif sql == EQUIPMENT_CLASS_SQL:
            assert params[:2] == ("MentzerBECMI", VERSION)
            code = params[-1]
            return [dict(RecordDate=VERSION, RulesetCode="MentzerBECMI", EquipmentCode=code,
                         ClassCode=c) for c in self.grants.get(code, "").split(",") if c]
        elif sql == COMBAT_PARAMETER_SQL:
            assert params == ("MentzerBECMI", VERSION)
            rows = [dict(common, StandardDamage="1d6", ShortRangeHit=1, MediumRangeHit=0,
                         LongRangeHit=-1, CoverMin=-4, CoverMax=0, ThrownMinimumFeet=5)]
        elif sql == ABILITY_MODIFIER_SQL:
            op = params[-1]
            rows = [dict(common, Operation=op, AbilityCode="STR" if op.startswith("MELEE") else "DEX",
                         Score=s, Amount=a) for s,a in zip(range(3,19),BANDS,strict=True)]
        elif sql == CHARACTER_HIT_SQL:
            _,v,cv,cls,level = params
            assert v == VERSION and cv == CLASS_VERSION
            rows = [dict(common, ClassLevelRecordDate=cv, Class=cls, Level=level,
                         DefenderAC=ac, RequiredRoll=roll)
                    for ac,roll in zip(range(9,-2,-1),range(10,21),strict=True)]
        elif self.b1 is not None:
            return self.b1(sql,params)
        else:
            raise AssertionError("Unexpected query")
        if self.defect is not None:
            rows = self.defect(sql, rows)
        return rows


def roster():
    actors = canonical_three_vs_three().encounter.members
    # The canonical synthetic Alho has no source AC; make equipment explicit
    # for this test rather than inferring inventory in the repository.
    a = replace(actors[0], equipped_items=actors[0].equipped_items +
                (EquipmentRef("plate", "Plate", "TEST_ONLY"),))
    return (a, *actors[1:])


def load(reader=None, *, actors=None):
    reader = reader or Reader()
    return load_combat_rules_snapshot(reader, record_date=VERSION,
        profile_code=reader.profile.code, profile_revision="v1.0",
        class_level_record_date=CLASS_VERSION, chart_record_date="2026-11-29",
        actors=roster() if actors is None else actors)


def test_immutable_authoritative_values_and_actor_context():
    reader = Reader()
    p = load(reader)
    reader.closed = True
    a, e, s, m = roster()[:4]
    assert p.weapon("flail", PROFILE).sides == 8
    assert p.weapon("longsword", PROFILE).sides == 8
    assert p.attack_target(a, 9)[0] == 10
    assert p.attack_target(a, -1)[0] == 20
    assert p.attack_target(m, 9) == p.hit_chart.lookup(m.monster_hd_ref, 9)
    assert p.strength_modifier(e,"MELEE_TO_HIT").amount == 3
    assert p.strength_modifier(e,"MELEE_DAMAGE").amount == 3
    assert p.strength_modifier(m,"MELEE_TO_HIT").amount == 0
    assert p.effective_ac(a,PROFILE)[0] == 3
    assert p.effective_ac(e,PROFILE)[0] == 2
    assert p.effective_ac(s,PROFILE)[0] == 1
    assert p.effective_ac(m,PROFILE)[0] == m.armor_class_source
    assert p.agent_weapon_context(a,PROFILE)[0]["damage"] == "1d8"
    assert p.is_shield("ordinary-shield")
    assert not p.is_shield("longsword")
    assert p.supports_monster_hit_dice("1")
    assert p.identity == ("MentzerBECMI","AIDM_BASIC_APPROVED","v1.0",VERSION,CLASS_VERSION,"2026-11-29")
    with pytest.raises(TypeError):
        p.equipment.definitions["new"] = None
    with pytest.raises(FrozenInstanceError):
        p.class_level_record_date = "2026-12-13"


def test_dex_derived_only_and_authorized_override():
    p = load()
    e = roster()[1]
    for score,expected in ((3,5),(11,2),(16,0),(18,-1)):
        a = replace(e, scenario_overrides=e.scenario_overrides + (ScenarioOverride("DEX",11,score,"TEST_ONLY"),))
        ac, parts = p.effective_ac(a,PROFILE)
        assert ac == expected
        assert any("AbilityModifier" in x.rule_id for x in parts)
        assert p.effective_ac(replace(a,armor_class_source=2),PROFILE)[0] == 2
    a = replace(e, ability_scores=tuple(v for v in e.ability_scores if v.name!="DEX"))
    with pytest.raises(UnsupportedRule):
        p.effective_ac(a,PROFILE)
    with pytest.raises(UnsupportedRule):
        p.effective_ac(replace(e,equipped_items=e.equipped_items[:-2]),PROFILE)
    with pytest.raises(UnsupportedRule):
        p.attack_target(e,-2)


def test_data_change_updates_same_provider_and_agent_projection():
    r = Reader()
    for row in r.profile.rows:
        if row["RuleId"] == "HR-002":
            row["SelectedValueJson"] = json.dumps({"allowed":True,"attack_damage":"1d10"})
    p = load(r)
    a = roster()[0]
    assert p.weapon("flail", PROFILE).sides == 10
    assert p.agent_weapon_context(a,PROFILE)[0]["damage"] == "1d10"
    with pytest.raises(UnsupportedRule):
        p.weapon("flail", replace(PROFILE,house_rule_overlays=()))
    q = load(Reader(profile="BASIC_SOURCE_ONLY"))
    with pytest.raises(UnsupportedRule):
        q.weapon("flail",replace(PROFILE,house_rule_overlays=()))
    with pytest.raises(UnsupportedRule):
        p.weapon("unknown",PROFILE)
    with pytest.raises(UnsupportedRule):
        p.weapon("plate",PROFILE)


def test_missile_data_and_policy():
    a = roster()[0]
    a = replace(a, equipped_items=(EquipmentRef("dagger","Dagger","TEST_ONLY"),
                 EquipmentRef("shortbow","Bow","TEST_ONLY"),EquipmentRef("plate","Plate","TEST_ONLY")))
    p = load(actors=(a,))
    assert p.weapon("dagger",PROFILE).attack_mode == "both"
    assert p.weapon("shortbow",PROFILE).attack_mode == "missile"
    assert p.is_thrown("dagger") and not p.is_thrown("shortbow")
    assert p.missile_range("shortbow",50,target_immobile=False) == ("SHORT",1)
    assert p.missile_range("shortbow",100,target_immobile=False) == ("MEDIUM",0)
    assert p.missile_range("shortbow",150,target_immobile=False) == ("LONG",-1)
    assert p.missile_range("shortbow",2,target_immobile=True) == ("SHORT",1)
    for ref,distance,immobile in (("shortbow",2,False),("shortbow",151,False),("dagger",2,True),("dagger",-1,False)):
        with pytest.raises(UnsupportedRule):
            p.missile_range(ref,distance,target_immobile=immobile)
    p.validate_cover(-4)
    with pytest.raises(UnsupportedRule):
        p.validate_cover(-5)


@pytest.mark.parametrize("field,bad",[
    ("AttackDamage","2d6"),("RecordDate","2026-12-13"),("Active",0),
    ("SourceStatus","Draft"),("RuntimeAlias","wrong"),("Category","OTHER"),
    ("MeleeAllowed","true"),("SourceReference",""),("HandsRequired",3),
    ("ShieldCompatible",2),("ShortRangeFeet",5),("RequiredDecisionId","HR-002"),
    ("BaseAC",3),("MissileAllowed",1),
])
def test_invalid_equipment_rejected(field,bad):
    r = Reader()
    r.definitions["longsword"][field] = bad
    with pytest.raises(CatalogueError):
        load_equipment_snapshot(r,record_date=VERSION,aliases=("longsword",))


@pytest.mark.parametrize("fault",["absent","duplicate","wrong_grant","unknown_class","bad_parameter","missing_parameter"])
def test_bad_equipment_sets_fail_closed(fault):
    r=Reader()
    if fault == "absent":
        del r.definitions["longsword"]
    elif fault == "unknown_class":
        r.grants["SWORD_NORMAL"]="bogus"
    elif fault == "wrong_grant":
        r.grants["SWORD_NORMAL"]="fighter,fighter"
    elif fault == "duplicate":
        r.defect=lambda q,rows: rows*2 if q==EQUIPMENT_SQL else rows
    elif fault == "bad_parameter":
        r.defect=lambda q,rows: [rows[0]|{"CoverMin":1}] if q==COMBAT_PARAMETER_SQL else rows
    else:
        r.defect=lambda q,rows: [] if q==COMBAT_PARAMETER_SQL else rows
    with pytest.raises(CatalogueError):
        load_equipment_snapshot(r,record_date=VERSION,aliases=("longsword",))


def test_authoritative_b1_admission_and_session_agent_share_one_snapshot():
    old, config = b1_setup()
    reader = Reader(old)
    config["combat_reference"]=dict(record_date=VERSION,class_level_record_date=CLASS_VERSION,
                                    profile_code="AIDM_BASIC_APPROVED",profile_revision="v1.0")
    _, results=prepare_reviewed_battles(reader,config)
    assert all(r.status=="READY" for r in results), [(r.source_id,r.blockers) for r in results]
    fixtures=tuple(r.fixture for r in results)
    from aidm.b1_fixtures import read_candidates
    assert {f.fixture_id for f in fixtures} == {c.fixture_id for c in read_candidates()}
    assert {f.label for f in fixtures} == {f"B1 {c.source_id} — {c.count_max} {c.label}" for c in read_candidates()}
    # No SQL after bootstrap, including session creation, engine and context.
    reader.closed=True
    old.disconnected=True
    from aidm.combat.modifiers import LegacyModelModifierAgent
    from types import SimpleNamespace
    policy=SimpleNamespace(interpret=lambda ctx: None)
    # DES-018.7.4: these stationary sources are TEST_ONLY; the authoritative service refuses them.
    assert {f.status for f in fixtures}=={"TEST_ONLY"}
    with pytest.raises(ValueError,match="Reviewed movement required"):
        CombatSessionService(battle_fixtures=fixtures,fixture_modifier_policy=policy,
                             require_authoritative_rules=True)
    service=CombatSessionService(battle_fixtures=fixtures,fixture_modifier_policy=policy)
    active=service._fresh_encounter("test",fixtures[0].fixture_id)
    engine=active.engine
    assert engine.provider is fixtures[0].rules_snapshot
    context=plan_context(engine,("alho",),human=True)
    assert context["actors"][0]["mechanical_reference"][0]["damage"]=="1d8"
    assert context["actors"][0]["reference_identity"]==engine.provider.identity
    assert engine.provider.attack_target(engine._actors["alho"],9)[0]==10
    with pytest.raises(ValueError):
        CombatSessionService(require_authoritative_rules=True)


def test_authoritative_engine_executes_changed_damage_and_corrected_hit_threshold():
    from aidm.battle_registry import prepare_dice
    from aidm.combat.dice import DiceRoller, FixedRollSource
    from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseResult, SurpriseKind
    from aidm.combat.rules_reference import RuleProfile
    from aidm.combat.state import EncounterDefinition
    r=Reader()
    for row in r.profile.rows:
        if row["RuleId"]=="HR-002":
            row["SelectedValueJson"]=json.dumps({"allowed":True,"attack_damage":"1d10"})
    actors=roster()
    base=canonical_three_vs_three().encounter
    definition=replace(base,party=replace(base.party,side=replace(base.party.side,members=actors[:3])))
    p=load(r,actors=definition.members)
    profile=replace(PROFILE,profile_id="MentzerBECMI:AIDM_BASIC_APPROVED:v1.0")
    kit=prepare_dice(definition,profile,require_all_ac=True,hit_chart=p.hit_chart,rules_snapshot=p)
    assert kit.damage["alho"].sides==10
    r.closed=True
    dice=FixedRollSource((6,1,13,9))
    engine=CombatEngine(definition,surprise=SurpriseResult(SurpriseKind.NONE,definition.encounter_id,
        "ENCOUNTER_AGENT","test-source",profile.profile_id),roller=DiceRoller(dice),
        dice=kit,profile=profile,session_id="pequod-actual-engine",provider=p)
    pending=engine.next_decision()
    assert pending.actor_id=="alho"
    result=engine.submit(CombatCommand("hit",engine.session_id,pending.actor_id,pending.version,
                       pending.token,"ATTACK_MELEE","orc-01"))
    # AC6 previously required 14; the owner-approved PM51 chart needs 13.
    # A d10 face 9 would be illegal on the former d8.
    assert result["hit"] and result["damage"]==9 and dice.cursor==4
    receipt=next(e.details for e in engine.journal() if e.kind=="MELEE_RESOLVED")
    assert receipt["needed_hit"]==13 and receipt["weapon_rule_ref"]==FLAIL_RULE
    assert p.agent_weapon_context(actors[0],profile)[0]["damage"]=="1d10"


def test_release_reference_pin_preserves_owner_review_and_rejects_version_override():
    from copy import deepcopy
    from aidm.b1_live import reviewed_reference_config
    _, review=b1_setup()
    original=deepcopy(review)
    composed=reviewed_reference_config(review)
    assert review == original
    assert composed["party"] == original["party"]
    assert composed["reviews"] == original["reviews"]
    assert composed["chart_version"] == original["chart_version"]
    assert composed["combat_reference"] == {
        "record_date": VERSION, "class_level_record_date": CLASS_VERSION,
        "profile_code": "AIDM_BASIC_APPROVED", "profile_revision": "v1.0"}
    assert reviewed_reference_config(composed)==composed
    with pytest.raises(CatalogueError):
        reviewed_reference_config({**composed,"combat_reference":{"record_date":"latest"}})
    with pytest.raises(CatalogueError):
        reviewed_reference_config([])


def test_plan029_owner_readback_script(capsys):
    from scripts.verify_combat_rules import verify
    original, config = b1_setup()
    verify(Reader(original), config)
    receipt=capsys.readouterr().out
    assert "READBACK PASS 5/5" in receipt
    assert "DES-001.6.4.1 TARGETED_READBACK_PASS" in receipt
    assert "DES-001.6.4.2 TARGETED_READBACK_PASS" in receipt
