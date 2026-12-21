"""CB-02 per-combatant movement step (DES-018.7.2, owner-directed experiment).

Owner design, in three stages:
  1. the team plan chooses each combatant's target;
  2. each combatant, one at a time, chooses a non-conflicting melee spot ("goal") on its target's
     contact ring, wherever that is on the map;
  3. the combatant moves toward that spot, avoiding collisions, and stops when its allowance is used.

The model chooses (goal slot and route); Python measures and validates. Two read-only tools:
`contact_slots` lists the contact positions around the target as clock positions with free/reachable
facts; `stop_point` reports exactly where a proposed route stops. Python never picks a goal, a
destination or a route. Earlier combatants' goals and final positions are fixed and conflict later ones.

Experimental: not yet wired into the combat session or the prompt registry.
"""
from __future__ import annotations

import json
from math import cos, dist, radians, sin
from time import perf_counter

from aidm.geometry import SpatialError
from aidm.movement import MoveIntent

TOLERANCE_FT = 1e-6
FULL_ALLOWANCE_SLACK_FT = 0.05
PROGRESS_SLACK_FT = 0.05
MAX_TOOL_CALLS = 8
MAX_OUTPUT_TOKENS = 1500   # per model request; reasoning tokens count against it
EXTRA_BODY: dict = {}   # test-harness only: extra request fields (e.g. reasoning effort) for model comparisons
# Test-harness only, empty in production: raise reasoning effort when a step is going badly.
#   "after_blocked": effort for every round after a stop_point result was BLOCKED (sticky within the step)
#   "revision":      effort for every round of the revision attempt (the one carrying validation_failure)
ESCALATION: dict = {}

STEP_INSTRUCTIONS = (
    "You plan ONE hostile combatant's movement for this round. The team plan already chose its target. "
    "Do two things in order. (1) Choose a GOAL from contact_slots in the context: a free melee spot on the target's "
    "contact ring, wherever it is, even if it cannot be reached this round (12 is the target's north, 3 its east; each "
    "spot lists free/conflict, straight_distance_ft and reachable_this_round). Spots held by earlier combatants' goals "
    "or final positions are not free; pick the nearest free spot that suits your approach. "
    "(2) Plan the ROUTE toward that goal with stop_point(goal_slot, destination, waypoints). It reports exactly where "
    "the route stops (full allowance, a blocker, or the destination), the remaining distance to the goal and whether "
    "melee contact is achieved. Aim the route at the goal. Move directly toward it, avoiding obstacles and creatures, "
    "and use the whole allowance unless melee contact is reached sooner. A route with needless bends is rejected: add a "
    "waypoint only to get around something, never to use up distance. If the straight line is blocked (stopped_by BLOCKED), "
    "changing the goal spot rarely helps: route around the blocker with a waypoint beside it (the result lists each blocker with "
    "its whole track_ft and footprint_ft, and lost_to_obstruction_ft says how much the obstruction costs you). When blocked, "
    "test several different routes in the SAME turn by calling stop_point several times at once (for example one passing each side "
    "of the blocker) instead of one route per turn. Never calculate distances yourself. "
    "Each stop_point result has a result_number, would_be_accepted and its validation. Your final answer is the "
    "result_number of the stop_point result you choose and a short tactical_reason; you cannot supply coordinates. "
    "You may call stop_point at most 8 times in total. "
    "If a validation_failure is shown, correct that specific problem."
)

TOOLS = [
    {"type": "function", "name": "stop_point", "strict": True,
     "description": ("Read-only measurement. For a route toward goal_slot (1-12), given the destination and optional "
                     "waypoints (absolute feet, same z), returns the exact point where you would stop, what stopped you, "
                     "the remaining distance to the goal, whether melee contact is achieved and whether the route "
                     "would be accepted."),
     "parameters": {"type": "object", "additionalProperties": False, "required": ["goal_slot", "destination", "waypoints"],
        "properties": {
            "goal_slot": {"type": "integer"},
            "destination": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "waypoints": {"type": "array", "maxItems": 8,
                          "items": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}}}}},
]

