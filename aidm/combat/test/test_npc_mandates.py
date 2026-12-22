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
    from aidm.prompt_registry import instructions_for
    assert "Chaotic alignment alone" in instructions_for("CB-02")
    assert "autonomous_mandates" not in context and "movement_contract" not in context
    for row in context["actors"]:
        facts = context["shared_actor_facts"]
        assert facts["monster_source"][row["monster_source_ref"]]["description"]
        assert facts["attack_doctrine"][row["attack_doctrine_ref"]]["policy"] == policy.selected_value
    # Not a forced-action rule: the model's mechanically legal HOLD survives.
    assert result.status=="PLAN" and all(o.action=="HOLD" for o in result.orders)
    assert "selected_attack_doctrine" not in plan_context(engine,allied,human=False)["actors"][0]


def test_tactical_projection_separates_contact_and_engagement_without_mutation():
    from copy import deepcopy
    from aidm.combat.party_plan import tactical_projection
    from aidm.prompt_registry import instructions_for
    raw = {
        "movement_mode": "REVIEWED_DATABASE",
        "combat_objective": {"active_combat": True, "actor_specific": True},
        "autonomous_mandates": "Selected source-backed mandate",
        "actors": [{
            "actor_id": "creature-a",
            "selected_attack_doctrine": {"rule_id": "HR-010", "revision": "v1.0"},
            "own_monster_tactics": {"alignment": "Chaotic", "description": "Aggressive"},
            "options": [
                {"action": "HOLD", "weapon_ref": None, "targets": []},
                {"action": "ATTACK_MELEE", "weapon_ref": "sword", "targets": ["a", "b"],
                 "currently_legal_targets": []},
            ],
            "movement": {"approach_options": [
                {"target_id": "a", "destination": [5.0, 0.0, 0.0], "distance_ft": 20.0,
                 "remaining_footprint_gap_ft": 0.0, "reaches_footprint_contact": True},
                {"target_id": "b", "destination": [0.0, 30.0, 0.0], "distance_ft": 30.0,
                 "remaining_footprint_gap_ft": 4.05, "reaches_footprint_contact": False},
            ]},
            "source_guidance": {"source@v1": "Specific attack exception"},
            "mechanical_reference": [{"weapon_ref": "sword", "damage": "1d6",
                                      "source": "rule", "revision": "v1"}],
            "reference_identity": ["rules", "profile", "v1.3"],
        }],
    }
    before = deepcopy(raw)
    view = tactical_projection(raw)
    assert raw == before
    row = view["actors"][0]
    assert list(view)[0] == "combat_objective"
    assert list(row).index("engagement_summary") < list(row).index("options")
    assert row["engagement_summary"] == {"attack_in_range": [], "contact_reachable": ["a"],
                                         "advance_without_contact": ["b"]}
    assert row["options"][0]["engagement_target_ids"] == ["a", "b"]
    assert row["options"][0]["attack_eligible_pre_move_ids"] == []
    assert "targets" not in row["options"][0] and "currently_legal_targets" not in row["options"][0]
    assert all(o["action"] != "HOLD" for o in row["options"])
    assert row["movement"] == raw["actors"][0]["movement"]
    assert view["shared_actor_facts"]["source_guidance"][row["source_guidance_ref"]] == raw["actors"][0]["source_guidance"]
    assert view["shared_actor_facts"]["monster_source"][row["monster_source_ref"]] == raw["actors"][0]["own_monster_tactics"]
    assert row["selected_attack_doctrine"] == raw["actors"][0]["selected_attack_doctrine"]
    assert row["weapon_capabilities"] == [{"weapon_ref": "sword", "damage": "1d6"}]
    assert "mechanical_reference" not in row and "reference_identity" not in row
    assert view["rules_reference_identity"] == raw["actors"][0]["reference_identity"]
    assert "An empty approach_options list does NOT prevent an in-range attack" in instructions_for("CB-02")
    assert "autonomous_mandates" not in view
    assert tactical_projection({"actors": []}) == {"actors": []}


