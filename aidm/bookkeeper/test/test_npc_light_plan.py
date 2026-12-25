"""AIDM-DES-018.2.3 — autonomous combatants choose their own light handling; Python checks it and carries it out.

Purpose: Prove, below the web layer, the host side of the NPC lighting interface that BON's 23 Dec brief (item 4) asked
         for: the strict shape of the plan's `light_commands`, which plans may carry it (a lit encounter's autonomous
         plan and nothing else), the plan-time check (a dry run of the typed Bookkeeper tool, repairable, changes
         nothing), the last-attempt rule (an optional extra never costs a round its plan), and the atomic carry-out
         inside round acceptance: roster order, action cost, hands, private refusals, and no state change at all when a
         declaration fails. The live conversation path is proved in test_npc_light_commands_live.py.
Usage:   python -m pytest aidm/bookkeeper/test/test_npc_light_plan.py -q
Change Log: 2026-12-24 COSTA — AIDM-DES-018.2.3 final integration corrections, item 4: new.

Every scene is a generic open room built from exact coordinates; nothing here names a character or species.
"""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

from aidm.bookkeeper.light_tools import (MAX_NPC_PROPOSALS, WRITE_TOOLS, LightProposal, LightToolbox, LightToolError, ToolRole,
                                         npc_light_commands_schema, parse_npc_proposals)
from aidm.combat.engine import CombatError
from aidm.combat.party_plan import (COLLECTIVE_SCHEMA, INDEPENDENT_MOVEMENT_SCHEMA, LIT_COLLECTIVE_SCHEMA,
                                    LIT_INDEPENDENT_MOVEMENT_SCHEMA, LIT_SCHEMA, MOVEMENT_SCHEMA, SCHEMA, Order, PlanError,
                                    lit_plan_variant, parse_proposal, validate_npc_lights)
from aidm.combat.state import EquipmentRef
from aidm.illumination.ledger import LightState
from aidm.illumination.test.lighting_support import (FOES_FIRST, PARTY_FIRST, declare, equip, lantern, lit_fixture,
                                                     lit_service, settle, torch)

HIT, DMG1, MISS = 20, 1, 1
POINTS = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 3.0), "wild-0": (20.0, 0.0), "wild-1": (20.0, 3.0)}
REASON = "Scripted tactical reason."
AXE = EquipmentRef("battleaxe", "Battleaxe", "test.fixture")


def room(*sources, points=None, human=(), fuel=(), dice=None, fixture_hook=None, **options):
    """A generic open room at its first declaration boundary. Every combatant is autonomous unless `human` names some."""
    fixture, allowance = lit_fixture(points or POINTS, sources=sources, human=human, fuel=fuel, **options)
    if fixture_hook is not None:
        fixture = fixture_hook(fixture)
    kwargs = {} if dice is None else {"dice": dice}
    svc, _ = lit_service(fixture, allowance, **kwargs)
    return svc._fresh_encounter("npc-lights", fixture.fixture_id).engine


def proposal(command, actor, source, to=None, reason=REASON):
    return LightProposal(command, actor, source, to, reason)


def hold(actor):
    return Order(actor, "HOLD", None, None, "AGENT", None, None)


def attack(actor, target):
    return Order(actor, "ATTACK_MELEE", "test-weapon", target, "AGENT", None, None)


def sources_of(engine):
    return {s["source_id"]: s for s in engine.lighting_state(scope="authority")["sources"]}


def events(engine, *kinds):
    return [e for e in engine.journal() if e.kind in kinds]


def frozen(engine):
    """Everything authoritative that a failed or merely-checked plan must leave exactly as it was."""
    lights = {k: v for k, v in engine.lighting_state(scope="authority").items() if k != "metrics"}
    return engine.snapshot(), len(engine.journal()), engine.version, lights


def unlit_lantern():
    return lantern("l1", holder="exp-1", state=LightState.UNLIT, remaining=14400)


# ── The strict shape of an autonomous plan's light_commands ──────────────────

def entry(command="IGNITE", actor="exp-1", source="l1", to=None, reason=REASON):
    return {"command": command, "actor_id": actor, "source_id": source, "to_actor_id": to, "reason": reason}