RESULT_SCHEMA = {"type": "object", "additionalProperties": False,
    "required": ["chosen_result", "tactical_reason"],
    "properties": {"chosen_result": {"type": "integer", "description": "result_number of the stop_point result you choose"},
                   "tactical_reason": {"type": "string"}}}


def _rect_circle_overlap(centre, radius, obj):
    fp = obj.get("footprint")
    if not fp:
        return False
    hx, hy = fp["width_ft"] / 2, fp["depth_ft"] / 2
    px, py, _ = obj["position_ft"]
    nx = min(max(centre[0], px - hx), px + hx)
    ny = min(max(centre[1], py - hy), py + hy)
    return dist((centre[0], centre[1]), (nx, ny)) < radius - TOLERANCE_FT


def blocked_reason(feet, allowance, blockers):
    return (f"BLOCKED: the route is stopped after {feet:.2f} of {allowance} ft by {', '.join(blockers)} and melee contact "
            f"is not achieved; a different goal spot on the same line is blocked the same way, so add a waypoint that goes "
            f"around the blocker (see blockers in the stop_point result) and use the whole allowance")


class Step:
    """Geometry for one combatant, given earlier combatants' fixed goals and intents."""

    def __init__(self, engine, context, actor_id, target_id, earlier, earlier_goals=()):
        self.engine, self.context = engine, context
        self.actor_id, self.target_id = actor_id, target_id
        self.earlier, self.earlier_goals = tuple(earlier), tuple(earlier_goals)
        self.graph = engine.spatial_provider
        self.grants = engine.current_movement_grants()
        grant = next((g for g in self.grants if g.actor_id == actor_id), None)
        self.allowance = None if grant is None else grant.feet
        ct = context["collective_tactics"]
        self.rows = {a["actor_id"]: a for a in ct["actors"]}
        self.objects = ct["objects"]
        self.bounds = context["environment"]["bounds_ft"]
        self.start = tuple(self.rows[actor_id]["position_ft"])
        self.target_pos = tuple(self.rows[target_id]["position_ft"])
        self._reference = {}

    # ---- slots -------------------------------------------------------------------------------
    def _radius(self, ident):
        d1, d2 = self.rows[ident]["footprint_ft"]
        return d1 / 2 if d1 == d2 else None

    def slots(self):
        me, tg = self._radius(self.actor_id), self._radius(self.target_id)
        if me is None or tg is None:
            return {"error": "NONCIRCULAR_FOOTPRINT: contact spots are only defined for circular footprints"}
        ring, out = me + tg, []
        fixed = [(m.actor_id, tuple(m.destination)) for m in self.earlier] + list(self.earlier_goals)
        lo, hi = self.bounds
        for k in range(1, 13):
            b = radians(k * 30)
            pos = (self.target_pos[0] + ring * sin(b), self.target_pos[1] + ring * cos(b), self.start[2])
            conflict = None
            if not (lo[0] + me <= pos[0] <= hi[0] - me and lo[1] + me <= pos[1] <= hi[1] - me):
                conflict = "OUT_OF_BOUNDS"
            for ident, row in self.rows.items():
                if conflict or ident in (self.actor_id, self.target_id):
                    continue
                if row["relationship"] == "OPPONENT" and dist(pos[:2], row["position_ft"][:2]) < me + (self._radius(ident) or 0) - TOLERANCE_FT:
                    conflict = f"OVERLAPS {ident}"
            for ident, where in fixed:
                if not conflict and dist(pos[:2], where[:2]) < me + (self._radius(ident) or 0) - TOLERANCE_FT:
                    conflict = f"OVERLAPS {ident}'s goal or final position"
            for obj in self.objects:
                if not conflict and obj.get("solid") and _rect_circle_overlap(pos, me, obj):
                    conflict = f"OVERLAPS {obj['object_id']}"
            straight = dist(self.start[:2], pos[:2])
            out.append({"slot": k, "o_clock": k, "position": [round(pos[0], 6), round(pos[1], 6), pos[2]],
                        "free": conflict is None, "conflict": conflict,
                        "straight_distance_ft": round(straight, 3),
                        "reachable_this_round": self.allowance is not None and straight <= self.allowance + 1e-9})
        return {"target_id": self.target_id, "slots": out}

    def goal(self, slot):
        found = self.slots()
        if "error" in found:
            return None, found["error"]
        row = next((s for s in found["slots"] if s["slot"] == slot), None)
        if row is None:
            return None, f"NO_SUCH_SLOT: {slot}"
        if not row["free"]:
            return None, f"GOAL_CONFLICT: slot {slot} {row['conflict']}"
        return tuple(row["position"]), None

    # ---- measurement -------------------------------------------------------------------------
    def _intent(self, destination, waypoints):
        return MoveIntent(self.actor_id, tuple(destination), "NORMAL", approach_target=self.target_id,
                          waypoints=tuple(tuple(w) for w in waypoints), coordinated=True)

    def _points(self, destination, waypoints):
        z = self.start[2]
        return [self.start, *[(w[0], w[1], z) for w in waypoints], (destination[0], destination[1], z)]

    def _preview(self, destination, waypoints):
        receipts, facts = self.graph.preview_batch((*self.earlier, self._intent(destination, waypoints)), self.grants,
            expected_version=self.context["graph_version"], round_index=self.engine.round_index)
        return receipts[-1], facts.get((self.actor_id, self.target_id))

    def _measure(self, destination, waypoints):
        """Where would this route stop? Pure measurement; nothing is committed."""
        pts = self._points(destination, waypoints)
        total = sum(dist(a, b) for a, b in zip(pts, pts[1:]))
        stopped_by, clipped = "DESTINATION_REACHED", pts
        if self.allowance is not None and total > self.allowance - 1e-9:
            budget, clipped = self.allowance - 1e-9, [pts[0]]
            for a, b in zip(pts, pts[1:]):
                seg = dist(a, b)
                if budget >= seg:
                    clipped.append(b)
                    budget -= seg
                else:
                    f = budget / seg if seg else 0.0
                    clipped.append(tuple(p + (q - p) * f for p, q in zip(a, b)))
                    break
            stopped_by = "ALLOWANCE" if total > self.allowance + 1e-9 else "DESTINATION_REACHED"
        end, bends = clipped[-1], list(clipped[1:-1])
        if dist(self.start, end) < 1e-9:
            return {"stop": self.start, "feet": 0.0, "stopped_by": "NO_MOVEMENT", "blockers": [], "contact": False, "bends": []}
        receipt, fact = self._preview(end, bends)          # may raise SpatialError
        proposed = sum(dist(a, b) for a, b in zip(clipped, clipped[1:]))
        if receipt.actual_feet < proposed - 1e-6:
            stopped_by, bends = "BLOCKED", self._bends_before(clipped, receipt.actual_feet)
        return {"stop": tuple(receipt.destination), "feet": float(receipt.actual_feet), "stopped_by": stopped_by,
                "blockers": list(receipt.contact_ids), "bends": bends,
                "contact": bool(fact and fact.melee_eligible and fact.has_line_of_sight)}

    @staticmethod
    def _bends_before(points, feet):
        bends, walked = [], 0.0
        for a, b in zip(points, points[1:]):
            walked += dist(a, b)
            if walked < feet - 1e-6 and b is not points[-1]:
                bends.append(b)
        return bends

    def _direct_remaining(self, slot, goal):
        """Reference: how close the plain straight route toward the goal would get."""
        if slot not in self._reference:
            try:
                m = self._measure(goal, [])
                self._reference[slot] = dist(m["stop"][:2], goal[:2])
            except SpatialError:
                self._reference[slot] = dist(self.start[:2], goal[:2])
        return self._reference[slot]

    # ---- validation and the tools --------------------------------------------------------------
    def validate(self, slot, destination, waypoints):
        """(reason|None). The route must stop exactly at `destination`; goal free; direct; complete."""
        goal, problem = self.goal(slot)
        if problem:
            return problem
        pts = self._points(destination, waypoints)
        try:
            m = self._measure(destination, waypoints)
        except SpatialError as exc:
            return f"PATH_ILLEGAL: {exc}"
        if dist(m["stop"], pts[-1]) > TOLERANCE_FT:
            return (f"DESTINATION_NOT_REACHED: the route stops at {[round(x, 4) for x in m['stop']]} "
                    f"({m['stopped_by']}, blockers {m['blockers']}), not at the proposed destination")
        remaining = dist(m["stop"][:2], goal[:2])
        reference = self._direct_remaining(slot, goal)
        if remaining > reference + PROGRESS_SLACK_FT:
            return (f"NOT_DIRECT_ENOUGH: it ends {remaining:.2f} ft from the goal, but the straight route toward the goal "
                    f"gets to {reference:.2f} ft; go at least that far (bends only to get around something)")
        if not m["contact"] and self.allowance is not None and m["feet"] < self.allowance - FULL_ALLOWANCE_SLACK_FT:
            return (f"SHORT_OF_CONTACT: melee contact is not achieved and the route uses {m['feet']:.2f} of "
                    f"{self.allowance} ft; reach contact or use the whole allowance")
        return None

    def stop_point(self, goal_slot, destination, waypoints):
        goal, problem = self.goal(goal_slot)
        try:
            m = self._measure(destination, waypoints)
        except SpatialError as exc:
            return {"error": str(exc)}
        stop = [float(x) for x in m["stop"]]
        reason = self.validate(goal_slot, stop, [list(b) for b in m["bends"]]) if problem is None else problem
        if reason and reason.startswith("SHORT_OF_CONTACT") and m["stopped_by"] == "BLOCKED" and m["blockers"]:
            reason = blocked_reason(m["feet"], self.allowance, m["blockers"])
        out = {"goal_slot": goal_slot, "stop_point": stop, "travelled_ft": m["feet"], "allowance_ft": self.allowance,
               "stopped_by": m["stopped_by"], "blocker_ids": m["blockers"],
               "melee_contact_with_target": m["contact"],
               "answer_if_chosen": {"goal_slot": goal_slot, "destination": stop,
                                    "waypoints": [[float(v) for v in b] for b in m["bends"]]},
               "blocked_by_ids": list(m["blockers"]) if m["stopped_by"] == "BLOCKED" else [],
               "would_be_accepted": reason is None, "validation": reason or "OK"}
        if m["blockers"]:
            fixed = {i.actor_id: list(i.destination) for i in self.earlier}
            tracks = {i.actor_id: [list(self.rows[i.actor_id]["position_ft"]), *[list(w) for w in i.waypoints],
                                   list(i.destination)] for i in self.earlier if i.actor_id in self.rows}
            out["blockers"] = [{"actor_id": b, "starts_at_ft": self.rows[b]["position_ft"] if b in self.rows else None,
                                "final_position_ft": fixed.get(b),
                                "track_ft": tracks.get(b),     # its whole fixed route (start, waypoints, end); absent if it does not move
                                "footprint_ft": self.rows[b]["footprint_ft"] if b in self.rows else None}
                               for b in m["blockers"]]
        if goal is not None:
            out["remaining_to_goal_ft"] = dist(m["stop"][:2], goal[:2])
            out["straight_route_remaining_ft"] = self._direct_remaining(goal_slot, goal)
            if self.allowance is not None:
                # Nothing in the way: the best any route could do. The gap is what obstruction costs.
                floor = max(0.0, dist(self.start[:2], goal[:2]) - self.allowance)
                out["best_possible_remaining_ft"] = floor
                out["lost_to_obstruction_ft"] = max(0.0, out["remaining_to_goal_ft"] - floor)
        return out


