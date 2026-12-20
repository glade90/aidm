"""DES-018.7 movement oracles; explicit synthetic inputs, no provider or SQL."""
from dataclasses import replace
import pytest
from aidm.geometry import SpatialError, SpatialSnapshot, InanimateDungeonObject, ObjectFootprint
from aidm.computed_geometry import ComputedSpatialProvider, PROVENANCE, CONTACT_FT, ObjectOptics
from aidm.movement import MovementAllowance, MoveIntent, footprint_gap
from aidm.combat.test.test_computed_geometry import node, actor, make, PROFILE, SOURCE

def scene(rows, *, objects=(), shapes=None, complete=True):
    actors=tuple(actor(n.entity_id,d1=5,d2=5) for n in rows if n.kind=="actor") if shapes is None else shapes
    _,snap,spec=make(rows,objects=objects,actors=actors,
                    optics=tuple(ObjectOptics(o.object_id,SOURCE,True) for o in objects),
                    complete=complete)
    return ComputedSpatialProvider(snap,replace(spec,contact_melee=True))

def grant(id, feet=40, round=1, profile=PROFILE):
    return MovementAllowance(id,round,feet,SOURCE,profile)

def move(g,*intents,grants=None,version=1,round=1):
    if grants is None: grants=tuple(grant(i.actor_id) for i in intents)
    return g.move_batch(intents,grants,expected_version=version,round_index=round)

def at(g,id):
    return next(n for n in g.snapshot().nodes if n.entity_id==id)

def test_tie_meets_at_first_contact_and_refreshes_all_pairs():
    g=scene((node("a",0),node("b",25),node("c",0,20)))
    assert g.get_facts("a","b").melee_eligible is False
    old=g.get_facts("c","b")
    a,b=move(g,MoveIntent("a",(25,0,0)),MoveIntent("b",(0,0,0)))
    assert a.actual_feet==pytest.approx(10) and b.actual_feet==pytest.approx(10)
    assert a.stopped_at_contact and b.stopped_at_contact
    assert at(g,"a").x_ft==pytest.approx(10) and at(g,"b").x_ft==pytest.approx(15)
    assert g.get_facts("a","b").melee_eligible is True
    assert g.get_facts("c","b").distance_ft!=old.distance_ft
    assert g.get_facts("c","b").graph_snapshot_version==2
    before=g.snapshot()
    with pytest.raises(SpatialError): move(g,MoveIntent("a",(0,0,0)))
    assert g.snapshot() is before

def test_unequal_speed_and_cascading_third_actor():
    g=scene((node("a",0),node("b",25),node("c",-20)))
    a,b,c=move(g,MoveIntent("a",(20,0,0)),MoveIntent("b",(15,0,0)),MoveIntent("c",(20,0,0)))
    assert a.stopped_at_contact and b.stopped_at_contact and c.stopped_at_contact
    assert at(g,"a").x_ft==pytest.approx(40/3)
    assert at(g,"b").x_ft-at(g,"a").x_ft==pytest.approx(5)
    assert at(g,"a").x_ft-at(g,"c").x_ft==pytest.approx(5)

def test_stationary_contact_then_departure_and_unobstructed_move():
    g=scene((node("a",0),node("b",10)))
    a,=move(g,MoveIntent("a",(20,0,0)))
    assert a.actual_feet==pytest.approx(5)
    a,=move(g,MoveIntent("a",(-5,0,0)),version=2)
    assert a.actual_feet==pytest.approx(10) and not a.stopped_at_contact
    assert g.get_facts("a","b").melee_eligible is False

def test_ellipse_orientation_and_swept_obstacle():
    shapes=(actor("a",d1=6,d2=2,angle=90),actor("b",d1=4,d2=2,angle=0))
    g=scene((node("a",0),node("b",10)),shapes=shapes)
    a,=move(g,MoveIntent("a",(15,0,0)))
    assert a.actual_feet==pytest.approx(7,abs=1e-7)
    assert a.stopped_at_contact
    assert footprint_gap((0,0),shapes[0],(3,0),shapes[1])==pytest.approx(0,abs=1e-9)
    o=InanimateDungeonObject("box","crate","crate.v1",SOURCE,footprint=ObjectFootprint(2,4,2),solid=True)
    g=scene((node("a",0),node("box",10,kind="object")),objects=(o,))
    a,=move(g,MoveIntent("a",(20,0,0)))
    assert a.actual_feet==pytest.approx(6.5,abs=1e-7) and a.stopped_at_contact

@pytest.mark.parametrize("dest,feet,maneuver",[((301,0,0),400,"NORMAL"),((1,0,1),40,"NORMAL"),((11,0,0),10,"NORMAL"),((6,0,0),10,"FIGHTING_WITHDRAWAL")])
def test_invalid_path_is_atomic(dest,feet,maneuver):
    g=scene((node("a",0),node("b",50)))
    before=g.snapshot()
    with pytest.raises(SpatialError): move(g,MoveIntent("a",dest,maneuver),grants=(grant("a",feet),))
    assert g.snapshot() is before

