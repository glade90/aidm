"""DES-018.7 generality: independently authored rosters, not B1/S25.
The mock interpreter chooses from the actual offered options; the host
still validates and executes every action. No live model calls.
"""
from dataclasses import replace
import json
import pytest
from fastapi.testclient import TestClient

from aidm.combat.state import (Combatant, CombatSide, Controller, Origin,
    EncounterParty, OpposingForce, MonsterGroup, AreaRef, BattlegroundDefinition,
    ActorPlacement, PositionRef, EncounterDefinition, EquipmentRef, AbilityValue)
from aidm.combat.engine import DiceKit
from aidm.combat.dice import Die, FixedRollSource
from aidm.combat.rules_reference import RuleProfile, PrototypeReferenceProvider
from aidm.combat.session import CombatSessionService
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.computed_geometry import ActorFootprint, ComputedScene, PROVENANCE
from aidm.geometry import SpatialNode, SpatialSnapshot
from aidm.movement import MovementAllowance, MoveIntent
from aidm.battle_registry import BattleFixture
from aidm.combat.test.test_party_plan import NarrationPolicy, start, declare
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.web.app import create_chat_app
from aidm.config import load_config
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.party_plan import PartyPlanAgent
from aidm.combat.live_policy import OpenAIResponsesPolicy


def general_battle(n_party,n_foes,spacing,diameters,rates):
    profile=RuleProfile(stationary_fixture=False,fixture_loadout_confirmed=True)
    pside,fside="expedition","wild-force"
    group="independent-group"
    ref="synthetic.reference.beast"
    abilities=tuple(AbilityValue(k,12) for k in ("STR","INT","WIS","CON","DEX","CHA"))
    party=tuple(Combatant(f"exp-{i}",f"Explorer {i}",pside,Origin.CHARACTER,
        f"character.reference.{i}",Controller.HUMAN if i==0 else Controller.AGENT,
        8,8,class_level_ref="human.fighter.1",armor_class_source=4,ability_scores=abilities,
        equipped_items=(EquipmentRef("longsword","Longsword","test.review"),))
        for i in range(n_party))
    foes=tuple(Combatant(f"wild-{i}",f"Creature {i}",fside,Origin.CREATURE,ref,
        Controller.AGENT,6,6,group_id=group,armor_class_source=6,
        monster_hd_ref="owner.HD1",save_profile_ref="owner.SaveF1",
        equipped_items=(EquipmentRef("handaxe","Handaxe","test.review"),),publicly_visible=True)
        for i in range(n_foes))
    members=party+foes
    area=AreaRef("generic-room",("open",))
    nodes=tuple(SpatialNode(a.encounter_actor_id,"actor",area.area_id,"local",x,i*12,0)
        for x,side in ((0,party),(spacing,foes)) for i,a in enumerate(side))
    shapes=tuple(ActorFootprint(a.encounter_actor_id,"test.occupancy",d,d,0,6,False)
        for side,d in ((party,diameters[0]),(foes,diameters[1])) for a in side)
    computed=ComputedScene((-10,-10,-1),(90,90,10),True,profile.profile_id,
        "generic.scene",actors=shapes,contact_melee=True,open_space_no_cover=True)
    battleground=BattlegroundDefinition(area,tuple(ActorPlacement(a.encounter_actor_id,PositionRef("open"))
        for a in members),spatial_snapshot=SpatialSnapshot(1,nodes,(),PROVENANCE),computed_scene=computed)
    definition=EncounterDefinition("generic-combat",EncounterParty("expedition-fixture",
        CombatSide(pside,"PARTY",party)),(OpposingForce("wild-fixture",
        CombatSide(fside,"OPPONENTS",foes,default_controller=Controller.AGENT),
        (MonsterGroup(group,tuple(a.encounter_actor_id for a in foes),ref),)),),
        battleground,profile.profile_id)
    dice=DiceKit({s.side_id:Die(s.side_id+"-initiative",6,"white") for s in definition.sides},
        {a.encounter_actor_id:Die(a.encounter_actor_id+"-attack",20,"gold") for a in members},
        {a.encounter_actor_id:Die(a.encounter_actor_id+"-damage",8 if a.origin is Origin.CHARACTER else 6,"red")
         for a in members})
    fixture=BattleFixture("generic-movement-test",definition,dice,profile)
    def allowance(definition):
        return lambda r:tuple(MovementAllowance(a.encounter_actor_id,r,
            rates[0 if a.origin is Origin.CHARACTER else 1],"test.allowance",profile.profile_id)
            for a in definition.members)
    return fixture,allowance


class OfferedOptionsTransport:
    """Deliberately ordinary deterministic test double, not runtime tactics."""
    def __init__(self):
        self.contexts=[]
    def __call__(self,body,key,timeout):
        ctx=json.loads(json.loads(body)["input"])
        self.contexts.append(ctx)
        orders=[]
        for row in ctx["actors"]:
            ident=row["actor_id"]
            movement=row["movement"]
            options=movement["approach_options"]
            # Move every test actor with a verified approach. This is only
            # the oracle's chosen tactic, never part of the host implementation.
            if options:
                chosen=min(options,key=lambda o:sum((v-w)**2 for v,w in zip(
                    o["destination"],movement["position_ft"])))
                action=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE"
                    and chosen["target_id"] in o.get("engagement_target_ids", o.get("targets", [])))
                order=MovementOrder(ident,"ATTACK_MELEE",action["weapon_ref"],chosen["target_id"],
                    "EXPLICIT" if ctx["request"]["operation"]=="HUMAN" else "AGENT",None,None,
                    MoveIntent(ident,tuple(chosen["destination"])))
            else:
                order=MovementOrder(ident,"HOLD",None,None,
                    "EXPLICIT" if ctx["request"]["operation"]=="HUMAN" else "AGENT",None,None,None,
                    tactical_reason="Deliberate test guard position.")
            orders.append(order_dict(order,movement_enabled=True))
        response={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":json.dumps(response)}]}]}
    def agent(self):
        return PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(
            OpenAIResponsesPolicy(api_key="test-only",model="configured-test-model",transport=self)))


