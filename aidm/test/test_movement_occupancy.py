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
    def __init__(self,dead_rule=False,tactical_rule=False):
        dead_rule=dead_rule or tactical_rule
        self.rows=[r for r in movement_rows() if (r["RuleId"],r["Revision"])!=("HR-007","v1.0")]
        self.header=dict(RulesetCode="MentzerBECMI",ProfileCode="AIDM_BASIC_APPROVED",
            ProfileRevision="v1.1",BaseEditionCode="MENTZER_BASIC_1983",
            SourcePrecedenceCode="BASIC_DMRB_OVER_PM",DamageMode="VARIABLE_DAMAGE",
            SelectedCount=13,ApprovalReference="SQL migration seed",ApprovalStatus="APPROVED")
        if dead_rule:
            migration=(ROOT/"DeadCombatantOccupancy_20261215_v1_0_0.sql").read_text(encoding="utf-8")
            payload=re.search(r"DECLARE @New nvarchar\(4000\)=N'([^']+)'",migration).group(1)
            old=next(r for r in self.rows if r["RuleId"]=="HR-009")
            self.rows[self.rows.index(old)]=dict(old,Revision="v1.1",SelectedValueJson=payload,
                ApprovalReference="Owner 15 Dec test readback",ApprovedOn=datetime(2026,12,15).date(),
                RecordDate=datetime(2026,12,15).date())
            self.header["ProfileRevision"]="v1.2"
        if tactical_rule:
            migration=(ROOT/"HostileMonsterDoctrine_20261217_v1_0_0.sql").read_text(encoding="utf-8")
            line=next(s for s in migration.splitlines() if s.startswith("(N\'MentzerBECMI\',N\'HR-010\'"))
            values=re.findall(r"N\'([^\']*)\'",line)
            row=dict(zip(_RULE_DECISION_COLS,values,strict=True))
            for key in ("ApprovedOn","RecordDate"):
                row[key]=datetime.strptime(row[key],"%Y%m%d").date()
            self.rows.append(row)
            self.header.update(ProfileRevision="v1.3",SelectedCount=14)
    def __call__(self,sql,params):
        assert params==("MentzerBECMI","AIDM_BASIC_APPROVED",self.header["ProfileRevision"])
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


from aidm.catalogue import CHARACTER_COMBAT_FACT_SQL, CHARACTER_LEVEL_FACT_SQL
from aidm.catalogue_combat import prepare_reviewed_movement_battle
from aidm.character_identity import CharacterSex
from aidm.combat.fixtures import canonical_movement_scene
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.engine import CombatCommand
from aidm.combat.dice import FixedRollSource
from aidm.combat.session import CombatSessionService
from aidm.combat.party_plan import plan_context
from aidm.combat.test.test_party_plan import Transport, NarrationPolicy
from aidm.combat.state import Origin
from aidm.computed_geometry import REVIEWED_PROVENANCE, ActorFootprint
from aidm.reviewed_movement import ReviewedActorMovement
from aidm.movement import MoveIntent
from aidm.test.test_catalogue import monster_row, FakeQuery
from aidm.test.test_pequod_combat_rules import Reader as RulesReader, roster, VERSION, CLASS_VERSION

