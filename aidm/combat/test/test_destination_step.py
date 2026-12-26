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


def test_loop_runs_stop_point_and_returns_the_chosen_result(world):
    t = scripted(STOP([9, 0, 0]), final(1))
    answer, log = ds.run_step(t, "k", "m", step(world, "01"), {"x": 1})
    assert [c["tool"] for c in log["tool_calls"]] == ["stop_point"]
    assert [x["name"] for x in t.calls[0]["tools"]] == ["stop_point"]
    assert answer["goal_slot"] == 3 and answer["destination"] == pytest.approx([9, 0, 0]) and answer["waypoints"] == []
    assert t.calls[1]["input"][-1]["type"] == "function_call_output"


def test_model_cannot_supply_coordinates_only_choose_a_measured_result(world):
    s = step(world, "01")
    assert ds.run_step(scripted(final(1)), "k", "m", s, {})[0] is None
    ans, log = ds.run_step(scripted(call("stop_point", {"goal_slot": 3}),
                                    final(1)), "k", "m", s, {})                          # result 1 is an error, not a route
    assert ans is None and log["error"] == "NO_USABLE_RESULT_CHOSEN"


def test_one_revision_with_the_specific_reason_then_accepted(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}}
    t = scripted(STOP([15, 0, 0]), final(1), STOP([9, 0, 0]), final(1))
    results, earlier, _ = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"], parallel=False)
    r = results[0]
    assert r["accepted"] and [a["validation"][:16] for a in r["attempts"]] == ["NOT_DIRECT_ENOUG", "OK"]
    assert "NOT_DIRECT_ENOUGH" in json.loads(t.calls[2]["input"][0]["content"])["validation_failure"]
    assert r["goal_slot"] == 3 and len(earlier) == 1


def test_second_failure_is_reported_not_fixed(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}}
    t = scripted(STOP([15, 0, 0]), final(1), STOP([16, 0, 0]), final(1))
    results, earlier, _ = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"], parallel=False)
    assert not results[0]["accepted"] and earlier == ()


def test_later_combatant_cannot_take_an_earlier_combatants_spot(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"},
            G + "04": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "y"}}
    t = scripted(STOP([9, 0, 0]), final(1),                                  # goblin 1 takes the 3 o'clock spot
                 STOP([9, 0, 0]), final(1), STOP([9, 0, 0]), final(1))       # goblin 4 tries the same spot twice
    results, _, _ = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01", G + "04"], parallel=False)
    assert results[0]["accepted"] and not results[1]["accepted"]
    assert results[1]["attempts"][0]["validation"].startswith("GOAL_CONFLICT")


def test_waves_hold_at_most_one_per_target_and_as_many_as_possible():
    row = lambda t: {"target_id": t}
    order = ["a", "b", "c", "d", "e", "f"]
    two_each = {"a": row("x"), "b": row("y"), "c": row("z"), "d": row("x"), "e": row("y"), "f": row("z")}
    assert ds.plan_waves(order, two_each) == [["a", "b", "c"], ["d", "e", "f"]]
    all_one = {i: row("evro") for i in order}
    assert ds.plan_waves(order, all_one) == [[i] for i in order]
    mixed = {"a": row("x"), "b": row("x"), "c": row("y"), "d": row("z"), "e": row("x"), "f": row("y")}
    assert ds.plan_waves(order, mixed) == [["a", "c", "d"], ["b", "f"], ["e"]]
    assert ds.plan_waves(["a", "zz"], {"a": row("x")}) == [["a"]]
    assert ds.plan_waves([], {}) == []