@pytest.mark.parametrize("party_count,foe_count,spacing,diameters,rates",[
    (2,1,18,(4,2),(15,9)),
    (4,3,28,(6,4),(23,12)),
    (1,4,20,(2,8),(11,14)),
])
def test_general_managed_round_uses_actor_data_not_fixture_identity(party_count,foe_count,spacing,diameters,rates):
    fixture,allowance=general_battle(party_count,foe_count,spacing,diameters,rates)
    transport=OfferedOptionsTransport()
    dice=FixedRollSource((6,3,*([1]*32)))
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        engine=svc._sessions["s1"].engine
        reply=declare(client,view,"Explorer 0 advances towards Creature 0 and attacks with the longsword.")
        contexts=transport.contexts
        assert len(contexts)==(3 if party_count>1 else 2)
        rows=[r for ctx in contexts for r in ctx["actors"]]
        assert {r["actor_id"] for r in rows}=={a.encounter_actor_id for a in engine.definition.members}
        for row in rows:
            rate=rates[0 if row["actor_id"].startswith("exp-") else 1]
            assert row["movement"]["allowance_ft"]==rate
            assert row["movement"]["approach_options"]
            assert all(0<o["distance_ft"]<=rate+1e-9 for o in row["movement"]["approach_options"])
        first=next(r for r in rows if r["actor_id"]=="exp-0")
        approach=next(o for o in first["movement"]["approach_options"] if o["target_id"]=="wild-0")
        assert approach["distance_ft"]==pytest.approx(min(rates[0],spacing-sum(diameters)/2))
        events=[e for e in engine.journal() if e.kind=="MOVEMENT_RESOLVED"]
        assert events and any(e.actor_id.startswith("wild-") for e in events)
        for e in events:
            assert e.details["actual_feet"]<=rates[0 if e.actor_id.startswith("exp-") else 1]+1e-9
            assert " -> " in e.public_message
        assert not engine._blocked_reason
        assert reply["combat"]["current_round"]==2
        assert engine.clock_runtime.player_clock()["completed_combat_rounds"]==1


@pytest.mark.parametrize("fault",["authoritative","stationary","legacy_geometry","mixed_prototype"])
def test_general_synthetic_adapter_does_not_bypass_authority(fault):
    fixture,allowance=general_battle(2,1,18,(4,2),(15,9))
    kwargs={}
    if fault=="authoritative":
        kwargs["require_authoritative_rules"]=True
    elif fault=="stationary":
        fixture=replace(fixture,profile=replace(fixture.profile,stationary_fixture=True))
    elif fault=="legacy_geometry":
        ground=fixture.definition.battleground
        fixture=replace(fixture,definition=replace(fixture.definition,battleground=replace(
            ground,computed_scene=None)))
    else:
        kwargs["prototype_encounter"]=fixture.definition
    with pytest.raises(ValueError):
        CombatSessionService(whole_party=True,party_plan_agent=OfferedOptionsTransport().agent(),
            battle_fixtures=(fixture,),movement_allowance_factory=allowance,**kwargs)

def test_registered_synthetic_adapter_does_not_activate_default_battle():
    fixture,allowance=general_battle(2,1,18,(4,2),(15,9))
    svc=CombatSessionService(whole_party=True,party_plan_agent=OfferedOptionsTransport().agent(),
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    assert svc._fresh_encounter("generic",fixture.fixture_id).engine._movement_enabled
    assert not svc._fresh_encounter("default").engine._movement_enabled


# Live corrective oracles: semantic proposals are controlled doubles;
# actual target binding, geometry, initiative, dice and execution are real.
from aidm.combat.party_plan import ask_plan, independent_orders, PlanError
from aidm.combat.engine import CombatCommand
from aidm.provider_audit import audit_turn, audit_round
from threading import Lock
from time import sleep, perf_counter
from statistics import median

class SemanticTransport(OfferedOptionsTransport):
    def __init__(self, *, latency=0, human_target=None, retreat_actor=None, deliberately_hold=False):
        super().__init__()
        self.latency=latency
        self.human_target=human_target
        self.retreat_actor=retreat_actor
        self.deliberately_hold=deliberately_hold
        self.lock=Lock()
        self.active=0
        self.peak=0

    def __call__(self,body,key,timeout):
        ctx=json.loads(json.loads(body)["input"])
        with self.lock:
            self.contexts.append(ctx)
            self.active+=1
            self.peak=max(self.peak,self.active)
        try:
            if self.latency: sleep(self.latency)
            orders=[]
            human=ctx["request"]["operation"]=="HUMAN"
            for row in ctx["actors"]:
                ident=row["actor_id"]
                if human:
                    opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
                    # Relative target is intentionally null, not an ID supplied
                    # by the oracle. Host determines the actual target.
                    order=MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],
                        self.human_target,"EXPLICIT",None,None,approach=False)
                elif ident==self.retreat_actor:
                    x,y,z=row["movement"]["position_ft"]
                    order=MovementOrder(ident,"HOLD",None,None,"AGENT",None,None,
                        MoveIntent(ident,(x+7,y,z),"RETREAT"),tactical_reason="Purposeful retreat.")
                else:
                    # The model double chooses the tactic, not the referee.
                    if self.deliberately_hold:
                        order=MovementOrder(ident,"HOLD",None,None,"AGENT",None,None,
                            tactical_reason="Guard this position deliberately.")
                    else:
                        opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
                        order=MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],None,
                            "AGENT",None,None,approach=True)
                orders.append(order_dict(order,movement_enabled=True))
            response={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(response)}]}]}
        finally:
            with self.lock: self.active-=1


