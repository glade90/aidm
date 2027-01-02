"""DES-018.7 side-phase execution and latest explicit clarification regression."""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.test.test_movement_generality import general_battle, OfferedOptionsTransport
from aidm.combat.test.test_party_plan import NarrationPolicy,start,declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.party_plan import MovementOrder,order_dict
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
        replace(a,hp_current=1) if a.encounter_actor_id=="exp-0" else replace(a,controller=Controller.HUMAN)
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
                        loser if ident==winner else winner,provenance,None,None,movement=move,
                        tactical_reason="Disengage with a fighting withdrawal." if move and not human else None))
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


def test_html_trace_through_actual_session_dispatch_and_position_snapshots(tmp_path):
    from aidm.turn_trace import TraceArchive
    fixture,allowance=general_battle(2,2,10,(5,5),(20,15))
    d=fixture.definition
    party=replace(d.party,side=replace(d.party.side,members=tuple(
        replace(a,controller=Controller.HUMAN) for a in d.party.members)))
    fixture=replace(fixture,definition=replace(d,party=party))

    class TracedOrders(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            self.contexts.append(ctx)
            human=ctx["request"]["operation"]=="HUMAN"
            if human:
                return response([MovementOrder(r["actor_id"],"ATTACK_MELEE",
                    next(o["weapon_ref"] for o in r["options"] if o["action"]=="ATTACK_MELEE"),
                    None,"EXPLICIT",None,None,approach=True) for r in ctx["actors"]])
            return response([MovementOrder(r["actor_id"],"HOLD",None,None,"AGENT",None,None,
                tactical_reason="Guard position.") for r in ctx["actors"]])

    svc,app,dice=service(fixture,allowance,TracedOrders(),(6,3,1,1,6,3,1,1))
    archive=TraceArchive(tmp_path/"private")
    # Test-only injection of the same archive that the host startup flag creates.
    app.state.html_trace_archive=archive
    with TestClient(app) as client:
        client.headers["X-AIDM-Trace-Session-Key"]="a"*32
        view=start(client,fixture)
        session=archive.session("a"*32)
        assert session.summary()["comments"][0]["operation"]=="START"
        assert (session.path/"comment-000001.html").is_file()
        engine=svc._sessions["s1"].engine
        before=engine.spatial_provider.snapshot()
        first=declare(client,view,"Advance and attack the nearest enemy.",ident="trace-first")
        after=engine.spatial_provider.snapshot()
        assert first["combat"]["current_round"]==2,first
        first_file=session.path/"comment-000002.html"
        report=first_file.read_text(encoding="utf-8")
        assert 'id="comment-2"' in report
        assert report.count('aria-label="Authoritative XY position graph"')==2
        # Graph versions belong to Geometry; fixtures need not start at zero.
        # Compare both ordered rendered graphs with the actual snapshots.
        import re
        assert after.graph_snapshot_version>before.graph_snapshot_version
        assert re.findall(r"graph version (\d+)",report)==[
            str(before.graph_snapshot_version),str(after.graph_snapshot_version)]
        coordinates=lambda snapshot:{n.entity_id:(n.x_ft,n.y_ft,n.z_ft) for n in snapshot.nodes}
        assert coordinates(before)!=coordinates(after)
        for snapshot in (before,after):
            for n in snapshot.nodes:
                assert f"({n.x_ft:.3f}, {n.y_ft:.3f}, {n.z_ft:.3f}) ft" in report
        assert "CombatSessionService._declare" in report and "LLM CB-01" in report
        # START and repeated identical declarations have their own immutable
        # files, each numbered in admission order.
        second=declare(client,first["combat"],"Advance and attack the nearest enemy.",ident="trace-second")
        assert "combat" in second
        assert len(list(session.path.glob("comment-*.html")))==3
        assert first_file.read_text(encoding="utf-8")==report
        second_report=(session.path/"comment-000003.html").read_text(encoding="utf-8")
        index=(session.path/"index.html").read_text(encoding="utf-8")
        assert all(f'href="comment-{n:06d}.html"' in index for n in (1,2,3))
        assert second_report.count('aria-label="Authoritative XY position graph"')==2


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
            if "Attacks nearest" in ctx["request"]["original_player_text"]:
                return response([inherited,MovementOrder("exp-1","ATTACK_MELEE","longsword",
                    None,"EXPLICIT",None,None)])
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
        calls=[c for c in transport.contexts if c["request"]["operation"]=="HUMAN" and c["round"]==2]
        # The scripted model deliberately repeats the same question on the
        # second reply. The new bounded repair attempts must reject that
        # loop, retain the reply, and not roll until the explicit correction.
        assert len(calls)==5
        assert [c["request"]["repair_reason"]["code"] for c in calls[2:4]]==[
            "CLARIFICATION_NO_PROGRESS","CLARIFICATION_NO_PROGRESS"]
        assert "answers are retained" in b["message"]
        assert calls[-1]["clarification"]["earlier_player_text"][-1]=="Raven should move to Creature 0 and attack with longsword"


def test_winner_delayed_melee_remains_after_loser_ordinary_melee():
    """HR-003 exception: don't give a delayed winner an ordinary first strike."""
    from aidm.combat.engine import CombatCommand
    fixture,allowance=general_battle(2,2,5,(5,5),(20,15))
    d=fixture.definition
    party=replace(d.party,side=replace(d.party.side,members=tuple(
        replace(a,hp_current=1) if a.encounter_actor_id=="exp-0" else a
        for a in d.party.members)))
    fixture=replace(fixture,definition=replace(d,party=party))
    svc,_,dice=service(fixture,allowance,OfferedOptionsTransport(),(6,3,20,1))
    e=svc._fresh_encounter("delayed-side",fixture.fixture_id).engine
    actions={"exp-0":"ATTACK_MELEE","wild-0":"ATTACK_MELEE"}
    intentions=tuple(e.preflight_attack(a.encounter_actor_id,
        actions.get(a.encounter_actor_id,"HOLD"),
        a.selected_weapon_ref if a.encounter_actor_id in actions else None,
        delay_source="test.approved.inherent-delay" if a.encounter_actor_id=="exp-0" else None,
        provenance="EXPLICIT" if a.controller is Controller.HUMAN else "AGENT")
        for a in e.definition.members)
    e.accept_managed_round(intentions,{"exp-0":"wild-0","wild-0":"exp-0",
        "exp-1":None,"wild-1":None},original_text="Controlled delayed attack",
        correlation_id="delay-test")
    for i in range(4):
        decision=e.next_decision()
        if decision is None:
            break
        kind=e.declared_action(decision.actor_id)
        e.submit(CombatCommand("delayed-"+str(i),e.session_id,decision.actor_id,
            decision.version,decision.token,kind,"exp-0" if decision.actor_id=="wild-0" else None))
    assert e.next_decision() is None
    assert not e._blocked_reason
    j=e.journal()
    assert [x.actor_id for x in j if x.kind=="MELEE_RESOLVED"]==["wild-0"]
    assert any(x.kind=="INCAPACITATED_SKIP" and x.actor_id=="exp-0" for x in j)
    assert e._is_dead("exp-0") and dice.cursor==4
    assert e.round_index==2


def test_reviewed_corpse_is_nonblocking_for_losing_side_movement():
    """Persisted HR-009 v1.1: death changes real graph before losing movement."""
    from aidm.test.test_movement_occupancy import offline_reviewed_battle
    from aidm.combat.engine import CombatCommand
    from aidm.combat.test.test_party_plan import Transport
    fixture=offline_reviewed_battle(dead_rule=True)
    dice=FixedRollSource((6,3,20,8))
    svc=CombatSessionService(whole_party=True,party_plan_agent=Transport([]).agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),require_authoritative_rules=True)
    e=svc._fresh_encounter("corpse-side",fixture.fixture_id).engine
    attacker=e.definition.party.members[0].encounter_actor_id
    target,following=(a.encounter_actor_id for a in e.definition.opposing_forces[0].side.members[:2])
    graph=e.spatial_provider
    points={n.entity_id:(n.x_ft,n.y_ft,n.z_ft) for n in graph.snapshot().nodes}
    # The loser has declared a real move before initiative; the second mover
    # declares the very same location as the first actor's future corpse.
    intended=(points[target][0]-5,points[target][1],points[target][2])
    moves=(MoveIntent(attacker,(20,0,0)),MoveIntent(target,intended),
           MoveIntent(following,points[target]))
    intentions=tuple(e.preflight_attack(a.encounter_actor_id,
        "ATTACK_MELEE" if a.encounter_actor_id==attacker else "HOLD",
        "flail" if a.encounter_actor_id==attacker else None,
        provenance="EXPLICIT" if a.controller.value=="HUMAN" else "AGENT")
        for a in e.definition.members)
    e.accept_managed_round(intentions,{a.encounter_actor_id:target if a.encounter_actor_id==attacker else None
        for a in e.definition.members},original_text="Advance and attack",
        correlation_id="corpse-side",moves=moves)
    for i in range(len(e.definition.members)+1):
        decision=e.next_decision()
        if decision is None:
            break
        kind=e.declared_action(decision.actor_id)
        e.submit(CombatCommand("corpse-side-"+str(i),e.session_id,decision.actor_id,
            decision.version,decision.token,kind,target if decision.actor_id==attacker else None))
    assert not e._blocked_reason
    assert e.round_index==2 and dice.cursor==4
    assert e._is_dead(target) and target in graph._scene.nonblocking_actor_ids
    j=e.journal()
    hit=next(x for x in j if x.kind=="MELEE_RESOLVED" and x.actor_id==attacker)
    moved=next(x for x in j if x.kind=="MOVEMENT_RESOLVED" and x.actor_id==following)
    assert hit.seq<moved.seq
    assert moved.details["destination"]==pytest.approx(points[target])
    assert any(x.kind=="MOVEMENT_INCAPACITATED_SKIP" and x.actor_id==target for x in j)
    assert not any(x.kind=="MOVEMENT_RESOLVED" and x.actor_id==target for x in j)
    final={n.entity_id:(n.x_ft,n.y_ft,n.z_ft) for n in graph.snapshot().nodes}
    assert final[target]==points[target] and final[following]==pytest.approx(points[target])


