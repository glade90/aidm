"""AIDM-DES-018.2.3 — typed lighting tools: a model proposes, Python validates and executes, receipts say what happened.

Purpose: Prove the tool contract for BOTH callers (a player directing characters, an autonomous NPC directing itself)
         and for ALL game modes: strict schemas, strictly parsed proposals, role and actor limits, grounding in the
         player's own words, fail-closed runs, replay safety, explicit refresh receipts, and that no path exists to
         change equipment. Exploration runs on the Bookkeeper host; combat runs on the real Combat Engine host.
Usage:   python -m pytest aidm/bookkeeper/test/test_light_tools.py -q
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: new.
"""
from __future__ import annotations

import pytest

from aidm.bookkeeper.light_tools import (
    MAX_PROPOSALS, READ_TOOL, WRITE_TOOLS, BookkeeperLightHost, LightProposal, LightToolbox, LightToolError, ToolRole,
    light_commands_schema, parse_proposals, tool_specs,
)
from aidm.bookkeeper.test.bookkeeper_support import cmd, grounded, held, opened
from aidm.combat.state import EquipmentRef
from aidm.illumination.ledger import CommandKind, LightState
from aidm.illumination.test.lighting_support import equip, lantern, lit_engine, lit_fixture, torch

SHIELD = EquipmentRef("ordinary-shield", "Ordinary shield", "test.review")


def row(command="EXTINGUISH", actor="pc", source="t1", to=None, quote="puts out the torch"):
    return {"command": command, "actor_id": actor, "source_id": source, "to_actor_id": to, "quote": quote}


def player(bk, actors=("pc",), namespace="declare-1"):
    return LightToolbox(BookkeeperLightHost(bk), role=ToolRole.PLAYER, actors=actors, namespace=namespace)


# ── The contract a model is shown ─────────────────────────────────────────────

def test_the_tool_specs_are_strict_and_there_is_one_write_tool_per_light_command():
    specs = {s["name"]: s for s in tool_specs()}
    assert set(specs) == {READ_TOOL, *WRITE_TOOLS} and len(specs) == 7
    assert sorted(k.value for k in WRITE_TOOLS.values()) == sorted(k.value for k in CommandKind)
    for spec in specs.values():
        schema = spec["parameters"]
        assert spec["type"] == "function" and spec["strict"] is True and schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"]), "strict mode: every property is required"
    assert set(specs["hand_over_light"]["parameters"]["required"]) == {"actor_id", "source_id", "to_actor_id"}
    assert set(specs["ignite_light"]["parameters"]["required"]) == {"actor_id", "source_id"}
    assert not any("weapon" in n or "equip" in n or "wield" in n for n in specs), "no tool touches equipment"
    schema = light_commands_schema()
    assert schema["items"]["properties"]["command"]["enum"] == [k.value for k in WRITE_TOOLS.values()]
    schema["items"]["required"].clear()
    assert light_commands_schema()["items"]["required"], "every caller gets a fresh copy"


def test_proposals_parse_exactly_the_typed_shape_and_nothing_else():
    ok = parse_proposals([row(), row("TRANSFER", "pc", "t1", "ally", "hands it to Evro")])
    assert [(p.command, p.actor_id, p.to_actor_id, p.tool) for p in ok] == [
        ("EXTINGUISH", "pc", None, "extinguish_light"), ("TRANSFER", "pc", "ally", "hand_over_light")]
    assert parse_proposals([]) == ()
    bad = [None, {}, "x", [None], [{**row(), "extra": 1}], [{k: v for k, v in row().items() if k != "quote"}],
           [row("BREAK")], [row(source="")], [row(actor=7)], [row(to="ally")], [row("TRANSFER", to=None)],
           [row(quote="")], [row(quote="   ")], [row(quote="x" * 401)], [row(source="s" * 81)],
           [row(), row()], [row(source=f"t{i}") for i in range(MAX_PROPOSALS + 1)]]
    for raw in bad:
        with pytest.raises(LightToolError) as caught:
            parse_proposals(raw)
        assert caught.value.code.startswith(("INVALID_LIGHT_COMMAND", "DUPLICATE_LIGHT_COMMAND")), raw