@pytest.mark.parametrize("grants", [(),(grant("a",round=2),),(grant("a",profile="foreign"),),(grant("a"),grant("a"))])
def test_missing_stale_or_duplicate_authority(grants):
    g=scene((node("a",0),node("b",50)))
    before=g.snapshot()
    with pytest.raises(SpatialError): move(g,MoveIntent("a",(5,0,0)),grants=grants)
    assert g.snapshot() is before

def test_noop_withdrawal_and_invalid_declarations():
    g=scene((node("a",0),node("b",50)))
    a,=move(g,MoveIntent("a",(0,0,0)),grants=(grant("a",0),))
    assert a.actual_feet==0 and g.snapshot().graph_snapshot_version==1
    a,=move(g,MoveIntent("a",(5,0,0),"FIGHTING_WITHDRAWAL"),grants=(grant("a",10),))
    assert a.actual_feet==5
    for args in [("",(0,0,0)),("a",(float("nan"),0,0)),("a",(0,0,0),"BAD")]:
        with pytest.raises(SpatialError): MoveIntent(*args)
    with pytest.raises(SpatialError): grant("a",-1)
    with pytest.raises(SpatialError): move(g,MoveIntent("a",(6,0,0)),MoveIntent("a",(7,0,0)),version=2)

def test_unknown_and_overlapping_scene_fails_closed():
    for g in (scene((node("a",0),node("b",2))),scene((node("a",0),node("b",20)),complete=False),
              scene((node("a",0),node("b",20,z=1))),
              scene((node("a",0),node("b",20)),shapes=(actor("a"),))):
        before=g.snapshot()
        with pytest.raises(SpatialError): move(g,MoveIntent("a",(1,0,0)))
        assert g.snapshot() is before


from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseKind, SurpriseResult, canonical_dice_kit
from aidm.combat.fixtures import canonical_computed_scene
from aidm.combat.initiative import melee_intent
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile, PrototypeReferenceProvider

def movement_engine(faces, *, retreat=False, invalid=False, tied=False, detour=False):
    base=canonical_computed_scene().encounter
    profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True,stationary_fixture=False)
    bg=base.battleground
    snap=replace(bg.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=20) if n.entity_id.startswith("orc-") else n
        for n in bg.spatial_snapshot.nodes))
    if detour:
        snap=replace(snap,nodes=tuple(replace(n,x_ft=10,y_ft=0) if n.entity_id=="evro"
                                      else n for n in snap.nodes))
    spec=replace(bg.computed_scene,reach=(),contact_melee=True)
    d=replace(base,battleground=replace(bg,spatial_snapshot=snap,computed_scene=spec))
    provider=PrototypeReferenceProvider()
    intents=tuple(melee_intent(provider,a,profile,"ATTACK_MELEE" if a.encounter_actor_id=="alho" else "HOLD") for a in d.members)
    moves=(MoveIntent("alho",(15,0,0) if retreat else (40 if invalid else 18,0,0),"RETREAT" if retreat else "NORMAL"),)
    if detour:
        moves=(MoveIntent("alho",(18,0,0),approach_target="orc-01"),)
    if tied:
        moves+=(MoveIntent("orc-01",(0,0,0)),)
    grants=tuple(MovementAllowance(i.actor_id,1,40,SOURCE,profile.profile_id) for i in moves)
    src=FixedRollSource(faces)
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","test",profile.profile_id),
        roller=DiceRoller(src),dice=canonical_dice_kit(d),profile=profile,session_id="movement-test",
        round_intentions=lambda _:intents,round_movement=lambda _:(moves,grants))
    return e,src

@pytest.mark.parametrize("faces,tied",[((6,3,20,1),False),((4,4,20,1),True)])
def test_engine_moves_before_attack_and_preserves_single_attack(faces,tied):
    e,s=movement_engine(faces,tied=tied)
    d=e.next_decision()
    assert d is not None and d.actor_id=="alho"
    assert "orc-01" in d.allowed_targets
    assert s.cursor==2
    commits=[x for x in e.journal() if x.kind=="MOVEMENT_COMMITTED"]
    assert len(commits)==1
    assert commits[0].details["graph_snapshot_version"]==2
    e.submit(CombatCommand("attack",e.session_id,d.actor_id,d.version,d.token,"ATTACK_MELEE","orc-01"))
    assert s.cursor==4
    assert len([x for x in e.journal() if x.kind=="MOVEMENT_COMMITTED"])==1

@pytest.mark.parametrize("kwargs",[{"retreat":True},{"invalid":True}])
def test_engine_rejects_illegal_movement_without_graph_write(kwargs):
    e,s=movement_engine((6,3),**kwargs)
    snap=e.spatial_provider.snapshot()
    assert e.next_decision() is None and e._blocked_reason
    assert e.spatial_provider.snapshot() is snap and e.version==0
    assert not any(x.kind=="MOVEMENT_COMMITTED" for x in e.journal())


from datetime import datetime
from pathlib import Path
import json
import re
from aidm.catalogue import CatalogueError
from aidm.rule_profiles import RuleDecision
from aidm.movement import fixture_encumbrance_allowance

