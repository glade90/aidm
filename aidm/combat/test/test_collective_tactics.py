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
    return p


def service(responses, faces=(3,6,1,1)):
    initial,_=movement_engine(())
    profile=initial.profile
    bg=initial.definition.battleground
    # Two creatures are in a column and one can advance into a space
    # vacated by the lead creature. These are synthetic test coordinates.
    coords={"orc-01":(10,0),"orc-02":(15,0),"orc-03":(20,10)}
    snap=replace(bg.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=coords[n.entity_id][0],y_ft=coords[n.entity_id][1])
        if n.entity_id in coords else n for n in bg.spatial_snapshot.nodes))
    definition=replace(initial.definition,battleground=replace(bg,spatial_snapshot=snap))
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
