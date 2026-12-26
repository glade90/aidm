"""AIDM-DES-018.2.3 — autonomous combatants handle light through the live combat conversation.

Purpose: Prove the whole path an autonomous combatant's light decision takes (BON's 23 Dec brief, item 4). A lit
         encounter's autonomous plan is offered an extra `light_commands` list and the versioned CB-02 light contract;
         the model PROPOSES typed commands; Python previews each one against the Bookkeeper (a refusal is repaired with
         the Bookkeeper's own reason), and carries them out only when the round is accepted, after every declared attack
         has been validated and before the plan is frozen. Action cost and legality are the Bookkeeper's. Nothing
         about a hidden combatant's light handling reaches the player, and an unlit encounter's wire is untouched.
Usage:   pytest aidm/bookkeeper/test/test_npc_light_commands_live.py
Notes:   The plan "models" are scripted transports that return exactly what a model could. These tests prove the
         host's schema, validation, repair, execution order, privacy and fall-back rules; they are not evidence of a
         live model's tactical judgement (that is the owner's UAT of the CB-02 wording).
Change Log: 2026-12-24 COSTA — AIDM-DES-018.2.3 final integration corrections, item 4: new.
"""
from __future__ import annotations

import json

import pytest

from aidm.bookkeeper.light_tools import npc_light_commands_schema
from aidm.bookkeeper.test import test_light_commands_live as live
from aidm.bookkeeper.test.test_light_commands_live import HallucinatingPlan, Table, action
from aidm.bookkeeper.test.test_light_completion_live import SIDE_BY_SIDE, ordinary_attack
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.combat.test.test_movement_generality import OfferedOptionsTransport as GeneralTransport, general_battle
from aidm.combat.test.test_read_only_queries import reply as dm_reply
from aidm.illumination.ledger import LightState
from aidm.illumination.test.lighting_support import lantern, torch
from aidm.prompt_registry import fragment_for, instructions_for

HOLD_WORDS = "Explorer 0 holds position"
FOE_PAIR = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 10.0), "wild-0": (20.0, 0.0), "wild-1": (20.0, 3.0)}
SECRET = "ZX-9F3-the-reason-only-the-model-gave"


def lights(command, source, to=None):
    """One scripted light decision (the planner fills in the actor and a reason)."""
    return {"command": command, "source_id": source, "to_actor_id": to}


class NpcPlanner(HallucinatingPlan):
    """A scripted round planner.

    The human's characters attack as `attacks` says (an approach) or hold. Each autonomous actor follows its own script:
    one step per planning attempt, each step {"light": lights(...), "attack": target, "raw_lights": [...]}; a step that
    is missing, or an exhausted script, is a plain tactical hold. Like a model under a strict schema it answers
    `light_commands` exactly when the schema it was given asks for them.
    """

    def __init__(self, script=None, attacks=None, reason=SECRET):
        super().__init__({})
        self.script = {actor: list(steps) for actor, steps in (script or {}).items()}
        self.attacks = dict(attacks or {})
        self.reason = reason
        self.humans, self.independent, self.repairs = [], [], []

    def __call__(self, body, key, timeout):
        wire = json.loads(body)
        ctx = json.loads(wire["input"])
        self.contexts.append(ctx)
        operation = ctx["request"]["operation"]
        orders, proposed, raw = [], [], None
        if operation == "HUMAN":
            self.humans.append((ctx, wire))
        else:
            self.independent.append((ctx, wire))
            self.repairs.append(ctx["request"].get("repair_reason"))
        for row in ctx["actors"]:
            ident = row["actor_id"]
            if operation == "HUMAN":
                target, step = self.attacks.get(ident), {}
            else:
                steps = self.script.get(ident)
                step = steps.pop(0) if steps else {}
                target = step.get("attack")
            order = (MovementOrder(ident, "ATTACK_MELEE", row["current_wielded_ref"], target,
                                   "EXPLICIT" if operation == "HUMAN" else "AGENT", None, None, approach=True)
                     if target else MovementOrder(ident, "HOLD", None, None, "EXPLICIT" if operation == "HUMAN" else "AGENT",
                                                  None, None, tactical_reason=None if operation == "HUMAN" else "Guard current position."))
            orders.append(order_dict(order, movement_enabled=True))
            if step.get("light"):
                proposed.append({"actor_id": ident, "reason": self.reason, **step["light"]})
            if "raw_lights" in step:
                raw = step["raw_lights"]
        reply = {"status": "PLAN", "orders": orders, "clarify_actor": None, "message": None}
        if "light_commands" in wire["text"]["format"]["schema"]["properties"]:
            reply["light_commands"] = raw if raw is not None else proposed
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(reply)}]}]}