def offline_reviewed_battle(*, protected=False, missile=False, fault=None, uat=False, dead_rule=False,
                            tactical_rule=False, standing_orders=False):
    """Full positive handoff using fixture DB rows, not actual PEQUOD data."""
    original=canonical_movement_scene().encounter
    dead_rule=dead_rule or tactical_rule
    revision="v1.3" if tactical_rule else "v1.2" if dead_rule else "v1.1"
    rule_profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,
        stationary_fixture=False,profile_id="MentzerBECMI:AIDM_BASIC_APPROVED:"+revision)
    ref="Rules.Monster:MentzerBECMI:GOBLIN:2026-11-22"
    approval=receipt._APPROVAL
    party_ref="offline.party.review"
    scene_ref="offline.scene.review"
    chars=[]
    inputs=[]
    heights=dict(receipt._CHARACTERS)
    source_map={a.source_ref:f"characters.Character:{a.display_name}:2026-10-18" for a in roster()[:3]}
    for a in roster()[:3]:
        name=a.display_name
        source=f"characters.Character:{name}:2026-10-18"
        actor=replace(a,source_ref=source,sex=CharacterSex.FEMALE,sex_source_ref=source,
            commanding_pc_ref=source_map.get(a.commanding_pc_ref,a.commanding_pc_ref),
            armor_class_source=None,equipped_items=tuple(replace(i,source_ref=party_ref,
                verification="REVIEWED_TEST_LOADOUT") for i in a.equipped_items))
        chars.append(actor)
        inputs.append(ReviewedActorMovement(
            ActorFootprint(a.encounter_actor_id,f"characters.CharacterAppearance:{name}:B1:2026-12-13",
                5,5,0,heights[name],name=="Sho-Rembo"),source,approval,Origin.CHARACTER,
            mock_encumbrance_cn=({"alho":400,"evro":800,"sho-rembo":1200}[a.encounter_actor_id] if uat else 400),mock_encumbrance_ref="offline.approved.cn",
            character_level_record_date="2026-10-18"))
    force=original.opposing_forces[0]
    foes=tuple(replace(a,source_ref=ref,monster_hd_ref="1",save_profile_ref="F1",
        armor_class_source=6) for a in force.side.members)
    if uat:
        from aidm.b1_fixtures import read_candidates
        candidate=next(c for c in read_candidates() if c.source_id=="S25")
        foes=tuple(replace(foes[0],encounter_actor_id=row["actor_id"],
            display_name=f"Goblin {i+1}",hp_current=row["hp_start"],hp_max=row["hp_start"])
            for i,row in enumerate(candidate.roster()))
    for a in foes:
        inputs.append(ReviewedActorMovement(ActorFootprint(a.encounter_actor_id,ref,5,5,0,4,False),
                      ref,approval,Origin.CREATURE,monster_round_feet=30))
    force=replace(force,side=replace(force.side,members=foes),
                  groups=tuple(replace(g,monster_definition_ref=ref,member_actor_ids=tuple(a.encounter_actor_id for a in foes)) for g in force.groups))
    bg=original.battleground
    scene=replace(bg.computed_scene,actors=tuple(a.footprint for a in inputs),
        profile_ref=rule_profile.profile_id,reviewed_scene_ref=scene_ref)
    if uat:
        from aidm.geometry import SpatialNode
        from aidm.combat.state import ActorPlacement
        old_placements={p.actor_id:p for p in bg.initial_placements}
        placements=tuple(old_placements[a.encounter_actor_id] for a in chars)+tuple(
            replace(old_placements["orc-01"],actor_id=a.encounter_actor_id) for a in foes)
        nodes=tuple(SpatialNode(a.encounter_actor_id,"actor",bg.area.area_id,"local-test",x,i*10,0)
                    for x,side in ((0,chars),(25,foes)) for i,a in enumerate(side))
        scene=replace(scene,lower=(-5,-5,-1),upper=(45,55,10))
        bg=replace(bg,initial_placements=placements,zone_relations=(),melee_relations=(),
                   spatial_snapshot=replace(bg.spatial_snapshot,nodes=nodes,provenance=REVIEWED_PROVENANCE),
                   computed_scene=scene)
    definition=replace(original,party=replace(original.party,side=replace(original.party.side,members=tuple(chars))),
        opposing_forces=(force,),monster_definitions=(),rules_profile_ref=rule_profile.profile_id,
        house_rule_overlay_refs=rule_profile.house_rule_overlays,
        battleground=replace(bg,spatial_snapshot=replace(bg.spatial_snapshot,provenance=REVIEWED_PROVENANCE),
                            computed_scene=scene))
    existing=RulesReader()
    profiles=MovementProfileReader(dead_rule=dead_rule,tactical_rule=tactical_rule)
    cat=FakeQuery(monsters=[monster_row(code="GOBLIN",record="2026-11-22",
          D1Feet=Decimal("5"),D2Feet=Decimal("5"),ZFeet=Decimal("4"),
          **({"Alignment":"Chaotic","GeneralDescription":"Source-reviewed aggressive creature in this test."} if tactical_rule else {}))])
    by_name={a.display_name:a for a in chars}
    closed=False
    def query(sql,params):
        assert not closed,"SQL must not cross into Combat"
        if sql in (RULE_PROFILE_SQL,RULE_SELECTION_SQL): return profiles(sql,params)
        if sql==CHARACTER_OCCUPANCY_SQL:
            if fault=="missing_occupancy": return []
            return [character(CharacterName=params[0],OccupiedZFeet=Decimal(str(heights[params[0]])),
                              OccupancyApprovalReference=approval)]
        if sql==MONSTER_OCCUPANCY_SQL: return [monster(OccupancyApprovalReference=approval)]
        if sql==CHARACTER_COMBAT_FACT_SQL:
            actor=by_name[params[0]]
            abilities={v.name:v.source_value for v in actor.ability_scores}
            return [dict(RecordDate=params[1],CharacterName=params[0],Active=1,
                Race="Halfling" if params[0]=="Sho-Rembo" else "Human",Sex="Female",
                **{field:abilities[code] for code,field in zip(
                  ("STR","INT","WIS","CON","DEX","CHA"),
                  ("Strength","Intelligence","Wisdom","Constitution","Dexterity","Charisma"))})]
        if sql==CHARACTER_LEVEL_FACT_SQL:
            actor=by_name[params[0]]
            return [dict(RecordDate=params[1],CharacterName=params[0],Level=params[2],Active=1,
                CharacterRecordDate="2026-10-18",ClassLevelRecordDate=CLASS_VERSION,
                RulesetCode="MentzerBECMI",Class="Halfling" if params[0]=="Sho-Rembo" else "Fighter",
                MaxHP=actor.hp_max)]
        if "[Rules].[Monster]" in sql: return cat(sql,params)
        return existing(sql,params)
    if protected:
        from types import SimpleNamespace
        from aidm.movement_live import prepare_reference_battle
        from aidm.fixture_modifiers import FixtureMeleePlan
        from aidm.combat.modifiers import RuleBundle
        plan=FixtureMeleePlan(tuple((a.encounter_actor_id,a.source_ref) for a in definition.members),
            tuple((a.encounter_actor_id,"ordinary") for a in definition.members),(),
            "Prior reviewed melee test",
            (RuleBundle(ref,"2026-11-22","Ordinary weapon attacks.",
                       tuple(a.encounter_actor_id for a in foes),species="GOBLIN",
                       source_field="SpecialAttacksFeatures"),))
        source=SimpleNamespace(source_id="S25",movement_snapshot=None,definition=definition,
            profile=replace(rule_profile,stationary_fixture=True),rules_snapshot=object(),
            melee_plan=plan,initial_game_seconds=4500)
        config={"chart_version":"2026-11-29","combat_reference":{
            "record_date":VERSION,"class_level_record_date":CLASS_VERSION,
            "profile_code":"AIDM_BASIC_APPROVED","profile_revision":"v1.0"},
            "movement_review":{"source_id":"S25","scene_review_ref":scene_ref,
             "party_review_ref":party_ref,"scene":"Reviewed open test room, ordinary attacks.",
             "facts":{},"lower":list(scene.lower),"upper":list(scene.upper),"positions":{
                n.entity_id:{"xyz":[n.x_ft,n.y_ft,n.z_ft],"orientation_degrees":0}
                for n in definition.battleground.spatial_snapshot.nodes},
             "actors":{a.encounter_actor_id:{"character_record_date":"2026-10-18",
                 "level_record_date":"2026-10-18","appearance_record_date":"2026-12-13",
                 "hp_current":a.hp_current,"mock_encumbrance_cn":({"alho":400,"evro":800,"sho-rembo":1200}[a.encounter_actor_id] if uat else 400),"mock_encumbrance_ref":"offline.cn",
                 "equipment":[{"item_ref":i.item_ref,"label":i.label} for i in a.equipped_items],
                 "overrides":[],"guidance":"Ordinary character attacks; no extra modifiers."}
                 for a in chars},"missile":None}}
        if dead_rule: config["movement_review"]["profile_revision"]=revision
        if standing_orders:
            config["movement_review"]["actors"]["evro"].update(
                commanding_pc_ref=by_name["Alho"].source_ref,
                standing_orders="Remain behind the frontline and provide supported assistance.")
        if missile:
            config["movement_review"]["actors"]["alho"]["equipment"].append(
                {"item_ref":"shortbow","label":"Shortbow"})
            config["movement_review"]["missile"]={"ordinary_character_shot_review_ref":"offline.shots",
               "ammunition":[{"actor_id":"alho","weapon_ref":"shortbow","count":4}]}
        if fault=="position": config["movement_review"]["positions"].pop("alho")
        if fault=="receipt": config["movement_review"]["scene_review_ref"]=""
        if fault=="ammo":
            config["movement_review"]["missile"]["ammunition"][0]["actor_id"]="orc-01"
        if fault=="source": config["movement_review"]["source_id"]="missing"
        fixture=prepare_reference_battle(query,config,(source,))
        closed=True
        return fixture
    fixture=prepare_reviewed_movement_battle(query,fixture_id="reviewed-movement-offline",
        definition=definition,profile=rule_profile,actors=tuple(inputs),
        scene_review_ref=scene_ref,party_review_ref=party_ref,record_date=VERSION,
        class_level_record_date=CLASS_VERSION,chart_record_date="2026-11-29",initial_game_seconds=4500)
    closed=True
    return fixture