def ri003():
    # Actual checked-in approved/persisted decision row, not a second rate table.
    sql=(Path(__file__).resolve().parents[3]/"Database/tables/migrations/RuleDecisions_Movement_20261213_v1_0_0.sql").read_text(encoding="utf-8")
    row=next(line for line in sql.splitlines() if line.startswith("(N'MentzerBECMI',N'RI-003'"))
    fields=re.findall(r"N'((?:''|[^'])*)'",row)
    fields[10]=datetime.strptime(fields[10],"%Y%m%d").date().isoformat()
    fields[11]=datetime.strptime(fields[11],"%Y%m%d").date().isoformat()
    return RuleDecision(*fields)

@pytest.mark.parametrize("coins,feet",[(0,40),(400,40),(401,30),(800,30),(801,20),
    (1200,20),(1201,10),(1600,10),(1601,5),(2400,5),(2401,0)])
def test_fixture_encumbrance_exact_approved_row(coins,feet):
    grant=fixture_encumbrance_allowance("a",1,coins,ri003(),PROFILE)
    assert grant.feet==feet and grant.source_ref=="RI-003@v1.0"

def test_invalid_rate_source_and_mock_input():
    decision=ri003()
    for coins in (-1,True,2.5):
        with pytest.raises(SpatialError):
            fixture_encumbrance_allowance("a",1,coins,decision,PROFILE)
    for field,value in (("rate_unit","MILES"),("bands",[]),("bands",[{"max_cn":100,"feet":10},{"max_cn":None,"feet":5}])):
        selected=decision.selected_value
        selected[field]=value
        with pytest.raises(CatalogueError):
            replace(decision,selected_json=json.dumps(selected))

def defence_engine(faces, *, approach=True, tie=False, delayed=True, defend_moves=False, fragile=False):
    initial,_=movement_engine(())
    base=initial.definition
    # Explicit test-only AC is required because the old canonical attacker
    # fixture does not establish Alho's defensive equipment.
    a=replace(base.party.members[0],armor_class_source=3,
              hp_current=1 if fragile else base.party.members[0].hp_current)
    base=replace(base,party=replace(base.party,side=replace(base.party.side,members=(a,*base.party.members[1:]))))
    profile=initial.profile
    provider=PrototypeReferenceProvider()
    intents=tuple(melee_intent(provider,a,profile,
        "ATTACK_MELEE" if a.encounter_actor_id in ("alho","orc-01") else "HOLD",
        inherent_delay_source="fixture.approved.delay" if a.encounter_actor_id=="orc-01" and delayed else None)
        for a in base.members)
    moves=(MoveIntent("alho",(1 if defend_moves else 0,0,0),"DEFEND_POSITION"),)
    if approach:
        moves+=(MoveIntent("orc-01",(0,0,0)),)
    grants=tuple(MovementAllowance(i.actor_id,1,40,SOURCE,profile.profile_id) for i in moves)
    src=FixedRollSource(faces)
    e=CombatEngine(base,surprise=SurpriseResult(SurpriseKind.NONE,base.encounter_id,"ENCOUNTER_AGENT","test",profile.profile_id),
        roller=DiceRoller(src),dice=canonical_dice_kit(base),profile=profile,session_id="defence-test",
        round_intentions=lambda _:intents,round_movement=lambda _:(moves,grants) if _==1 else ((),()))
    return e,src

@pytest.mark.parametrize("faces",[(6,3,1,1),(4,4,1,1)])
def test_reserved_defender_yields_even_to_delayed_approacher(faces):
    e,s=defence_engine(faces)
    acted=[]
    for i in range(6):
        d=e.next_decision()
        assert d is not None
        ident=d.actor_id
        target={"alho":"orc-01","orc-01":"alho"}.get(ident)
        e.submit(CombatCommand("defence-"+ident,e.session_id,ident,d.version,d.token,
                               "ATTACK_MELEE" if target else "HOLD",target))
        acted.append(ident)
    assert acted.index("orc-01")<acted.index("alho")
    assert s.cursor==4 and acted.count("alho")==1

def test_defence_no_contact_expires_without_attack_or_dice():
    e,s=defence_engine((6,3),approach=False)
    # The unrelated ordinary attack is not part of this expiry oracle.
    e._round_intentions=lambda _:tuple(replace(i,action="HOLD",weapon_ref=None,hands_required=None,
        inherent_delay_source=None) if i.actor_id=="orc-01" else i
        for i in defence_engine(() ,approach=False)[0]._round_intentions(1))
    for _ in range(5):
        d=e.next_decision()
        assert d is not None and d.actor_id!="alho"
        e.submit(CombatCommand("hold-"+d.actor_id,e.session_id,d.actor_id,d.version,d.token,"HOLD"))
    assert e.next_decision() is None
    assert any(x.kind=="DEFENCE_EXPIRED" and x.actor_id=="alho" for x in e.journal())
    assert s.cursor==2

def test_defence_cannot_move_or_consume_initiative_on_invalid_order():
    e,s=defence_engine((6,3),defend_moves=True)
    before=e.spatial_provider.snapshot()
    assert e.next_decision() is None and e._blocked_reason and s.cursor==0
    assert e.spatial_provider.snapshot() is before

from aidm.combat.party_plan import MovementOrder, order_dict, parse_proposal, PlanError
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_party_plan import Transport, NarrationPolicy, start, declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.web.app import create_chat_app
from aidm.config import load_config
from fastapi.testclient import TestClient