def step_context(engine, context, actor_id, intent_row, earlier, slots=None):
    ct = context["collective_tactics"]
    actors = {a["actor_id"]: a for a in ct["actors"]}
    return {
        "round": engine.round_index, "frame": ct["frame"], "bounds_ft": context["environment"]["bounds_ft"],
        "combatant": actors[actor_id], "target": actors[intent_row["target_id"]],
        "team_intent": {k: intent_row[k] for k in ("target_id", "weapon_ref", "tactical_reason")},
        "earlier_combatants_final_positions": [{"actor_id": m.actor_id, "destination": list(m.destination)}
                                               for m in earlier],
        "other_creatures_current_positions": [a for k, a in actors.items()
                                              if k not in {m.actor_id for m in earlier} | {actor_id, intent_row["target_id"]}],
        "objects": ct["objects"],
        **({"contact_slots": slots["slots"]} if slots is not None else {}),
    }


def _text(response):
    return "\n".join(c.get("text", "") for i in response.get("output", ()) if i.get("type") == "message"
                     for c in i.get("content", ()) if c.get("type") == "output_text").strip()


def run_step(transport, key, model, step, ctx, failure=None, timeout=30):
    """One combatant: bounded tool loop then a structured choice. Returns (answer|None, log)."""
    user = {"context": ctx}
    if failure:
        user["validation_failure"] = failure
    items = [{"role": "user", "content": json.dumps(user, separators=(",", ":"))}]
    log = {"requests": [], "tool_calls": [], "input_tokens": 0, "output_tokens": 0, "latency_s": 0.0,
           "efforts": []}
    for round_no in range(MAX_TOOL_CALLS + 2):
        body = {"model": model, "instructions": STEP_INSTRUCTIONS, "input": items, "store": False,
                "max_output_tokens": MAX_OUTPUT_TOKENS,
                "text": {"format": {"type": "json_schema", "name": "movement_step", "strict": True,
                                    "schema": RESULT_SCHEMA}}}
        if len(log["tool_calls"]) < MAX_TOOL_CALLS:
            body["tools"] = TOOLS
        body.update(EXTRA_BODY)
        effort = None
        if failure and ESCALATION.get("revision"):
            effort = ESCALATION["revision"]
        if ESCALATION.get("after_blocked") and any(c["result"].get("stopped_by") == "BLOCKED" for c in log["tool_calls"]):
            effort = ESCALATION["after_blocked"]
        if effort:
            body["reasoning"] = {"effort": effort}
        log["efforts"].append((body.get("reasoning") or {}).get("effort"))
        started = perf_counter()
        try:
            response = transport(json.dumps(body, separators=(",", ":")).encode(), key, timeout)
        except Exception as exc:   # report the provider's own reason; no retry here
            log["latency_s"] += perf_counter() - started
            detail = ""
            if hasattr(exc, "read"):
                try:
                    detail = exc.read(2000).decode("utf-8", "replace")
                except Exception:
                    detail = ""
            return None, {**log, "error": f"PROVIDER_ERROR: {type(exc).__name__}: {exc} {detail}".strip()}
        log["latency_s"] += perf_counter() - started
        usage = response.get("usage") or {}
        log["input_tokens"] += usage.get("input_tokens", 0)
        log["output_tokens"] += usage.get("output_tokens", 0)
        if response.get("status") not in (None, "completed"):
            return None, {**log, "error": f"INCOMPLETE_RESPONSE: {response.get('status')} "
                                          f"{json.dumps(response.get('incomplete_details'))}"}
        log["requests"].append(body if round_no == 0 else {"input_len": len(items)})
        calls = [i for i in response.get("output", ()) if i.get("type") == "function_call"]
        if not calls:
            try:
                chosen = json.loads(_text(response))
                picked = log["tool_calls"][chosen["chosen_result"] - 1]["result"]
                ready = picked["answer_if_chosen"]
            except (ValueError, KeyError, IndexError, TypeError):
                return None, {**log, "error": "NO_USABLE_RESULT_CHOSEN"}
            return {**ready, "blocked_by_ids": picked.get("blocked_by_ids", []), "travelled_ft": picked.get("travelled_ft"),
                    "tactical_reason": chosen.get("tactical_reason"),
                    "chosen_result": chosen["chosen_result"]}, log
        items.extend(response.get("output", ()))
        for call in calls:
            try:
                if len(log["tool_calls"]) >= MAX_TOOL_CALLS:      # several calls in one turn may not exceed the cap
                    result = {"error": f"TOOL_CALL_LIMIT: at most {MAX_TOOL_CALLS} stop_point calls; choose one of your results"}
                else:
                    args = json.loads(call["arguments"])
                    result = step.stop_point(args["goal_slot"], args["destination"], args["waypoints"])
            except (KeyError, ValueError, TypeError) as exc:
                result = {"error": f"BAD_TOOL_ARGUMENTS: {exc}"}
            result["result_number"] = len(log["tool_calls"]) + 1
            result["tool_calls_remaining"] = MAX_TOOL_CALLS - len(log["tool_calls"]) - 1
            log["tool_calls"].append({"tool": call["name"], "arguments": call.get("arguments"), "result": result})
            items.append({"type": "function_call_output", "call_id": call["call_id"], "output": json.dumps(result)})
    return None, {**log, "error": "TOO_MANY_TOOL_ROUNDS"}