def test_wave_members_plan_concurrently_then_settle_in_order(world):
    """G1/G2/G3 target different opponents: one wave, planned together, all accepted."""
    import threading
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}, G + "02": {"target_id": "evro", "weapon_ref": None, "tactical_reason": "x"}, G + "03": {"target_id": "sho-rembo", "weapon_ref": None, "tactical_reason": "x"}}
    lock, seen = threading.Lock(), []
    answers = {"alho": ([9, 0, 0]), "evro": ([3, 14, 0]), "sho-rembo": ([9, 28, 0])}
    state = {}
    def transport(body, key, timeout):
        b = json.loads(body)
        who = json.loads(b["input"][0]["content"])["context"]["target"]["actor_id"]
        with lock:
            n = state.get(who, 0); state[who] = n + 1; seen.append(who)
        if n == 0:
            return call("stop_point", {"goal_slot": 3, "destination": answers[who], "waypoints": []})
        return final(1)
    results, earlier, waves = ds.resolve_side(transport, "k", "m", engine, context, rows, list(rows))
    assert [r["accepted"] for r in results] == [True, True, True] and len(waves) == 1
    assert sorted(waves[0]["actors"]) == sorted(rows) and waves[0]["actors"][0] == G + "01"        # closest first
    assert len(earlier) == 3 and {r["wave"] for r in results} == {1}


def test_same_target_attackers_go_in_separate_waves_and_see_the_earlier_goal(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}, G + "04": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}}
    t = scripted(STOP([9, 0, 0]), final(1), STOP([9, 0, 0]), final(1), STOP([9, 0, 0]), final(1))
    results, _, waves = ds.resolve_side(t, "k", "m", engine, context, rows, list(rows), parallel=False)
    assert [w["actors"] for w in waves] == [[G + "01"], [G + "04"]]
    assert results[0]["accepted"] and results[1]["attempts"][0]["validation"].startswith("GOAL_CONFLICT")


def test_slots_are_in_the_starting_context_not_a_tool_call(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}}
    t = scripted(STOP([9, 0, 0]), final(1))
    ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"], parallel=False)
    first = json.loads(t.calls[0]["input"][0]["content"])["context"]
    assert len(first["contact_slots"]) == 12 and first["contact_slots"][2]["position"] == [9.0, 0.0, 0]
    assert "contact_slots" not in json.dumps(t.calls[0]["tools"])


def test_waves_put_the_closest_attacker_of_each_target_first():
    row = lambda t: {"target_id": t}
    rows = {"far-x": row("x"), "near-x": row("x"), "mid-y": row("y"), "far-y": row("y"), "near-y": row("y")}
    d = {"far-x": 40, "near-x": 10, "mid-y": 25, "far-y": 50, "near-y": 5}
    assert ds.plan_waves(list(rows), rows, d) == [["near-y", "near-x"], ["mid-y", "far-x"], ["far-y"]]


def test_defer_moves_to_next_wave_and_bumps_same_target_down_the_line():
    row = lambda t: {"target_id": t}
    rows = {"a": row("x"), "b": row("y"), "c": row("x"), "d": row("x"), "e": row("z")}
    d = {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5}
    waves = [["a", "b", "e"], ["c"], ["d"]]
    ds.defer(waves, 0, "a", rows, d)                # a (target x) joins wave 2, bumping c to wave 3, which bumps d to wave 4
    assert waves == [["a", "b", "e"], ["a"], ["c"], ["d"]] or waves[1:] == [["a"], ["c"], ["d"]]
    waves = [["b"], ["e"]]
    ds.defer(waves, 0, "b", rows, d)                # no clash: joins the next wave
    assert waves == [["b"], ["e", "b"]] or sorted(waves[1]) == ["b", "e"]
    waves = [["b"]]
    ds.defer(waves, 0, "b", rows, d)                # creates a new wave
    assert waves == [["b"], ["b"]]


def test_route_that_touches_a_wave_mate_is_deferred_not_corrected(world, monkeypatch):
    """G1 (alho) and G2 (evro) share a wave. G2's route is fine alone but not once G1 is fixed: it moves to wave 2."""
    engine, context, _ = world
    real = ds.Step.validate
    def validate(self, slot, destination, waypoints):
        if self.actor_id == G + "02" and self.earlier:           # conflicts only once a wave-mate is fixed
            return "PATH_ILLEGAL: touches b1-s25-goblin-01"
        return real(self, slot, destination, waypoints)
    monkeypatch.setattr(ds.Step, "validate", validate)
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"},
            G + "02": {"target_id": "evro", "weapon_ref": None, "tactical_reason": "y"}}
    def transport(body, key, timeout):
        b = json.loads(body)
        who = json.loads(b["input"][0]["content"])["context"]["combatant"]["actor_id"]
        if sum(1 for i in b["input"] if i.get("type") == "function_call_output") == 0:
            return call("stop_point", {"goal_slot": 3, "destination": [9, 0, 0] if who.endswith("1") else [3, 14, 0],
                                       "waypoints": []})
        return final(1)
    results, earlier, waves = ds.resolve_side(transport, "k", "m", engine, context, rows, list(rows), parallel=False)
    assert [w["actors"] for w in waves][0] == [G + "01", G + "02"] and waves[0]["deferred"] == [G + "02"]
    assert waves[1]["actors"] == [G + "02"]
    two = next(r for r in results if r["actor_id"] == G + "02")
    assert two["deferrals"][0]["from_wave"] == 1 and "touches" in two["deferrals"][0]["because"]