def movement_plan(*orders):
    return {"status":"PLAN","orders":[order_dict(o,movement_enabled=True) for o in orders],
            "clarify_actor":None,"message":None}

def managed_order(ident, *, agent=False, weapon=None, target=None, destination=None, maneuver="NORMAL"):
    return MovementOrder(ident,"ATTACK_MELEE" if weapon else "HOLD",weapon,target,
        "AGENT" if agent else "EXPLICIT",None,None,
        movement=None if destination is None else MoveIntent(ident,destination,maneuver),
        tactical_reason="Deliberate guard or reposition for this test." if agent and not weapon else None)

def test_movement_schema_and_managed_player_monster_commit_clock_and_replay():
    initial,_=movement_engine(())
    humans=movement_plan(managed_order("alho",weapon="flail",target="orc-01",destination=(18,0,0)),
                         managed_order("sho-rembo"))
    ally=movement_plan(managed_order("evro",agent=True))
    monsters=movement_plan(managed_order("orc-01",agent=True),
        managed_order("orc-02",agent=True,destination=(10,5,0)),managed_order("orc-03",agent=True))
    transport=Transport([humans,ally,monsters])
    source=FixedRollSource((6,3,1))
    profile=initial.profile
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        prototype_encounter=initial.definition,rule_profile_factory=lambda:profile,
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:source,
        movement_allowance_factory=lambda definition:lambda r:tuple(
            fixture_encumbrance_allowance(a.encounter_actor_id,r,400,ri003(),profile.profile_id)
            for a in definition.members))
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
                        combat_session_handler=svc)
    with TestClient(app) as client:
        v=start(client)
        engine=svc._sessions["s1"].engine
        clock_before=engine.clock_runtime.player_clock()
        reply=declare(client,v,"Alho advances and attacks Orc 1; Sho holds.")
        assert reply["combat"]["current_round"]==2
        assert source.cursor==3 and len(transport.calls)==3
        assert at(engine.spatial_provider,"alho").x_ft==18
        assert at(engine.spatial_provider,"orc-02").x_ft==10
        journal=engine.journal()
        assert len([x for x in journal if x.kind=="MOVEMENT_COMMITTED"])==2
        assert len([x for x in journal if x.kind=="MELEE_RESOLVED"])==1
        assert engine.clock_runtime.player_clock()["completed_combat_rounds"]==1
        assert engine.clock_runtime.player_clock()["elapsed_game_seconds"]-clock_before["elapsed_game_seconds"]==10
        for call in transport.calls:
            schema=call["text"]["format"]["schema"]
            assert "movement" in schema["properties"]["orders"]["items"]["required"]
        ctx=json.loads(transport.calls[2]["input"])
        assert {row["actor_id"] for row in ctx["actors"]}=={"orc-01","orc-02","orc-03"}
        assert "evro" not in {row["actor_id"] for row in ctx["actors"]}
        assert ctx["movement_mode"]=="SYNTHETIC_FIXTURE"
        assert ctx["request"]["original_player_text"]=="" and ctx["accepted_history"]==[]
        before=engine.snapshot(),engine.spatial_provider.snapshot(),source.cursor
        assert declare(client,v,"replay")["status"]=="BLOCKED"
        assert before==(engine.snapshot(),engine.spatial_provider.snapshot(),source.cursor)

def test_movement_proposal_cannot_leak_into_stationary_contract():
    row=movement_plan(managed_order("alho",destination=(1,0,0)))
    assert parse_proposal(json.dumps(row),movement_enabled=True).orders[0].movement.destination==(1,0,0)
    with pytest.raises(PlanError): parse_proposal(json.dumps(row))
    row["orders"][0]["movement"]["destination"]=[1,2]
    with pytest.raises(PlanError): parse_proposal(json.dumps(row),movement_enabled=True)


from aidm.combat.missile_fixtures import missile_test_battle, test_intentions as missile_intentions
from aidm.combat.missile import shot_facts
from aidm.combat.rules_reference import UnsupportedRule

def moving_missile_engine(*, mobility=True, no_cover=True):
    fixture,missiles=missile_test_battle()
    base=fixture.definition
    profile=replace(fixture.profile,stationary_fixture=False)
    ground=base.battleground
    ref=canonical_computed_scene().encounter.battleground
    positions=tuple(replace(n,area_id=ground.area.area_id,x_ft=30 if n.entity_id.startswith("orc-") else 0)
                    for n in ref.spatial_snapshot.nodes)
    snap=replace(ref.spatial_snapshot,nodes=positions)
    spec=replace(ref.computed_scene,profile_ref=profile.profile_id,reach=(),contact_melee=True,
                 open_space_no_cover=no_cover,upper=(60,30,10))
    definition=replace(base,battleground=replace(ground,spatial_snapshot=snap,computed_scene=spec))
    src=FixedRollSource((6,3,1))
    move=MoveIntent("sho-rembo",(10,10,0))
    grants=(MovementAllowance("sho-rembo",1,20,SOURCE,profile.profile_id),)
    e=CombatEngine(definition,surprise=SurpriseResult(SurpriseKind.NONE,definition.encounter_id,"ENCOUNTER_AGENT","test",profile.profile_id),
        roller=DiceRoller(src),dice=fixture.dice,profile=profile,session_id="move-missile",
        round_intentions=lambda r:missile_intentions(definition,profile,r),missile_scene=missiles,
        round_movement=lambda r:((move,),grants),
        fixture_target_immobile=(lambda r,t:False) if mobility else None)
    return e,src