def plan_waves(order, team_rows, distance=None):
    """Batches of combatants: as many as possible per wave, never two on one target.

    With `distance` (actor -> feet to its target) the closest attacker of each target goes in wave 1,
    the second closest in wave 2, and so on; members of a wave are ordered closest first. Without it,
    the given order is used.
    """
    ranked = [i for i in order if i in team_rows]
    if distance:
        ranked.sort(key=lambda i: distance.get(i, float("inf")))
    waves, remaining = [], ranked
    while remaining:
        taken, wave, rest = set(), [], []
        for ident in remaining:
            target = team_rows[ident]["target_id"]
            if target in taken:
                rest.append(ident)
            else:
                taken.add(target)
                wave.append(ident)
        waves.append(wave)
        remaining = rest
    return waves


def defer(waves, number, ident, team_rows, distance=None):
    """Move `ident` from wave `number` (0-based) to the next wave.

    If that wave already holds an attacker of the same target, that attacker is bumped to the wave after,
    and so on; a new wave is created when needed. Order inside a wave stays closest first.
    """
    k = number + 1
    while True:
        while len(waves) <= k:
            waves.append([])
        clash = next((m for m in waves[k] if team_rows[m]["target_id"] == team_rows[ident]["target_id"]), None)
        if clash is not None:
            waves[k].remove(clash)
        waves[k].append(ident)
        if distance:
            waves[k].sort(key=lambda i: distance.get(i, float("inf")))
        if clash is None:
            return
        ident, k = clash, k + 1