def rig(sources, script=None, *, attacks=None, replies=None, reason=SECRET, **fixture_options):
    plan = NpcPlanner(script, attacks, reason)
    return Table(sources, replies or [action()], plan=plan, **fixture_options), plan


def kinds(table):
    return [e.kind for e in table.engine.journal()]


def log_texts(out):
    return [(item["kind"], item["text"]) for item in out["combat"]["new_log_entries"]]


def held(table, actor):
    return [e for e in table.events("ACTION_HELD") if e.actor_id == actor]


def settled_cleanly(table, out, plan, *, rounds_played=1):
    assert out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None
    assert table.engine.round_index == 1 + rounds_played
    assert plan.repairs and all(r is None for r in plan.repairs), "nothing needed repairing"


# ── What the model is given ──────────────────────────────────────────────────

def test_a_lit_encounters_autonomous_plan_is_offered_light_commands_and_the_versioned_contract():
    table, plan = rig((lantern("l1", holder="exp-1", state=LightState.UNLIT, remaining=14400),), {"exp-1": [{"light": lights("IGNITE", "l1")}]})
    with table.open():
        table.say(HOLD_WORDS)
        (human_ctx, human_wire) = plan.humans[0]
        assert len(plan.independent) == 2, "the party's retainer and the opponents are planned as two groups"
        for ctx, wire in plan.independent:
            schema = wire["text"]["format"]["schema"]
            assert schema["properties"]["light_commands"] == npc_light_commands_schema()
            assert schema["required"][-1] == "light_commands" and wire["text"]["format"]["strict"] is True
            assert ctx["npc_light_contract"] == fragment_for("CB-02", "npc_light_contract")
            assert ctx["npc_light_contract"].startswith("AUTONOMOUS LIGHT HANDLING")
            assert wire["instructions"] == instructions_for("CB-02"), "the approved CB-02 instructions are byte-identical"
            assert "light_commands" not in wire["instructions"]
            for row in ctx["actors"]:
                assert row["lighting"]["handle_a_light_with"] == "light_commands"
                assert row["lighting"]["light_actions_orderable_in_round_plan"] is False
        # The human's own plan never changes: no light list, no contract, no instruction to use one.
        assert "light_commands" not in human_wire["text"]["format"]["schema"]["properties"]
        assert "npc_light_contract" not in human_ctx and wire_text(human_wire).count("light_commands") == 0
        assert all("handle_a_light_with" not in row["lighting"] for row in human_ctx["actors"])
        assert human_wire["instructions"] == instructions_for("CB-01")


def wire_text(wire):
    return json.dumps(wire)


def test_the_menu_an_autonomous_combatant_chooses_from_is_the_bookkeepers_own_dry_run():
    table, plan = rig((lantern("l1", holder="exp-1", state=LightState.UNLIT, remaining=14400),
                       torch("t1", holder="wild-0", remaining=600)))
    with table.open():
        table.say(HOLD_WORDS)
        rows = {row["actor_id"]: row["lighting"] for ctx, _ in plan.independent for row in ctx["actors"]}
        ally = {(a["command"], a["source_id"]): a for a in rows["exp-1"]["legal_light_actions"]}
        assert set(ally) == {("IGNITE", "l1"), ("DROP", "l1")}
        assert ally[("IGNITE", "l1")]["consumes_action"] is True and ally[("DROP", "l1")]["consumes_action"] is False
        foe = {(a["command"], a["source_id"]) for a in rows["wild-0"]["legal_light_actions"]}
        assert foe == {("EXTINGUISH", "t1"), ("DROP", "t1")}
        assert "l1" not in json.dumps(rows["wild-0"]), "an opponent is told nothing about the party's lantern"
        assert rows["wild-0"]["hands"]["taken_by_carried_lights"] == 1


