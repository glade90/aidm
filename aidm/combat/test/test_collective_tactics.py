"""Controlled CB-02 transport; no live calls or SQL."""
from dataclasses import replace
from math import degrees
from types import SimpleNamespace
import json

import pytest

from aidm.combat.test.test_movement import movement_engine, movement_plan, managed_order, scene, node, grant
from aidm.combat.test.test_party_plan import Transport, NarrationPolicy, start, declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.session import CombatSessionService
from aidm.combat.party_plan import ask_plan, COLLECTIVE_SCHEMA, PlanError, ASSESSMENT_FIELDS
from aidm.combat.collective import fit_route
from aidm.combat.dice import FixedRollSource
from aidm.config import load_config
from aidm.movement import MovementAllowance, MoveIntent
from aidm.web.app import create_chat_app
from fastapi.testclient import TestClient

ASSESSMENT=dict(zip(ASSESSMENT_FIELDS,(
    "Source permits simple coordinated actions", "Move in pairs", "Use observed lanes",
    "Reach legal attack positions", "Simple mutual support", "Controlled model assessment")))
FOES=("orc-01","orc-02","orc-03")


def response(*moves, assessment=ASSESSMENT):
    orders=[]
    by_actor={i:(dest,target) for i,dest,target in moves}
    for ident in FOES:
        if ident in by_actor:
            dest,target=by_actor[ident]
            row=managed_order(ident,agent=True,weapon="shortsword",target=target,
                              destination=dest)
            row=replace(row,tactical_reason="Open a lane for the following ally")
        else:
            row=managed_order(ident,agent=True)
        orders.append(row)
    p=movement_plan(*orders)
    p["assessment"]=assessment
    for o in p["orders"]:
        if o["movement"] is not None:
            o["movement"]["waypoints"]=[]
            o["movement"]["contact_arc_degrees"]=None
    return p


def service(responses, faces=(3,6,1,1), description=None, engaged=False):
    initial,_=movement_engine(())
    profile=initial.profile
    bg=initial.definition.battleground
    # Two creatures are in a column and one can advance into a space
    # vacated by the lead creature. These are synthetic test coordinates.
    coords={"orc-01":(10,0),"orc-02":(15,0),"orc-03":(20,10)}
    if engaged:
        coords.update({"orc-01":(2,0),"orc-02":(8,0)})
    snap=replace(bg.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=coords[n.entity_id][0],y_ft=coords[n.entity_id][1])
        if n.entity_id in coords else n for n in bg.spatial_snapshot.nodes))
    definition=replace(initial.definition,battleground=replace(bg,spatial_snapshot=snap))
    party=definition.party
    definition=replace(definition,party=replace(party,side=replace(party.side,members=tuple(
        replace(a,armor_class_source=3) for a in party.members))))
    if description is not None:
        force=definition.opposing_forces[0]
        members=tuple(replace(a,tactical_source_ref=a.source_ref,
                              tactical_description=description) for a in force.side.members)
        definition=replace(definition,opposing_forces=(replace(force,side=replace(force.side,members=members)),))
    transport=Transport(responses)
    agent=transport.agent()
    agent.collective_enabled=True
    source=FixedRollSource(faces)
    svc=CombatSessionService(whole_party=True,party_plan_agent=agent,
        prototype_encounter=definition,rule_profile_factory=lambda:profile,
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:source,
        movement_allowance_factory=lambda definition:lambda r:tuple(
            MovementAllowance(a.encounter_actor_id,r,40,"fixture",profile.profile_id)
            for a in definition.members))
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
                        combat_session_handler=svc)
    return svc,app,transport,source


@pytest.mark.parametrize("initiative",[(6,3),(3,6),(4,4)])
def test_collective_paths_share_one_commit(initiative):
    humans=movement_plan(managed_order("alho"),managed_order("sho-rembo"))
    ally=movement_plan(managed_order("evro",agent=True))
    enemies=response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    svc,app,t,source=service([humans,ally,enemies],(*initiative,1))
    with TestClient(app) as client:
        v=start(client)
        e=svc._sessions["s1"].engine
        result=declare(client,v,"Alho and Sho hold.")
        assert result["combat"]["current_round"]==2,result
        commits=[x for x in e.journal() if x.kind=="MOVEMENT_COMMITTED"]
        assert len(commits)==1
        receipts=commits[0].details["receipts"]
        assert {r["actor_id"] for r in receipts}=={"orc-01","orc-02"}
        assert receipts[1]["destination"]==(10.,0.,0.)
        assert len([x for x in e.journal() if x.kind=="MELEE_RESOLVED"])==1
        assert source.cursor==3
        packet=t.calls[2]
        assert packet["text"]["format"]["schema"]==COLLECTIVE_SCHEMA
        ctx=json.loads(packet["input"])["collective_tactics"]
        assert ctx["assessment_required"] and len(ctx["actors"])==6
        assert e._collective_assessments