def test_an_npc_entry_becomes_a_typed_proposal_whose_quote_is_its_tactical_reason():
    parsed = parse_npc_proposals([entry(), entry("TRANSFER", "exp-0", "t1", "exp-1", "  Hand the torch over.  ")])
    assert parsed == (LightProposal("IGNITE", "exp-1", "l1", None, REASON),
                      LightProposal("TRANSFER", "exp-0", "t1", "exp-1", "Hand the torch over."))
    assert parse_npc_proposals([]) == ()


@pytest.mark.parametrize("raw, code", [
    ("IGNITE", "INVALID_LIGHT_COMMANDS"),
    ({"command": "IGNITE"}, "INVALID_LIGHT_COMMANDS"),
    ([entry()] * 1 + [entry(source=f"s{n}") for n in range(MAX_NPC_PROPOSALS)], "INVALID_LIGHT_COMMANDS"),
    (["IGNITE"], "INVALID_LIGHT_COMMAND"),
    ([{**entry(), "quote": "words"}], "INVALID_LIGHT_COMMAND"),
    ([{k: v for k, v in entry().items() if k != "reason"}], "INVALID_LIGHT_COMMAND"),
    ([{**entry(), "extra": 1}], "INVALID_LIGHT_COMMAND"),
    ([entry(command="LIGHT_IT")], "INVALID_LIGHT_COMMAND"),
    ([entry(command="ignite")], "INVALID_LIGHT_COMMAND"),
    ([entry(actor="")], "INVALID_LIGHT_COMMAND"),
    ([entry(source=None)], "INVALID_LIGHT_COMMAND"),
    ([entry(command="TRANSFER")], "INVALID_LIGHT_COMMAND"),
    ([entry(to="exp-0")], "INVALID_LIGHT_COMMAND"),
    ([entry(reason="")], "INVALID_LIGHT_COMMAND"),
    ([entry(reason="   ")], "INVALID_LIGHT_COMMAND"),
    ([entry(reason="x" * 241)], "INVALID_LIGHT_COMMAND"),
    ([entry(reason=7)], "INVALID_LIGHT_COMMAND"),
    ([entry(), entry()], "DUPLICATE_LIGHT_COMMAND"),
])
def test_a_malformed_light_list_is_refused_with_a_typed_code_and_nothing_is_guessed(raw, code):
    with pytest.raises(LightToolError) as refused:
        parse_npc_proposals(raw)
    assert refused.value.code == code


def test_the_schema_offers_exactly_the_typed_light_commands_and_nothing_to_change_equipment():
    schema = npc_light_commands_schema()
    item = schema["items"]
    assert schema["maxItems"] == MAX_NPC_PROPOSALS and item["additionalProperties"] is False
    assert item["required"] == ["actor_id", "command", "source_id", "to_actor_id", "reason"]
    assert set(item["properties"]) == set(item["required"])
    assert item["properties"]["command"]["enum"] == [kind.value for kind in WRITE_TOOLS.values()]
    assert set(item["properties"]["command"]["enum"]) == {"IGNITE", "EXTINGUISH", "PICK_UP", "DROP", "TRANSFER", "REFUEL"}
    assert item["properties"]["to_actor_id"]["type"] == ["string", "null"]
    assert "Never propose weapon or equipment changes" in schema["description"]


# ── Which plans may carry it ────────────────────────────────────────────────

@pytest.mark.parametrize("plain, lit", [(SCHEMA, LIT_SCHEMA), (INDEPENDENT_MOVEMENT_SCHEMA, LIT_INDEPENDENT_MOVEMENT_SCHEMA),
                                        (COLLECTIVE_SCHEMA, LIT_COLLECTIVE_SCHEMA)])
def test_a_lit_plan_schema_is_the_plain_one_plus_one_required_list(plain, lit):
    assert lit_plan_variant(plain) is lit
    assert "light_commands" not in plain["properties"] and "light_commands" not in plain["required"], "never edited in place"
    assert lit["required"] == [*plain["required"], "light_commands"]
    assert lit["properties"]["light_commands"] == npc_light_commands_schema()
    rest = {k: v for k, v in lit["properties"].items() if k != "light_commands"}
    assert rest == plain["properties"]
    assert {k: v for k, v in lit.items() if k not in ("required", "properties")} == \
           {k: v for k, v in plain.items() if k not in ("required", "properties")}


def test_a_schema_that_is_not_an_autonomous_plan_is_never_extended():
    assert lit_plan_variant(MOVEMENT_SCHEMA) is MOVEMENT_SCHEMA, "the human movement plan has no light list"
    assert lit_plan_variant({"type": "object"}) == {"type": "object"}