def run_semantic_round(fixture,allowance,transport,faces,text,answer=None):
    source=FixedRollSource((*faces,*([1]*64)))
    policy=NarrationPolicy()
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=policy,roll_source_factory=lambda:source,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        reply=declare(client,view,text)
        engine=svc._sessions["s1"].engine
        if answer is not None:
            # DES-004.3.11: a PC whose named target is no longer available is
            # asked once; the round resumes at the same checkpoint when answered.
            pending=reply["combat"]["next_decision"]
            assert pending["input_kind"]=="REPLACEMENT_TARGET",reply
            assert reply["combat"]["current_round"]==1 and not engine._blocked_reason
            reply=declare(client,reply["combat"],answer,ident="replacement")
        assert not engine._blocked_reason,reply
        assert reply["combat"]["current_round"]==2,reply
        return engine,source,reply,policy


@pytest.mark.parametrize("faces",[(6,3),(3,6),(4,4)])
@pytest.mark.parametrize("n,diameters",[(1,(4,2)),(2,(6,4)),(3,(2,8))])
def test_relative_nearest_contact_and_ordinary_autonomous_attacks_all_initiatives(faces,n,diameters):
    fixture,allowance=general_battle(n,n,sum(diameters)/2,diameters,(23,14))
    transport=SemanticTransport()
    e,source,reply,_=run_semantic_round(fixture,allowance,transport,faces,
        "Each person in the party attacks its nearest enemy with melee.")
    attacks=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"]
    assert len(attacks)==2*n and source.cursor==2+2*n
    assert {x.actor_id for x in attacks}=={a.encounter_actor_id for a in e.definition.members}
    for event in attacks:
        side,index=event.actor_id.split("-")
        assert event.details["target_id"]==("wild-" if side=="exp" else "exp-")+index
        assert event.details.get("simultaneous",False)==(faces[0]==faces[1])
    assert all(x.details["actual_feet"]==0 for x in e.journal() if x.kind=="MOVEMENT_RESOLVED")
    assert not any(x.kind in ("ACTION_HELD","NO_LEGAL_MELEE_TARGET") for x in e.journal())
    assert e.clock_runtime.player_clock()["completed_combat_rounds"]==1