# ── Exploration and encounters: the same tools on the Bookkeeper host ─────────

def test_a_player_directs_all_six_light_commands_in_exploration_with_no_budget_and_a_refresh_receipt():
    bk, _ = opened(held("t1", state=LightState.UNLIT), grounded("g1", at=(1.0, 0.0, 0.0), state=LightState.UNLIT),
                   grounded("l1", at=(0.0, 1.0, 0.0), profile="LANTERN", state=LightState.UNLIT, remaining=100),
                   fuel=(("pc", 1),))
    tools = player(bk)
    ignite = tools.call("ignite_light", {"actor_id": "pc", "source_id": "t1"})
    assert (ignite.accepted, ignite.code, ignite.mode, ignite.consumed_action, ignite.refresh) == (True, "OK", "EXPLORATION", False, True)
    assert ignite.as_dict()["refresh"] is True and ignite.as_dict()["tool"] == "ignite_light"
    assert bk.ledger.get("t1").state is LightState.LIT
    steps = [tools.call("extinguish_light", {"actor_id": "pc", "source_id": "t1"}),
             tools.call("drop_light", {"actor_id": "pc", "source_id": "t1"}),
             tools.call("pick_up_light", {"actor_id": "pc", "source_id": "g1"}),
             tools.call("refuel_lantern", {"actor_id": "pc", "source_id": "l1"})]
    assert [(r.accepted, r.code, r.consumed_action, r.refresh) for r in steps] == [(True, "OK", False, True)] * 4
    assert bk.ledger.get("t1").holder_id is None and bk.ledger.get("g1").holder_id == "pc"
    assert steps[3].detail["flasks_left"] == 0 and bk.ledger.remaining_at(bk.ledger.get("l1")) == 14400, "one flask, one fill"
    again = tools.call("refuel_lantern", {"actor_id": "pc", "source_id": "l1"})
    assert (again.accepted, again.code, again.refresh) == (False, "ALREADY_FULL", False), "a full lantern wastes no oil"
    handed = tools.call("hand_over_light", {"actor_id": "pc", "source_id": "g1", "to_actor_id": "ally"})
    assert (handed.accepted, handed.to_actor_id, handed.refresh) == (True, "ally", True)
    assert bk.ledger.get("g1").holder_id == "ally"


def test_reading_lighting_returns_equipment_hands_and_the_legal_menu_and_changes_nothing():
    bk, _ = opened(held("t1"), grounded("g1", at=(2.0, 0.0, 0.0), state=LightState.UNLIT))
    tools = player(bk)
    before = (bk.ledger.version, bk.clock_seconds)
    reply = tools.read("pc")
    assert reply["ok"] is True and reply["actor_id"] == "pc"
    lighting = reply["lighting"]
    assert lighting["mode"] == "EXPLORATION" and lighting["hands"] == {
        "available": 2, "taken_by_equipment": 1, "taken_by_carried_lights": 1, "free": 0}
    assert [c["source_id"] for c in lighting["carried_lights"]] == ["t1"]
    menu = {(a["command"], a["source_id"]) for a in lighting["legal_light_actions"]}
    assert ("EXTINGUISH", "t1") in menu and ("DROP", "t1") in menu and ("PICK_UP", "g1") not in menu, "no free hand"
    assert (bk.ledger.version, bk.clock_seconds) == before
    for stranger in ("ally", "nobody", None, 7):
        assert tools.read(stranger) == {"ok": False, "code": "ACTOR_NOT_ALLOWED", "message": "That character is not yours to direct"}


def test_a_full_hand_refuses_and_nothing_can_change_the_equipment():
    bk, _ = opened(grounded("g1", at=(1.0, 0.0, 0.0), state=LightState.UNLIT), equipment={"pc": 2, "ally": 1})
    tools = player(bk)
    before = bk.equipment_hands()
    refused = tools.call("pick_up_light", {"actor_id": "pc", "source_id": "g1"})
    assert (refused.accepted, refused.code, refused.changed) == (False, "HANDS_FULL", False)
    assert bk.equipment_hands() == before and bk.ledger.get("g1").holder_id is None, "no weapon was unequipped"


