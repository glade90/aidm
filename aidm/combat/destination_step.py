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
from uuid import uuid4

from aidm.geometry import SpatialError
from aidm.movement import MoveIntent
from aidm.turn_trace import current as html_trace, quiet, span

TOLERANCE_FT = 1e-6
# DES-035.8.1: how this stage's provider round trips are labelled in the owner's HTML trace. A host label for a
# diagnostic row, not a prompt-registry task; the rows carry `task_operation: MOVEMENT_STEP`.
TRACE_TASK = "CB-02S"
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
    "its whole track_ft and footprint_ft). When blocked, "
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


# ---- the owner's HTML trace (DES-035.8.1) ----------------------------------------------------------
# These round trips go straight to the transport, so the provider audit that records every other model call never
# sees them. When a trace is armed, each round trip is recorded as a model-call row (what was sent, what came back,
# tokens, and the time the provider took) so the cost of this stage can be read from the trace. Recording adds no
# call, is skipped entirely when no trace is armed, and can never change an outcome: every write is guarded.

def _opaque_free(items):
    """Conversation items as a diagnostic page should show them.

    A reasoning model hands back its hidden reasoning as an encrypted item that must be echoed on the next round
    trip. It is unreadable, can be many kilobytes, and random text in it could trip the trace's credential filter
    and hide the whole payload, so only its length is recorded.
    """
    return [({**i, "encrypted_content": f"[{len(i['encrypted_content'])} characters, opaque, not recorded]"}
             if isinstance(i, dict) and isinstance(i.get("encrypted_content"), str) else i) for i in items]


def _record(report, meta, event, payload):
    try:
        report.provider(event, meta, payload)
    except Exception:
        pass   # a diagnostic page never changes a combat outcome


def _begin_round(report, body, items, shown, step, failure, round_no, model, tool_calls):
    """Open this round trip's model-call row; returns its metadata (or None). Never raises.

    The first round trip of a step records the whole request. Each later one resends that conversation plus what
    was added (the model's reasoning and tool calls, and the geometry results returned), so only the additions
    are recorded and `items_already_recorded` says how many earlier items they follow.
    """
    try:
        meta = {"task": TRACE_TASK, "task_operation": "MOVEMENT_STEP", "request_id": "step-" + uuid4().hex,
                "attempt": 2 if failure else 1, "transport_attempt": 1, "step_round": round_no + 1,
                "actor_id": step.actor_id, "target_id": step.target_id, "model": model, "stop_points_so_far": tool_calls,
                "items_already_recorded": shown}
        new = _opaque_free(items[shown:])
        again = shown > 0
        report.provider("llm.debug.request", meta, {
            "capture_status": "CAPTURED",
            "rendered_instructions": "[as in this step's first round trip]" if again else body["instructions"],
            "input_text": json.dumps(new, separators=(",", ":")),
            "request_body": json.dumps({**body, "instructions": "[as in this step's first round trip]" if again
                                        else body["instructions"], "input": new}, separators=(",", ":")),
            "wire_body_available": False,
            "projection": ("only the items added since the previous round trip of this step (that conversation "
                           f"is its first {shown} items); " if again else "") +
                          "encrypted reasoning carried between round trips is replaced by its length"})
        return meta
    except Exception:
        return None


def _record_failure(report, meta, exc, elapsed):
    code = getattr(exc, "code", None)
    _record(report, meta, "llm.debug.parse_failure", {
        "stage": "TRANSPORT_OR_WIRE_DECODE", "exception_type": type(exc).__name__,
        "raw_response_body": None, "wire_body_available": False})
    _record(report, meta, "Provider receipt", {
        "provider_elapsed_ms": round(elapsed * 1000, 3), "http_status": code if type(code) is int else None,
        "exception_type": type(exc).__name__, "max_output_tokens": MAX_OUTPUT_TOKENS})


def _record_response(report, meta, response, elapsed):
    try:
        usage = response.get("usage") or {}
        output = list(response.get("output", ()))
        calls = [i for i in output if isinstance(i, dict) and i.get("type") == "function_call"]
        text = _text(response)
        status = response.get("status")
        _record(report, meta, "llm.debug.response", {
            "capture_status": "CAPTURED", "raw_response_body": None, "wire_body_available": False,
            "decoded_response": {"id": response.get("id"), "status": status,
                                 "incomplete_details": response.get("incomplete_details"), "usage": usage,
                                 "output": _opaque_free(output)},
            "projection": "encrypted reasoning carried between round trips is replaced by its length"})
        if status not in (None, "completed"):
            _record(report, meta, "llm.debug.parse_failure", {
                "stage": "INCOMPLETE_RESPONSE", "status": status,
                "incomplete_details": response.get("incomplete_details")})
        else:
            decoded = "TOOL_CALLS" if calls and not text else "NO_OUTPUT"
            if text:
                try:
                    json.loads(text)
                    decoded = "DECODED"
                except ValueError:
                    decoded = "INVALID_JSON"
            extracted = {"extracted_text": text, "json_decode_status": decoded}
            if calls:
                extracted["tool_calls"] = [{"name": c.get("name"), "arguments": c.get("arguments")} for c in calls]
            _record(report, meta, "llm.debug.extracted", extracted)
        _record(report, meta, "Provider receipt", {
            "provider_elapsed_ms": round(elapsed * 1000, 3), "provider_status": status,
            "http_status": None, "provider_response_id": response.get("id"),
            "provider_cached_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens"),
            "provider_reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
            "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
            "tool_call_count": len(calls), "max_output_tokens": MAX_OUTPUT_TOKENS, "store": False})
    except Exception:
        pass