def test_complete_reviewed_handoff_consumes_pinned_inputs_and_receipts_without_sql():
    fixture=offline_reviewed_battle()
    dice=FixedRollSource((6,3,1))
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),require_authoritative_rules=True)
    engine=svc._fresh_encounter("reviewed-s1",fixture.fixture_id).engine
    assert engine.spatial_provider.snapshot().provenance==REVIEWED_PROVENANCE
    context=plan_context(engine,("alho",))
    assert context["movement_mode"]=="REVIEWED_DATABASE"
    assert context["actors"][0]["movement"]["allowance_ft"]==40
    assert {g.feet for g in engine.current_movement_grants()}=={30,40}
    intents=tuple(engine.preflight_attack(a.encounter_actor_id,
        "ATTACK_MELEE" if a.encounter_actor_id=="alho" else "HOLD",
        "flail" if a.encounter_actor_id=="alho" else None,
        provenance="EXPLICIT" if a.controller.value=="HUMAN" else "AGENT") for a in engine.definition.members)
    targets={a.encounter_actor_id:("orc-01" if a.encounter_actor_id=="alho" else None)
             for a in engine.definition.members}
    engine.accept_managed_round(intents,targets,original_text="offline advance",
        correlation_id="offline-round",moves=(MoveIntent("alho",(20,0,0)),))
    d=engine.next_decision()
    assert d is not None and d.actor_id=="alho" and "orc-01" in d.allowed_targets
    engine.submit(CombatCommand("offline-attack",engine.session_id,d.actor_id,d.version,d.token,"ATTACK_MELEE","orc-01"))
    receipts=[e for e in engine.journal() if e.kind=="MOVEMENT_AUTHORITY_PINNED"]
    assert len(receipts)==1 and receipts[0].details["profile_ref"]==fixture.profile.profile_id
    assert len(receipts[0].details["decision_pins"])==13
    assert receipts[0].details["player_visible"] is False
    assert len(receipts[0].details["occupied_inputs"])==6
    assert dice.cursor==3