def test_an_npc_may_direct_only_itself_and_a_player_only_the_characters_it_is_given():
    bk, _ = opened(held("t1", holder="ally", state=LightState.UNLIT), held("t2", holder="pc", state=LightState.UNLIT))
    npc = LightToolbox(BookkeeperLightHost(bk), role=ToolRole.NPC, actors=("ally",), namespace="npc-ally-1")
    stranger = npc.call("ignite_light", {"actor_id": "pc", "source_id": "t2"})
    assert (stranger.accepted, stranger.code) == (False, "ACTOR_NOT_ALLOWED") and bk.ledger.get("t2").state is LightState.UNLIT
    assert npc.call("ignite_light", {"actor_id": "ally", "source_id": "t1"}).accepted
    assert npc.read("pc")["code"] == "ACTOR_NOT_ALLOWED" and npc.read("ally")["ok"] is True
    host = BookkeeperLightHost(bk)
    with pytest.raises(LightToolError):
        LightToolbox(host, role=ToolRole.NPC, actors=("ally", "pc"), namespace="npc-1")
    for bad in (dict(role="PLAYER"), dict(actors=()), dict(namespace="has space"), dict(namespace="")):
        with pytest.raises(LightToolError):
            LightToolbox(host, **{"role": ToolRole.PLAYER, "actors": ("pc",), "namespace": "ok-1", **bad})
    with pytest.raises(LightToolError):
        LightToolbox(object(), role=ToolRole.PLAYER, actors=("pc",), namespace="ok-1")


def test_malformed_calls_are_typed_refusals_never_exceptions_and_change_nothing():
    bk, _ = opened(held("t1", state=LightState.UNLIT))
    tools = player(bk)
    before = bk.ledger.version
    cases = [("light_a_fire", {"actor_id": "pc", "source_id": "t1"}, "UNKNOWN_TOOL"),
             (None, {"actor_id": "pc", "source_id": "t1"}, "UNKNOWN_TOOL"),
             ("ignite_light", {"actor_id": "pc"}, "INVALID_ARGUMENTS"),
             ("ignite_light", {"actor_id": "pc", "source_id": "t1", "to_actor_id": "ally"}, "INVALID_ARGUMENTS"),
             ("hand_over_light", {"actor_id": "pc", "source_id": "t1"}, "INVALID_ARGUMENTS"),
             ("ignite_light", {"actor_id": 1, "source_id": "t1"}, "INVALID_ARGUMENTS"),
             ("ignite_light", {"actor_id": "pc", "source_id": "x" * 81}, "INVALID_ARGUMENTS"),
             ("ignite_light", {"actor_id": "pc", "source_id": "bad id!"}, "INVALID_ARGUMENTS"),
             ("ignite_light", "pc t1", "INVALID_ARGUMENTS"),
             ("ignite_light", {"actor_id": "ally", "source_id": "t1"}, "ACTOR_NOT_ALLOWED"),
             ("ignite_light", {"actor_id": "pc", "source_id": "nope"}, "UNKNOWN_SOURCE")]
    for tool, arguments, code in cases:
        receipt = tools.call(tool, arguments)
        assert (receipt.accepted, receipt.code, receipt.refresh) == (False, code, False), (tool, arguments, receipt.code)
    assert bk.ledger.version == before and bk.ledger.get("t1").state is LightState.UNLIT


# ── Runs: ordered, grounded, fail closed, replay safe ─────────────────────────