def test_bon_exact_player_correction_on_reviewed_roster():
    from aidm.test.test_movement_occupancy import offline_reviewed_battle,BON_ADVANCE
    from aidm.combat.modifiers import ModifierDecision
    class VerifiedOrdinaryModifierDouble:
        def interpret(self,ctx):
            return ModifierDecision(ctx,"NO_MODIFIER","Controlled ordinary attack oracle",(),contract="melee-v4")
    fixture=offline_reviewed_battle(protected=True,uat=True,dead_rule=True)
    foes=fixture.definition.opposing_forces[0].side.members
    named={"alho":foes[0].encounter_actor_id,"sho-rembo":foes[2].encounter_actor_id}
    class ReviewedClarifyingTransport(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            self.contexts.append(ctx)
            if ctx["request"]["operation"]=="INDEPENDENT":
                return response([MovementOrder(r["actor_id"],"HOLD",None,None,"AGENT",None,None,
                    tactical_reason="Controlled stationary opponent.") for r in ctx["actors"]])
            if ctx["round"]==1:
                return response([MovementOrder(r["actor_id"],"ATTACK_MELEE",
                    next(o["weapon_ref"] for o in r["options"] if o["action"]=="ATTACK_MELEE"),
                    named[r["actor_id"]],"EXPLICIT",None,None,approach=True) for r in ctx["actors"]])
            assert "latest original_player_text" in ctx["movement_contract"]
            if "Attacks nearest" in ctx["request"]["original_player_text"]:
                return response([MovementOrder("alho","ATTACK_MELEE","flail",named["alho"],
                    "INHERITED",1,None,approach=True),
                    MovementOrder("sho-rembo","ATTACK_MELEE","handaxe",None,"EXPLICIT",None,None)])
            return response([MovementOrder("alho","ATTACK_MELEE","flail",named["alho"],
                "INHERITED",1,None,approach=True)],status="CLARIFY",actor="sho-rembo",
                message="Sho-Rembo’s previous approach movement must be withdrawal or retreat.")
    transport=ReviewedClarifyingTransport()
    dice=FixedRollSource((6,3,1,1,6,3,1,1))
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),require_authoritative_rules=True,
        fixture_modifier_policy=VerifiedOrdinaryModifierDouble())
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        first=declare(client,view,BON_ADVANCE,ident="reviewed-first")
        assert first["combat"]["current_round"]==2,first
        before=dice.cursor
        a=declare(client,first["combat"],"Ok alho and sho repeat the previous instructions",ident="reviewed-repeat")
        assert a["combat"]["next_decision"]["actor_id"]=="sho-rembo"
        b=declare(client,a["combat"],"Sho should move to goblin2 and attack with axe",ident="reviewed-move")
        assert b["combat"]["next_decision"]["actor_id"]=="sho-rembo"
        assert dice.cursor==before
        final=declare(client,b["combat"],"No. Sho Attacks nearest goblin",ident="reviewed-correction")
        assert final["combat"]["current_round"]==3,final
        e=svc._sessions["s1"].engine
        assert not e._blocked_reason
        accepted=[x for x in e.journal() if x.kind=="ROUND_INTENTIONS_ACCEPTED"][-1]
        rows={r["actor_id"]:r for r in accepted.details["intents"]}
        assert rows["alho"]["provenance"]=="INHERITED"
        assert rows["sho-rembo"]["target_preference"] is None
        assert rows["sho-rembo"]["provenance"]=="EXPLICIT"
        assert not any(r["actor_id"]=="sho-rembo" for r in accepted.details["movement_intentions"])
        assert final["combat"]["clock"]["completed_combat_rounds"]==2
        assert any(x.kind=="MELEE_RESOLVED" and x.actor_id=="sho-rembo" and x.round_index==2 for x in e.journal())
        assert dice.cursor==before+4