from aidm.combat.test.test_combat_session import FakeLogger
from aidm.web.app import create_chat_app
from aidm.config import load_config
from fastapi.testclient import TestClient
from aidm.movement_live import MOVEMENT_FIXTURE_ID, prepare_reference_battle
from aidm.combat.modifiers import ModifierDecision

class OrdinaryModifierPolicy:
    def interpret(self,context):
        raise AssertionError("This test executes a reviewed ordinary missile, not melee modifiers")

@pytest.mark.parametrize("fault",["position","receipt","missing_occupancy","source","ammo"])
def test_protected_movement_option_rejects_missing_review_or_data(fault):
    with pytest.raises(ValueError): offline_reviewed_battle(protected=True,missile=True,fault=fault)

def test_absent_reference_review_is_a_block_not_an_empty_option():
    with pytest.raises(ValueError,match="SPATIAL_REFERENCE_MISSING movement_review"):
        prepare_reference_battle(None,{},())

def test_protected_browser_movement_selector_and_computed_missile():
    fixture=offline_reviewed_battle(protected=True,missile=True)
    assert fixture.status=="READY" and fixture.fixture_id==MOVEMENT_FIXTURE_ID
    assert fixture.profile.missile_enabled and fixture.melee_plan is not None
    dice=FixedRollSource((6,3,1))
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),require_authoritative_rules=True,
        fixture_modifier_policy=OrdinaryModifierPolicy())
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        assert MOVEMENT_FIXTURE_ID in client.get("/chat").text
        response=client.post("/api/turn",json={"session_id":"reviewed-s1",
            "combat":{"kind":"START","fixture_id":MOVEMENT_FIXTURE_ID}})
        assert response.status_code==200
        assert response.json()["combat"]["fixture_status"]=="READY"
        engine=svc._sessions["reviewed-s1"].engine
        intents=tuple(engine.preflight_attack(a.encounter_actor_id,
            "ATTACK_MISSILE" if a.encounter_actor_id=="alho" else "HOLD",
            "shortbow" if a.encounter_actor_id=="alho" else None,
            provenance="EXPLICIT" if a.controller.value=="HUMAN" else "AGENT")
            for a in engine.definition.members)
        targets={a.encounter_actor_id:("orc-01" if a.encounter_actor_id=="alho" else None)
                 for a in engine.definition.members}
        engine.accept_managed_round(intents,targets,original_text="advance and shoot",
            correlation_id="offline-shot",moves=(MoveIntent("alho",(10,0,0)),))
        d=engine.next_decision()
        assert d.actor_id=="alho" and "orc-01" in d.allowed_targets
        assert engine.spatial_provider.get_facts("alho","orc-01").distance_ft==15
        engine.submit(CombatCommand("shot",engine.session_id,d.actor_id,d.version,d.token,"ATTACK_MISSILE","orc-01"))
        assert dice.cursor==3 and engine.ammunition_snapshot()[("alho","shortbow")]==3
        assert any(e.kind=="MISSILE_RESOLVED" for e in engine.journal())
        assert any(e.kind=="MOVEMENT_AUTHORITY_PINNED" for e in engine.journal())
        fresh=svc._fresh_encounter("fresh",MOVEMENT_FIXTURE_ID).engine
        assert fresh.spatial_provider.get_facts("alho","orc-01").distance_ft==25
        assert fresh.ammunition_snapshot()[("alho","shortbow")]==4