# ── Each command, carried out by Python when the round is accepted ───────────

def test_an_autonomous_ally_lights_its_lantern_and_the_party_is_told_in_plain_words():
    table, plan = rig((lantern("l1", holder="exp-1", state=LightState.UNLIT, remaining=14400),),
                      {"exp-1": [{"light": lights("IGNITE", "l1")}]})
    with table.open():
        out = table.say(HOLD_WORDS)
        settled_cleanly(table, out, plan)
        assert table.source("l1")["state"] == "LIT"
        (lit,) = table.events("LIGHT_SOURCE_IGNITED")
        assert (lit.actor_id, lit.details["consumed_action"], lit.details["mode"]) == ("exp-1", True, "COMBAT")
        assert lit.public_message == "Explorer 1 lights Lantern" and lit.details["player_visible"] is True
        assert ("LIGHT_SOURCE_IGNITED", "Explorer 1 lights Lantern") in log_texts(out)
        assert kinds(table).index("LIGHT_SOURCE_IGNITED") < kinds(table).index("ROUND_INTENTIONS_ACCEPTED") < kinds(table).index("SIDE_INITIATIVE")
        assert len(held(table, "exp-1")) == 1, "having spent its action, the ally holds"


def test_a_hostile_puts_out_the_torch_it_carries():
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600),), {"wild-0": [{"light": lights("EXTINGUISH", "t1")}]})
    with table.open():
        out = table.say(HOLD_WORDS)
        settled_cleanly(table, out, plan)
        assert table.source("t1")["state"] == "UNLIT" and table.source("t1")["holder_id"] == "wild-0"
        (event,) = table.events("LIGHT_SOURCE_EXTINGUISHED")
        assert event.actor_id == "wild-0" and event.details["consumed_action"] is True
        assert event.public_message == "Creature 0 puts out Torch", "the party saw it by its own light as it happened"


def test_an_autonomous_ally_picks_up_a_light_within_reach():
    table, plan = rig((lantern("l1", position=(1.0, 10.0, 0.0), state=LightState.UNLIT, remaining=14400),),
                      {"exp-1": [{"light": lights("PICK_UP", "l1")}]})
    with table.open():
        out = table.say(HOLD_WORDS)
        settled_cleanly(table, out, plan)
        assert table.source("l1")["holder_id"] == "exp-1" and table.source("l1")["grounded"] is False
        assert [e.actor_id for e in table.events("LIGHT_SOURCE_PICKED_UP")] == ["exp-1"]


def test_putting_a_light_down_is_free_so_the_same_hostile_still_attacks(monkeypatch):
    monkeypatch.setattr(live, "POINTS", {**live.POINTS, "wild-0": (5.0, 0.0)})
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600),),
                      {"wild-0": [{"light": lights("DROP", "t1"), "attack": "exp-0"}]})
    with table.open():
        out = table.say(HOLD_WORDS)
        settled_cleanly(table, out, plan)
        assert (table.source("t1")["grounded"], table.source("t1")["state"]) == (True, "LIT")
        (dropped,) = table.events("LIGHT_SOURCE_DROPPED")
        assert dropped.actor_id == "wild-0" and dropped.details["consumed_action"] is False
        assert [e.actor_id for e in table.events("MELEE_RESOLVED")] == ["wild-0"], "the attack was not displaced"
        assert kinds(table).index("LIGHT_SOURCE_DROPPED") < kinds(table).index("MELEE_RESOLVED")