def test_collective_obstruction_is_one_batched_retry():
    # Second actor's stationary ally obstructs advance; give the same side a
    # new plan with a moving lead actor.
    first=response(("orc-02",(0,0,0),"alho"))
    second=response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    svc,_,t,source=service([first,second])
    active=svc._fresh_encounter("collective")
    e=active.engine
    graph=e.spatial_provider.snapshot()
    proposal=ask_plan(svc._party_agent,e,text="",required=FOES,
        human=False,active_combat=True,bundles=active.round_bundles)
    assert proposal.status=="PLAN" and len(t.calls)==2
    repair=json.loads(t.calls[1]["input"])["request"]["repair_reason"]
    assert repair["code"]=="COLLECTIVE_OBSTRUCTION"
    assert repair["affected"][0]["contact_ids"]==["orc-01"]
    assert e.spatial_provider.snapshot() is graph and source.cursor==0


def test_assessment_and_previous_receipts_are_retained_in_second_round():
    humans=movement_plan(managed_order("alho"),managed_order("sho-rembo"))
    ally=movement_plan(managed_order("evro",agent=True))
    enemies=response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    later=response(assessment=None)
    svc,app,t,source=service([humans,ally,enemies,humans,ally,later],(6,3,1,6,3))
    with TestClient(app) as client:
        v=start(client)
        first=declare(client,v,"Alho and Sho hold.")
        assert first["combat"]["current_round"]==2
        second=declare(client,first["combat"],"Alho and Sho hold.",ident="second")
        assert second["combat"]["current_round"]==3
    packet=json.loads(t.calls[-1]["input"])
    context=packet["collective_tactics"]
    assert context["previous_assessment"]==ASSESSMENT
    assert not context["assessment_required"]
    assert {r["actor_id"] for r in context["previous_actual_paths"]}=={"orc-01","orc-02"}
    assert source.cursor==5


def test_collective_preview_accounts_for_vacating_ally_and_bends():
    g=scene((node("front",10),node("rear",0),node("opponent",30)))
    grants=(grant("front"),grant("rear"))
    # A front actor advances and frees the destination in the same phase.
    first=MoveIntent("front",(20,0,0),approach_target="opponent",coordinated=True)
    second=MoveIntent("rear",(10,0,0),approach_target="opponent",coordinated=True,
                      waypoints=((5,0,0),))
    single=g.preview_move(second,grants,expected_version=1,round_index=1)
    assert single.destination==(5,0,0) and single.contact_ids==("front",)
    snapshot=g.snapshot()
    receipts,facts=g.preview_batch((first,second),grants,expected_version=1,round_index=1)
    assert receipts[1].destination==(10,0,0)
    assert g.snapshot() is snapshot
    assert receipts==g.move_batch((first,second),grants,expected_version=1,round_index=1)


@pytest.mark.parametrize("description,cooperation",[
    ("Driven by instinct; attacks directly with no awareness of its allies.","No deliberate cooperation"),
    ("Understands allied positions and deliberately cooperates with nearby fighters.","Coordinated advance"),
])
def test_strategy_uses_verified_descriptions_without_host_species_classifier(description,cooperation):
    assessment={**ASSESSMENT,"cooperation":cooperation,"source_basis":description}
    svc,_,t,_=service([response(assessment=assessment)],description=description)
    active=svc._fresh_encounter("collective-source")
    e=active.engine
    p=ask_plan(svc._party_agent,e,text="",required=FOES,human=False,
               active_combat=True,bundles=active.round_bundles)
    packet=json.loads(t.calls[0]["input"])
    assert {r["description"] for r in packet["shared_actor_facts"]["monster_source"].values()}=={description}
    assert e._pending_collective_assessments[e._actors[FOES[0]].side_id]==assessment
    assert len(t.calls)==1