# BON live failure reproduction: exact approved S25 room, roster, mock rates
# and utterance. Responses are explicit doubles, not live model evidence.
from aidm.combat.party_plan import ask_plan, independent_orders, PlanError, ProposalBudget
from aidm.combat.test.test_movement import movement_plan, managed_order
from aidm.combat.test.test_party_plan import start, declare

BON_ADVANCE="Alho advances towards Goblin 1 and attacks with her flail. Sho-Rembo advances towards Goblin 3 and attacks with her handaxe."

def bon_engine():
    f=offline_reviewed_battle(protected=True,uat=True)
    dice=FixedRollSource((6,3,*([1]*15)))
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(f,),require_authoritative_rules=True,
        fixture_modifier_policy=OrdinaryModifierPolicy())
    return svc._fresh_encounter("bon-uat",f.fixture_id),dice

def bon_humans(engine, *, overbudget=False, weapon="handaxe"):
    foes=engine.definition.opposing_forces[0].side.members
    return movement_plan(
        managed_order("alho",weapon="flail",target=foes[0].encounter_actor_id,destination=(20,0,0)),
        managed_order("sho-rembo",weapon=weapon,target=foes[2].encounter_actor_id,
                      destination=(25 if overbudget else 20,20,0)))

def test_bon_natural_approach_uses_contact_option_and_repairs_without_dice():
    active,dice=bon_engine()
    e=active.engine
    t=Transport([bon_humans(e,overbudget=True),bon_humans(e)])
    before=e.spatial_provider.snapshot(),e.snapshot(),e.journal()
    p=ask_plan(t.agent(),e,text=BON_ADVANCE,required=("alho","sho-rembo"))
    assert p.status=="PLAN" and len(t.calls)==2
    context=json.loads(t.calls[0]["input"])
    assert context["request"]["original_player_text"]==BON_ADVANCE
    assert "do not ask the player for coordinates" in context["movement_contract"]
    sho=next(row for row in context["actors"] if row["actor_id"]=="sho-rembo")
    assert sho["movement"]["allowance_ft"]==20
    target=e.definition.opposing_forces[0].side.members[2].encounter_actor_id
    option=next(o for o in sho["movement"]["approach_options"] if o["target_id"]==target)
    assert option["destination"]==[20,20,0] and option["distance_ft"]==20
    reason=json.loads(t.calls[1]["input"])["request"]["repair_reason"]
    assert reason["code"]=="MOVEMENT_PATH_REJECTED" and reason["detail"]=="ALLOWANCE_EXCEEDED"
    assert reason["preserve_action_weapon_target"] is True
    assert p.orders[1].movement.destination==(20,20,0)
    assert (e.spatial_provider.snapshot(),e.snapshot(),e.journal())==before and dice.cursor==0