def test_a_run_stops_at_the_first_refusal_and_reports_exactly_what_happened():
    bk, _ = opened(held("t1", state=LightState.UNLIT), held("t2", state=LightState.UNLIT, holder="ally"))
    tools = player(bk, actors=("pc", "ally"))
    proposals = parse_proposals([row("IGNITE", "pc", "t1", quote="lights the torch"),
                                 row("DROP", "pc", "t2", quote="drops Evro's torch"),
                                 row("IGNITE", "ally", "t2", quote="Evro lights his")])
    report = tools.run(proposals)
    assert [r.accepted for r in report.receipts] == [True, False], "the second names a light pc does not hold"
    assert report.completed is False and report.changed is True and report.refusal.code == report.receipts[1].code
    assert report.refusal.code == "NOT_HELD"
    assert bk.ledger.get("t1").state is LightState.LIT and bk.ledger.get("t2").state is LightState.UNLIT
    assert [r.actor_id for r in report.receipts] == ["pc", "pc"], "nothing after the refusal was attempted"


def test_a_run_refuses_words_the_player_never_said_and_executes_nothing():
    bk, _ = opened(held("t1"))
    tools = player(bk)
    proposals = parse_proposals([row("EXTINGUISH", quote="puts out the torch")])
    report = tools.run(proposals, text="Alho looks around the room")
    assert [(r.accepted, r.code, r.refresh) for r in report.receipts] == [(False, "UNGROUNDED_QUOTE", False)]
    assert bk.ledger.get("t1").state is LightState.LIT and report.completed is False
    ok = tools.run(proposals, text="Alho puts out the torch and waits")
    assert ok.completed is True and bk.ledger.get("t1").state is LightState.UNLIT


def test_replaying_a_run_returns_the_original_receipts_and_never_acts_twice():
    bk, _ = opened(held("t1"), grounded("g1", at=(1.0, 0.0, 0.0), state=LightState.UNLIT))
    proposals = parse_proposals([row("EXTINGUISH"), row("DROP", source="t1", quote="drops it")])
    first = player(bk, namespace="declare-77").run(proposals)
    assert first.completed and first.changed
    version = bk.ledger.version
    again = player(bk, namespace="declare-77").run(proposals)
    assert [r.replayed for r in again.receipts] == [True, True] and again.changed is False
    assert [r.refresh for r in again.receipts] == [False, False] and bk.ledger.version == version
    fresh = player(bk, namespace="declare-78").run(parse_proposals([row("EXTINGUISH")]))
    assert fresh.completed is False, "a new request is judged on the present state: it is already out"


def test_previews_never_change_anything_and_say_what_would_happen():
    bk, _ = opened(held("t1"))
    tools = player(bk)
    version = bk.ledger.version
    receipt = tools.call("extinguish_light", {"actor_id": "pc", "source_id": "t1"}, preview=True)
    assert (receipt.accepted, receipt.preview, receipt.refresh) == (True, True, False)
    assert bk.ledger.version == version and bk.ledger.get("t1").state is LightState.LIT
    report = tools.run(parse_proposals([row("EXTINGUISH")]), preview=True)
    assert report.completed and not report.changed


def test_an_encounter_is_free_light_handling_that_passes_no_time():
    bk, _ = opened(held("t1"), held("t2", state=LightState.UNLIT))
    bk.begin_encounter()
    tools = player(bk)
    one = tools.call("extinguish_light", {"actor_id": "pc", "source_id": "t1"})
    two = tools.call("ignite_light", {"actor_id": "pc", "source_id": "t2"})
    assert (one.accepted, one.mode, one.consumed_action, one.time_cost_seconds) == (True, "ENCOUNTER", False, 0)
    assert two.accepted and two.consumed_action is False and two.clock_seconds == one.clock_seconds


# ── Combat: the real engine is the host ───────────────────────────────────────

POINTS = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 10.0), "wild-0": (5.0, 0.0), "wild-1": (5.0, 10.0)}


def combat_tools(*, actors=("exp-0", "exp-1"), role=ToolRole.PLAYER):
    """exp-0 carries a lit torch; an unlit lantern lies at its feet; exp-1 (sword and shield) stands by a spare torch."""
    fixture, allowance = lit_fixture(
        POINTS, human=("exp-0", "exp-1"),
        sources=(torch("t1", holder="exp-0"), lantern("l1", position=(1.0, 0.0, 0.0), state=LightState.UNLIT, remaining=100),
                 torch("g1", position=(1.0, 10.0, 0.0), state=LightState.UNLIT)))
    engine, _ = lit_engine(equip(fixture, "exp-1", SHIELD), allowance)
    return engine, LightToolbox(engine, role=role, actors=actors, namespace="declare-1")