@pytest.mark.parametrize("faces",[(6,3),(3,6),(4,4)])
@pytest.mark.parametrize("relative",[True,False])
def test_named_target_loss_vs_relative_current_contact(faces,relative):
    fixture,allowance=general_battle(1,2,3,(4,2),(20,15))
    ground=fixture.definition.battleground
    snapshot=replace(ground.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=0,y_ft=3) if n.entity_id=="wild-1" else n
        for n in ground.spatial_snapshot.nodes))
    fixture=replace(fixture,definition=replace(fixture.definition,
        battleground=replace(ground,spatial_snapshot=snapshot)))
    transport=SemanticTransport(human_target=None if relative else "wild-0",
        retreat_actor="wild-0",deliberately_hold=True)
    asked=not relative and faces[0]<=faces[1]
    e,source,reply,policy=run_semantic_round(fixture,allowance,transport,faces,
        "Explorer 0 attacks the nearest enemy." if relative else "Explorer 0 attacks Creature 0.",
        answer="nearest" if asked else None)
    attacks=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"]
    skips=[x for x in e.journal() if x.kind=="NO_LEGAL_MELEE_TARGET"]
    if faces[0]>faces[1]:
        # The winning ordinary attack sees the original contact. Losing
        # retreat is not yet committed, regardless of relative/named order.
        assert [(x.actor_id,x.details["target_id"]) for x in attacks]==[("exp-0","wild-0")]
        retreat=next(x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED" and x.actor_id=="wild-0")
        assert attacks[0].seq<retreat.seq and retreat.details["actual_feet"]>0
        assert source.cursor==3 and not skips
    elif relative:
        assert [(x.actor_id,x.details["target_id"]) for x in attacks]==[("exp-0","wild-1")]
        assert source.cursor==3 and not skips
    else:
        # DES-004.3.11 (owner, 17 Dec): the named target left reach while Creature 1
        # is in contact, so the PC is asked instead of silently losing the attack.
        # The answer resumes the same actor and phase; nothing is re-declared.
        required=[x for x in e.journal() if x.kind=="REPLACEMENT_TARGET_REQUIRED"]
        resolved=[x for x in e.journal() if x.kind=="REPLACEMENT_TARGET_RESOLVED"]
        assert len(required)==1 and required[0].details["reason"]=="TARGET_NOT_IN_CONTACT"
        assert [c["target_id"] for c in required[0].details["candidates"]]==["wild-1"]
        assert len(resolved)==1 and resolved[0].details["selected_target_id"]=="wild-1"
        assert [(x.actor_id,x.details["target_id"]) for x in attacks]==[("exp-0","wild-1")]
        assert attacks[0].details.get("simultaneous",False)==(faces[0]==faces[1])
        assert source.cursor==3 and not skips
        assert any("Explorer 0 chooses Creature 1 instead of Creature 0" in text
                   for texts in policy.calls for text in texts)
    assert len([x for x in e.journal() if x.kind=="ACTION_HELD"])==2
    assert e.clock_runtime.player_clock()["completed_combat_rounds"]==1


def test_semantic_approach_rejects_unauthorised_disengagement_and_preserves_contact():
    fixture,allowance=general_battle(1,1,3,(4,2),(20,15))
    svc=CombatSessionService(whole_party=True,party_plan_agent=SemanticTransport().agent(),
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    e=svc._fresh_encounter("contact",fixture.fixture_id).engine
    intent=e.preflight_attack("exp-0","ATTACK_MELEE","longsword")
    with pytest.raises(ValueError,match="Normal movement cannot disengage"):
        e.preflight_move(MoveIntent("exp-0",(-5,0,0)),intent,e.current_movement_grants())
    receipt=e.preflight_move(MoveIntent("exp-0",(-5,0,0),"FIGHTING_WITHDRAWAL"),
        intent,e.current_movement_grants())
    assert receipt.actual_feet==5


def test_independent_provider_parallel_latency_and_audit_isolation(monkeypatch,tmp_path,capsys):
    fixture,allowance=general_battle(2,2,18,(4,2),(15,9))
    results={}
    for parallel in (False,True):
        monkeypatch.setattr(OpenAIResponsesPolicy,"allows_parallel_planning",property(lambda self:parallel))
        samples=[]
        for i in range(5):
            transport=SemanticTransport(latency=0.075)
            trace_dir=tmp_path/("parallel" if parallel else "serial")/str(i)
            agent=PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(
                OpenAIResponsesPolicy(api_key="test-only",model="configured-test-model",
                    transport=transport,trace_directory=trace_dir)))
            svc=CombatSessionService(whole_party=True,party_plan_agent=agent,
                battle_fixtures=(fixture,),movement_allowance_factory=allowance)
            active=svc._fresh_encounter("bench",fixture.fixture_id)
            e=active.engine
            with audit_turn("bench-"+str(i),"bench-request"):
                audit_round(e.definition.encounter_id,e.round_index)
                t=perf_counter()
                orders=independent_orders(e,("exp-1","wild-0","wild-1"),bundles=(),
                    agent=agent,trace_id="bench-"+str(i))
                samples.append((perf_counter()-t)*1000)
            assert len(orders)==3 and len(transport.contexts)==2
            assert transport.peak==(2 if parallel else 1)
            assert {frozenset(r["actor_id"] for r in x["actors"]) for x in transport.contexts}=={
                frozenset(("exp-1",)),frozenset(("wild-0","wild-1"))}
            trace,=trace_dir.glob("*.telemetry.jsonl")
            rows=[json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
            completed=[r for r in rows if r["event"]=="llm.completed"]
            validated=[r for r in rows if r["event"]=="llm.domain_validation"]
            assert len(completed)==len(validated)==2
            assert {r["request_id"] for r in completed}=={r["request_id"] for r in validated}
            assert [r["sequence"] for r in rows]==list(range(1,len(rows)+1))
            assert all(r["validation"]=="PASSED" for r in validated)
            assert next(r for r in rows if r["event"]=="workflow.summary")["llm_calls"]==2
            assert not any(x.kind=="SIDE_INITIATIVE" for x in e.journal())
        results["parallel" if parallel else "serial"]=(median(samples),max(samples))
    with capsys.disabled():
        print("MOVEMENT_LATENCY_CONTROLLED_MS serial_median=%.3f serial_max=%.3f parallel_median=%.3f parallel_max=%.3f injected_provider_ms=75 trials=5" %
            (*results["serial"],*results["parallel"]))


def test_enemy_wire_packet_and_repair_are_observation_only():
    """Inspect actual serialized Responses request at the injected transport seam."""
    fixture,allowance=general_battle(2,2,18,(4,2),(15,9))
    service=CombatSessionService(whole_party=True,party_plan_agent=SemanticTransport().agent(),
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    e=service._fresh_encounter("privacy",fixture.fixture_id).engine
    # Hidden metadata deliberately contains recognizable canaries. No changes
    # to observed geometry, wielded equipment, or authority are made.
    from dataclasses import replace
    party=e.definition.party.members
    for a in party:
        e._actors[a.encounter_actor_id]=replace(a,hidden_traits=("PRIVATE_ABILITY_CANARY",),
            special_action_refs=("PRIVATE_SPELL_CANARY",),
            class_level_ref="PRIVATE_CLASS_CANARY")
    private_text="PRIVATE_PLAYER_INTENTION_CANARY"
    packets=[]
    class RetryTransport:
        def __call__(self,body,key,timeout):
            packet=json.loads(body)
            packets.append(packet)
            ctx=json.loads(packet["input"])
            orders=[]
            for row in ctx["actors"]:
                orders.append(order_dict(MovementOrder(row["actor_id"],"HOLD",None,None,
                    "AGENT",None,None,tactical_reason=None if len(packets)==1 else "Guard position."),
                    movement_enabled=True))
            result={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(result)}]}]}
    agent=PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(
        OpenAIResponsesPolicy(api_key="test-only",model="configured-test-model",transport=RetryTransport())))
    ids=tuple(a.encounter_actor_id for a in e.definition.opposing_forces[0].side.members)
    proposal=ask_plan(agent,e,text=private_text,required=ids,human=False,active_combat=True)
    assert len(packets)==2 and all(o.action=="HOLD" and o.movement is None for o in proposal.orders)
    for raw in packets:
        ctx=json.loads(raw["input"])
        assert ctx["request"]["original_player_text"]==""
        assert ctx["accepted_history"]==ctx["draft"]==[]
        assert {a["actor_id"] for a in ctx["actors"]}==set(ids)
        wire=json.dumps(raw)
        for secret in ("PRIVATE_ABILITY_CANARY","PRIVATE_SPELL_CANARY","PRIVATE_CLASS_CANARY",private_text):
            assert secret not in wire
        for a in ctx["actors"]:
            assert "own_current_hp" in a and "own_max_hp" in a
            assert "nearest_melee_target" not in a["movement"]
            assert all(set(v)<= {"actor_id","position_ft","observation","relationship","apparent_height_ft","apparent_wielded_weapon"}
                       for v in a["movement"]["visible_actor_positions"])
        assert all(ctx["target_names"].get(a.encounter_actor_id) in (None,"Observed opponent") for a in party)
    assert json.loads(packets[1]["input"])["request"]["repair_reason"]["code"]=="UNJUSTIFIED_HOLD"