def _settle(transport, key, model, engine, context, ident, row, earlier, goals, first=None):
    """Validate one combatant's answer against what is already fixed; one revision."""
    step = Step(engine, context, ident, row["target_id"], earlier, goals)
    ctx = step_context(engine, context, ident, row, earlier, step.slots())
    outcome = {"actor_id": ident, "target_id": row["target_id"], "attempts": []}
    failure, accepted, goal_slot = None, None, None
    for attempt in (1, 2):
        if attempt == 1 and first is not None:
            answer, log = first
        else:
            answer, log = run_step(transport, key, model, step, ctx, failure)
        record = {"attempt": attempt, "answer": answer, **log}
        outcome["attempts"].append(record)
        if answer is None:
            failure = f"UNPARSEABLE: {log.get('error')}"
            record["validation"] = failure
            continue
        reason = step.validate(answer["goal_slot"], answer["destination"], answer["waypoints"])
        if reason and reason.startswith("SHORT_OF_CONTACT") and answer.get("blocked_by_ids"):
            reason = blocked_reason(answer["travelled_ft"], step.allowance, answer["blocked_by_ids"])
        record["validation"] = reason or "OK"
        if reason is None:
            accepted, goal_slot = step._intent(answer["destination"], answer["waypoints"]), answer["goal_slot"]
            break
        failure = reason
    outcome["accepted"] = accepted is not None
    goal = None
    if accepted is not None:
        goal, _ = step.goal(goal_slot)
        outcome.update(destination=list(accepted.destination), goal_slot=goal_slot, goal=list(goal),
                       waypoints=[list(w) for w in accepted.waypoints])
    return outcome, accepted, goal