def test_blocked_route_is_reported_as_blocked_with_blocker_positions(world):
    s = step(world, "04", earlier=[g1_intent(world)], goals=[(G + "01", (9.0, 0.0, 0.0))])
    goal = next(x for x in s.slots()["slots"] if x["slot"] == 1)["position"]
    r = s.stop_point(1, goal, [])                                   # goblin 1 stands on the straight line
    assert r["stopped_by"] == "BLOCKED" and r["validation"].startswith("BLOCKED:") and "waypoint" in r["validation"]
    b = r["blockers"][0]
    assert b["actor_id"] == G + "01" and b["final_position_ft"] == [9.0, 0.0, 0.0] and b["starts_at_ft"] == [29, 0, 0]


def test_revision_feedback_names_the_blocker_not_a_generic_short_of_contact(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"},
            G + "04": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "y"}}
    slot1 = lambda: call("stop_point", {"goal_slot": 1, "destination": [6.5, 4.330127, 0], "waypoints": []})
    t = scripted(STOP([9, 0, 0]), final(1), slot1(), final(1), slot1(), final(1))
    results, _, _ = ds.resolve_side(t, "k", "m", engine, context, rows, list(rows), parallel=False)
    first = results[1]["attempts"][0]["validation"]
    assert first.startswith("BLOCKED:") and G + "01" in first and "waypoint" in first
    assert "BLOCKED" in json.dumps(t.calls[4]["input"][0]["content"])          # the revision is told why


def test_provider_error_and_incomplete_response_are_reported_not_raised(world):
    s = step(world, "01")
    def boom(body, key, timeout):
        raise RuntimeError("model does not accept this parameter")
    ans, log = ds.run_step(boom, "k", "m", s, {})
    assert ans is None and log["error"].startswith("PROVIDER_ERROR: RuntimeError") and "parameter" in log["error"]
    ans, log = ds.run_step(lambda b, k, t: {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                                           "output": []}, "k", "m", s, {})
    assert ans is None and log["error"].startswith("INCOMPLETE_RESPONSE: incomplete") and "max_output_tokens" in log["error"]
    ans, log = ds.run_step(lambda b, k, t: {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                                           "output": [], "usage": {"input_tokens": 7, "output_tokens": 1500}}, "k", "m", s, {})
    assert log["output_tokens"] == 1500 and log["input_tokens"] == 7     # spent tokens are counted even when truncated


def test_extra_body_reaches_the_request_only_when_set(world, monkeypatch):
    s = step(world, "01")
    t = scripted(final(1))
    ds.run_step(t, "k", "m", s, {})
    assert "reasoning" not in t.calls[0]
    monkeypatch.setitem(ds.EXTRA_BODY, "reasoning", {"effort": "low"})
    t = scripted(final(1))
    ds.run_step(t, "k", "m", s, {})
    assert t.calls[0]["reasoning"] == {"effort": "low"}


