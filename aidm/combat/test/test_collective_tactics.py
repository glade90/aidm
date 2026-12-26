"""Controlled CB-02 transport; no live calls or SQL."""
from dataclasses import replace
import json

import pytest

from aidm.combat.test.test_movement import movement_engine, movement_plan, managed_order, scene, node, grant
from aidm.combat.test.test_party_plan import Transport, NarrationPolicy, start, declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.session import CombatSessionService
from aidm.combat.party_plan import ask_plan, COLLECTIVE_SCHEMA, PlanError, ASSESSMENT_FIELDS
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
    """Team call: targets and weapons only. Routes never travel in this call."""
    orders=[]
    by_actor={i:(dest,target) for i,dest,target in moves}
    for ident in FOES:
        if ident in by_actor:
            dest,target=by_actor[ident]
            row=managed_order(ident,agent=True,weapon="shortsword",target=target,destination=dest)
            row=replace(row,tactical_reason="Open a lane for the following ally")
        else:
            row=managed_order(ident,agent=True)
        orders.append(row)
    p=movement_plan(*orders)
    p["assessment"]=assessment
    for o in p["orders"]:
        o["movement"]=None
        o["approach"]=False
    return p


def routes(*moves, arc=None):
    """What the per-combatant step would return (stub; the live loop is tested in test_destination_step)."""
    return {i:(dest,target) for i,dest,target in moves}


def stub_resolver(planned):
    """planned: list of {actor: (destination, target)}, one entry consumed per resolver call."""
    queue=list(planned)
    def resolve(engine, context, rows, order):
        chosen=queue.pop(0)
        results,intents=[],[]
        for ident in order:
            dest,target=chosen[ident]
            assert rows[ident]["target_id"]==target
            results.append({"actor_id":ident,"accepted":True,"attempts":[{"validation":"OK"}]})
            intents.append(MoveIntent(ident,tuple(dest),"NORMAL",approach_target=target,coordinated=True))
        return results,tuple(intents),[{"wave":1,"actors":list(order)}]
    resolve.calls_left=lambda:len(queue)
    return resolve


def service(responses, faces=(3,6,1,1), description=None, engaged=False, planned=()):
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
    agent.step_resolver=stub_resolver(planned) if planned else None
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
    moves=(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    enemies=response(*moves)
    svc,app,t,source=service([humans,ally,enemies],(*initiative,1),planned=[routes(*moves)])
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
    one=(("orc-02",(0,0,0),"alho"),)
    two=(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    first,second=response(*one),response(*two)
    svc,_,t,source=service([first,second],planned=[routes(*one),routes(*two)])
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
    moves=(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))
    enemies=response(*moves)
    later=response(assessment=None)
    svc,app,t,source=service([humans,ally,enemies,humans,ally,later],(6,3,1,6,3),planned=[routes(*moves)])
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


def test_engaged_attacker_needs_no_route_step():
    """Already in contact with its target: no goal or route is planned and none is invented."""
    from aidm.combat.collective import resolve_routes
    svc,_,t,_=service([response(("orc-01",(2,0,0),"alho"))],engaged=True)
    active=svc._fresh_encounter("engaged")
    e=active.engine
    class Boom:
        step_resolver=staticmethod(lambda *a: (_ for _ in ()).throw(AssertionError("must not be called")))
    from aidm.combat.party_plan import plan_context
    ctx=plan_context(e,FOES,human=False,bundles=active.round_bundles,collective=True)
    pairs={tuple(x) for x in ctx["collective_tactics"]["contact_pairs"]}
    assert ("orc-01","alho") in pairs
    from aidm.combat.party_plan import parse_proposal
    p=parse_proposal(json.dumps(response(("orc-01",(2,0,0),"alho"))),movement_enabled=True,independent=True,collective=True)
    only=replace(p,orders=tuple(o for o in p.orders if o.actor_id=="orc-01"))
    out,trace=resolve_routes(Boom,e,ctx,only)
    assert out.orders[0].movement is None and trace is None


def test_goblin_that_fails_twice_stays_stationary_with_logged_reason(caplog):
    from aidm.combat.collective import resolve_routes
    from aidm.combat.party_plan import plan_context, parse_proposal
    svc,_,_,_=service([response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))])
    active=svc._fresh_encounter("failing")
    e=active.engine
    ctx=plan_context(e,FOES,human=False,bundles=active.round_bundles,collective=True)
    p=parse_proposal(json.dumps(response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))),
                     movement_enabled=True,independent=True,collective=True)
    class Agent:
        @staticmethod
        def step_resolver(eng,c,rows,order):
            ok=MoveIntent("orc-02",(10,0,0),"NORMAL",approach_target="alho",coordinated=True)
            return ([{"actor_id":"orc-01","accepted":False,"attempts":[{"validation":"BLOCKED: x"},{"validation":"BLOCKED: y"}]},
                     {"actor_id":"orc-02","accepted":True,"attempts":[{"validation":"OK"}]}],(ok,),[])
    with caplog.at_level("WARNING"):
        out,trace=resolve_routes(Agent,e,ctx,p)
    one=next(o for o in out.orders if o.actor_id=="orc-01")
    two=next(o for o in out.orders if o.actor_id=="orc-02")
    assert one.action=="HOLD" and one.movement is None and one.target_id is None and one.weapon_ref is None
    assert "BLOCKED: y" in one.tactical_reason and "stationary" in one.tactical_reason
    assert two.action=="ATTACK_MELEE" and two.movement is not None        # the others are unaffected
    assert trace["stationary"]=={"orc-01":["BLOCKED: x","BLOCKED: y"]}
    assert "collective_step_failed actor=orc-01" in caplog.text and "BLOCKED: y" in caplog.text
    class Missing: step_resolver=None
    with pytest.raises(PlanError) as exc:
        resolve_routes(Missing,e,ctx,p)
    assert exc.value.code=="STEP_RESOLVER_UNAVAILABLE"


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