def test_movement_then_missile_uses_new_graph_and_one_ammo():
    e,s=moving_missile_engine()
    d=e.next_decision()
    assert d is not None and d.actor_id=="sho-rembo" and "orc-03" in d.allowed_targets
    assert at(e.spatial_provider,"sho-rembo").x_ft==10
    assert e.spatial_provider.get_facts("sho-rembo","orc-03").distance_ft==20
    assert e.spatial_provider.get_facts("sho-rembo","orc-03").cover_penalty==0
    e.submit(CombatCommand("shot",e.session_id,d.actor_id,d.version,d.token,"ATTACK_MISSILE","orc-03"))
    assert s.cursor==3 and e.ammunition_snapshot()[("sho-rembo","shortbow")]==3
    assert len([x for x in e.journal() if x.kind=="MISSILE_RESOLVED"])==1
    assert next(x.seq for x in e.journal() if x.kind=="MOVEMENT_COMMITTED")<next(
        x.seq for x in e.journal() if x.kind=="MISSILE_RESOLVED")

@pytest.mark.parametrize("kwargs",[{"mobility":False},{"no_cover":False}])
def test_moving_missile_missing_authority_fails_closed(kwargs):
    e,s=moving_missile_engine(**kwargs)
    d=e.next_decision()
    assert d is not None and d.actor_id!="sho-rembo"
    assert s.cursor==2 and e.ammunition_snapshot()[("sho-rembo","shortbow")]==4
    assert any(x.kind=="NO_LEGAL_MISSILE_TARGET" for x in e.journal())

def test_defender_incapacitated_by_approacher_does_not_attack():
    e,s=defence_engine((6,3,20,1),fragile=True)
    for i in range(5):
        d=e.next_decision()
        assert d is not None and d.actor_id!="alho"
        target="alho" if d.actor_id=="orc-01" else None
        e.submit(CombatCommand("before-"+d.actor_id,e.session_id,d.actor_id,d.version,d.token,
            "ATTACK_MELEE" if target else "HOLD",target))
    assert e.snapshot()["hp"]["alho"]==0
    assert e.next_decision() is None
    assert any(x.kind=="INCAPACITATED_SKIP" and x.actor_id=="alho" for x in e.journal())
    assert s.cursor==4

def test_defend_movement_and_magic_unsupported_in_stationary_contract():
    for action in ("CAST_SPELL","DEFEND_POSITION"):
        row=movement_plan(managed_order("alho"))
        row["orders"][0]["action"]=action
        with pytest.raises(PlanError):
            parse_proposal(json.dumps(row),movement_enabled=True)


from aidm.combat.fixtures import canonical_movement_scene

def test_owner_approved_character_footprints_in_separate_fixture():
    fixture=canonical_movement_scene()
    scene=fixture.encounter.battleground.computed_scene
    assert scene.contact_melee and not scene.reach
    shapes={a.actor_id:a for a in scene.actors}
    assert [(shapes[k].d1_ft,shapes[k].d2_ft,shapes[k].height_ft) for k in
            ("alho","evro","sho-rembo")]==[(5,5,5.5),(5,5,6.5),(5,5,3)]
    assert shapes["sho-rembo"].short_exception is True
    graph=fixture.encounter.battleground.spatial_provider()
    grants=tuple(MovementAllowance(k,1,40,SOURCE,scene.profile_ref) for k in ("alho","orc-01"))
    receipts=graph.move_batch((MoveIntent("alho",(25,0,0)),MoveIntent("orc-01",(0,0,0))),grants,
        expected_version=1,round_index=1)
    assert [r.actual_feet for r in receipts]==pytest.approx([10,10])
    assert graph.get_facts("alho","orc-01").melee_eligible is True

@pytest.mark.parametrize("maneuver,action",[("FIGHTING_WITHDRAWAL","ATTACK_MELEE"),("RETREAT","HOLD")])
def test_maneuver_round_integration(maneuver,action):
    initial,_=movement_engine(())
    base=initial.definition
    ground=base.battleground
    pos={"orc-01":(2,0),"orc-02":(-4,2)}
    snap=replace(ground.spatial_snapshot,nodes=tuple(replace(n,x_ft=pos[n.entity_id][0],y_ft=pos[n.entity_id][1])
         if n.entity_id in pos else n for n in ground.spatial_snapshot.nodes))
    definition=replace(base,battleground=replace(ground,spatial_snapshot=snap))
    profile=initial.profile
    intents=tuple(melee_intent(PrototypeReferenceProvider(),a,profile,
        action if a.encounter_actor_id=="alho" else "HOLD") for a in definition.members)
    move=MoveIntent("alho",(-4,0,0),maneuver)
    grants=(MovementAllowance("alho",1,8,SOURCE,profile.profile_id),)
    src=FixedRollSource((6,3,1))
    e=CombatEngine(definition,surprise=SurpriseResult(SurpriseKind.NONE,definition.encounter_id,"ENCOUNTER_AGENT","test",profile.profile_id),
        roller=DiceRoller(src),dice=canonical_dice_kit(definition),profile=profile,session_id="withdrawal-test",
        round_intentions=lambda _:intents,round_movement=lambda _:((move,),grants))
    d=e.next_decision()
    assert d.actor_id=="alho" and at(e.spatial_provider,"alho").x_ft==pytest.approx(-4)
    e.submit(CombatCommand("maneuver",e.session_id,d.actor_id,d.version,d.token,action,
                           "orc-02" if action=="ATTACK_MELEE" else None))
    assert src.cursor==(3 if action=="ATTACK_MELEE" else 2)
    assert len([x for x in e.journal() if x.kind=="MELEE_RESOLVED"])==(1 if action=="ATTACK_MELEE" else 0)
    assert any(x.kind=="MOVEMENT_RESOLVED" and x.actor_id=="alho" for x in e.journal())