def test_escalation_is_off_by_default_and_raises_effort_after_blocked_and_on_revision(world, monkeypatch):
    s = step(world, "04", earlier=(g1_intent(world),))     # goblin 01 blocks the straight line to slot 1
    straight = lambda: call("stop_point", {"goal_slot": 1, "destination": [6.5, 4.330127, 0], "waypoints": []})
    t = scripted(straight(), final(1))
    ans, log = ds.run_step(t, "k", "m", s, {})
    assert log["tool_calls"][0]["result"]["stopped_by"] == "BLOCKED"
    assert log["efforts"] == [None, None] and all("reasoning" not in c for c in t.calls)
    monkeypatch.setitem(ds.ESCALATION, "after_blocked", "high")
    t = scripted(straight(), final(1))
    ans, log = ds.run_step(t, "k", "m", s, {})
    assert log["efforts"] == [None, "high"] and "reasoning" not in t.calls[0]   # only after the BLOCKED result
    monkeypatch.setitem(ds.ESCALATION, "revision", "medium")
    t = scripted(final(1))
    ds.run_step(t, "k", "m", s, {}, failure="BLOCKED: x")
    assert t.calls[0]["reasoning"] == {"effort": "medium"}
    t = scripted(final(1))
    ds.run_step(t, "k", "m", s, {})                        # a first attempt is not escalated
    assert "reasoning" not in t.calls[0]


def test_max_output_tokens_is_a_module_setting(world, monkeypatch):
    s = step(world, "01")
    t = scripted(final(1))
    ds.run_step(t, "k", "m", s, {})
    assert t.calls[0]["max_output_tokens"] == 1500
    monkeypatch.setattr(ds, "MAX_OUTPUT_TOKENS", 4000)
    t = scripted(final(1))
    ds.run_step(t, "k", "m", s, {})
    assert t.calls[0]["max_output_tokens"] == 4000


def test_blocked_result_shows_the_blockers_whole_track(world):
    g1 = g1_intent(world)
    s = step(world, "04", earlier=(g1,))
    out = s.stop_point(1, [6.5, 4.330127, 0], [])
    assert out["stopped_by"] == "BLOCKED" and out["blocker_ids"] == [G + "01"]
    b = out["blockers"][0]
    assert b["actor_id"] == G + "01" and b["track_ft"][0] == b["starts_at_ft"] and b["track_ft"][-1] == [9.0, 0.0, 0.0]
    assert "best_possible_remaining_ft" not in out and "lost_to_obstruction_ft" not in out   # no number to chase to zero

def test_several_calls_in_one_turn_are_all_answered_and_bounded_by_the_cap(world, monkeypatch):
    s = step(world, "01")
    both = {"output": [*call("stop_point", {"goal_slot": 3, "destination": [9, 0, 0], "waypoints": []}, "a")["output"],
                       *call("stop_point", {"goal_slot": 3, "destination": [9, 0, 0], "waypoints": []}, "b")["output"],
                       *call("stop_point", {"goal_slot": 3, "destination": [9, 0, 0], "waypoints": []}, "c")["output"]],
            "usage": {"input_tokens": 10, "output_tokens": 2}}
    monkeypatch.setattr(ds, "MAX_TOOL_CALLS", 2)
    t = scripted(both, final(1))
    ans, log = ds.run_step(t, "k", "m", s, {})
    outs = [i for i in t.calls[1]["input"] if i.get("type") == "function_call_output"]
    assert [o["call_id"] for o in outs] == ["a", "b", "c"]                       # every call is answered
    assert len(log["tool_calls"]) == 3 and "error" in log["tool_calls"][2]["result"]
    assert log["tool_calls"][2]["result"]["error"].startswith("TOOL_CALL_LIMIT")
    assert ans is not None and ans["chosen_result"] == 1


# ---- DES-035.8.1: the movement step is visible in the owner's HTML trace, and nothing else changes ----------

def _wave_rows(world):
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"},
            G + "02": {"target_id": "evro", "weapon_ref": None, "tactical_reason": "x"},
            G + "03": {"target_id": "sho-rembo", "weapon_ref": None, "tactical_reason": "x"}}
    return engine, context, rows


def _concurrent_transport():
    """Same three-combatant wave as above: each plans a stop_point, then chooses it; thread-safe."""
    import threading
    answers = {"alho": [9, 0, 0], "evro": [3, 14, 0], "sho-rembo": [9, 28, 0]}
    lock, state = threading.Lock(), {}

    def transport(body, key, timeout):
        b = json.loads(body)
        who = json.loads(b["input"][0]["content"])["context"]["target"]["actor_id"]
        with lock:
            n = state.get(who, 0)
            state[who] = n + 1
        if n == 0:
            return {**call("stop_point", {"goal_slot": 3, "destination": answers[who], "waypoints": []}),
                    "usage": {"input_tokens": 100, "output_tokens": 20,
                              "input_tokens_details": {"cached_tokens": 64}, "output_tokens_details": {"reasoning_tokens": 12}}}
        return final(1)
    return transport