def test_autonomous_explicit_tactic_is_never_normalized_to_nearest():
    from aidm.combat.party_plan import bind_movement_order
    fixture,allowance=general_battle(2,1,18,(4,2),(15,9))
    service=CombatSessionService(whole_party=True,party_plan_agent=SemanticTransport().agent(),
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    e=service._fresh_encounter("tactic",fixture.fixture_id).engine
    ident="wild-0"
    chosen=MovementOrder(ident,"ATTACK_MELEE","handaxe","exp-1","AGENT",None,None,approach=True)
    bound=bind_movement_order(e,chosen,human=False)
    assert bound.action==chosen.action and bound.target_id=="exp-1"
    assert bound.movement.approach_target=="exp-1"
    hold=MovementOrder(ident,"HOLD",None,None,"AGENT",None,None,tactical_reason="Cover the exit")
    assert bind_movement_order(e,hold,human=False)==hold


@pytest.mark.parametrize("faces",[(6,3),(3,6),(4,4)])
def test_tactician_named_non_nearest_choice_and_wire_privacy_across_repair(faces):
    fixture,allowance=general_battle(2,1,3,(4,2),(20,15))
    definition=fixture.definition
    party=definition.party
    ground=definition.battleground
    members=tuple(replace(a,source_ref="PRIVATE_CHARACTER_SHEET_SENTINEL",
        hp_current=71+i,hp_max=93+i) for i,a in enumerate(party.members))
    party=replace(party,side=replace(party.side,members=members))
    snapshot=replace(ground.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=3,y_ft=4) if n.entity_id=="exp-1" else n
        for n in ground.spatial_snapshot.nodes))
    computed=replace(ground.computed_scene,actors=tuple(
        replace(a,d1_ft=6,d2_ft=6) if a.actor_id=="exp-1" else a
        for a in ground.computed_scene.actors))
    fixture=replace(fixture,definition=replace(definition,party=party,
        battleground=replace(ground,spatial_snapshot=snapshot,computed_scene=computed)))
    class ChoiceTransport(OfferedOptionsTransport):
        def __init__(self):
            super().__init__()
            self.enemy_packets=[]
        def __call__(self,body,key,timeout):
            wire=json.loads(body)
            ctx=json.loads(wire["input"])
            human=ctx["request"]["operation"]=="HUMAN"
            enemy=any(row["actor_id"]=="wild-0" for row in ctx["actors"])
            if enemy:
                self.enemy_packets.append(wire)
            rows=[]
            for row in ctx["actors"]:
                ident=row["actor_id"]
                if enemy and len(self.enemy_packets)>1:
                    # Deliberately choose the farther, still adjacent target.
                    order=MovementOrder(ident,"ATTACK_MELEE","handaxe","exp-1","AGENT",None,None)
                else:
                    order=MovementOrder(ident,"HOLD",None,None,
                        "EXPLICIT" if human else "AGENT",None,None,
                        tactical_reason=None if enemy or human else "Guard deliberately")
                rows.append(order_dict(order,movement_enabled=True))
            response={"status":"PLAN","orders":rows,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(response)}]}]}
    transport=ChoiceTransport()
    # Reviewed runtime has separate per-side budgets; directly exercise the
    # actual serialized proposal/repair path on the generic fixture first.
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    engine=svc._fresh_encounter("privacy",fixture.fixture_id).engine
    assert engine.nearest_target("wild-0",("exp-0","exp-1"))=="exp-0"
    proposal=ask_plan(transport.agent(),engine,text="PRIVATE_PLAYER_INTENTION_SENTINEL",
        required=("wild-0",),human=False,active_combat=True)
    assert proposal.orders[0].target_id=="exp-1" and proposal.orders[0].movement is None
    assert len(transport.enemy_packets)==2
    for wire in transport.enemy_packets:
        ctx=json.loads(wire["input"])
        assert wire["store"] is False
        assert "PRIVATE_CHARACTER_SHEET_SENTINEL" not in wire["input"]
        assert "PRIVATE_PLAYER_INTENTION_SENTINEL" not in wire["input"]
        assert ctx["accepted_history"]==ctx["draft"]==[]
        assert ctx["request"]["original_player_text"]==""
        assert [r["actor_id"] for r in ctx["actors"]]==["wild-0"]
        assert ctx["target_names"]["exp-0"]=="Observed opponent"
        assert ctx["target_names"]["exp-1"]=="Observed opponent"
        assert ctx["actors"][0]["own_current_hp"]==6
        assert ctx["actors"][0]["own_max_hp"]==6
        assert "nearest_melee_target" not in ctx["actors"][0]["movement"]
        assert "class_level_ref" not in wire["input"] and "armor_class_source" not in wire["input"]
        assert "ability_scores" not in wire["input"] and "effective_abilities" not in wire["input"]
        assert ":71" not in wire["input"] and ":93" not in wire["input"]
    assert json.loads(transport.enemy_packets[1]["input"])["request"]["repair_reason"]["code"]=="UNJUSTIFIED_HOLD"
    # Reuse the now-correct model response (no repair budget contention in
    # this synthetic session), and execute one real attack through the host.
    e,source,_,_=run_semantic_round(fixture,allowance,transport,faces,"Hold position.")
    attacks=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"]
    assert [(x.actor_id,x.details["target_id"]) for x in attacks]==[("wild-0","exp-1")]
    assert source.cursor==3