@pytest.mark.parametrize("initiative",[(6,3),(3,6),(4,4)])
def test_engaged_contact_arc_admits_second_attacker(initiative):
    humans=movement_plan(managed_order("alho"),managed_order("sho-rembo"))
    ally=movement_plan(managed_order("evro",agent=True))
    enemies=response(("orc-01",(2,0,0),"alho"),("orc-02",(2,0,0),"alho"))
    enemies["orders"][0]["movement"]["contact_arc_degrees"]=-90
    svc,app,t,source=service([humans,ally,enemies],(*initiative,1,1),engaged=True)
    with TestClient(app) as client:
        v=start(client)
        e=svc._sessions["s1"].engine
        result=declare(client,v,"Alho and Sho hold.")
        assert result["combat"]["current_round"]==2,result
        receipts=next(x.details["receipts"] for x in e.journal() if x.kind=="MOVEMENT_COMMITTED")
        assert receipts[0]["contact_arc_degrees"]==pytest.approx(-90)
        assert receipts[0]["actual_feet"]==pytest.approx(3.141592653589793)
        assert e.spatial_provider.get_facts("orc-01","alho").melee_eligible
        assert e.spatial_provider.get_facts("orc-02","alho").melee_eligible
        assert {x.actor_id for x in e.journal() if x.kind=="MELEE_RESOLVED"}=={"orc-01","orc-02"}
        assert source.cursor==4 and len(t.calls)==3


def test_continuous_arc_interception_and_budget():
    from math import hypot,pi
    from aidm.geometry import SpatialError
    g=scene((node("a",5),node("anchor",0),node("block",0,8)))
    i=MoveIntent("a",(5,0,0),approach_target="anchor",coordinated=True,contact_arc_degrees=90)
    before=g.snapshot()
    with pytest.raises(SpatialError,match="Movement allowance exceeded"):
        g.preview_move(i,(grant("a",7),),expected_version=1,round_index=1)
    assert g.snapshot() is before
    r,=g.move_batch((i,),(grant("a"),),expected_version=1,round_index=1)
    assert r.contact_ids==("block",) and 0<r.contact_arc_degrees<90
    assert hypot(*r.destination[:2])==pytest.approx(5)
    assert r.actual_feet==pytest.approx(5*pi*r.contact_arc_degrees/180)
    assert g.get_facts("a","anchor").melee_eligible


# --- DES-018.7.2 UAT07 regression (trace 20261220-183723-e3c2e84626b0) -------
# The model chooses intent; the referee owns the arithmetic. Each case below
# reproduced a whole-side planning failure at f5a0fd1.

def _plan(responses, **kw):
    svc,_,t,_=service(responses,**kw)
    active=svc._fresh_encounter("uat07")
    e=active.engine
    proposal=ask_plan(svc._party_agent,e,text="",required=FOES,human=False,
                      active_combat=True,bundles=active.round_bundles)
    return proposal,t,e


def _order(proposal, ident):
    return next(o for o in proposal.orders if o.actor_id==ident)


def test_semantic_approach_is_accepted_and_routed_by_referee():
    # UAT07 attempt 2: Goblin 1 returned approach=true, movement=null and the
    # host rejected COLLECTIVE_PATH_REQUIRED although it can compute the route.
    p=response(("orc-01",(2,0,0),"alho"))
    p["orders"][0]["approach"]=True
    p["orders"][0]["movement"]=None
    proposal,t,e=_plan([p]*3)
    assert len(t.calls)==1
    order=_order(proposal,"orc-01")
    assert order.approach and order.movement.approach_target=="alho"
    assert order.movement.destination!=(10,0,0)


@pytest.mark.parametrize("initiative",[(6,3),(3,6),(4,4)])
def test_round_with_semantic_approach_executes_under_every_initiative(initiative):
    humans=movement_plan(managed_order("alho"),managed_order("sho-rembo"))
    ally=movement_plan(managed_order("evro",agent=True))
    enemies=response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    for row in enemies["orders"][:2]:
        row["approach"]=True
        row["movement"]=None
    svc,app,t,source=service([humans,ally,enemies],(*initiative,1,1))
    with TestClient(app) as client:
        v=start(client)
        e=svc._sessions["s1"].engine
        result=declare(client,v,"Alho and Sho hold.")
        assert result["combat"]["current_round"]==2,result
        assert len(t.calls)==3
        assert [x for x in e.journal() if x.kind=="MOVEMENT_COMMITTED"]