def plan_json(**extra):
    row = {"actor_id": "exp-1", "action": "HOLD", "weapon_ref": None, "target_id": None, "provenance": "AGENT",
           "inherit_round": None, "delay_source": None}
    return json.dumps({"status": "PLAN", "orders": [row], "clarify_actor": None, "message": None, **extra})


def test_a_lit_autonomous_plan_carries_its_light_commands_and_an_absent_list_is_an_empty_one():
    lit = parse_proposal(plan_json(light_commands=[entry()]), lit=True)
    assert lit.light_commands == (LightProposal("IGNITE", "exp-1", "l1", None, REASON),)
    assert parse_proposal(plan_json(light_commands=[]), lit=True).light_commands == ()
    assert parse_proposal(plan_json(), lit=True).light_commands == ()


def test_any_other_plan_that_carries_light_commands_has_the_wrong_shape():
    with pytest.raises(PlanError) as shape:
        parse_proposal(plan_json(light_commands=[entry()]))
    assert shape.value.code == "PROPOSAL_SHAPE"
    with pytest.raises(PlanError) as shape:
        parse_proposal(plan_json(light_commands=[]), independent=True)
    assert shape.value.code == "PROPOSAL_SHAPE", "an unlit encounter's plan has no such field, even an empty one"
    with pytest.raises(PlanError) as shape:
        parse_proposal(plan_json(surprise=1), lit=True)
    assert shape.value.code == "PROPOSAL_SHAPE", "no other extra field is admitted either"


def test_a_malformed_light_list_in_a_lit_plan_is_a_typed_plan_error():
    with pytest.raises(PlanError) as bad:
        parse_proposal(plan_json(light_commands=[{**entry(), "quote": "x"}]), lit=True)
    assert bad.value.code == "INVALID_LIGHT_COMMAND"
    with pytest.raises(PlanError) as bad:
        parse_proposal(plan_json(light_commands=[entry(), entry()]), lit=True)
    assert bad.value.code == "DUPLICATE_LIGHT_COMMAND"


# ── The plan-time check: a dry run of the typed tool, repairable, changing nothing ───────────

def test_a_legal_command_passes_the_plan_check_and_the_check_changes_nothing():
    engine = room(unlit_lantern())
    before = frozen(engine)
    kept, dropped = validate_npc_lights(engine, (proposal("IGNITE", "exp-1", "l1"),), {"exp-1": hold("exp-1")}, ("exp-1",))
    assert [(p.command, p.actor_id, p.source_id) for p in kept] == [("IGNITE", "exp-1", "l1")] and dropped == ()
    assert frozen(engine) == before and sources_of(engine)["l1"]["state"] == "UNLIT"


def test_a_free_drop_may_accompany_an_attack_but_an_action_spending_command_replaces_it():
    engine = room(unlit_lantern())
    kept, _ = validate_npc_lights(engine, (proposal("DROP", "exp-1", "l1"),), {"exp-1": attack("exp-1", "wild-0")}, ("exp-1",))
    assert [p.command for p in kept] == ["DROP"], "putting a light down is free"
    with pytest.raises(PlanError) as replaced:
        validate_npc_lights(engine, (proposal("IGNITE", "exp-1", "l1"),), {"exp-1": attack("exp-1", "wild-0")}, ("exp-1",))
    assert (replaced.value.code, replaced.value.actor_id) == ("LIGHT_ACTION_REPLACES_ATTACK", "exp-1")
    kept, _ = validate_npc_lights(engine, (proposal("IGNITE", "exp-1", "l1"),), {"exp-1": hold("exp-1")}, ("exp-1",))
    assert len(kept) == 1, "the same command beside a hold is fine"


def test_the_bookkeepers_own_refusal_is_what_the_planner_is_told():
    engine = room(unlit_lantern(), torch("t1", holder="wild-0", remaining=600))
    refused = proposal("TRANSFER", "wild-0", "t1", "exp-0")
    with pytest.raises(PlanError) as bad:
        validate_npc_lights(engine, (refused,), {"wild-0": hold("wild-0")}, ("wild-0",))
    assert (bad.value.code, bad.value.actor_id) == ("LIGHT_COMMAND_REFUSED", "wild-0")
    typed = LightToolbox(engine, role=ToolRole.NPC, actors=("wild-0",), namespace="probe").call(
        refused.tool, {"actor_id": "wild-0", "source_id": "t1", "to_actor_id": "exp-0"}, preview=True)
    assert typed.accepted is False
    assert bad.value.detail == {"command": "TRANSFER", "source_id": "t1", "refusal": typed.code, "message": typed.message}
    assert typed.code == "RECEIVER_INVALID", "the receiver must be on the same side"
    unknown = proposal("IGNITE", "exp-1", "no-such-light")
    with pytest.raises(PlanError) as bad:
        validate_npc_lights(engine, (unknown,), {"exp-1": hold("exp-1")}, ("exp-1",))
    assert bad.value.detail["refusal"] == "UNKNOWN_SOURCE"