def test_movement_http_timeout_unknown_outcome_reconciles_without_duplicate_action():
    from threading import Event
    from aidm.combat.test.test_combat_session import log
    fixture,allowance=general_battle(1,1,3,(4,2),(20,15))
    class SlowOnce(SemanticTransport):
        def __init__(self):
            super().__init__()
            self.started,self.release=Event(),Event()
        def __call__(self,body,key,timeout):
            if not self.started.is_set():
                self.started.set()
                self.release.wait(timeout=10)
            return super().__call__(body,key,timeout)
    transport=SlowOnce()
    dice=FixedRollSource((6,3,1,1))
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test",
        "AIDM_REQUEST_TIMEOUT_SECONDS":"1.0"}),logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        decision=view["next_decision"]
        body={"kind":"DECLARE","encounter_id":view["encounter_id"],
            "decision_token":decision["decision_token"],
            "expected_encounter_version":view["state_version"],
            "client_action_id":"timed-plan","log_since_sequence":view["log_next_cursor"]}
        if decision["actor_id"] is not None: body["actor_id"]=decision["actor_id"]
        request={"session_id":"s1","correlation_id":"timed-plan",
            "message":"Attack nearest.","combat":body}
        try:
            failed=client.post("/api/turn",json=request)
            assert transport.started.is_set() and failed.status_code==504
            assert failed.json()["error"]["code"]=="TIMEOUT"
            assert dice.cursor==0
        finally:
            transport.release.set()
        # This read acquires the encounter lock; it observes the committed
        # result only after the worker is done. Never retry the timed command.
        deadline=perf_counter()+5
        while True:
            checked=log(client,view)
            if checked["status"]!="BLOCKED":
                break
            assert perf_counter()<deadline
            sleep(0.01)
        assert checked["combat"]["current_round"]==2,checked
        assert dice.cursor==4 and len(transport.contexts)==2
        e=svc._sessions["s1"].engine
        before=e.snapshot(),e.journal(),e.spatial_provider.snapshot()
        duplicate=client.post("/api/turn",json=request).json()
        assert duplicate["status"]=="BLOCKED"
        assert dice.cursor==4 and before==(e.snapshot(),e.journal(),e.spatial_provider.snapshot())