def test_bon_movement_repair_cannot_substitute_weapon():
    active,dice=bon_engine()
    e=active.engine
    t=Transport([bon_humans(e,overbudget=True),bon_humans(e,weapon="flail")])
    with pytest.raises(PlanError,match="MOVEMENT_REPAIR_CHANGED_ACTION"):
        ask_plan(t.agent(),e,text=BON_ADVANCE,required=("alho","sho-rembo"))
    assert dice.cursor==0 and not any(x.kind=="SIDE_INITIATIVE" for x in e.journal())

def test_bon_autonomous_allied_and_hostile_approaches_are_available_and_separate():
    active,dice=bon_engine()
    e=active.engine
    foes=e.definition.opposing_forces[0].side.members
    ids=tuple(a.encounter_actor_id for a in foes)
    ally=movement_plan(managed_order("evro",agent=True,weapon="longsword",target=ids[1],destination=(20,10,0)))
    hostile=movement_plan(managed_order(ids[0],agent=True,weapon=foes[0].selected_weapon_ref,
        target="alho",destination=(5,0,0)),*(managed_order(i,agent=True) for i in ids[1:]))
    t=Transport([ally,hostile])
    # Human repair may have exhausted the previous shared budget; independent
    # reviewed side budgets are bounded separately and retain isolation.
    orders=independent_orders(e,("evro",*ids),bundles=active.round_bundles,
        agent=t.agent(),trace_id="bon-independent",budget=ProposalBudget(0))
    assert len(orders)==7 and sum(o.movement is not None for o in orders)==2
    allied,enemy=(json.loads(x["input"]) for x in t.calls)
    assert {r["actor_id"] for r in allied["actors"]}=={"evro"}
    assert {r["actor_id"] for r in enemy["actors"]}==set(ids)
    for ctx in (allied,enemy):
        assert "movement_contract" not in ctx and "autonomous_mandates" not in ctx
        assert ctx["request"]["original_player_text"]=="" and ctx["accepted_history"]==[]
        assert ctx["draft"]==[]
        assert any(r["movement"]["approach_options"] for r in ctx["actors"])
    assert dice.cursor==0

