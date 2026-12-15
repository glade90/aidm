"""DES-018.7 side-phase execution and latest explicit clarification regression."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.test.test_movement_generality import general_battle, OfferedOptionsTransport
from aidm.combat.test.test_party_plan import NarrationPolicy,start,declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.party_plan import MovementOrder,order_dict,explicit_stationary_correction
from aidm.combat.session import CombatSessionService
from aidm.combat.state import Controller
from aidm.combat.dice import FixedRollSource
from aidm.movement import MoveIntent
from aidm.web.app import create_chat_app
from aidm.config import load_config


def response(orders, *, status="PLAN", actor=None, message=None):
    payload={"status":status,"orders":[order_dict(o,movement_enabled=True) for o in orders],
             "clarify_actor":actor,"message":message}
    return {"status":"completed","output":[{"type":"message","content":[
        {"type":"output_text","text":json.dumps(payload)}]}]}


def service(fixture,allowance,transport,faces):
    dice=FixedRollSource(faces)
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    return svc,app,dice


@pytest.mark.parametrize("faces",[(6,3),(3,6)])
def test_winner_kills_losing_mover_before_their_checkpoint(faces):
    fixture,allowance=general_battle(2,2,5,(5,5),(20,15))
    d=fixture.definition
    party=replace(d.party,side=replace(d.party.side,members=tuple(
        replace(a,hp_current=1) if a.encounter_actor_id=="exp-0" else a
        for a in d.party.members)))
    foe=d.opposing_forces[0]
    foe=replace(foe,side=replace(foe.side,members=tuple(
        replace(a,hp_current=1) if a.encounter_actor_id=="wild-0" else a
        for a in foe.side.members)))
    fixture=replace(fixture,definition=replace(d,party=party,opposing_forces=(foe,)))
    winner="exp-0" if faces[0]>faces[1] else "wild-0"
    loser="wild-0" if winner=="exp-0" else "exp-0"
    class Tactics(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            self.contexts.append(ctx)
            human=ctx["request"]["operation"]=="HUMAN"
            orders=[]
            for row in ctx["actors"]:
                ident=row["actor_id"]
                provenance="EXPLICIT" if human else "AGENT"
                if ident in (winner,loser):
                    opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
                    move=(MoveIntent(ident,(-2,0,0) if ident=="exp-0" else (7,0,0),
                        "FIGHTING_WITHDRAWAL") if ident==loser else None)
                    orders.append(MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],
                        loser if ident==winner else winner,provenance,None,None,movement=move))
                else:
                    orders.append(MovementOrder(ident,"HOLD",None,None,provenance,None,None,
                        tactical_reason="Guard the other combatant." if not human else None))
            return response(orders)
    svc,app,dice=service(fixture,allowance,Tactics(),(*faces,20,1))
    with TestClient(app) as client:
        view=start(client,fixture)
        reply=declare(client,view,"Attack the named adjacent enemy.")
        assert reply["combat"]["current_round"]==2,reply
        e=svc._sessions["s1"].engine
        assert not e._blocked_reason
        j=e.journal()
        hit=next(x for x in j if x.kind=="MELEE_RESOLVED")
        assert hit.actor_id==winner and hit.details["target_id"]==loser
        assert e._is_dead(loser)
        checkpoints=[(x.side_id,x.phase) for x in j if x.kind=="PHASE_CHECKPOINT"]
        sides=[e._actors[winner].side_id,e._actors[loser].side_id]
        assert checkpoints==[(side,phase) for side in sides
            for phase in ("MONSTER_NPC_MORALE","MOVEMENT","MISSILE","MAGIC","MELEE")]
        losing_movement=next(x for x in j if x.kind=="PHASE_CHECKPOINT"
            and x.side_id==sides[1] and x.phase=="MOVEMENT")
        assert hit.seq<losing_movement.seq
        skipped=next(x for x in j if x.kind=="MOVEMENT_INCAPACITATED_SKIP" and x.actor_id==loser)
        assert losing_movement.seq<skipped.seq
        assert not any(x.actor_id==loser and x.kind in ("MOVEMENT_RESOLVED","MELEE_RESOLVED") for x in j)
        assert e.spatial_provider.snapshot().graph_snapshot_version==1
        assert dice.cursor==4
        assert reply["combat"]["clock"]["completed_combat_rounds"]==1


def test_latest_explicit_stationary_attack_breaks_pending_withdrawal_loop():
    fixture,allowance=general_battle(2,2,10,(5,5),(20,15))
    d=fixture.definition
    party=replace(d.party,side=replace(d.party.side,members=tuple(
        replace(a,controller=Controller.HUMAN,display_name="Raven-Scout")
        if a.encounter_actor_id=="exp-1" else a for a in d.party.members)))
    fixture=replace(fixture,definition=replace(d,party=party))
    class ClarifyingTransport(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            self.contexts.append(ctx)
            human=ctx["request"]["operation"]=="HUMAN"
            if not human:
                return response([MovementOrder(r["actor_id"],"HOLD",None,None,"AGENT",None,None,
                    tactical_reason="Hold against the approaching attackers.") for r in ctx["actors"]])
            if ctx["round"]==1:
                return response([MovementOrder("exp-"+str(i),"ATTACK_MELEE","longsword",
                    "wild-"+str(i),"EXPLICIT",None,None,approach=True) for i in range(2)])
            inherited=MovementOrder("exp-0","ATTACK_MELEE","longsword","wild-0",
                                    "INHERITED",1,None,approach=True)
            return response([inherited],status="CLARIFY",actor="exp-1",
                message="Do you want the previous approach to be withdrawal or retreat?")
    transport=ClarifyingTransport()
    svc,app,dice=service(fixture,allowance,transport,(6,3,1,1,6,3,1,1))
    with TestClient(app) as client:
        v=start(client,fixture)
        first=declare(client,v,"Explorer 0 and Raven-Scout advance and attack.",ident="first")
        assert first["combat"]["current_round"]==2,first
        e=svc._sessions["s1"].engine
        assert dice.cursor==4
        v=first["combat"]
        a=declare(client,v,"Ok Explorer 0 and Raven repeat the previous instructions",ident="repeat")
        assert a["combat"]["next_decision"]["actor_id"]=="exp-1"
        assert dice.cursor==4
        b=declare(client,a["combat"],"Raven should move to Creature 0 and attack with longsword",ident="move")
        assert b["combat"]["next_decision"]["actor_id"]=="exp-1"
        assert dice.cursor==4
        assert explicit_stationary_correction(e,"Raven should retreat",("exp-0","exp-1")) is None
        result=declare(client,b["combat"],"No. Raven Attacks nearest creature",ident="correct")
        assert result["combat"]["current_round"]==3,result
        assert dice.cursor==8
        accepted=[x for x in e.journal() if x.kind=="ROUND_INTENTIONS_ACCEPTED"][-1]
        by_id={row["actor_id"]:row for row in accepted.details["intents"]}
        assert by_id["exp-0"]["provenance"]=="INHERITED"
        assert by_id["exp-1"]["provenance"]=="EXPLICIT"
        assert by_id["exp-1"]["target_preference"] is None
        assert not any(row["actor_id"]=="exp-1" for row in accepted.details["movement_intentions"])
        assert not any(x.kind=="MOVEMENT_RESOLVED" and x.round_index==2
                       and x.actor_id=="exp-1" for x in e.journal())
        assert svc._sessions["s1"].round_focus is None
        assert result["combat"]["clock"]["completed_combat_rounds"]==2
        assert len([c for c in transport.contexts if c["request"]["operation"]=="HUMAN"
                    and c["round"]==2])==2