def test_an_autonomous_ally_hands_its_lantern_to_the_character_beside_it(monkeypatch):
    monkeypatch.setattr(live, "POINTS", SIDE_BY_SIDE)
    table, plan = rig((lantern("l1", holder="exp-1", remaining=14400),), {"exp-1": [{"light": lights("TRANSFER", "l1", "exp-0")}]})
    with table.open():
        out = table.say(HOLD_WORDS)
        settled_cleanly(table, out, plan)
        assert table.source("l1")["holder_id"] == "exp-0"
        (moved,) = table.events("LIGHT_SOURCE_TRANSFERRED")
        assert (moved.actor_id, moved.details["receiver_id"], moved.details["consumed_action"]) == ("exp-1", "exp-0", True)
        assert moved.public_message == "Explorer 1 hands over Lantern to Explorer 0"


def test_hostiles_hand_a_light_between_themselves_and_not_to_the_party(monkeypatch):
    monkeypatch.setattr(live, "POINTS", FOE_PAIR)
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600),), {"wild-0": [{"light": lights("TRANSFER", "t1", "wild-1")}]})
    with table.open():
        out = table.say(HOLD_WORDS)
        settled_cleanly(table, out, plan)
        assert table.source("t1")["holder_id"] == "wild-1"
    menu = [(a["command"], a.get("to_actor_id")) for ctx, _ in plan.independent for row in ctx["actors"]
            if row["actor_id"] == "wild-0" for a in row["lighting"]["legal_light_actions"]]
    assert ("TRANSFER", "wild-1") in menu and ("TRANSFER", "exp-0") not in menu


def test_an_autonomous_ally_refills_its_lantern_from_a_flask_it_carries():
    table, plan = rig((lantern("l1", holder="exp-1", state=LightState.UNLIT, remaining=60),),
                      {"exp-1": [{"light": lights("REFUEL", "l1")}]}, fuel=(("exp-1", 1),))
    with table.open():
        out = table.say(HOLD_WORDS)
        settled_cleanly(table, out, plan)
        assert table.source("l1")["remaining_seconds"] > 60 and table.source("l1")["state"] == "UNLIT"
        (refilled,) = table.events("LIGHT_SOURCE_REFUELLED")
        assert refilled.actor_id == "exp-1" and refilled.details["consumed_action"] is True


# ── A refused command is repaired with the Bookkeeper's own words ────────────

def test_a_refused_light_command_is_sent_back_with_the_bookkeepers_reason_and_changes_nothing_meanwhile(monkeypatch):
    out_of_reach = {"light": lights("TRANSFER", "t1", "wild-1")}
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600),), {"wild-0": [out_of_reach, {"light": lights("EXTINGUISH", "t1")}]},
                      party=1)
    with table.open():
        before = table.frozen()
        out = table.say(HOLD_WORDS)
        assert out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None and table.engine.round_index == 2
        assert plan.repairs[0] is None
        assert plan.repairs[1] == {"code": "LIGHT_COMMAND_REFUSED", "actor_id": "wild-0",
                                   "detail": {"command": "TRANSFER", "source_id": "t1", "refusal": "NO_ACCESS",
                                              "message": "The receiver is out of reach"}}
        assert table.source("t1")["state"] == "UNLIT" and table.source("t1")["holder_id"] == "wild-0", "the repaired choice ran"
        assert table.events("LIGHT_SOURCE_TRANSFERRED") == [] and table.events("NPC_LIGHT_COMMAND_REFUSED") == []
        assert before != table.frozen()