@pytest.mark.parametrize("expanded",[False,True])
def test_exact_trace_packet_replay_comparison_is_read_only(tmp_path,expanded):
    from html import escape
    from aidm.combat.party_plan import MOVEMENT_SCHEMA, INDEPENDENT_MOVEMENT_SCHEMA
    from aidm.replay_cb02_trace import compare
    # Minimal synthetic trace using the same actual HTML renderer markers.
    # The owner uses the original private failing file, not this fixture.
    context={"movement_mode":"REVIEWED_DATABASE","actors":[{
        "actor_id":"creature-x","options":[{"action":"HOLD","weapon_ref":None,"targets":[]},
            {"action":"ATTACK_MELEE","weapon_ref":"axe","targets":["opponent"],
             "currently_legal_targets":[]}],
        "selected_attack_doctrine":{"rule_id":"HR-010","revision":"v1.0"},
        "movement":{"approach_options":[{"target_id":"opponent","distance_ft":30,
            "reaches_footprint_contact":False,"remaining_footprint_gap_ft":4.05}]} }],
        "request":{"operation":"INDEPENDENT","original_player_text":""}}
    original={"model":"fixture-model","instructions":"Old instructions",
        "input":json.dumps(context),"max_output_tokens":1200,"store":False,
        "text":{"format":{"type":"json_schema","name":"combat_round_plan",
            "strict":True,"schema":MOVEMENT_SCHEMA}}}
    request={"capture_status":"CAPTURED","wire_body_available":True,
        "request_body":json.dumps(original),"input_text":original["input"],
        "rendered_instructions":original["instructions"]}
    old_reply={"status":"PLAN","orders":[{"actor_id":"creature-x","action":"HOLD"}]}
    html='<section id="comment-1" class="comment"><details class="call llm">'
    html+='<summary><b>156. LLM CB-02 · attempt 1</b></summary>'
    html+="<details class='payload'><summary>Expand llm.debug.request (100 characters)</summary><pre>"
    html+=escape(json.dumps(request))+"</pre></details>"
    label="<summary>Expand llm.debug.extracted (100 characters)</summary>" if expanded else "<h4>llm.debug.extracted</h4>"
    html+=label+"<pre>"+escape(json.dumps({"decoded_proposal":old_reply}))+"</pre></details></section>"
    path=tmp_path/"trace.html"
    path.write_text(html,encoding="utf-8")
    r=compare(path)
    assert r["original_request"]==original and r["original_response"]==old_reply
    assert r["corrected_response"] is None and r["committed_movement"] is False
    assert r["corrected_request"]["text"]["format"]=={**original["text"]["format"],
        "schema":INDEPENDENT_MOVEMENT_SCHEMA}
    corrected=json.loads(r["corrected_request"]["input"])
    assert list(corrected)[-1]=="request"
    assert corrected["actors"][0]["engagement_summary"]["advance_without_contact"]==["opponent"]
    assert path.read_text(encoding="utf-8")==html


def test_offensive_projection_distinguishes_stationary_attack_from_partial_advance():
    """Trace-shaped regression: immediate attack and partial approach are independent.

    These are synthetic actor identities and geometry facts, not model responses.
    """
    from copy import deepcopy
    from aidm.combat.party_plan import tactical_projection
    from aidm.prompt_registry import instructions_for
    source = {"source_ref":"source-v1","alignment":"Chaotic",
              "description":"Source-supported aggressive behaviour."}
    guidance = {"source-v1@v1":"Source-specific behaviour remains applicable."}
    doctrine = {"rule_id":"HR-010","revision":"v1.0",
                "policy":{"default_mode":"ATTACK","force_attack_or_move":False}}
    common = {"own_monster_tactics":source,"source_guidance":guidance,
              "selected_attack_doctrine":doctrine,"own_condition_codes":[]}
    immediate = {**common,"actor_id":"actor-a",
        "options":[{"action":"HOLD","weapon_ref":None,"targets":[]},
                   {"action":"ATTACK_MELEE","weapon_ref":"axe","targets":["opponent-a"],
                    "currently_legal_targets":["opponent-a"]}],
        "movement":{"currently_engaged":True,"approach_options":[],"reposition_options":[]}}
    partial = {**common,"actor_id":"actor-b",
        "options":[{"action":"HOLD","weapon_ref":None,"targets":[]},
                   {"action":"ATTACK_MELEE","weapon_ref":"axe","targets":["opponent-b"],
                    "currently_legal_targets":[]}],
        "movement":{"currently_engaged":False,"allowance_ft":30.0,
            "approach_options":[{"target_id":"opponent-b","distance_ft":30.0,
                "remaining_footprint_gap_ft":4.05,"reaches_footprint_contact":False}],
            "reposition_options":[{"destination":[0,2.5,0],"distance_ft":2.5}]}}
    raw={"movement_mode":"REVIEWED_DATABASE","round":3,
         "combat_objective":{"active_combat":True,"actor_specific":True},
         "movement_contract":"obsolete duplicate","autonomous_mandates":"obsolete duplicate",
         "actors":[immediate,partial]}
    before=deepcopy(raw)
    view=tactical_projection(raw)
    assert raw==before
    a,b=view["actors"]
    assert a["engagement_summary"]=={"attack_in_range":["opponent-a"],
        "contact_reachable":[],"advance_without_contact":[]}
    assert b["engagement_summary"]=={"attack_in_range":[],
        "contact_reachable":[],"advance_without_contact":["opponent-b"]}
    assert a["options"][0]["attack_eligible_pre_move_ids"]==["opponent-a"]
    assert b["movement"]=={k:v for k,v in partial["movement"].items() if k!="reposition_options"} | {
        "alternative_reposition_options":partial["movement"]["reposition_options"]}
    shared=view["shared_actor_facts"]
    assert len(shared["monster_source"])==len(shared["source_guidance"])==len(shared["attack_doctrine"])==1
    assert a["monster_source_ref"]==b["monster_source_ref"]
    assert a["source_guidance_ref"]==b["source_guidance_ref"]
    assert a["attack_doctrine_ref"]==b["attack_doctrine_ref"]
    assert shared["attack_doctrine"][a["attack_doctrine_ref"]]==doctrine
    assert "movement_contract" not in view and "autonomous_mandates" not in view
    prompt=instructions_for("CB-02")
    assert "using the full legal movement allowance" in prompt
    assert "standing still while attacking is ATTACK, not HOLD" in prompt
    assert "An empty approach_options list does NOT prevent an in-range attack" in prompt
    # The previous release's wire representation is also accepted for replay.
    previous=deepcopy(raw)
    for row in previous["actors"]:
        for opt in row["options"]:
            opt["engagement_target_ids"]=opt.pop("targets")
            opt["attack_eligible_pre_move_ids"]=opt.pop("currently_legal_targets",[])
    assert tactical_projection(previous)==view
    # Different actual source facts must never collapse into a shared record.
    distinct=deepcopy(raw)
    distinct["actors"][1]["own_monster_tactics"]={**source,"description":"Different approved behaviour."}
    projected=tactical_projection(distinct)
    assert len(projected["shared_actor_facts"]["monster_source"])==2