def test_overlong_explicit_path_is_stopped_at_allowance_not_rejected():
    # UAT07 attempt 1: Goblin 4's hand-summed waypoints exceeded its allowance
    # (ALLOWANCE_EXCEEDED) and discarded the whole side's plan.
    p=response(("orc-03",(-7,25,0),"alho"))
    p["orders"][2]["movement"]["waypoints"]=[[20,25,0]]
    proposal,t,e=_plan([p]*3)
    assert len(t.calls)==1
    move=_order(proposal,"orc-03").movement
    assert move.waypoints==((20,25,0),)
    assert move.destination[0]==pytest.approx(-5) and move.destination[1]==pytest.approx(25)
    legal=e.spatial_provider.preview_move(move,e.current_movement_grants(),
        expected_version=e.spatial_provider.snapshot().graph_snapshot_version,round_index=e.round_index)
    assert legal.actual_feet<=40


def test_path_leaving_bounds_is_stopped_at_the_wall_and_z_is_planar():
    p=response(("orc-03",(35,10,7),"alho"))
    proposal,t,e=_plan([p]*3)
    assert len(t.calls)==1
    shape=next(a for a in e.spatial_provider._scene.actors if a.actor_id=="orc-03")
    wall=e.spatial_provider._scene.upper[0]-shape.d1_ft/2
    x,y,z=_order(proposal,"orc-03").movement.destination
    assert (x,y,z)==(pytest.approx(wall),pytest.approx(10),0)


def test_geometry_rejection_falls_back_to_referee_route_keeping_intent():
    # Orc 1 is engaged; an ordinary linear move out of contact is illegal.
    # The model's actor, weapon and target survive; only the route is replaced.
    p=response(("orc-01",(10,0,0),"alho"))
    proposal,t,e=_plan([p]*3,engaged=True)
    assert len(t.calls)==1
    order=_order(proposal,"orc-01")
    assert order.approach and order.target_id=="alho" and order.weapon_ref=="shortsword"


def test_referee_adjustments_reach_the_model_only_with_a_repair():
    # Clipped at the wall AND blocked by Orc 1: the one collective repair
    # reports both facts. A clip alone costs no extra model call (see above).
    first=response(("orc-02",(-20,0,0),"alho"))
    second=response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    proposal,t,e=_plan([first,second])
    assert proposal.status=="PLAN" and len(t.calls)==2
    affected=json.loads(t.calls[1]["input"])["request"]["repair_reason"]["affected"]
    codes={(row["actor_id"],row.get("code")) for row in affected}
    assert ("orc-02","PATH_CLIPPED_BY_REFEREE") in codes
    assert any(row["actor_id"]=="orc-02" and row.get("contact_ids")==["orc-01"] for row in affected)


def test_fit_route_clips_contact_arc_to_allowance():
    g=scene((node("a",5),node("anchor",0)))
    order=replace(managed_order("a",agent=True,weapon="shortsword",target="anchor"),
        movement=MoveIntent("a",(5,0,0),approach_target="anchor",coordinated=True,contact_arc_degrees=90))
    engine=SimpleNamespace(spatial_provider=g,current_movement_grants=lambda:(grant("a",7),))
    fitted,notes=fit_route(engine,order)
    assert fitted.movement.contact_arc_degrees==pytest.approx(degrees(7/5),abs=1e-6)
    assert notes[0]["code"]=="ARC_CLIPPED_TO_ALLOWANCE"
    g.preview_move(fitted.movement,(grant("a",7),),expected_version=1,round_index=1)


def test_fit_route_leaves_a_legal_path_untouched():
    g=scene((node("a",0),node("opponent",30)))
    order=replace(managed_order("a",agent=True,weapon="shortsword",target="opponent"),
        movement=MoveIntent("a",(10,0,0),approach_target="opponent",coordinated=True,waypoints=((5,0,0),)))
    engine=SimpleNamespace(spatial_provider=g,current_movement_grants=lambda:(grant("a"),))
    fitted,notes=fit_route(engine,order)
    assert fitted==order and notes==[]