def test_bon_committed_coordinates_in_main_summary_and_public_journal():
    active,dice=bon_engine()
    e=active.engine
    ids=tuple(a.encounter_actor_id for a in e.definition.opposing_forces[0].side.members)
    # Two opposing movers on the same line; the winning side moves first.
    # Alho's proposed centre x25 is allowed by the budget but stops at x20.
    humans=bon_humans(e)
    humans["orders"][0]["movement"]["destination"]=[25,0,0]
    p=Transport([humans]).agent()
    human=ask_plan(p,e,text=BON_ADVANCE,required=("alho","sho-rembo"))
    intents=[]
    for a in e.definition.members:
        o=next((o for o in human.orders if o.actor_id==a.encounter_actor_id),None)
        intents.append(e.preflight_attack(a.encounter_actor_id,o.action if o else "HOLD",
            o.weapon_ref if o else None,provenance=o.provenance if o else "AGENT"))
    e.accept_managed_round(tuple(intents),{a.encounter_actor_id:next((o.target_id for o in human.orders
        if o.actor_id==a.encounter_actor_id),None) for a in e.definition.members},
        original_text=BON_ADVANCE,correlation_id="bon-journal",moves=tuple(o.movement for o in human.orders))
    e.next_decision()
    events=[x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED"]
    alho=next(x for x in events if x.actor_id=="alho")
    assert alho.details["origin"]==(0,0,0) and alho.details["destination"]==(20,0,0)
    assert alho.details["stopped_at_contact"] is True
    public,_=CombatSessionService._public_events(e,0)
    assert any(x["text"]=="Alho moves 20 ft: (0, 0, 0) -> (20, 0, 0)" for x in public)
    assert not any(x["kind"] in ("MOVEMENT_AUTHORITY_PINNED","MOVEMENT_COMMITTED") for x in public)


def test_bon_three_round_semantic_replay_with_reviewed_authority():
    """Reproduce the actual command sequence, without pretending to replay the live LLM.

    Only the fixture and explicit human semantics are specific to BON's case.
    All NPC engagement, target selection, geometry and attack mechanics are real.
    """
    import json
    from aidm.combat.party_plan import MovementOrder, order_dict, PartyPlanAgent
    from aidm.combat.round_agent import CombatRoundAgent
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    fixture=offline_reviewed_battle(protected=True,uat=True)
    foes=fixture.definition.opposing_forces[0].side.members
    explicit={"alho":foes[0].encounter_actor_id,"sho-rembo":foes[2].encounter_actor_id}
    commands=(BON_ADVANCE,"each person in the party attacks its nearest goblin with melee",
              "Alho attacks the nearest goblin.  Sho attacks the nearest goblin to her")
    class ReplayTransport:
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            human=ctx["request"]["operation"]=="HUMAN"
            advance=human and ctx["request"]["original_player_text"]==commands[0]
            orders=[]
            for actor in ctx["actors"]:
                ident=actor["actor_id"]
                if human:
                    weapon=next(o["weapon_ref"] for o in actor["options"] if o["action"]=="ATTACK_MELEE")
                    order=MovementOrder(ident,"ATTACK_MELEE",weapon,explicit[ident] if advance else None,
                        "EXPLICIT",None,None,approach=advance)
                else:
                    opt=next(o for o in actor["options"] if o["action"]=="ATTACK_MELEE")
                    order=MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],None,"AGENT",None,None,approach=True)
                orders.append(order_dict(order,movement_enabled=True))
            result={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(result)}]}]}
    class VerifiedOrdinaryModifierDouble:
        def interpret(self,ctx):
            return ModifierDecision(ctx,"NO_MODIFIER","Controlled ordinary attack oracle",(),contract="melee-v4")
    agent=PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(
        OpenAIResponsesPolicy(api_key="test-only",model="configured-test-model",transport=ReplayTransport())))
    # A constant low roll makes all attacks miss and isolates movement/targeting
    # from damage, mortality and morale. Initiative outcomes use the reported
    # BON faces, injected before each round, not a fixed count of attack dice.
    from aidm.combat.dice import SystemRandomSource, SourceFace
    class RoundDice(SystemRandomSource):
        def __init__(self): self.values=[]
        def roll_sequence(self,sides):
            return tuple(SourceFace(self.values.pop(0) if self.values else 1) for _ in sides)
    dice=RoundDice()
    svc=CombatSessionService(whole_party=True,party_plan_agent=agent,intent_policy=NarrationPolicy(),
        roll_source_factory=lambda:dice,battle_fixtures=(fixture,),require_authoritative_rules=True,
        fixture_modifier_policy=VerifiedOrdinaryModifierDouble())
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        engine=svc._sessions["s1"].engine
        for index,(faces,command) in enumerate(zip(((5,4),(4,4),(1,2)),commands),1):
            dice.values=list(faces)
            before=len(engine.journal())
            result=declare(client,view,command,ident=f"bon-replay-{index}")
            assert result["combat"]["current_round"]==index+1,result
            assert not engine._blocked_reason
            events=engine.journal()[before:]
            attacks=[e for e in events if e.kind=="MELEE_RESOLVED"]
            skips=[e for e in events if e.kind=="NO_LEGAL_MELEE_TARGET"]
            assert attacks and any(e.actor_id not in explicit for e in attacks)
            assert not any(e.kind=="ACTION_HELD" for e in events)
            assert len(attacks)+len(skips)==len(fixture.definition.members)
            assert len({e.actor_id for e in attacks+skips})==len(fixture.definition.members)
            if index==1:
                assert all(any(e.actor_id==ident and e.details["target_id"]==target for e in attacks)
                           for ident,target in explicit.items())
            else:
                assert not any(e.kind=="MOVEMENT_RESOLVED" and e.actor_id in explicit
                               and e.details["actual_feet"]>0 for e in events)
            view=result["combat"]
        assert engine.clock_runtime.player_clock()["completed_combat_rounds"]==3


def test_dead_rule_exact_profile_selection_and_revision_guard():
    reader=MovementProfileReader(dead_rule=True)
    p=RuleProfileRepository(reader).load("AIDM_BASIC_APPROVED","v1.2")
    assert require_movement_profile(p)=="MentzerBECMI:AIDM_BASIC_APPROVED:v1.2"
    assert p.require("HR-009","v1.1").selected_value["dead_combatants"]["retain_body_position"] is True
    assert "dead_combatants" not in profile().require("HR-009","v1.0").selected_value
    bad=next(r for r in reader.rows if r["RuleId"]=="HR-009")
    bad["Revision"]="v1.0"
    with pytest.raises(CatalogueError): RuleProfileRepository(reader).load("AIDM_BASIC_APPROVED","v1.2")