def test_a_light_that_would_replace_an_attack_is_repaired_before_anything_happens(monkeypatch):
    monkeypatch.setattr(live, "POINTS", {**live.POINTS, "wild-0": (5.0, 0.0)})
    steps = [{"light": lights("IGNITE", "t1"), "attack": "exp-0"}, {"light": lights("IGNITE", "t1")}]
    table, plan = rig((torch("t1", holder="wild-0", state=LightState.UNLIT, remaining=3600),), {"wild-0": steps}, party=1)
    with table.open():
        out = table.say(HOLD_WORDS)
        assert out["status"] == "NEEDS_PLAYER_INPUT" and table.engine.round_index == 2
        assert plan.repairs[1]["code"] == "LIGHT_ACTION_REPLACES_ATTACK" and plan.repairs[1]["actor_id"] == "wild-0"
        assert table.source("t1")["state"] == "LIT"
        assert table.events("MELEE_RESOLVED") == [], "the combatant spent its action lighting the torch"
        assert len(held(table, "wild-0")) == 1


def test_one_light_command_per_combatant_and_one_handler_per_light_are_enforced_in_the_plan():
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600), torch("t2", holder="wild-1", remaining=3600)),
                      {"wild-0": [{"light": lights("EXTINGUISH", "t1")}] * 2, "wild-1": [{"light": lights("EXTINGUISH", "t1")}, {}]},
                      party=1)
    with table.open():
        out = table.say(HOLD_WORDS)
        assert out["status"] == "NEEDS_PLAYER_INPUT" and table.engine.round_index == 2
        assert (plan.repairs[1]["code"], plan.repairs[1]["actor_id"]) == ("LIGHT_SOURCE_CONFLICT", "wild-1")
        assert table.source("t1")["state"] == "UNLIT" and table.source("t2")["state"] == "LIT", "only the first handler's command ran"


def test_an_autonomous_combatant_cannot_handle_a_light_it_neither_holds_nor_reaches():
    table, plan = rig((torch("t1", holder="exp-0", remaining=3600),), {"wild-0": [{"light": lights("EXTINGUISH", "t1")}, {}]}, party=1)
    with table.open():
        out = table.say(HOLD_WORDS)
        assert out["status"] == "NEEDS_PLAYER_INPUT" and table.engine.round_index == 2
        assert table.source("t1")["state"] == "LIT" and table.source("t1")["holder_id"] == "exp-0", "the party's torch is untouched"
        assert plan.repairs[1]["code"] == "LIGHT_COMMAND_REFUSED"
        assert plan.repairs[1]["detail"]["command"] == "EXTINGUISH" and plan.repairs[1]["detail"]["refusal"] == "NO_ACCESS"
        assert table.events("LIGHT_SOURCE_EXTINGUISHED") == []


def test_when_the_last_attempt_still_proposes_an_illegal_light_it_is_left_out_and_the_round_goes_ahead():
    illegal = {"light": lights("TRANSFER", "t1", "wild-1")}
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600),), {"wild-0": [illegal, illegal, illegal]}, party=1)
    with table.open():
        out = table.say(HOLD_WORDS)
        assert out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None and table.engine.round_index == 2
        assert plan.repairs[1]["code"] == "LIGHT_COMMAND_REFUSED"
        (note,) = table.events("NPC_LIGHT_COMMAND_REFUSED")
        assert (note.actor_id, note.details["code"], note.details["command"]) == ("wild-0", "NO_ACCESS", "TRANSFER")
        assert note.public_message is None and note.details["player_visible"] is False
        assert note.details["tactical_reason"] == SECRET
        assert table.source("t1")["holder_id"] == "wild-0" and table.source("t1")["state"] == "LIT"
        assert len(held(table, "wild-0")) == 1, "the combatant simply keeps its declared order"
        assert SECRET not in json.dumps(out)


def test_a_malformed_light_list_fails_the_plan_like_any_malformed_plan_and_the_round_waits():
    malformed = {"raw_lights": [{"command": "IGNITE"}]}
    table, plan = rig((torch("t1", holder="wild-0", state=LightState.UNLIT, remaining=3600),),
                      {"wild-0": [malformed, malformed, malformed]}, party=1, replies=[action(), action()])
    with table.open():
        before = table.frozen()
        out = table.say(HOLD_WORDS)
        assert out["message"].startswith("The complete round plan could not be verified. No initiative was rolled.")
        assert table.engine.round_index == 1 and plan.repairs[1]["code"] == "INVALID_LIGHT_COMMAND"
        assert table.source("t1")["state"] == "UNLIT" and table.events("LIGHT_SOURCE_IGNITED") == []
        assert table.engine.snapshot()["hp"] == before[0]["hp"] and table.events("ROUND_STARTED") == []
        # Nothing was committed: the same declaration is simply asked again and goes through.
        again = table.say(HOLD_WORDS, ident="d2")
        assert again["status"] == "NEEDS_PLAYER_INPUT" and table.engine.round_index == 2