def test_winning_missile_resolves_before_losing_movement():
    from aidm.combat.test.test_movement import moving_missile_engine
    from aidm.combat.engine import CombatCommand
    from aidm.movement import MovementAllowance
    e,dice=moving_missile_engine()
    moves=(MoveIntent("sho-rembo",(10,10,0)),MoveIntent("orc-03",(22,10,0)))
    grants=tuple(MovementAllowance(m.actor_id,1,20,"test.approved",e.profile.profile_id) for m in moves)
    e._round_movement=lambda r:(moves,grants) if r==1 else ((),())
    decision=e.next_decision()
    assert decision.actor_id=="sho-rembo"
    assert e.spatial_provider.get_facts("sho-rembo","orc-03").distance_ft==20
    e.submit(CombatCommand("first-shot",e.session_id,decision.actor_id,decision.version,
        decision.token,"ATTACK_MISSILE","orc-03"))
    shot=next(x for x in e.journal() if x.kind=="MISSILE_RESOLVED")
    assert dice.cursor==3 and e.ammunition_snapshot()[("sho-rembo","shortbow")]==3
    assert not any(x.actor_id=="orc-03" and x.kind=="MOVEMENT_RESOLVED" for x in e.journal())
    for i in range(3):
        decision=e.next_decision()
        assert decision is not None
        if e._actors[decision.actor_id].side_id!=e._party:
            break
        e.submit(CombatCommand("hold-"+str(i),e.session_id,decision.actor_id,decision.version,
            decision.token,"HOLD"))
    movement=next(x for x in e.journal() if x.actor_id=="orc-03" and x.kind=="MOVEMENT_RESOLVED")
    assert movement.seq>shot.seq and movement.details["destination"]==(22,10,0)
    assert e.spatial_provider.get_facts("sho-rembo","orc-03").distance_ft==12