def _outcome(results):
    return [(r["actor_id"], r["accepted"], r["goal_slot"], r["destination"], r["waypoints"], r["wave"]) for r in results]


def test_every_step_round_trip_is_a_model_row_under_its_wave_and_changes_no_outcome(world, tmp_path, monkeypatch):
    from aidm.turn_trace import TraceArchive, trace_turn, traced
    engine, context, rows = _wave_rows(world)
    plain, plain_earlier, _ = ds.resolve_side(_concurrent_transport(), "k", "m", engine, context, rows, list(rows))

    @traced("what")
    def leaf(what):             # stands in for the many small traced geometry calls a step makes
        return what
    real_slots, real_stop = ds.Step.slots, ds.Step.stop_point
    monkeypatch.setattr(ds.Step, "slots", lambda self, *a, **k: (leaf("slots"), real_slots(self, *a, **k))[1])
    monkeypatch.setattr(ds.Step, "stop_point", lambda self, *a, **k: (leaf("stop"), real_stop(self, *a, **k))[1])
    archive = TraceArchive(tmp_path / "t")
    with trace_turn("step-trace", True, archive=archive) as trace:
        results, earlier, waves = ds.resolve_side(_concurrent_transport(), "k", "m", engine, context, rows, list(rows))
    leaves = [(s["thread"], json.loads(dict(s["sections"])["Input"])["what"]) for s in trace.steps if "leaf" in s["label"]]
    assert leaves and {w for t, w in leaves} == {"slots"} and {t for t, _ in leaves} == {"MainThread"}
    # ^ settlement's own calls stay itemized as before; a member's planning and its stop_point calls are summarized.
    assert _outcome(results) == _outcome(plain) and earlier == plain_earlier and len(waves) == 1
    assert [r["accepted"] for r in results] == [True, True, True]

    wave = [s for s in trace.steps if s["label"].startswith("resolve_side · wave")]
    llm = [s for s in trace.steps if s["label"].startswith("LLM CB-02S")]
    assert len(wave) == 1 and len(llm) == 6                                    # 3 combatants x (tool call + choice)
    assert {s["parent"] for s in llm} == {wave[0]["id"]} and all(s["depth"] == wave[0]["depth"] + 1 for s in llm)
    assert all(s["thread"].startswith("combat-step") for s in llm)             # pool threads are named and traced
    # The geometry behind each member's plan is summarized in the wave row, not itemized: only model rows run there.
    assert [s["label"] for s in trace.steps if s["thread"].startswith("combat-step")
            and not s["label"].startswith("LLM ")] == []
    # The first round trip of a step records the whole request; a later one only what it added to that conversation.
    metas = [json.loads(dict(s["sections"])["Call metadata"]) for s in llm]
    first_row = next(s for s, m in zip(llm, metas) if m["step_round"] == 1)
    later_row = next(s for s, m in zip(llm, metas) if m["step_round"] == 2)
    req1 = json.loads(dict(first_row["sections"])["llm.debug.request"])
    assert req1["rendered_instructions"].startswith("You plan ONE hostile combatant")
    assert [i["role"] for i in json.loads(req1["input_text"])] == ["user"]
    req2 = json.loads(dict(later_row["sections"])["llm.debug.request"])
    assert req2["rendered_instructions"].startswith("[as in this step's first round trip]")
    assert [i["type"] for i in json.loads(req2["input_text"])] == ["function_call", "function_call_output"]
    assert json.loads(req2["request_body"])["input"] == json.loads(req2["input_text"]) and "its first 1 items" in req2["projection"]
    assert sorted(m["items_already_recorded"] for m in metas) == [0, 0, 0, 1, 1, 1]
    one = llm[0]
    names = [label for label, _ in one["sections"]]
    assert names[0] == "Call metadata" and {"llm.debug.request", "llm.debug.response", "llm.debug.extracted",
                                           "Provider receipt"} <= set(names)
    assert isinstance(one["elapsed_ms"], float) and one["elapsed_ms"] >= 0
    meta = json.loads(dict(one["sections"])["Call metadata"])
    assert meta["task"] == "CB-02S" and meta["task_operation"] == "MOVEMENT_STEP" and meta["attempt"] == 1
    receipts = [json.loads(dict(s["sections"])["Provider receipt"]) for s in llm]
    first = [r for r in receipts if r["tool_call_count"] == 1]
    assert len(first) == 3 and all((r["input_tokens"], r["output_tokens"], r["provider_cached_tokens"],
                                    r["provider_reasoning_tokens"]) == (100, 20, 64, 12) for r in first)
    row = json.loads(dict(wave[0]["sections"])["Output"])
    assert row["concurrent_plan_s"] >= 0 and row["deferred"] == [] and len(row["settled"]) == 3
    assert all(x["accepted"] and x["attempts"][0]["round_trips"] == 2 and x["attempts"][0]["stop_point_calls"] == 1
               and x["attempts"][0]["input_tokens"] == 110 for x in row["settled"])
    totals = ds.stage_totals(results, waves)
    assert (totals["actors"], totals["waves"], totals["round_trips"], totals["input_tokens"], totals["output_tokens"],
            totals["unresolved"]) == (3, 1, 6, 330, 75, 0)
    assert totals["provider_s"] >= 0 and totals["geometry_tool_s"] > 0 and totals["wall_s"] == pytest.approx(waves[0]["wall_s"], abs=1e-3)
    assert ds.stage_totals(None, None)["actors"] == 0 and ds.stage_totals([{"accepted": False}], [{}])["unresolved"] == 1
    summary = trace.summary(1)
    assert summary["llm_calls"] == 6 and summary["llm_error_calls"] == 0 and summary["llm_retries"] == 0
    # The owner's timing tool reads these rows back: tokens, provider time and the combatant behind each call.
    from aidm.trace_performance import model_calls, read_rows
    calls = model_calls(read_rows((archive.default.path / "comment-000001.html").read_text(encoding="utf-8")))
    assert [c["task"] for c in calls] == ["CB-02S"] * 6 and {c["actor_id"] for c in calls} == set(rows)
    assert sorted(c["output_tokens"] for c in calls) == [5, 5, 5, 20, 20, 20]
    assert sum(c["reasoning_tokens"] or 0 for c in calls) == 36 and all(c["thread"].startswith("combat-step") for c in calls)