# ── Atomic: a light that goes out can never void a declaration already accepted ─────────

def test_a_hostile_who_puts_out_the_torch_the_party_sees_by_does_not_void_the_partys_declaration():
    plan_script = {"wild-0": [{"light": lights("EXTINGUISH", "t1")}]}
    reply = {**dm_reply("ACTION"), "intent_updates": [ordinary_attack("exp-0", "wild-0", "attacks Creature 0")], "light_commands": []}
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600),), plan_script, replies=[reply], attacks={"exp-0": "wild-0"})
    with table.open():
        assert table.engine.sight_of("exp-0", "wild-0").visible is True, "the party sees it only by its own torch"
        out = table.say("Explorer 0 attacks Creature 0")
        assert out["status"] == "NEEDS_PLAYER_INPUT" and out["error"] is None, "the declaration was accepted"
        assert all(r is None for r in plan.repairs)
        assert table.source("t1")["state"] == "UNLIT"
        order = kinds(table)
        assert order.index("LIGHT_SOURCE_EXTINGUISHED") < order.index("ROUND_INTENTIONS_ACCEPTED") < order.index("SIDE_INITIATIVE")
        assert table.engine.sight_of("exp-0", "wild-0").visible is False
        # Existing checkpoint rules decide what an attack on a combatant who has since vanished from sight does: it is
        # not made, and nothing is invented about the target.
        assert table.events("MELEE_RESOLVED") == []
        assert [e.actor_id for e in table.events("NO_LEGAL_MELEE_TARGET")] == ["exp-0"]
        assert table.engine.round_index == 2


# ── Privacy ──────────────────────────────────────────────────────────────────

OPAQUE_COUNTERS = {"seq", "state_version", "request_id", "decision_token", "log_next_cursor", "correlation_id", "encounter_id",
                   "ledger_version"}


def scrubbed(value):
    """The player's response with only its opaque counters and random ids removed."""
    if isinstance(value, dict):
        return {k: scrubbed(v) for k, v in value.items() if k not in OPAQUE_COUNTERS}
    return [scrubbed(v) for v in value] if isinstance(value, list) else value


def unseen_pickup(handled):
    table, plan = rig((lantern("l9", position=(21.0, 10.0, 0.0), state=LightState.UNLIT, remaining=14400, known=False),),
                      {"wild-1": [{"light": lights("PICK_UP", "l9")}]} if handled else {})
    with table.open():
        assert table.engine.sight_of("exp-0", "wild-1").visible is False
        out = table.say(HOLD_WORDS)
        return table, plan, out


def test_an_unseen_combatants_light_command_never_reaches_the_player():
    table, plan, out = unseen_pickup(True)
    settled_cleanly(table, out, plan)
    assert table.source("l9")["holder_id"] == "wild-1" and table.source("l9")["state"] == "UNLIT"
    (grabbed,) = table.events("LIGHT_SOURCE_PICKED_UP")
    assert grabbed.actor_id == "wild-1" and grabbed.public_message is None and grabbed.details["player_visible"] is False
    assert table.engine.sight_of("exp-0", "wild-1").visible is False, "an unlit lantern gives it away no more than before"
    assert not [k for k, _ in log_texts(out) if k.startswith("LIGHT_SOURCE")], "no light event is in the player's log"
    shown = json.dumps(out)
    assert "wild-1" not in shown and "Creature 1" not in shown and "Lantern" not in shown and "l9" not in shown
    assert SECRET not in shown and SECRET not in json.dumps(table.dm.calls)