def _awareness_battle():
    """Generic open space: an intervening body, two different allied contacts."""
    fixture, allowance = general_battle(3,4,18,(4,2),(30,9))
    definition=fixture.definition
    commander,npc,protected=definition.party.members
    npc=replace(npc,commanding_pc_ref=commander.source_ref,standing_orders="Watch the vanguard.")
    protected=replace(protected,controller=Controller.HUMAN)
    party=replace(definition.party,side=replace(definition.party.side,members=(commander,npc,protected)))
    force=definition.opposing_forces[0]
    foes=(*force.side.members[:-1], replace(force.side.members[-1],publicly_visible=False))
    force=replace(force,side=replace(force.side,members=foes))
    points={"exp-0":(10,-4),"exp-1":(0,0),"exp-2":(0,20),
            "wild-0":(10,-7),"wild-1":(3,20),"wild-2":(0,10),"wild-3":(45,45)}
    ground=definition.battleground
    snapshot=replace(ground.spatial_snapshot,nodes=tuple(
        replace(n,x_ft=points[n.entity_id][0],y_ft=points[n.entity_id][1])
        for n in ground.spatial_snapshot.nodes))
    fixture=replace(fixture,definition=replace(definition,party=party,opposing_forces=(force,),
        battleground=replace(ground,spatial_snapshot=snapshot)))
    svc=CombatSessionService(whole_party=True,party_plan_agent=ContextTransport().agent(),
        intent_policy=NarrationPolicy(),battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    engine=svc._fresh_encounter("awareness",fixture.fixture_id).engine
    engine.set_standing_orders(commander_actor_id="exp-0",npc_actor_id="exp-1",
        orders="Protect Explorer 2. [Actors: Explorer 2 (exp-2)]")
    return engine,fixture


def test_shared_ally_awareness_contact_and_stale_receipt_no_omniscience():
    engine,fixture=_awareness_battle()
    graph=engine.spatial_provider
    assert graph.get_facts("exp-1","exp-2").has_line_of_sight is False
    assert graph.get_facts("exp-0","exp-2").has_line_of_sight is True
    assert not engine.actor_observes("exp-1","exp-2")
    assert engine.side_observes("exp-1","exp-2")
    before=engine.snapshot(),engine.journal(),engine.clock_runtime.player_clock()
    context=plan_context(engine,("exp-1",),human=False)
    row=context["actors"][0]
    visible={v["actor_id"]:v for v in row["movement"]["visible_actor_positions"]}
    assert visible["exp-2"]["observation"]=="OWN_SIDE"
    assert visible["exp-2"]["position_ft"]==[0,20,0]
    assert visible["exp-0"]["observation"]=="DIRECT"
    assert visible["exp-2"]["apparent_status"]=="NOT_DOWN"
    assert row["allied_awareness"]["observed_melee_contacts"]==[
        {"ally_actor_id":"exp-0","opponent_actor_id":"wild-0"},
        {"ally_actor_id":"exp-2","opponent_actor_id":"wild-1"}]
    assert context["target_names"]["exp-2"]=="Explorer 2"
    assert "wild-3" not in visible and "wild-3" not in context["target_names"]
    assert (engine.snapshot(),engine.journal(),engine.clock_runtime.player_clock())==before
    # Actual new geometry changes: commander and NPC are both occluded.
    previous=graph.snapshot()
    nodes=tuple(replace(n,x_ft=0,y_ft=-8) if n.entity_id=="exp-0"
                else replace(n,y_ft=24) if n.entity_id=="exp-2" else n for n in previous.nodes)
    graph.replace_scene(replace(previous,nodes=nodes,graph_snapshot_version=previous.graph_snapshot_version+1),
        fixture.definition.battleground.computed_scene,expected_version=previous.graph_snapshot_version)
    assert not engine.side_observes("exp-1","exp-2")
    assert not engine.actor_observes("exp-2","exp-2")
    current=plan_context(engine,("exp-1",),human=False)
    row=current["actors"][0]
    sight=next(a for a in row["allied_awareness"]["known_allies"] if a["actor_id"]=="exp-2")
    assert sight=={"actor_id":"exp-2","name":"Explorer 2","observation":"UNOBSERVED",
        "last_known_position_ft":[0,20,0],"last_seen_round":engine.round_index,
        "last_seen_graph_version":previous.graph_snapshot_version}
    assert "exp-2" not in {v["actor_id"] for v in row["movement"]["visible_actor_positions"]}
    assert all(c["ally_actor_id"]!="exp-2" for c in row["allied_awareness"]["observed_melee_contacts"])
    assert current["target_names"]["exp-2"]=="Explorer 2"
    # A fresh encounter has no last-known receipt.
    fresh,_=_awareness_battle()
    fresh.spatial_provider.replace_scene(replace(previous,nodes=nodes,graph_snapshot_version=previous.graph_snapshot_version+1),
        fixture.definition.battleground.computed_scene,expected_version=previous.graph_snapshot_version)
    row=plan_context(fresh,("exp-1",),human=False)["actors"][0]
    sight=next(a for a in row["allied_awareness"]["known_allies"] if a["actor_id"]=="exp-2")
    assert sight=={"actor_id":"exp-2","name":"Explorer 2","observation":"UNOBSERVED"}


@pytest.mark.parametrize("deviation",[False,True])
def test_mandate_reason_repair_model_selects_observed_protective_target(deviation):
    class TacticalOracle(OfferedOptionsTransport):
        def __call__(self,body,key,timeout):
            wire=json.loads(body)
            ctx=json.loads(wire["input"])
            self.contexts.append(ctx)
            assert "primary tactical objective" in wire["instructions"]
            row=ctx["actors"][0]
            assert row["standing_orders"]["orders"].startswith("Protect Explorer 2")
            # The short approach is to a different ally; the model has both
            # legal choices AND the observed contact relationship.
            approaches={x["target_id"]:x for x in row["movement"]["approach_options"]}
            assert approaches["wild-0"]["distance_ft"]<approaches["wild-1"]["distance_ft"]
            assert approaches["wild-1"]["reaches_footprint_contact"]
            assert {"ally_actor_id":"exp-2","opponent_actor_id":"wild-1"} in row["allied_awareness"]["observed_melee_contacts"]
            if len(self.contexts)==1:
                chosen,reason="wild-0",None  # Reproduce missing rationale.
            else:
                assert ctx["request"]["repair_reason"]["code"]=="NPC_MANDATE_REASON_REQUIRED"
                chosen,reason=(("wild-0","Intervene against wild-0 in contact with exp-0 before returning to protect exp-2.")
                               if deviation else ("wild-1","Reach wild-1, which is in melee contact with exp-2."))
            order=MovementOrder("exp-1","ATTACK_MELEE","longsword",chosen,"AGENT",None,None,
                approach=True,tactical_reason=reason)
            return {"status":"completed","output":[{"type":"message","content":[
                {"type":"output_text","text":json.dumps({"status":"PLAN","orders":[order_dict(order,movement_enabled=True)],
                    "clarify_actor":None,"message":None})}]}]}

    engine,_=_awareness_battle()
    transport=TacticalOracle()
    before=engine.snapshot(),engine.journal(),engine.clock_runtime.player_clock()
    proposal=ask_plan(transport.agent(),engine,text="",required=("exp-1",),human=False,active_combat=True)
    assert len(transport.contexts)==2
    assert proposal.orders[0].target_id==("wild-0" if deviation else "wild-1")
    assert proposal.orders[0].movement is not None
    assert proposal.orders[0].tactical_reason==("Intervene against wild-0 in contact with exp-0 before returning to protect exp-2."
        if deviation else "Reach wild-1, which is in melee contact with exp-2.")
    assert (engine.snapshot(),engine.journal(),engine.clock_runtime.player_clock())==before