def test_a_revision_is_attempt_two_and_a_failed_call_is_an_error_row(world, tmp_path):
    from aidm.turn_trace import TraceArchive, trace_turn
    engine, context, _ = world
    rows = {G + "01": {"target_id": "alho", "weapon_ref": None, "tactical_reason": "x"}}
    t = scripted(STOP([15, 0, 0]), final(1), STOP([9, 0, 0]), final(1))
    with trace_turn("revision", True, archive=TraceArchive(tmp_path / "t")) as trace:
        results, _, _ = ds.resolve_side(t, "k", "m", engine, context, rows, [G + "01"], parallel=False)
    assert results[0]["accepted"] and len(results[0]["attempts"]) == 2
    attempts = [json.loads(dict(s["sections"])["Call metadata"])["attempt"]
                for s in trace.steps if s["label"].startswith("LLM CB-02S")]
    assert attempts == [1, 1, 2, 2]
    assert trace.summary(1)["llm_retries"] == 2                                # the revision's two round trips

    def boom(body, key, timeout):
        raise RuntimeError("model does not accept this parameter")
    with trace_turn("failure", True, archive=TraceArchive(tmp_path / "u")) as bad:
        results, _, _ = ds.resolve_side(boom, "k", "m", engine, context, rows, [G + "01"], parallel=False)
    assert not results[0]["accepted"] and results[0]["attempts"][0]["error"].startswith("PROVIDER_ERROR: RuntimeError")
    assert bad.summary(1)["llm_error_calls"] == 2                              # first attempt and its one revision
    receipt = json.loads(dict(next(s for s in bad.steps if s["label"].startswith("LLM CB-02S"))["sections"])["Provider receipt"])
    assert receipt["exception_type"] == "RuntimeError" and receipt["provider_elapsed_ms"] >= 0