def test_approach_preview_is_read_only_and_respects_contact_and_allowance():
    g=scene((node("a",0),node("b",25),node("c",0,20)))
    old=g.snapshot()
    for feet,destination in ((20,(20,0,0)),(40,(20,0,0)),(10,(10,0,0)),(0,(0,0,0))):
        r=g.preview_approach("a","b",(grant("a",feet),),expected_version=1,round_index=1)
        assert r.destination==pytest.approx(destination)
        assert r.actual_feet<=feet
        assert g.snapshot() is old
    with pytest.raises(SpatialError):
        g.preview_approach("a","b",(grant("a"),),expected_version=2,round_index=1)
    with pytest.raises(SpatialError):
        g.preview_approach("a","unknown",(grant("a"),),expected_version=1,round_index=1)

def test_approach_preview_intervening_creature_and_diagonal_budget():
    g=scene((node("a",0),node("b",25),node("c",10)))
    r=g.preview_approach("a","b",(grant("a"),),expected_version=1,round_index=1)
    assert r.destination==pytest.approx((5,0,0))
    assert r.stopped_at_contact
    g=scene((node("a",0),node("b",25,25)))
    r=g.preview_approach("a","b",(grant("a",20),),expected_version=1,round_index=1)
    assert r.actual_feet<=20 and r.actual_feet==pytest.approx(20)
    assert g.snapshot().graph_snapshot_version==1