@pytest.mark.parametrize("proposals, required, code", [
    ((proposal("IGNITE", "wild-0", "t1"),), ("exp-1",), "LIGHT_ACTOR_NOT_AUTHORISED"),
    ((proposal("IGNITE", "exp-1", "l1"), proposal("EXTINGUISH", "exp-1", "l1")), ("exp-1",), "LIGHT_COMMAND_LIMIT"),
    ((proposal("IGNITE", "exp-1", "l1"), proposal("IGNITE", "wild-0", "l1")), ("exp-1", "wild-0"), "LIGHT_SOURCE_CONFLICT"),
])
def test_a_combatant_directs_only_itself_once_a_round_and_no_light_is_handled_twice(proposals, required, code):
    engine = room(unlit_lantern(), torch("t1", holder="wild-0", state=LightState.UNLIT, remaining=600))
    orders = {actor: hold(actor) for actor in ("exp-1", "wild-0")}
    with pytest.raises(PlanError) as bad:
        validate_npc_lights(engine, proposals, orders, required)
    assert bad.value.code == code


def test_on_the_last_permitted_attempt_an_illegal_command_is_left_out_not_fatal():
    engine = room(unlit_lantern(), torch("t1", holder="wild-0", remaining=600))
    cross_side = proposal("TRANSFER", "wild-0", "t1", "exp-0")
    legal = proposal("IGNITE", "exp-1", "l1")
    orders = {"exp-1": hold("exp-1"), "wild-0": hold("wild-0")}
    kept, left_out = validate_npc_lights(engine, (cross_side, legal), orders, ("exp-1", "wild-0"), final=True)
    assert kept == (legal,), "a legal command beside an illegal one still happens"
    assert left_out == ((cross_side, "RECEIVER_INVALID", "The receiver must be another member of the same side"),)
    # The structural rules are lenient in the same way: the first command wins, the rest are only recorded.
    kept, left_out = validate_npc_lights(
        engine, (proposal("IGNITE", "exp-1", "l1"), proposal("EXTINGUISH", "exp-1", "l1"), proposal("IGNITE", "nobody", "l1")),
        orders, ("exp-1",), final=True)
    assert [p.command for p in kept] == ["IGNITE"]
    assert [code for _, code, _ in left_out] == ["LIGHT_COMMAND_LIMIT", "LIGHT_ACTOR_NOT_AUTHORISED"]
    assert all(isinstance(message, str) and message for _, _, message in left_out)


def test_a_command_that_would_replace_an_attack_is_left_out_so_the_attack_stands_on_the_last_attempt():
    engine = room(unlit_lantern())
    ignite = proposal("IGNITE", "exp-1", "l1")
    kept, left_out = validate_npc_lights(engine, (ignite,), {"exp-1": attack("exp-1", "wild-0")}, ("exp-1",), final=True)
    assert kept == () and [code for _, code, _ in left_out] == ["LIGHT_ACTION_REPLACES_ATTACK"]


# ── The atomic carry-out inside round acceptance ─────────────────────────────

def test_an_autonomous_command_is_carried_out_when_the_round_is_accepted_and_before_it_starts():
    engine = room(unlit_lantern())
    declare(engine, {}, light_commands=(proposal("IGNITE", "exp-1", "l1"),))
    assert sources_of(engine)["l1"]["state"] == "LIT"
    (lit,) = events(engine, "LIGHT_SOURCE_IGNITED")
    assert lit.actor_id == "exp-1" and lit.details["consumed_action"] is True and lit.details["kind"] == "IGNITE"
    assert engine.bookkeeper.action_used(1, "exp-1") is not None, "the Bookkeeper charged the action, not the host"
    assert engine.light_action_spent("exp-1") is True and engine.light_action_spent("exp-0") is False
    assert engine.round_index == 1 and not events(engine, "ROUND_STARTED"), "no initiative was rolled"
    assert events(engine, "NPC_LIGHT_COMMAND_REFUSED") == []