def test_an_incomplete_response_is_an_error_row_that_keeps_its_spent_tokens(world, tmp_path):
    from aidm.turn_trace import TraceArchive, trace_turn
    s = step(world, "01")
    with trace_turn("incomplete", True, archive=TraceArchive(tmp_path / "t")) as trace:
        ans, log = ds.run_step(lambda b, k, t: {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                                                "output": [], "usage": {"input_tokens": 7, "output_tokens": 1500,
                                                "output_tokens_details": {"reasoning_tokens": 1500}}}, "k", "m", s, {})
    assert ans is None and log["error"].startswith("INCOMPLETE_RESPONSE")
    row = next(x for x in trace.steps if x["label"].startswith("LLM CB-02S"))
    sections = dict(row["sections"])
    assert "llm.debug.parse_failure" in sections and "INCOMPLETE_RESPONSE" in sections["llm.debug.parse_failure"]
    receipt = json.loads(sections["Provider receipt"])
    assert (receipt["provider_status"], receipt["output_tokens"], receipt["provider_reasoning_tokens"]) == ("incomplete", 1500, 1500)
    assert trace.summary(1)["llm_error_calls"] == 1


def test_opaque_reasoning_carried_between_round_trips_is_recorded_by_length_only(world, tmp_path):
    from aidm.turn_trace import TraceArchive, trace_turn
    s = step(world, "01")
    secret_looking = "gAAAAAB" + "sk-abcdefghijklmnopqrstuvwxyz0123456789" * 6        # would hide a whole payload if recorded
    first = call("stop_point", {"goal_slot": 3, "destination": [9, 0, 0], "waypoints": []})
    first["output"].insert(0, {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": secret_looking})
    t = scripted(first, final(1))
    with trace_turn("opaque", True, archive=TraceArchive(tmp_path / "t")) as trace:
        ans, _ = ds.run_step(t, "k", "m", s, {})
    assert ans["goal_slot"] == 3
    assert t.calls[1]["input"][1]["encrypted_content"] == secret_looking          # the model still gets exactly what it sent
    page = "\n".join(text for row in trace.steps for _, text in row["sections"])
    assert secret_looking not in page and f"[{len(secret_looking)} characters, opaque, not recorded]" in page
    assert "credential pattern omitted" not in page


def test_nothing_is_recorded_and_nothing_differs_when_no_trace_is_armed(world):
    from aidm.turn_trace import current
    engine, context, rows = _wave_rows(world)
    assert current() is None
    results, earlier, waves = ds.resolve_side(_concurrent_transport(), "k", "m", engine, context, rows, list(rows))
    assert [r["accepted"] for r in results] == [True, True, True] and len(earlier) == 3 and len(waves) == 1
    assert all(a["tool_s"] >= 0 and len(a["efforts"]) == 2 for r in results for a in r["attempts"])


def test_a_broken_trace_never_changes_a_step(world, tmp_path, monkeypatch):
    from aidm.turn_trace import TraceArchive, TurnTrace, trace_turn
    def broken(self, *a, **k):
        raise RuntimeError("the diagnostic page failed")
    monkeypatch.setattr(TurnTrace, "provider", broken)
    with trace_turn("broken", True, archive=TraceArchive(tmp_path / "t")):
        ans, log = ds.run_step(scripted(STOP([9, 0, 0]), final(1)), "k", "m", step(world, "01"), {"x": 1})
        assert ans["goal_slot"] == 3 and len(log["tool_calls"]) == 1 and log["efforts"] == [None, None]

        def boom(body, key, timeout):
            raise RuntimeError("model does not accept this parameter")
        ans, log = ds.run_step(boom, "k", "m", step(world, "01"), {})
        assert ans is None and log["error"].startswith("PROVIDER_ERROR: RuntimeError")
        ans, log = ds.run_step(lambda b, k, t: {"status": "incomplete", "output": []}, "k", "m", step(world, "01"), {})
        assert ans is None and log["error"].startswith("INCOMPLETE_RESPONSE")
