"""CB-02 per-combatant destination step: geometry tool, validation and loop. No live calls."""
import json
from math import dist

import pytest

from aidm.combat import destination_step as ds
from aidm.combat.party_plan import plan_context
from aidm.combat.test.live_cb02_isolated import build

G = "b1-s25-goblin-"


@pytest.fixture(scope="module")
def world():
    agent, active, foes = build((lambda *a: None, "offline", "offline"))
    engine = active.engine
    context = plan_context(engine, foes, human=False, bundles=active.round_bundles, collective=True)
    return engine, context, foes


def step(world, n, target, earlier=()):
    engine, context, _ = world
    return ds.Step(engine, context, G + n, target, earlier)


def test_tool_reports_allowance_stop_along_the_line(world):
    r = step(world, "04", "alho").stop_point([4, 7, 0], [])           # 36 ft along y=7, allowance 30
    assert r["stopped_by"] == "ALLOWANCE" and r["travelled_ft"] == pytest.approx(30)
    assert r["stop_point"] == pytest.approx([10, 7, 0], abs=1e-6)
    assert not r["melee_contact_with_target"]


def test_tool_reports_an_unmoved_ally_as_blocker(world):
    r = step(world, "04", "alho").stop_point([4, 0, 0], [])           # straight line clips goblin-01 at (29,0)
    assert r["stopped_by"] == "BLOCKED" and r["blocker_ids"] == [G + "01"]


def test_tool_reports_first_contact_and_blocker(world):
    r = step(world, "01", "alho").stop_point([4, 0, 0], [])
    assert r["stopped_by"] == "BLOCKED" and r["blocker_ids"] == ["alho"]
    assert r["travelled_ft"] == pytest.approx(20) and r["melee_contact_with_target"]


def test_tool_treats_earlier_destination_as_obstacle(world):
    first, _ = ds.Step(*world[:2], G + "01", "alho", ()).validate([9, 0, 0], [])
    assert first is None
    intent = ds.Step(*world[:2], G + "01", "alho", ()).validate([9, 0, 0], [])[1]
    r = step(world, "04", "alho", (intent,)).stop_point([9, 0, 0], [])
    assert r["stopped_by"] == "BLOCKED" and G + "01" in r["blocker_ids"]


def test_validation_accepts_a_tool_stop_point_in_contact(world):
    s = step(world, "01", "alho")
    r = s.stop_point([4, 0, 0], [])
    assert s.validate(r["stop_point"], [])[0] is None


def test_validation_rejects_short_of_reachable_contact(world):
    reason, _ = step(world, "01", "alho").validate([15, 0, 0], [])
    assert reason.startswith("SHORT_OF_CONTACT")


def test_validation_rejects_over_allowance_and_wrong_direction(world):
    assert step(world, "02", "evro").validate([-2, 29, 0], [])[0].startswith("PATH_ILLEGAL")
    assert step(world, "04", "alho").validate([50, 7, 0], [])[0].startswith("NO_PROGRESS")


def test_validation_rejects_destination_inside_another_creature(world):
    # The target's own footprint: the swept path stops at first contact, not here.
    assert step(world, "01", "alho").validate([4, 0, 0], [])[0].startswith("DESTINATION_BLOCKED")


def scripted(*responses):
    queue, calls = list(responses), []
    def transport(body, key, timeout):
        calls.append(json.loads(body))
        return queue.pop(0)
    transport.calls = calls
    return transport


def call(args, cid="c1"):
    return {"output": [{"type": "function_call", "call_id": cid, "name": "stop_point",
                        "arguments": json.dumps(args)}], "usage": {"input_tokens": 10, "output_tokens": 2}}


def final(number):
    return {"output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(
        {"chosen_result": number, "tactical_reason": "advance"})}]}],
        "usage": {"input_tokens": 10, "output_tokens": 5}}


def test_loop_executes_the_tool_and_returns_the_chosen_results_route(world):
    s = step(world, "01", "alho")
    t = scripted(call({"destination": [4, 0, 0], "waypoints": []}), final(1))
    answer, log = ds.run_step(t, "k", "m", s, {"x": 1})
    assert answer["destination"] == log["tool_calls"][0]["result"]["stop_point"] and answer["waypoints"] == []
    assert log["tool_calls"][0]["result"]["stopped_by"] == "BLOCKED" and "chosen_result" in answer
    assert t.calls[1]["input"][-1]["type"] == "function_call_output"      # result fed back
    assert log["input_tokens"] == 20 and "tools" in t.calls[0]


def test_model_cannot_supply_coordinates_only_choose_a_measured_result(world):
    s = step(world, "01", "alho")
    assert ds.run_step(scripted(final(1)), "k", "m", s, {})[0] is None                        # no tool call yet
    ans, log = ds.run_step(scripted(call({"destination": [4, 0, 0], "waypoints": []}), final(7)), "k", "m", s, {})
    assert ans is None and log["error"] == "NO_USABLE_RESULT_CHOSEN"


def test_one_revision_with_the_specific_reason_then_accepted(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "team_destination": [4, 0, 0], "tactical_reason": "x"}}
    t = scripted(call({"destination": [15, 0, 0], "waypoints": []}), final(1),
                 call({"destination": [4, 0, 0], "waypoints": []}), final(1))
    results, earlier = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"])
    r = results[0]
    assert r["accepted"] and [a["validation"][:16] for a in r["attempts"]] == ["SHORT_OF_CONTACT", "OK"]
    assert "SHORT_OF_CONTACT" in json.loads(t.calls[2]["input"][0]["content"])["validation_failure"]
    assert len(earlier) == 1


def test_second_failure_is_reported_not_fixed(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "team_destination": [4, 0, 0], "tactical_reason": "x"}}
    t = scripted(call({"destination": [15, 0, 0], "waypoints": []}), final(1),
                 call({"destination": [16, 0, 0], "waypoints": []}), final(1))
    results, earlier = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"])
    assert not results[0]["accepted"] and earlier == ()


def test_tool_result_carries_a_ready_answer_and_its_validation(world):
    s = step(world, "01", "alho")
    r = s.stop_point([4, 0, 0], [])                      # first contact
    assert r["would_be_accepted"] and r["validation"] == "OK"
    assert r["answer_if_chosen"] == {"destination": r["stop_point"], "waypoints": []}
    assert s.validate(**{"destination": r["answer_if_chosen"]["destination"],
                         "waypoints": r["answer_if_chosen"]["waypoints"]})[0] is None
    short = s.stop_point([15, 0, 0], [])
    assert not short["would_be_accepted"] and short["validation"].startswith("SHORT_OF_CONTACT")
    far = step(world, "04", "alho").stop_point([4, 7, 0], [])        # allowance stop, closer to the target
    assert far["stopped_by"] == "ALLOWANCE" and far["would_be_accepted"]


def test_blocked_route_answer_keeps_only_the_bends_before_the_stop(world):
    s = step(world, "01", "alho")
    r = s.stop_point([4, 0, 0], [[20, 0, 0]])           # bend at 9 ft along the route, contact at 20 ft
    assert r["stopped_by"] == "BLOCKED" and r["answer_if_chosen"]["waypoints"] == [[20.0, 0.0, 0.0]]
    assert r["would_be_accepted"]


def test_tool_call_budget_is_reported(world):
    s = step(world, "01", "alho")
    t = scripted(call({"destination": [4, 0, 0], "waypoints": []}), final(1))
    _, log = ds.run_step(t, "k", "m", s, {})
    assert log["tool_calls"][0]["result"]["tool_calls_remaining"] == ds.MAX_TOOL_CALLS - 1
