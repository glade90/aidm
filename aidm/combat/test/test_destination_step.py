"""CB-02 goal-slot and route step: tools, validation and loop. No live calls."""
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
    return engine, plan_context(engine, foes, human=False, bundles=active.round_bundles, collective=True), foes


def step(world, n, target="alho", earlier=(), goals=()):
    return ds.Step(world[0], world[1], G + n, target, earlier, goals)


def g1_intent(world):
    s = step(world, "01")
    assert s.validate(3, [9, 0, 0], []) is None
    return s._intent([9, 0, 0], [])


def test_contact_slots_ring_around_the_target(world):
    out = step(world, "01").slots()
    pos = {s["slot"]: s for s in out["slots"]}
    assert len(pos) == 12 and pos[3]["position"] == pytest.approx([9, 0, 0]) and pos[9]["position"] == pytest.approx([-1, 0, 0])
    assert pos[12]["position"] == pytest.approx([4, 5, 0])
    assert all(dist(s["position"][:2], (4, 0)) == pytest.approx(5) for s in pos.values())
    assert pos[3]["free"] and pos[3]["reachable_this_round"] and pos[3]["straight_distance_ft"] == pytest.approx(20)
    assert not step(world, "04").slots()["slots"][2]["reachable_this_round"]      # 31.8 ft away, allowance 30


def test_slots_taken_by_earlier_goals_and_neighbours_are_not_free(world):
    s = step(world, "04", goals=[(G + "01", (9.0, 0.0, 0.0))])
    free = {x["slot"]: x["free"] for x in s.slots()["slots"]}
    assert not free[3] and not free[2] and not free[4]        # overlapping goblin 1's spot
    assert free[1] and free[5]                                  # 60 degrees away: touching, not overlapping
    assert s.validate(3, [9, 0, 0], []).startswith("GOAL_CONFLICT")


def test_route_to_a_reachable_goal_ends_there_in_contact(world):
    r = step(world, "01").stop_point(3, [9, 0, 0], [])
    assert r["would_be_accepted"] and r["melee_contact_with_target"] and r["remaining_to_goal_ft"] == pytest.approx(0, abs=1e-6)


def test_unreachable_goal_stops_when_the_allowance_is_used(world):
    s = step(world, "04", earlier=[g1_intent(world)], goals=[(G + "01", (9.0, 0.0, 0.0))])
    goal = next(x for x in s.slots()["slots"] if x["slot"] == 1)["position"]      # 1 o'clock, 33.6 ft away
    straight = s.stop_point(1, goal, [])                           # goblin 1 stands on the straight line
    assert straight["stopped_by"] == "BLOCKED" and not straight["would_be_accepted"]
    r = s.stop_point(1, goal, [[20, 7, 0]])                        # a route round it
    assert r["stopped_by"] == "ALLOWANCE" and r["travelled_ft"] == pytest.approx(30) and r["would_be_accepted"]
    assert r["remaining_to_goal_ft"] < straight["remaining_to_goal_ft"]


def test_padding_bend_is_rejected_as_not_direct_enough(world):
    s = step(world, "04", earlier=[g1_intent(world)], goals=[(G + "01", (9.0, 0.0, 0.0))])
    goal = next(x for x in s.slots()["slots"] if x["slot"] == 12)["position"]
    r = s.stop_point(12, goal, [[15, 7, 0]])                       # bends away from the goal to use up distance
    assert not r["would_be_accepted"] and r["validation"].startswith("NOT_DIRECT_ENOUGH")


def test_short_route_without_contact_is_rejected(world):
    s = step(world, "01")
    assert s.validate(3, [15, 0, 0], []).startswith("NOT_DIRECT_ENOUGH")


def test_destination_must_be_where_the_route_actually_stops(world):
    assert step(world, "01").validate(3, [4, 0, 0], []).startswith("DESTINATION_NOT_REACHED")   # inside the target


def scripted(*responses):
    queue, calls = list(responses), []
    def transport(body, key, timeout):
        calls.append(json.loads(body))
        return queue.pop(0)
    transport.calls = calls
    return transport


def call(name, args, cid="c1"):
    return {"output": [{"type": "function_call", "call_id": cid, "name": name, "arguments": json.dumps(args)}],
            "usage": {"input_tokens": 10, "output_tokens": 2}}


def final(number):
    return {"output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(
        {"chosen_result": number, "tactical_reason": "advance"})}]}], "usage": {"input_tokens": 10, "output_tokens": 5}}


STOP = lambda dest: call("stop_point", {"goal_slot": 3, "destination": dest, "waypoints": []})


def test_loop_runs_both_tools_and_returns_the_chosen_result(world):
    t = scripted(call("contact_slots", {}), STOP([9, 0, 0]), final(2))
    answer, log = ds.run_step(t, "k", "m", step(world, "01"), {"x": 1})
    assert [c["tool"] for c in log["tool_calls"]] == ["contact_slots", "stop_point"]
    assert answer["goal_slot"] == 3 and answer["destination"] == pytest.approx([9, 0, 0]) and answer["waypoints"] == []
    assert t.calls[2]["input"][-1]["type"] == "function_call_output" and "tools" in t.calls[0]


def test_model_cannot_supply_coordinates_only_choose_a_measured_result(world):
    s = step(world, "01")
    assert ds.run_step(scripted(final(1)), "k", "m", s, {})[0] is None
    ans, log = ds.run_step(scripted(call("contact_slots", {}), final(1)), "k", "m", s, {})   # result 1 is not a route
    assert ans is None and log["error"] == "NO_USABLE_RESULT_CHOSEN"


def test_one_revision_with_the_specific_reason_then_accepted(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}}
    t = scripted(STOP([15, 0, 0]), final(1), STOP([9, 0, 0]), final(1))
    results, earlier = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"])
    r = results[0]
    assert r["accepted"] and [a["validation"][:16] for a in r["attempts"]] == ["NOT_DIRECT_ENOUG", "OK"]
    assert "NOT_DIRECT_ENOUGH" in json.loads(t.calls[2]["input"][0]["content"])["validation_failure"]
    assert r["goal_slot"] == 3 and len(earlier) == 1


def test_second_failure_is_reported_not_fixed(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}}
    t = scripted(STOP([15, 0, 0]), final(1), STOP([16, 0, 0]), final(1))
    results, earlier = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"])
    assert not results[0]["accepted"] and earlier == ()


def test_later_combatant_cannot_take_an_earlier_combatants_spot(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"},
            G + "04": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "y"}}
    t = scripted(STOP([9, 0, 0]), final(1),                                  # goblin 1 takes the 3 o'clock spot
                 STOP([9, 0, 0]), final(1), STOP([9, 0, 0]), final(1))       # goblin 4 tries the same spot twice
    results, _ = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01", G + "04"])
    assert results[0]["accepted"] and not results[1]["accepted"]
    assert results[1]["attempts"][0]["validation"].startswith("GOAL_CONFLICT")
