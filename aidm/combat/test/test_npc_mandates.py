"""DES-004.3.9/.10 source and authority checks, no live-provider proof."""
from dataclasses import replace
import json

import pytest

from aidm.catalogue import CatalogueError
from aidm.combat.engine import CombatError
from aidm.combat.party_plan import ask_plan, MovementOrder, order_dict, plan_context
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_movement_generality import general_battle, OfferedOptionsTransport
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.state import Controller, FixtureError
from aidm.rule_profiles import RuleProfileRepository
from aidm.test.test_movement_occupancy import MovementProfileReader, offline_reviewed_battle


class ContextTransport(OfferedOptionsTransport):
    def __call__(self, body, key, timeout):
        ctx=json.loads(json.loads(body)["input"])
        self.contexts.append(ctx)
        orders=[MovementOrder(row["actor_id"],"HOLD",None,None,"AGENT",None,None,
                    tactical_reason="Explicit controlled support/guard test choice.")
                for row in ctx["actors"]]
        payload={"status":"PLAN","orders":[order_dict(o,movement_enabled=True) for o in orders],
                 "clarify_actor":None,"message":None}
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":json.dumps(payload)}]}]}


def test_standing_orders_authority_and_current_mandate():
    fixture,allowance=general_battle(4,1,18,(4,2),(15,9))
    d=fixture.definition
    pc,npc,other,unassigned=d.party.members
    npc=replace(npc,standing_orders="Advance and engage in melee.",commanding_pc_ref=pc.source_ref)
    other=replace(other,controller=Controller.HUMAN)
    party=replace(d.party,side=replace(d.party.side,members=(pc,npc,other,unassigned)))
    fixture=replace(fixture,definition=replace(d,party=party))
    transport=ContextTransport()
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    engine=svc._fresh_encounter("mandates",fixture.fixture_id).engine
    assert engine.standing_order_for(npc.encounter_actor_id)==npc.standing_orders
    with pytest.raises(CombatError,match="not authorised"):
        engine.set_standing_orders(commander_actor_id=other.encounter_actor_id,
            npc_actor_id=npc.encounter_actor_id,orders="Wrong commander")
    before=engine.snapshot()
    engine.set_standing_orders(commander_actor_id=pc.encounter_actor_id,
        npc_actor_id=npc.encounter_actor_id,orders="Remain behind the frontline and provide supported assistance.")
    after=engine.snapshot()
    assert {k:v for k,v in after.items() if k!="standing_orders"}=={
        k:v for k,v in before.items() if k!="standing_orders"}
    assert engine.standing_orders_for_bookkeeper()==((npc.source_ref,pc.source_ref,
        "Remain behind the frontline and provide supported assistance."),)
    ids=(npc.encounter_actor_id,unassigned.encounter_actor_id)
    result=ask_plan(transport.agent(),engine,text="",required=ids,human=False,active_combat=True)
    rows={r["actor_id"]:r for r in transport.contexts[-1]["actors"]}
    assert rows[ids[0]]["standing_orders"]["status"]=="RECORDED"
    assert rows[ids[0]]["standing_orders"]["orders"].startswith("Remain behind")
    assert rows[ids[0]]["own_class_level_ref"]==npc.class_level_ref
    assert rows[ids[0]]["own_abilities"]["STR"]==12
    assert rows[ids[1]]["standing_orders"]["status"]=="MISSING"
    assert "selected_attack_doctrine" not in rows[ids[0]]
    assert all(o.action=="HOLD" for o in result.orders)
    assert engine.snapshot()==after
    # The exact commanding association is validated at the encounter boundary.
    wrong=replace(npc,commanding_pc_ref="foreign-character")
    with pytest.raises(FixtureError,match="Commanding PC"):
        replace(d,party=replace(party,side=replace(party.side,members=(pc,wrong,other,unassigned))))


def test_exact_tactical_profile_and_source_scoped_context():
    old=RuleProfileRepository(MovementProfileReader(dead_rule=True)).load("AIDM_BASIC_APPROVED","v1.2")
    new=RuleProfileRepository(MovementProfileReader(tactical_rule=True)).load("AIDM_BASIC_APPROVED","v1.3")
    assert len(new.decisions)==14
    assert all(new.require(*d.key)==d for d in old.decisions)
    policy=new.require("HR-010","v1.0")
    assert policy.selected_value["requires_source_supported_aggression"] is True
    assert policy.selected_value["force_attack_or_move"] is False
    reader=MovementProfileReader(tactical_rule=True)
    reader.rows.pop()
    with pytest.raises(CatalogueError):
        RuleProfileRepository(reader).load("AIDM_BASIC_APPROVED","v1.3")
    fixture=offline_reviewed_battle(protected=True,tactical_rule=True)
    transport=ContextTransport()
    from aidm.test.test_movement_occupancy import OrdinaryModifierPolicy
    svc=CombatSessionService(whole_party=True,party_plan_agent=transport.agent(),
        intent_policy=NarrationPolicy(),battle_fixtures=(fixture,),require_authoritative_rules=True,
        fixture_modifier_policy=OrdinaryModifierPolicy())
    engine=svc._fresh_encounter("source-mandates",fixture.fixture_id).engine
    foes=tuple(a.encounter_actor_id for a in fixture.definition.opposing_forces[0].side.members)
    allied=tuple(a.encounter_actor_id for a in fixture.definition.party.members if a.controller is Controller.AGENT)
    assert len(allied)==1
    own=ask_plan(transport.agent(),engine,text="",required=allied,human=False,active_combat=True)
    context=transport.contexts[-1]
    assert context["actors"][0]["standing_orders"]["status"]=="RECORDED"
    # Use the actual canonical mock data, not an order injected by this test.
    from aidm.combat.fixtures import canonical_three_vs_three
    mock=next(a for a in canonical_three_vs_three().encounter.party.members if a.controller is Controller.AGENT)
    assert context["actors"][0]["standing_orders"]["orders"]==mock.standing_orders
    assert context["actors"][0]["standing_orders"]["commanding_pc_ref"]==next(
        a.source_ref for a in fixture.definition.party.members if a.encounter_actor_id=="alho")
    assert "own_monster_tactics" not in context["actors"][0]
    result=ask_plan(transport.agent(),engine,text="",required=foes,human=False,active_combat=True)
    context=transport.contexts[-1]
    for row in context["actors"]:
        assert row["own_monster_tactics"]["alignment"]=="Chaotic"
        assert row["selected_attack_doctrine"]["rule_id"]=="HR-010"
        assert "standing_orders" not in row
    assert "Chaotic alignment alone" in context["autonomous_mandates"]
    # Not a forced-action rule: the model's mechanically legal HOLD survives.
    assert result.status=="PLAN" and all(o.action=="HOLD" for o in result.orders)
    assert "selected_attack_doctrine" not in plan_context(engine,allied,human=False)["actors"][0]