def test_team_call_may_not_carry_a_route():
    from aidm.combat.party_plan import parse_proposal
    plan=response(("orc-01",(5,0,0),"alho"))
    plan["orders"][0]["movement"]={"destination":[5,0,0],"maneuver":"NORMAL"}
    with pytest.raises(PlanError) as exc:
        parse_proposal(json.dumps(plan),movement_enabled=True,independent=True,collective=True)
    assert exc.value.code=="COLLECTIVE_ROUTE_NOT_ACCEPTED"
    assert COLLECTIVE_SCHEMA["properties"]["orders"]["items"]["properties"]["movement"]["type"]=="null"


def test_collective_semantic_approach_is_rejected_not_routed_by_python():
    from aidm.combat.party_plan import parse_proposal
    plan=response(("orc-01",(5,0,0),"alho"))
    row=plan["orders"][0]
    row["approach"]=True; row["movement"]=None
    with pytest.raises(PlanError) as exc:
        parse_proposal(json.dumps(plan),movement_enabled=True,independent=True,collective=True)
    assert exc.value.code=="COLLECTIVE_PATH_REQUIRED"


def test_schema_forces_approach_false_in_the_team_call():
    props=COLLECTIVE_SCHEMA["properties"]["orders"]["items"]["properties"]
    assert props["approach"]["enum"]==[False] and props["movement"]["type"]=="null"
    assert props["tactical_reason"]["type"]=="string"            # never null in collective mode


def test_movement_stage_is_one_row_in_the_html_trace_with_each_combatants_reasons(tmp_path, caplog):
    """DES-035.8.1: the stage that plans every attacker's route was not visible in the owner's trace."""
    from aidm.combat.collective import resolve_routes
    from aidm.combat.party_plan import plan_context, parse_proposal
    from aidm.turn_trace import TraceArchive, trace_turn
    svc,_,_,_=service([response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))])
    active=svc._fresh_encounter("traced-stage")
    e=active.engine
    ctx=plan_context(e,FOES,human=False,bundles=active.round_bundles,collective=True)
    p=parse_proposal(json.dumps(response(("orc-01",(2,0,0),"alho"),("orc-02",(10,0,0),"alho"))),
                     movement_enabled=True,independent=True,collective=True)
    class Agent:
        @staticmethod
        def step_resolver(eng,c,rows,order):
            ok=MoveIntent("orc-02",(10,0,0),"NORMAL",approach_target="alho",coordinated=True)
            tries=[{"attempt":1,"validation":"BLOCKED: x","efforts":[None,None],"tool_calls":[{}],"input_tokens":900,
                    "output_tokens":300,"latency_s":4.25,"tool_s":0.01,"requests":[{"instructions":"BODY-IS-NOT-COPIED"}]},
                   {"attempt":2,"validation":"BLOCKED: y","error":"INCOMPLETE_RESPONSE: incomplete","efforts":[None]}]
            return ([{"actor_id":"orc-01","target_id":"alho","accepted":False,"wave":1,"attempts":tries},
                     {"actor_id":"orc-02","accepted":True,"wave":1,"attempts":[{"validation":"OK"}]}],(ok,),
                    [{"wave":1,"actors":["orc-01","orc-02"],"deferred":[],"wall_s":4.3,"concurrent_plan_s":4.2}])
    plain,_=resolve_routes(Agent,e,ctx,p)
    caplog.clear()
    with caplog.at_level("WARNING"), trace_turn("stage",True,archive=TraceArchive(tmp_path/"t")) as trace:
        out,_=resolve_routes(Agent,e,ctx,p)
    assert out==plain                                                            # recording changes nothing
    line=next(r.getMessage() for r in caplog.records if r.getMessage().startswith("movement_timing step_stage"))
    assert ("actors=2 waves=1 round_trips=3 input_tokens=900 output_tokens=300 provider_s=4.250 geometry_tool_s=0.010 "
            "wall_s=4.300 unresolved=1") in line
    row=next(s for s in trace.steps if s["label"]=="resolve_routes")
    text=dict(row["sections"])
    assert set(json.loads(text["Input"])["attackers"])=={"orc-01","orc-02"}
    done=json.loads(text["Output"])
    first=done["outcomes"][0]
    assert (first["actor_id"],first["accepted"],first["wave"])==("orc-01",False,1)
    assert [a["validation"] for a in first["attempts"]]==["BLOCKED: x","BLOCKED: y"]
    assert first["attempts"][0]["round_trips"]==2 and first["attempts"][0]["input_tokens"]==900
    assert first["attempts"][0]["provider_s"]==4.25 and first["attempts"][1]["error"].startswith("INCOMPLETE_RESPONSE")
    assert done["waves"][0]["concurrent_plan_s"]==4.2 and "BODY-IS-NOT-COPIED" not in text["Output"]
    assert done["totals"]["round_trips"]==3 and done["totals"]["unresolved"]==1 and done["totals"]["wall_s"]==4.3