def test_the_player_sees_exactly_what_it_would_have_seen_had_the_unseen_combatant_done_nothing():
    _, _, handled = unseen_pickup(True)
    _, _, idle = unseen_pickup(False)
    assert scrubbed(handled) == scrubbed(idle), "only opaque counters differ"


def test_what_a_hostile_decided_and_why_is_never_given_to_the_players_side():
    table, plan = rig((torch("t1", holder="wild-0", remaining=3600),), {"wild-0": [{"light": lights("EXTINGUISH", "t1")}]})
    with table.open():
        out = table.say(HOLD_WORDS)
        assert SECRET not in json.dumps(out) and SECRET not in json.dumps(table.dm.calls)
        for ctx, _ in plan.humans:
            assert SECRET not in json.dumps(ctx)
        party_side = [ctx for ctx, _ in plan.independent if ctx["actors"][0]["actor_id"].startswith("exp-")]
        assert party_side and all(SECRET not in json.dumps(ctx) for ctx in party_side)
        assert table.events("LIGHT_SOURCE_EXTINGUISHED")[0].details.get("tactical_reason") is None


# ── An unlit encounter is exactly what it was ────────────────────────────────

def test_an_encounter_without_lighting_sends_no_light_field_no_contract_and_refuses_one():
    fixture, allowance = general_battle(2, 1, 18, (4, 2), (15, 9))

    class Recording(GeneralTransport):
        def __init__(self):
            super().__init__()
            self.wires = []

        def __call__(self, body, key, timeout):
            self.wires.append(json.loads(body))
            return super().__call__(body, key, timeout)

    from aidm.combat.dice import FixedRollSource
    from aidm.combat.session import CombatSessionService
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.combat.test.test_party_plan import NarrationPolicy, declare, start
    from aidm.config import load_config
    from aidm.web.app import create_chat_app
    from fastapi.testclient import TestClient

    transport = Recording()
    dice = FixedRollSource((6, 3, *([1] * 32)))
    svc = CombatSessionService(whole_party=True, party_plan_agent=transport.agent(), intent_policy=NarrationPolicy(),
                               roll_source_factory=lambda: dice, battle_fixtures=(fixture,), movement_allowance_factory=allowance)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(), combat_session_handler=svc)
    with TestClient(app) as client:
        view = start(client, fixture)
        assert svc._sessions["s1"].engine.lighting_enabled is False
        reply = declare(client, view, "Explorer 0 advances towards Creature 0 and attacks with the longsword.")
        assert reply["combat"]["current_round"] == 2
    operations = [json.loads(wire["input"])["request"]["operation"] for wire in transport.wires]
    assert "INDEPENDENT" in operations and "HUMAN" in operations
    for wire in transport.wires:
        ctx = json.loads(wire["input"])
        assert "light_commands" not in wire["text"]["format"]["schema"]["properties"]
        assert "light_commands" not in wire["text"]["format"]["schema"]["required"]
        assert "npc_light_contract" not in ctx and "lighting" not in ctx
        assert all("lighting" not in row for row in ctx["actors"])
        assert "light_commands" not in json.dumps(wire) and "AUTONOMOUS LIGHT HANDLING" not in json.dumps(wire)
        assert wire["instructions"] == instructions_for("CB-02" if json.loads(wire["input"])["request"]["operation"] == "INDEPENDENT" else "CB-01")
    from aidm.combat.party_plan import PlanError, parse_proposal
    row = {"actor_id": "wild-0", "action": "HOLD", "weapon_ref": None, "target_id": None, "provenance": "AGENT",
           "inherit_round": None, "delay_source": None}
    with pytest.raises(PlanError) as shape:
        parse_proposal(json.dumps({"status": "PLAN", "orders": [row], "clarify_actor": None, "message": None, "light_commands": []}),
                       independent=True)
    assert shape.value.code == "PROPOSAL_SHAPE"