def test_tied_public_movement_receipts_use_actual_positions():
    e,_=movement_engine((4,4,20,1),tied=True)
    e.next_decision()
    actual=[x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED"]
    assert len(actual)==2
    for x in actual:
        assert x.details["destination"]==(at(e.spatial_provider,x.actor_id).x_ft,at(e.spatial_provider,x.actor_id).y_ft,at(e.spatial_provider,x.actor_id).z_ft)
        assert " -> " in x.public_message
        assert x.details["actual_feet"]<20


def test_alternate_approach_improves_on_obstructed_direct_path_and_is_cached():
    from math import hypot
    g=scene((node("a",0),node("b",25),node("block",10)))
    grants=(grant("a",40),)
    before=g.snapshot()
    direct=g.preview_approach("a","b",grants,expected_version=1,round_index=1)
    best=g.best_approach("a","b",grants,expected_version=1,round_index=1)
    assert direct.destination==pytest.approx((5,0,0))
    assert best.actual_feet<=40
    assert hypot(best.destination[0]-25,best.destination[1]) < hypot(direct.destination[0]-25,direct.destination[1])
    assert g.snapshot() is before
    assert g.best_approach("a","b",grants,expected_version=1,round_index=1) is best
    committed,=g.move_batch((MoveIntent("a",best.destination,approach_target="b",waypoints=best.waypoints),),grants,expected_version=1,round_index=1)
    assert committed.destination==pytest.approx(best.destination)
    assert not g._approach_cache
    assert g.snapshot().graph_snapshot_version==2
    with pytest.raises(SpatialError):
        g.best_approach("a","b",grants,expected_version=1,round_index=1)

def test_full_precision_diagonal_contact_consistent_both_directions():
    from math import hypot
    g=scene((node("a",0),node("b",17,11)))
    grants=(grant("a",40),)
    path=g.best_approach("a","b",grants,expected_version=1,round_index=1)
    receipt,=g.move_batch((MoveIntent("a",path.destination),),grants,expected_version=1,round_index=1)
    assert receipt.destination==pytest.approx(path.destination,abs=1e-12)
    assert hypot(receipt.destination[0]-17,receipt.destination[1]-11)==pytest.approx(5,abs=1e-9)
    for a,b in (("a","b"),("b","a")):
        f=g.get_facts(a,b,expected_version=2)
        assert f.melee_eligible is True and f.has_line_of_sight is True
    # A distinct geometry version must never reuse a prior approach.
    assert not g._approach_cache


@pytest.mark.parametrize("diameters",[(5,5,5),(2,6,4),(4,2,8)])
def test_nonblocking_occupancy_preserves_corpse_position_and_living_obstacles(diameters):
    a,b,d=diameters
    g=scene((node("mover",0),node("body",10),node("opponent",25)),
        shapes=tuple(actor(k,d1=w,d2=w) for k,w in zip(("mover","body","opponent"),diameters)))
    assert g.get_facts("mover","opponent").has_line_of_sight is False
    old=g.best_approach("mover","opponent",(grant("mover"),),expected_version=1,round_index=1)
    pos=at(g,"body")
    assert g.refresh_nonblocking(frozenset(("body",)),expected_version=1).graph_snapshot_version==2
    assert at(g,"body")==pos and not g._approach_cache
    assert g.get_facts("mover","opponent").has_line_of_sight is True
    assert g.get_facts("mover","body").melee_eligible is False
    r=g.best_approach("mover","opponent",(grant("mover"),),expected_version=2,round_index=1)
    # A clear direct approach may travel less than an obstructed detour.
    assert r.destination==pytest.approx((25-(a+d)/2,0,0))
    assert r.stopped_at_contact and r.destination!=old.destination
    through,=move(g,MoveIntent("mover",(10,0,0)),version=2)
    assert through.actual_feet==pytest.approx(10) and at(g,"body")==pos
    assert not g.get_facts("mover","body").melee_eligible
    with pytest.raises(SpatialError):
        g.refresh_nonblocking(frozenset(),expected_version=3)
    with pytest.raises(SpatialError):
        move(g,MoveIntent("body",(11,0,0)),version=3)
    end,=move(g,MoveIntent("mover",(25,0,0)),version=3)
    assert end.stopped_at_contact and g.get_facts("mover","opponent").melee_eligible
    assert at(g,"body")==pos


@pytest.mark.parametrize("diameters",[(5,5,5),(2,4,8),(8,2,4)])
def test_nonblocking_projection_keeps_corpse_position_and_living_obstruction(diameters):
    # Generic distinct occupancy, no encounter-specific code.
    from aidm.computed_geometry import ActorFootprint
    from aidm.movement import footprint_gap
    d1,d2,d3=diameters
    g=scene((node("a",0),node("b",12),node("c",30)),
        shapes=tuple(ActorFootprint(k,"test.occupancy",d,d,0,6,False)
                     for k,d in zip(("a","b","c"),diameters)))
    before=g.snapshot()
    grant_a=(grant("a",40),)
    old=g.preview_approach("a","c",grant_a,expected_version=1,round_index=1)
    assert old.destination[0] < 12
    assert g.get_facts("a","c").has_line_of_sight is False
    g.best_approach("a","c",grant_a,expected_version=1,round_index=1)
    g.refresh_nonblocking(frozenset(("b",)),expected_version=1)
    assert g.snapshot().nodes==before.nodes
    assert not g._approach_cache
    assert g.snapshot().graph_snapshot_version==2
    assert g.get_facts("a","c",expected_version=2).has_line_of_sight is True
    assert g.get_facts("a","b").melee_eligible is False
    with pytest.raises(SpatialError):
        g.preview_approach("a","b",grant_a,expected_version=2,round_index=1)
    with pytest.raises(SpatialError):
        g.best_approach("a","c",grant_a,expected_version=1,round_index=1)
    # Ending exactly over the retained body is legal.
    receipt,=g.move_batch((MoveIntent("a",(12,0,0)),),grant_a,expected_version=2,round_index=1)
    assert receipt.actual_feet==12
    assert at(g,"b").x_ft==12
    assert g.get_facts("a","b").melee_eligible is False
    with pytest.raises(SpatialError):
        g.refresh_nonblocking(frozenset(),expected_version=3)
    # Next move can traverse the body but still stops at the living enemy.
    receipt,=g.move_batch((MoveIntent("a",(30,0,0)),),grant_a,expected_version=3,round_index=1)
    assert receipt.destination[0]==pytest.approx(30-(d1+d3)/2)
    assert g.get_facts("a","c").melee_eligible is True


@pytest.mark.parametrize("angle", [0,37,90])
def test_swept_axis_fast_rejection_agrees_with_exact_solver(angle,monkeypatch):
    import aidm.movement as movement
    sa,sb=actor("a",d1=6,d2=2,angle=angle),actor("b",d1=4,d2=2,angle=17)
    cases=[
        ((0,0),(30,10),(5,0),(0,0)),       # provably separated
        ((0,0),(10,0),(20,0),(0,0)),       # actual collision
        ((0,0),(10,2),(20,0),(0,0)),       # grazing/oblique
        ((0,0),(10,0),(12,0),(-5,0)),      # moving pair
        ((0,0),(20,20),(10,10),(0,0)),     # diagonal
    ]
    expected=[]
    for p,q,v,w in cases:
        expected.append(movement._contact(p,q,v,w,sa,sb,1.0))
    monkeypatch.setattr(movement,"_axis_separated",lambda *a,**k:False)
    exact=[movement._contact(p,q,v,w,sa,sb,1.0) for p,q,v,w in cases]
    assert expected==exact


def test_static_axis_separation_never_rejects_touch_or_overlap():
    from aidm.movement import _axis_separated
    a,b=actor("a",d1=6,d2=2,angle=90),actor("b",d1=4,d2=2)
    assert _axis_separated((0,0),(30,0),a,b)
    assert not _axis_separated((0,0),(3,0),a,b)
    assert not _axis_separated((0,0),(2,0),a,b)
    assert not _axis_separated((0,0),(3+CONTACT_FT/2,0),a,b)
    # A fast sweep crosses the separation interval, so exact solver must run.
    assert not _axis_separated((0,0),(30,0),a,b,(40,0),1)


@pytest.mark.parametrize("start",[(0,20),(-0.4335815634334855,14.116685178696954)])
def test_s25_recorded_approach_rounds_six_and_seven(start):
    # Independent checkpoint replays from 20261217-183624-258906ad323c.
    g=scene((node("sho",*start),node("evro",4.3308859455107,12.60015975648499),
             node("alho",6.045997542761989,3.2335302241354418),
             node("g4",6.690285758731819,8.191845733939392)))
    grants=(grant("sho",20),)
    direct=g.preview_approach("sho","g4",grants,expected_version=1,round_index=1)
    assert direct.contact_ids==("evro",)
    route=g.best_approach("sho","g4",grants,expected_version=1,round_index=1)
    assert route.waypoints and route.actual_feet<=20
    intent=MoveIntent("sho",route.destination,approach_target="g4",waypoints=route.waypoints)
    receipt,=move(g,intent,grants=grants)
    assert receipt==route
    assert g.snapshot().graph_snapshot_version==2
    facts=g.get_facts("sho","g4")
    assert facts.melee_eligible and facts.has_line_of_sight


def test_tied_collision_during_detour_cancels_remaining_legs():
    g=scene((node("a",0),node("b",20),node("other",10,10)))
    a,other=move(g,MoveIntent("a",(15,0,0),approach_target="b",waypoints=((0,10,0),(15,10,0))),
                 MoveIntent("other",(0,10,0)))
    assert a.contact_ids==("other",) and other.contact_ids==("a",)
    assert a.approach_target=="b" and not g.get_facts("a","b").melee_eligible
    assert a.actual_feet<25 and a.waypoints==((0,10,0),)
    assert g.snapshot().graph_snapshot_version==2


def test_no_budget_reset_at_bends():
    g=scene((node("a",0),node("b",20)))
    before=g.snapshot()
    with pytest.raises(SpatialError,match="Movement allowance exceeded"):
        move(g,MoveIntent("a",(15,0,0),approach_target="b",waypoints=((0,10,0),)),
             grants=(grant("a",20),))
    assert g.snapshot() is before


@pytest.mark.parametrize("initiative",[(6,3),(3,6),(4,4)])
def test_approach_around_ally_executes_one_melee_attack(initiative):
    e,source=movement_engine((*initiative,20,1),detour=True)
    decision=e.next_decision()
    for _ in range(5):
        assert decision is not None
        if decision.actor_id=="alho":
            break
        e.submit(CombatCommand("hold-"+decision.actor_id,e.session_id,decision.actor_id,
                               decision.version,decision.token,"HOLD",None))
        decision=e.next_decision()
    assert decision.actor_id=="alho" and "orc-01" in decision.allowed_targets
    assert source.cursor==2
    e.submit(CombatCommand("attack",e.session_id,"alho",decision.version,decision.token,
                           "ATTACK_MELEE","orc-01"))
    assert source.cursor==4
    committed=[x for x in e.journal() if x.kind=="MOVEMENT_COMMITTED"]
    assert len(committed)==1
    receipt=committed[0].details["receipts"][0]
    assert receipt["waypoints"] and receipt["approach_target"]=="orc-01"
    assert 18 < receipt["actual_feet"] <= 40


@pytest.mark.parametrize("sizes",[(2,4,6),(6,2,4),(5,5,5)])
def test_obstructed_approach_respects_each_footprint(sizes):
    g=scene((node("a",0),node("o",10),node("b",20)),
            shapes=tuple(actor(k,d1=w,d2=w) for k,w in zip("aob",sizes)))
    grants=(grant("a"),)
    r=g.best_approach("a","b",grants,expected_version=1,round_index=1)
    assert r.waypoints
    result,=move(g,MoveIntent("a",r.destination,approach_target="b",waypoints=r.waypoints))
    assert result.contact_ids==("b",)
    assert g.get_facts("a","b").melee_eligible and g.get_facts("a","b").has_line_of_sight


def test_solid_crate_detour_is_swept_before_commit():
    crate=InanimateDungeonObject("box","crate","crate.v1",SOURCE,
                                  footprint=ObjectFootprint(2,4,2),solid=True)
    g=scene((node("a",0),node("box",10,kind="object"),node("b",20)),objects=(crate,))
    grants=(grant("a"),)
    direct=g.preview_approach("a","b",grants,expected_version=1,round_index=1)
    assert direct.contact_ids==("box",)
    r=g.best_approach("a","b",grants,expected_version=1,round_index=1)
    assert r.waypoints
    result,=move(g,MoveIntent("a",r.destination,approach_target="b",waypoints=r.waypoints))
    assert result.contact_ids==("b",) and result.actual_feet>15
    assert g.get_facts("a","b").melee_eligible and g.get_facts("a","b").has_line_of_sight


def test_diagonal_shortfall_does_not_grant_contact():
    g=scene((node("a",0),node("b",25,10)))
    grants=(grant("a",20),)
    r=g.best_approach("a","b",grants,expected_version=1,round_index=1)
    result,=move(g,MoveIntent("a",r.destination,approach_target="b"),grants=grants)
    assert abs(result.actual_feet-20)<CONTACT_FT and not result.contact_ids
    assert not g.get_facts("a","b").melee_eligible