@pytest.mark.parametrize("diameters,rate",[((4,2),5),((6,4),7),((2,8),9)])
@pytest.mark.parametrize("initiative",[(6,3),(3,6),(4,4)])
def test_autonomous_continues_partial_approach_in_rounds_two_and_three(diameters,rate,initiative):
    """Real multi-round geometry and referee, with a controlled CB02 tactician."""
    spacing=sum(diameters)/2+3*rate
    fixture,allowance=general_battle(1,1,spacing,diameters,(20,rate))
    class MultiRoundTransport(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            packet=json.loads(body)
            ctx=json.loads(packet["input"])
            self.contexts.append(ctx)
            orders=[]
            for row in ctx["actors"]:
                ident=row["actor_id"]
                if ctx["request"]["operation"]=="HUMAN":
                    order=MovementOrder(ident,"HOLD",None,None,"EXPLICIT",None,None)
                else:
                    opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
                    assert "OFFENSIVE DEFAULT" in packet["instructions"]
                    assert "movement_contract" not in ctx
                    assert row["movement"]["approach_options"]
                    preview=row["movement"]["approach_options"][0]
                    assert preview["reaches_footprint_contact"]==(ctx["round"]==3)
                    if ctx["round"]==1:
                        assert row["own_previous_round"] is None
                    else:
                        previous=row["own_previous_round"]
                        assert previous["round"]==ctx["round"]-1
                        assert previous["declared_action"]=="ATTACK_MELEE"
                        assert previous["declared_movement"] is True
                        assert previous["actual_movement_ft"]==pytest.approx(rate)
                        assert previous["attack_outcome"]=="NO_LEGAL_MELEE_TARGET"
                    order=MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],
                        opt["engagement_target_ids"][0],"AGENT",None,None,approach=True)
                orders.append(order_dict(order,movement_enabled=True))
            response={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(response)}]}]}
    transport=MultiRoundTransport()
    dice=FixedRollSource((*initiative,*initiative,*initiative,1))
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        e=svc._sessions["s1"].engine
        for round_index in (1,2,3):
            reply=declare(client,view,"Explorer 0 holds position.",ident=f"advance-{round_index}")
            assert reply["combat"]["current_round"]==round_index+1,reply
            view=reply["combat"]
        moves=[x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED" and x.actor_id=="wild-0"]
        assert [x.round_index for x in moves]==[1,2,3]
        assert all(x.details["actual_feet"]==pytest.approx(rate) for x in moves)
        attacks=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"]
        assert [(x.round_index,x.actor_id) for x in attacks]==[(3,"wild-0")]
        assert dice.cursor==7
        assert not e._blocked_reason
        assert view["clock"]["completed_combat_rounds"]==3
        packets=[c for c in transport.contexts if c["request"]["operation"]=="INDEPENDENT"]
        assert [c["round"] for c in packets]==[1,2,3]
        assert [c["actors"][0]["movement"]["position_ft"][0] for c in packets]==pytest.approx(
            [spacing,spacing-rate,spacing-2*rate])


def test_autonomous_reposition_previews_are_legal_but_not_forced():
    from aidm.combat.party_plan import plan_context, validate_order
    fixture,allowance=general_battle(1,1,40,(4,2),(15,5))
    svc=CombatSessionService(whole_party=True,party_plan_agent=SemanticTransport().agent(),
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    e=svc._fresh_encounter("reposition",fixture.fixture_id).engine
    before=e.journal(),e.spatial_provider.snapshot()
    ctx=plan_context(e,("wild-0",),human=False)
    row=ctx["actors"][0]["movement"]
    assert row["currently_engaged"] is False
    assert row["reposition_options"]
    lateral=next(o for o in row["reposition_options"] if abs(o["destination"][1])>1)
    chosen=MovementOrder("wild-0","HOLD",None,None,"AGENT",None,None,
        MoveIntent("wild-0",tuple(lateral["destination"])),
        tactical_reason="Reposition to an unobstructed flank.", tactical_maneuver="FLANK")
    assert validate_order(e,chosen,allowed=("wild-0",),human=False).action=="HOLD"
    # Legitimate stationary guarding remains an available LLM choice.
    hold=MovementOrder("wild-0","HOLD",None,None,"AGENT",None,None,
        tactical_reason="Guard the vulnerable position rather than advance.")
    assert validate_order(e,hold,allowed=("wild-0",),human=False).action=="HOLD"
    assert (e.journal(),e.spatial_provider.snapshot())==before


def test_multiple_autonomous_actors_reassess_and_execute_different_tactics_each_round():
    """Partial advances and a chosen flank reposition are not stationary HOLD."""
    fixture,allowance=general_battle(1,2,40,(4,2),(15,5))
    class SideTactician(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            self.contexts.append(ctx)
            orders=[]
            for row in ctx["actors"]:
                ident=row["actor_id"]
                if ctx["request"]["operation"]=="HUMAN":
                    order=MovementOrder(ident,"HOLD",None,None,"EXPLICIT",None,None)
                elif ctx["round"]==2 and ident=="wild-0":
                    previous=row["own_previous_round"]
                    assert previous["declared_action"]=="ATTACK_MELEE"
                    assert previous["declared_target"]=="exp-0"
                    assert previous["actual_movement_ft"]>0
                    y=row["movement"]["position_ft"][1]
                    lateral=next(o for o in row["movement"]["alternative_reposition_options"]
                                 if o["destination"][1]<y-1)
                    order=MovementOrder(ident,"HOLD",None,None,"AGENT",None,None,
                        MoveIntent(ident,tuple(lateral["destination"])),
                        tactical_reason="Move laterally to change the approach bearing.", tactical_maneuver="FLANK")
                else:
                    if ctx["round"]==3 and ident=="wild-0":
                        previous=row["own_previous_round"]
                        assert previous["declared_action"]=="HOLD"
                        assert previous["declared_movement"]
                        assert previous["actual_movement_ft"]>0
                        assert previous["attack_outcome"]=="ACTION_HELD"
                    opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
                    order=MovementOrder(ident,"ATTACK_MELEE",opt["weapon_ref"],
                        opt["engagement_target_ids"][0],"AGENT",None,None,approach=True)
                orders.append(order_dict(order,movement_enabled=True))
            response={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(response)}]}]}
    transport=SideTactician()
    dice=FixedRollSource((6,3,3,6,4,4))
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        e=svc._sessions["s1"].engine
        for round_index in (1,2,3):
            reply=declare(client,view,"Explorer 0 holds position.",ident=f"mixed-{round_index}")
            assert reply["combat"]["current_round"]==round_index+1,reply
            view=reply["combat"]
        events=e.journal()
        moves=[x for x in events if x.kind=="MOVEMENT_RESOLVED"]
        assert {(x.round_index,x.actor_id) for x in moves}=={
            (r,a) for r in (1,2,3) for a in ("wild-0","wild-1")}
        assert all(0<x.details["actual_feet"]<=5+1e-9 for x in moves)
        lateral=next(x for x in moves if x.round_index==2 and x.actor_id=="wild-0")
        assert lateral.details["destination"][1]<lateral.details["origin"][1]-1
        assert not any(x.kind=="MELEE_RESOLVED" for x in events)
        assert dice.cursor==6
        assert not e._blocked_reason
        assert view["clock"]["completed_combat_rounds"]==3