def stage_totals(results, waves):
    """The whole movement stage as a few numbers (for the application log and the trace). `provider_s` and
    `geometry_tool_s` add up every combatant's time, so with concurrent members they exceed the stage's `wall_s`.
    Tolerates a result from any resolver."""
    attempts = [a for r in results or () for a in r.get("attempts") or ()]
    return {"actors": len(results or ()), "waves": len(waves or ()),
            "round_trips": sum(len(a.get("efforts") or ()) for a in attempts),
            "input_tokens": sum(a.get("input_tokens") or 0 for a in attempts),
            "output_tokens": sum(a.get("output_tokens") or 0 for a in attempts),
            "provider_s": round(sum(a.get("latency_s") or 0.0 for a in attempts), 3),
            "geometry_tool_s": round(sum(a.get("tool_s") or 0.0 for a in attempts), 3),
            "wall_s": round(sum(w.get("wall_s") or 0.0 for w in waves or ()), 3),
            "unresolved": sum(1 for r in results or () if not r.get("accepted"))}


def outcome_summary(outcome):
    """One combatant's result as the trace shows it: reasons, round trips, tokens and time, never request bodies
    (those are in the model-call rows). Tolerates a result from any resolver."""
    return {"actor_id": outcome.get("actor_id"), "target_id": outcome.get("target_id"),
            "accepted": outcome.get("accepted"), "wave": outcome.get("wave"), "goal_slot": outcome.get("goal_slot"),
            "attempts": [{"attempt": a.get("attempt"), "validation": a.get("validation"), "error": a.get("error"),
                          "round_trips": len(a.get("efforts") or ()), "stop_point_calls": len(a.get("tool_calls") or ()),
                          "input_tokens": a.get("input_tokens"), "output_tokens": a.get("output_tokens"),
                          "provider_s": round(a.get("latency_s") or 0.0, 3),
                          "geometry_tool_s": round(a.get("tool_s") or 0.0, 3)} for a in outcome.get("attempts") or ()]}


def run_step(transport, key, model, step, ctx, failure=None, timeout=30):
    """One combatant: bounded tool loop then a structured choice. Returns (answer|None, log)."""
    user = {"context": ctx}
    if failure:
        user["validation_failure"] = failure
    items = [{"role": "user", "content": json.dumps(user, separators=(",", ":"))}]
    log = {"requests": [], "tool_calls": [], "input_tokens": 0, "output_tokens": 0, "latency_s": 0.0,
           "efforts": [], "tool_s": 0.0}
    report, recorded = html_trace(), 0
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
        meta = None
        if report is not None:
            meta = _begin_round(report, body, items, recorded, step, failure, round_no, model, len(log["tool_calls"]))
            recorded = len(items)
        started = perf_counter()
        try:
            response = transport(json.dumps(body, separators=(",", ":")).encode(), key, timeout)
        except Exception as exc:   # report the provider's own reason; no retry here
            elapsed = perf_counter() - started
            log["latency_s"] += elapsed
            if meta is not None:
                _record_failure(report, meta, exc, elapsed)
            detail = ""
            if hasattr(exc, "read"):
                try:
                    detail = exc.read(2000).decode("utf-8", "replace")
                except Exception:
                    detail = ""
            return None, {**log, "error": f"PROVIDER_ERROR: {type(exc).__name__}: {exc} {detail}".strip()}
        elapsed = perf_counter() - started
        log["latency_s"] += elapsed
        if meta is not None:
            _record_response(report, meta, response, elapsed)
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
                    measured = perf_counter()
                    with quiet():    # counted and timed in the step's summary, not given a row per geometry call
                        result = step.stop_point(args["goal_slot"], args["destination"], args["waypoints"])
                    log["tool_s"] += perf_counter() - measured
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
    from contextvars import copy_context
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
        first_result = len(results)

        def first_answer(ident):
            row = team_rows[ident]
            with quiet():    # the geometry behind a member's plan is summarized in its wave row, not itemized
                step = Step(engine, context, ident, row["target_id"], base_earlier, base_goals)
                ctx = step_context(engine, context, ident, row, base_earlier, step.slots())
            return run_step(transport, key, model, step, ctx)
        started = perf_counter()
        concurrent = parallel and len(wave) > 1
        with span(f"resolve_side · wave {n + 1}", {"actors": list(wave), "concurrent": concurrent,
                                                   "targets": {i: team_rows[i]["target_id"] for i in wave}}) as seen:
            if concurrent:
                # Each member runs in a copy of this context, so its model calls are recorded under this wave
                # and carry the turn's log correlation; a plain pool would run them with neither.
                with ThreadPoolExecutor(max_workers=len(wave), thread_name_prefix="combat-step") as pool:
                    pending = [pool.submit(copy_context().run, first_answer, i) for i in wave]
                    firsts = [f.result() for f in pending]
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
            seen.update(deferred=list(deferred), concurrent_plan_s=round(planned_s, 3),
                        wall_s=round(perf_counter() - started, 3),
                        settled=[outcome_summary(r) for r in results[first_result:]],
                        deferrals={i: deferrals[i] for i in wave if i in deferrals})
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