def test_in_combat_a_light_command_costs_the_round_action_and_the_receipt_says_to_refresh():
    engine, tools = combat_tools()
    version = engine.version
    out = tools.call("extinguish_light", {"actor_id": "exp-0", "source_id": "t1"})
    assert (out.accepted, out.mode, out.consumed_action, out.refresh) == (True, "COMBAT", True, True)
    assert engine.version == version + 1, "the engine state moved, so the view and the GeoGraph are redrawn"
    assert [e.kind for e in engine.journal()][-1] == "LIGHT_SOURCE_EXTINGUISHED"
    second = tools.call("pick_up_light", {"actor_id": "exp-0", "source_id": "l1"})
    assert (second.accepted, second.code, second.refresh) == (False, "ACTION_ALREADY_USED", False)
    free = tools.call("drop_light", {"actor_id": "exp-0", "source_id": "t1"})
    assert (free.accepted, free.consumed_action, free.refresh) == (True, False, True), "dropping is free at the boundary"
    assert engine.version == version + 2 and [e.kind for e in engine.journal()][-1] == "LIGHT_SOURCE_DROPPED"


def test_in_combat_a_full_hand_refuses_and_the_weapon_and_shield_stay_exactly_where_they_were():
    engine, tools = combat_tools()
    before, version = engine.lighting_equipment("exp-1"), engine.version
    assert len(before) == 2, "a weapon and a shield"
    refused = tools.call("pick_up_light", {"actor_id": "exp-1", "source_id": "g1"})
    assert (refused.accepted, refused.code, refused.refresh) == (False, "HANDS_FULL", False)
    assert engine.lighting_equipment("exp-1") == before and engine.version == version


def test_the_engine_host_reads_equipment_the_mode_and_the_menu_and_refuses_what_it_is_not_asked_to_direct():
    engine, tools = combat_tools(actors=("exp-0",))
    reply = tools.read("exp-0")
    assert reply["ok"] is True
    lighting = reply["lighting"]
    assert lighting["mode"] == "COMBAT" and [i["item_ref"] for i in lighting["equipment"]] == ["longsword"]
    assert [c["source_id"] for c in lighting["carried_lights"]] == ["t1"] and lighting["hands"]["free"] == 0
    menu = {(a["command"], a["source_id"]) for a in lighting["legal_light_actions"]}
    assert {("EXTINGUISH", "t1"), ("DROP", "t1")} <= menu and ("PICK_UP", "l1") not in menu, "both hands are busy"
    assert tools.read("exp-1")["code"] == "ACTOR_NOT_ALLOWED"
    foe = tools.call("ignite_light", {"actor_id": "wild-0", "source_id": "t1"})
    assert (foe.accepted, foe.code) == (False, "ACTOR_NOT_ALLOWED"), "a player never directs the opposition"
    npc = LightToolbox(engine, role=ToolRole.NPC, actors=("exp-1",), namespace="npc-exp-1")
    assert npc.call("extinguish_light", {"actor_id": "exp-0", "source_id": "t1"}).code == "ACTOR_NOT_ALLOWED"
    assert npc.read("exp-1")["ok"] is True


def test_proposals_are_grounded_in_the_players_words_and_judged_on_the_present_state_in_combat():
    engine, tools = combat_tools()
    said = "Alho puts out his torch and Evro waits"
    ok = tools.run(parse_proposals([row("EXTINGUISH", "exp-0", "t1", quote="puts out his torch")]), text=said)
    assert ok.completed and ok.receipts[0].consumed_action and ok.changed
    invented = tools.run(parse_proposals([row("DROP", "exp-0", "t1", quote="throws the torch away")]), text=said)
    assert [r.code for r in invented.receipts] == ["UNGROUNDED_QUOTE"] and invented.changed is False
    assert LightProposal("DROP", "a", "b", None, "q").tool == "drop_light"