@pytest.mark.parametrize("faces",[(6,3),(3,6),(4,4)])
@pytest.mark.parametrize("target_only",[False,True])
def test_named_attack_reassesses_committed_casualty_without_extra_rolls(faces,target_only):
    """Two combatants share a named preference; only a committed death releases it."""
    fixture,allowance=general_battle(2,2,5,(5,5),(20,15))
    d=fixture.definition
    party=replace(d.party,side=replace(d.party.side,members=tuple(
        replace(a,hp_current=1,controller=Controller.HUMAN) if a.encounter_actor_id=="exp-1" else a
        for a in d.party.members)))
    opposing=d.opposing_forces[0]
    opposing=replace(opposing,side=replace(opposing.side,members=tuple(
        replace(a,hp_current=1) if a.encounter_actor_id=="wild-0" else a
        for a in opposing.side.members)))
    # Every opponent is at exact five-foot footprint contact; allies do not overlap.
    points={"exp-0":(0,0),"exp-1":(0,6),"wild-0":(4,3),"wild-1":(-4,3)}
    ground=d.battleground
    snapshot=replace(ground.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=points[n.entity_id][0],y_ft=points[n.entity_id][1])
        for n in ground.spatial_snapshot.nodes))
    fixture=replace(fixture,definition=replace(d,party=party,opposing_forces=(opposing,),
        battleground=replace(ground,spatial_snapshot=snapshot)))
    class NamedTransport(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            self.contexts.append(ctx)
            human=ctx["request"]["operation"]=="HUMAN"
            orders=[]
            for row in ctx["actors"]:
                ident=row["actor_id"]
                ally=ident.startswith("exp-")
                opt=next(o for o in row["options"] if o["action"]=="ATTACK_MELEE")
                chosen="wild-0" if ally else "exp-1"
                assert chosen in opt["currently_legal_targets" if human else "attack_eligible_pre_move_ids"]
                orders.append(order_dict(MovementOrder(ident,"ATTACK_MELEE",
                    opt["weapon_ref"],chosen,"EXPLICIT" if human else "AGENT",None,None,
                    target_only=target_only),movement_enabled=True))
            response={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(response)}]}]}
    transport=NamedTransport()
    # First attack hits and kills the 1-HP preference; all subsequent attacks miss.
    dice=FixedRollSource((*faces,20,1,*([1]*8)))
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        reply=declare(client,view,"Attack the named opponent only." if target_only else
                      "Attack the named opponent.",ident="named-death")
        e=svc._sessions["s1"].engine
        if faces[0]>faces[1] and not target_only:
            # DES-004.3.11: the PC follower (HUMAN) is asked, once, before its
            # attack; the choice resumes the same phase without any extra roll.
            pending=reply["combat"]["next_decision"]
            assert pending["input_kind"]=="REPLACEMENT_TARGET" and pending["actor_id"]=="exp-1"
            assert pending["allowed_targets"]==["wild-1"] and dice.cursor==4
            assert reply["combat"]["current_round"]==1
            reply=declare(client,reply["combat"],"nearest",ident="named-death-replace")
        assert reply["combat"]["current_round"]==2,reply
        assert not e._blocked_reason
        attacks=[x for x in e.journal() if x.kind=="MELEE_RESOLVED"]
        hits={x.actor_id:x.details["target_id"] for x in attacks}
        if faces[0]==faces[1]:
            assert hits=={"exp-0":"wild-0","exp-1":"wild-0",
                          "wild-0":"exp-1","wild-1":"exp-1"}
            assert all(x.details.get("simultaneous") for x in attacks)
            assert dice.cursor==7
        else:
            winner_party=faces[0]>faces[1]
            follower="exp-1" if winner_party else "wild-1"
            replacement="wild-1" if winner_party else "exp-0"
            corpse="wild-0" if winner_party else "exp-1"
            assert e._is_dead(corpse)
            if target_only:
                assert follower not in hits
                lost=[x for x in e.journal() if x.kind=="NO_LEGAL_MELEE_TARGET" and x.actor_id==follower]
                assert len(lost)==1 and lost[0].details["policy"]=="TARGET_ONLY_FORFEIT"
                assert not [x for x in e.journal() if x.kind in ("REPLACEMENT_TARGET_REQUIRED","TARGET_REASSESSED")]
                assert dice.cursor==5
            else:
                assert hits[follower]==replacement
                assert dice.cursor==6
            assert len([x for x in attacks if x.details["target_id"]==corpse])==1
            assert corpse not in hits
        assert len(hits)==len(attacks)
        assert not [x for x in e.journal() if x.kind=="MOVEMENT_RESOLVED"]
        assert reply["combat"]["clock"]["completed_combat_rounds"]==1


def test_fallen_named_target_without_current_contact_skips_no_extra_movement():
    fixture,allowance=general_battle(2,2,5,(5,5),(20,15))
    d=fixture.definition
    opposing=d.opposing_forces[0]
    opposing=replace(opposing,side=replace(opposing.side,members=tuple(
        replace(a,hp_current=1) if a.encounter_actor_id=="wild-0" else a
        for a in opposing.side.members)))
    points={"exp-0":(0,0),"exp-1":(0,6),"wild-0":(4,3),"wild-1":(35,3)}
    ground=d.battleground
    snapshot=replace(ground.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=points[n.entity_id][0],y_ft=points[n.entity_id][1])
        for n in ground.spatial_snapshot.nodes))
    fixture=replace(fixture,definition=replace(d,opposing_forces=(opposing,),
        battleground=replace(ground,spatial_snapshot=snapshot)))
    class AttackOrHold(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            ctx=json.loads(json.loads(body)["input"])
            human=ctx["request"]["operation"]=="HUMAN"
            orders=[]
            for row in ctx["actors"]:
                ident=row["actor_id"]
                if ident.startswith("exp-"):
                    order=MovementOrder(ident,"ATTACK_MELEE","longsword","wild-0",
                        "EXPLICIT" if human else "AGENT",None,None)
                else:
                    order=MovementOrder(ident,"HOLD",None,None,"AGENT",None,None,
                        tactical_reason="Guard current position.")
                orders.append(order_dict(order,movement_enabled=True))
            response={"status":"PLAN","orders":orders,"clarify_actor":None,"message":None}
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps(response)}]}]}
    transport=AttackOrHold()
    dice=FixedRollSource((6,3,20,1))
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),
        logger=FakeLogger(),combat_session_handler=svc)
    with TestClient(app) as client:
        view=start(client,fixture)
        reply=declare(client,view,"Attack Creature 0.",ident="no-replacement")
        e=svc._sessions["s1"].engine
        assert reply["combat"]["current_round"]==2,reply
        assert not e._blocked_reason and e._is_dead("wild-0")
        skipped=[x for x in e.journal() if x.kind=="NO_LEGAL_MELEE_TARGET"]
        assert len(skipped)==1 and skipped[0].actor_id=="exp-1"
        assert skipped[0].details["reason"]=="FALLEN_TARGET_NO_ELIGIBLE_REPLACEMENT"
        assert not any(x.kind=="MOVEMENT_RESOLVED" for x in e.journal())
        assert dice.cursor==4