def resolve_side(transport, key, model, engine, context, team_rows, order, parallel=True):
    """Wave resolution. team_rows: actor_id -> {target_id, weapon_ref, tactical_reason}.

    Waves hold at most one combatant per target; the closest attacker of each target goes first. Members of a
    wave plan concurrently against the same fixed earlier waves, then are settled closest first. A route that is
    legal against the earlier waves but touches a wave-mate already settled (blocked by it, or competing for the same
    spot) is not corrected: the combatant moves to the next wave and plans again with the wave-mate's result fixed,
    bumping any same-target combatant already there. Any other failure gets that combatant one revision with the
    specific reason. Nothing is corrected by Python.
    """
    from concurrent.futures import ThreadPoolExecutor
    ranked = [i for i in order if i in team_rows]
    distance = {}
    for ident in ranked:
        probe = Step(engine, context, ident, team_rows[ident]["target_id"], (), ())
        distance[ident] = dist(probe.start[:2], probe.target_pos[:2])
    waves = plan_waves(ranked, team_rows, distance)
    earlier, goals, results, wave_log = [], [], [], []
    deferrals = {}
    n = 0
    while n < len(waves):
        wave = list(waves[n])
        base_earlier, base_goals = tuple(earlier), tuple(goals)

        def first_answer(ident):
            row = team_rows[ident]
            step = Step(engine, context, ident, row["target_id"], base_earlier, base_goals)
            return run_step(transport, key, model, step,
                            step_context(engine, context, ident, row, base_earlier, step.slots()))
        started = perf_counter()
        if parallel and len(wave) > 1:
            with ThreadPoolExecutor(max_workers=len(wave)) as pool:
                firsts = list(pool.map(first_answer, wave))
        else:
            firsts = [first_answer(i) for i in wave]
        planned_s = perf_counter() - started
        deferred = []
        for ident, first in zip(wave, firsts):
            answer = first[0]
            if answer is not None and len(wave) > 1:
                alone = Step(engine, context, ident, team_rows[ident]["target_id"], base_earlier, base_goals)
                now = Step(engine, context, ident, team_rows[ident]["target_id"], earlier, goals)
                args = (answer["goal_slot"], answer["destination"], answer["waypoints"])
                if alone.validate(*args) is None and (reason := now.validate(*args)) is not None:
                    deferrals.setdefault(ident, []).append({"from_wave": n + 1, "because": reason})
                    deferred.append(ident)
                    continue
            outcome, accepted, goal = _settle(transport, key, model, engine, context, ident,
                                              team_rows[ident], earlier, goals, first)
            outcome["wave"] = n + 1
            if accepted is not None:
                earlier.append(accepted)
                goals.append((ident, goal))
            results.append(outcome)
        for ident in deferred:
            defer(waves, n, ident, team_rows, distance)
        waves[n] = [i for i in wave if i not in deferred]
        wave_log.append({"wave": n + 1, "actors": list(wave), "deferred": list(deferred),
                         "wall_s": perf_counter() - started, "concurrent_plan_s": planned_s})
        n += 1
    for outcome in results:
        outcome["deferrals"] = deferrals.get(outcome["actor_id"], [])
    results.sort(key=lambda r: ranked.index(r["actor_id"]))
    return results, tuple(earlier), wave_log