@pytest.mark.parametrize("faces",[(6,3),(3,6),(4,4)])
@pytest.mark.parametrize("dead_rule",[False,True])
def test_committed_casualty_retains_body_and_refreshes_occupancy(faces,dead_rule):
    from aidm.combat.engine import CombatCommand
    fixture=offline_reviewed_battle(dead_rule=dead_rule)
    dice=FixedRollSource((*faces,20,8,*([1]*16)))
    service=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),require_authoritative_rules=True)
    e=service._fresh_encounter("death-check",fixture.fixture_id).engine
    actor=e.definition.party.members[0]
    foe=e.definition.opposing_forces[0].side.members[0]
    attacker,target=actor.encounter_actor_id,foe.encounter_actor_id
    # Only the declared attacker acts; remaining combatants hold. Tied
    # damage must not remove occupancy until the simultaneous exchange commits.
    intents=tuple(e.preflight_attack(a.encounter_actor_id,
        "ATTACK_MELEE" if a.encounter_actor_id==attacker else "HOLD",
        "flail" if a.encounter_actor_id==attacker else None,
        provenance="EXPLICIT" if a.controller.value=="HUMAN" else "AGENT") for a in e.definition.members)
    e.accept_managed_round(intents,{a.encounter_actor_id:target if a.encounter_actor_id==attacker else None
        for a in e.definition.members},original_text="fixture advance",correlation_id="death-test",
        moves=(MoveIntent(attacker,(20,0,0)),))
    graph=e.spatial_provider
    corpse=next(n for n in graph.snapshot().nodes if n.entity_id==target)
    for i in range(len(e.definition.members)):
        d=e.next_decision()
        assert d is not None
        kind=e.declared_action(d.actor_id)
        e.submit(CombatCommand("death-"+str(i),e.session_id,d.actor_id,d.version,d.token,
            kind,target if d.actor_id==attacker else None))
        if d.actor_id==attacker and faces[0]==faces[1]:
            assert not e._is_dead(target)
            assert target not in graph._scene.nonblocking_actor_ids
        if e._is_dead(target) and faces[0]!=faces[1]:
            assert (target in graph._scene.nonblocking_actor_ids)==dead_rule
            break
    if faces[0]==faces[1]:
        e.next_decision()
    assert e._is_dead(target)
    assert (target in graph._scene.nonblocking_actor_ids)==dead_rule
    assert next(n for n in graph.snapshot().nodes if n.entity_id==target)==corpse
    assert not e._melee_eligible(attacker,target)
    assert target not in e.legal_intent_targets(e.preflight_attack(attacker,"ATTACK_MELEE","flail"),prospective=True)
    # Nearest is calculated against living opponents even when an obsolete
    # candidate list still contains the closer body.
    assert e.nearest_target(attacker,(target,)) is None
    living=tuple(a.encounter_actor_id for a in e.definition.opposing_forces[0].side.members
                 if a.encounter_actor_id!=target and not e._is_dead(a.encounter_actor_id))
    if dead_rule:
        from math import dist
        positions={n.entity_id:(n.x_ft,n.y_ft,n.z_ft) for n in graph.snapshot().nodes}
        assert all(dist(positions[attacker],positions[target])<dist(positions[attacker],positions[t])
                   for t in living)
        visible=tuple(t for t in living if graph.get_facts(attacker,t).has_line_of_sight)
        assert visible
        assert e.nearest_target(attacker,(target,*living))==min(visible,
            key=lambda t:dist(positions[attacker],positions[t]))



def test_readback_v12_preserves_previous_profile_and_selects_only_new_occupancy():
    previous,calls=receipt_reader()
    new=MovementProfileReader(dead_rule=True)
    def query(sql,params):
        if sql in (RULE_PROFILE_SQL,RULE_SELECTION_SQL) and params[-1]=="v1.2":
            return new(sql,params)
        return previous(sql,params)
    result=receipt.readback(query,profile_revision="v1.2")
    assert result["profile"]["revision"]=="v1.2"
    assert [x["count"] for x in result["historical_profiles"]]==[2,7,13]
    assert len(result["profile"]["decisions"])==13
    assert [d["revision"] for d in result["profile"]["decisions"] if d["rule_id"]=="HR-009"]==["v1.1"]
    with pytest.raises(CatalogueError): receipt.readback(query,profile_revision="v1.3")
