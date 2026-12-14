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
                    and chosen["target_id"] in o["targets"])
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