def test_each_command_goes_through_the_typed_tool_and_pays_the_bookkeepers_price():
    engine = room(torch("t1", holder="exp-1", remaining=600), lantern("l2", holder="wild-0", state=LightState.UNLIT, remaining=60),
                  lantern("l3", position=(21.0, 3.0, 0.0), state=LightState.UNLIT, remaining=14400),
                  torch("t4", holder="exp-0", state=LightState.UNLIT, remaining=600), fuel=(("wild-0", 1),))
    declare(engine, {}, light_commands=(
        proposal("EXTINGUISH", "exp-1", "t1"), proposal("REFUEL", "wild-0", "l2"), proposal("PICK_UP", "wild-1", "l3"),
        proposal("DROP", "exp-0", "t4")))
    after = sources_of(engine)
    assert after["t1"]["state"] == "UNLIT" and after["t1"]["holder_id"] == "exp-1"
    assert after["l2"]["remaining_seconds"] > 60, "a flask of oil refilled the lantern"
    assert after["l3"]["holder_id"] == "wild-1" and after["l3"]["grounded"] is False
    assert after["t4"]["holder_id"] is None and after["t4"]["grounded"] is True
    done = {e.kind: e.actor_id for e in events(engine, "LIGHT_SOURCE_EXTINGUISHED", "LIGHT_SOURCE_REFUELLED",
                                               "LIGHT_SOURCE_PICKED_UP", "LIGHT_SOURCE_DROPPED")}
    assert done == {"LIGHT_SOURCE_EXTINGUISHED": "exp-1", "LIGHT_SOURCE_REFUELLED": "wild-0",
                    "LIGHT_SOURCE_PICKED_UP": "wild-1", "LIGHT_SOURCE_DROPPED": "exp-0"}
    assert events(engine, "NPC_LIGHT_COMMAND_REFUSED") == []
    spent = {who: engine.bookkeeper.action_used(1, who) is not None for who in ("exp-0", "exp-1", "wild-0", "wild-1")}
    assert spent == {"exp-0": False, "exp-1": True, "wild-0": True, "wild-1": True}, "a drop is free; the others cost the action"


def test_a_hand_over_between_allies_moves_the_light_and_costs_the_givers_action():
    engine = room(lantern("l1", holder="wild-0", remaining=14400))
    declare(engine, {}, light_commands=(proposal("TRANSFER", "wild-0", "l1", "wild-1"),))
    assert sources_of(engine)["l1"]["holder_id"] == "wild-1"
    (moved,) = events(engine, "LIGHT_SOURCE_TRANSFERRED")
    assert (moved.actor_id, moved.details["receiver_id"], moved.details["consumed_action"]) == ("wild-0", "wild-1", True)


def test_a_refused_command_is_recorded_privately_and_blocks_neither_the_round_nor_the_others():
    engine = room(unlit_lantern(), torch("t1", holder="wild-0", state=LightState.UNLIT, remaining=600))
    # exp-1 comes first in the roster and is refused (the receiver is on the other side); wild-0 comes after it and is legal
    declare(engine, {}, light_commands=(proposal("IGNITE", "wild-0", "t1"), proposal("TRANSFER", "exp-1", "l1", "wild-0")))
    assert sources_of(engine)["t1"]["state"] == "LIT", "the legal command, later in the roster, was still carried out"
    assert sources_of(engine)["l1"]["holder_id"] == "exp-1", "the refused one changed nothing"
    (note,) = events(engine, "NPC_LIGHT_COMMAND_REFUSED")
    assert note.actor_id == "exp-1" and note.public_message is None and note.details["player_visible"] is False
    assert (note.details["code"], note.details["command"], note.details["source_id"], note.details["receiver_id"]) == \
           ("RECEIVER_INVALID", "TRANSFER", "l1", "wild-0")
    assert note.details["tactical_reason"] == REASON
    assert engine.next_decision() is not None, "the round is accepted and runs"


def test_commands_the_planner_left_out_are_recorded_the_same_private_way():
    engine = room(unlit_lantern())
    left_out = ((proposal("EXTINGUISH", "exp-1", "l1"), "LIGHT_COMMAND_LIMIT", "A combatant handles one light a round"),)
    declare(engine, {}, light_dropped=left_out)
    (note,) = events(engine, "NPC_LIGHT_COMMAND_REFUSED")
    assert (note.details["code"], note.details["message"]) == ("LIGHT_COMMAND_LIMIT", "A combatant handles one light a round")
    assert note.public_message is None and note.details["player_visible"] is False
    assert sources_of(engine)["l1"]["state"] == "UNLIT"