def test_opposing_winning_melee_engages_missile_actor_before_losing_movement():
    from aidm.combat.test.test_movement import moving_missile_engine
    from aidm.combat.engine import CombatCommand
    from aidm.combat.dice import DiceRoller
    from aidm.movement import MovementAllowance
    from aidm.combat.initiative import melee_intent
    e,_=moving_missile_engine()
    dice=FixedRollSource((3,6,1))
    e.roller=DiceRoller(dice)
    original=e._round_intentions
    def intentions(r):
        return tuple(replace(melee_intent(e.provider,e._actors[i.actor_id],e.profile,"ATTACK_MELEE"),
                provenance="AGENT") if i.actor_id=="orc-03" else i for i in original(r))
    e._round_intentions=intentions
    moves=(MoveIntent("sho-rembo",(10,10,0)),MoveIntent("orc-03",(2,10,0)))
    grants=tuple(MovementAllowance(m.actor_id,1,30,"test.approved",e.profile.profile_id) for m in moves)
    e._round_movement=lambda r:(moves,grants) if r==1 else ((),())
    for i in range(3):
        decision=e.next_decision()
        assert decision is not None and decision.actor_id.startswith("orc-")
        target="sho-rembo" if decision.actor_id=="orc-03" else None
        e.submit(CombatCommand("foe-"+str(i),e.session_id,decision.actor_id,decision.version,
            decision.token,"ATTACK_MELEE" if target else "HOLD",target))
    hit=next(x for x in e.journal() if x.kind=="MELEE_RESOLVED" and x.actor_id=="orc-03")
    assert e.spatial_provider.get_facts("sho-rembo","orc-03").distance_ft==2
    assert not any(x.actor_id=="sho-rembo" and x.kind=="MOVEMENT_RESOLVED" for x in e.journal())
    e.next_decision()
    moved=next(x for x in e.journal() if x.actor_id=="sho-rembo" and x.kind=="MOVEMENT_RESOLVED")
    assert moved.seq>hit.seq and moved.details["actual_feet"]==0
    assert dice.cursor==3 and e.ammunition_snapshot()[("sho-rembo","shortbow")]==4


@pytest.mark.parametrize("second",[("ATTACK_MELEE","flail",1),("CAST",None,None)])      # DES-001.4.2, R2: a spell too
def test_delayed_winning_missile_conflict_requires_explicit_ruling(second):
    from aidm.combat.test.test_movement import moving_missile_engine
    from aidm.combat.initiative import AttackIntent
    e,_=moving_missile_engine()
    winner,loser=(s.side_id for s in e.definition.sides)
    # Pure schedule probe: type-valid declarations demonstrate the conflict
    # between pinned cross-side delayed ordering and ordinary side phases.
    e._declared={
        "sho-rembo":AttackIntent("sho-rembo",winner,"ATTACK_MISSILE","shortbow",2),
        "alho":AttackIntent("alho",winner,*second),
        "orc-01":AttackIntent("orc-01",loser,"ATTACK_MISSILE","test-ordinary-missile",1),
    }
    e._setup_side_phase_steps([winner,loser])
    assert e._blocked_reason=="Delayed missile and side-phase ordering require an explicit ruling"
    assert not e._side_phase_steps
    assert any(x.kind=="PHASE_ORDER_RULING_REQUIRED" for x in e.journal())