def test_only_an_autonomous_combatant_plans_its_own_light_handling():
    engine = room(lantern("l1", holder="exp-0", state=LightState.UNLIT, remaining=14400), human=("exp-0",))
    declare(engine, {}, light_commands=(proposal("IGNITE", "exp-0", "l1"),))
    assert sources_of(engine)["l1"]["state"] == "UNLIT", "a player's character is never lit by the NPC route"
    (note,) = events(engine, "NPC_LIGHT_COMMAND_REFUSED")
    assert note.details["code"] == "ACTOR_NOT_AUTONOMOUS" and note.actor_id == "exp-0"


LIT_ROOM = {"exp-0": (0.0, 12.0), "exp-1": (0.0, 0.0), "wild-0": (5.0, 0.0), "wild-1": (80.0, 80.0)}


def test_a_command_that_spends_the_action_is_refused_when_the_same_combatant_declared_an_attack():
    engine = room(unlit_lantern(), torch("lit", holder="exp-0"), points=LIT_ROOM)
    declare(engine, {"exp-1": "wild-0"}, light_commands=(proposal("IGNITE", "exp-1", "l1"),))
    assert sources_of(engine)["l1"]["state"] == "UNLIT"
    (note,) = events(engine, "NPC_LIGHT_COMMAND_REFUSED")
    assert note.details["code"] == "ACTION_REPLACES_ATTACK"
    assert engine.light_action_spent("exp-1") is False, "nothing was spent: the attack stands"


def test_a_free_drop_beside_an_attack_is_carried_out_and_the_attack_still_runs():
    engine = room(lantern("l1", holder="exp-1", remaining=14400), torch("lit", holder="exp-0"), points=LIT_ROOM,
                  dice=(*PARTY_FIRST, *([MISS] * 40)))
    declare(engine, {"exp-1": "wild-0"}, light_commands=(proposal("DROP", "exp-1", "l1"),))
    ground = sources_of(engine)["l1"]
    assert ground["grounded"] is True and ground["state"] == "LIT" and ground["holder_id"] is None
    assert engine.light_action_spent("exp-1") is False
    settle(engine, {"exp-1": "wild-0"})
    assert [e.actor_id for e in events(engine, "MELEE_RESOLVED")] == ["exp-1"], "the attack was not displaced"


def switch_to_axe(fixture):
    """The receiver carries a sword now, and will declare an attack with a two-handed axe it also has."""
    sword = next(m for m in fixture.definition.members if m.encounter_actor_id == "exp-0").selected_weapon_ref
    fixture = equip(fixture, "exp-0", AXE)
    party = fixture.definition.party
    members = tuple(replace(m, wielded_weapon_ref=sword) if m.encounter_actor_id == "exp-0" else m for m in party.side.members)
    return replace(fixture, definition=replace(fixture.definition, party=replace(party, side=replace(party.side, members=members))))


def test_a_hand_over_is_refused_when_it_would_leave_the_receivers_declared_attack_without_a_hand():
    points = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 4.0), "wild-0": (5.0, 0.0), "wild-1": (80.0, 80.0)}
    engine = room(unlit_lantern(), torch("lit", position=(2.0, 6.0, 0.0)), points=points, fixture_hook=switch_to_axe)
    assert engine._equipment_hands(engine._actors["exp-0"]) == 1, "the sword in hand leaves a hand free, so the ledger would accept"
    receiver = engine.preflight_attack("exp-0", "ATTACK_MELEE", "battleaxe", provenance="AGENT")
    assert receiver.hands_required == 2
    intents = tuple(receiver if a.encounter_actor_id == "exp-0" else engine.preflight_attack(a.encounter_actor_id, "HOLD", None, provenance="AGENT")
                    for a in engine.definition.members)
    targets = {a.encounter_actor_id: ("wild-0" if a.encounter_actor_id == "exp-0" else None) for a in engine.definition.members}
    engine.accept_managed_round(intents, targets, original_text="t", correlation_id="c",
                                light_commands=(proposal("TRANSFER", "exp-1", "l1", "exp-0"),))
    assert sources_of(engine)["l1"]["holder_id"] == "exp-1", "the hand-over would have blocked the round when it started"
    (note,) = events(engine, "NPC_LIGHT_COMMAND_REFUSED")
    assert note.details["code"] == "RECEIVER_HANDS_COMMITTED"
    assert engine.next_decision() is not None


def test_when_two_combatants_contest_a_light_the_one_first_in_the_roster_gets_it():
    points = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 3.0), "wild-0": (20.0, 0.0), "wild-1": (20.0, 3.0)}
    engine = room(lantern("l1", position=(1.0, 1.0, 0.0), state=LightState.UNLIT, remaining=14400), points=points)
    declare(engine, {}, light_commands=(proposal("PICK_UP", "exp-1", "l1"), proposal("PICK_UP", "exp-0", "l1")))
    assert sources_of(engine)["l1"]["holder_id"] == "exp-0", "roster order, not the order the model wrote them in"
    (note,) = events(engine, "NPC_LIGHT_COMMAND_REFUSED")
    assert note.actor_id == "exp-1" and note.details["code"] not in (None, "OK")


def test_a_declaration_that_fails_leaves_every_light_exactly_as_it_was():
    engine = room(unlit_lantern(), torch("lit", holder="exp-0"), points=LIT_ROOM)
    before = frozen(engine)
    with pytest.raises(Exception) as failed:
        # exp-1 cannot attack a combatant it cannot see; the declaration fails before any light is touched
        declare(engine, {"exp-1": "wild-1"}, light_commands=(proposal("EXTINGUISH", "exp-0", "lit"),))
    assert isinstance(failed.value, (CombatError, ValueError))
    assert frozen(engine) == before and sources_of(engine)["lit"]["state"] == "LIT"
    assert events(engine, "LIGHT_SOURCE_EXTINGUISHED", "NPC_LIGHT_COMMAND_REFUSED") == []


# ── A combatant that cannot act cannot be handed a light ────────────────────

def test_a_fallen_ally_is_not_offered_a_light_and_a_hand_over_to_it_is_refused():
    points = {"exp-0": (33.0, 0.0), "exp-1": (30.0, 12.0), "wild-0": (38.0, 0.0), "wild-1": (38.0, 4.0)}
    engine = room(torch("mine", holder="exp-1"), torch("t1", holder="wild-1", remaining=600), points=points,
                  hp={"wild-0": 1}, dice=(*PARTY_FIRST, HIT, DMG1, *([MISS] * 40)))
    menu = engine.lighting_actor_context("wild-1")["legal_light_actions"]
    assert any(a.get("to_actor_id") == "wild-0" for a in menu if a["command"] == "TRANSFER"), "while it stands it is offered"
    declare(engine, {"exp-0": "wild-0"})
    settle(engine, {"exp-0": "wild-0"})
    assert engine.snapshot()["hp"]["wild-0"] == 0
    menu = engine.lighting_actor_context("wild-1")["legal_light_actions"]
    assert not any(a.get("to_actor_id") == "wild-0" for a in menu), "a fallen combatant is no longer a receiver"
    receipt = LightToolbox(engine, role=ToolRole.NPC, actors=("wild-1",), namespace="probe").call(
        "hand_over_light", {"actor_id": "wild-1", "source_id": "t1", "to_actor_id": "wild-0"}, preview=True)
    assert (receipt.accepted, receipt.code) == (False, "RECEIVER_CANNOT_ACT")


def test_a_player_hand_over_to_a_fallen_ally_is_refused_the_same_way():
    points = {"exp-0": (0.0, 4.0), "exp-1": (0.0, 0.0), "wild-0": (5.0, 0.0), "wild-1": (80.0, 80.0)}
    engine = room(torch("t1", holder="exp-0"), torch("lit", position=(2.0, 6.0, 0.0)), points=points, hp={"exp-1": 1},
                  dice=(*FOES_FIRST, HIT, DMG1, *([MISS] * 40)))
    declare(engine, {"wild-0": "exp-1"})
    settle(engine, {"wild-0": "exp-1"})
    assert engine.snapshot()["hp"]["exp-1"] == 0
    receipt = LightToolbox(engine, role=ToolRole.PLAYER, actors=("exp-0",), namespace="probe").call(
        "hand_over_light", {"actor_id": "exp-0", "source_id": "t1", "to_actor_id": "exp-1"}, preview=True)
    assert (receipt.accepted, receipt.code) == (False, "RECEIVER_CANNOT_ACT")
