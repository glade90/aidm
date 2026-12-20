"""CB-02 per-combatant destination step (DES-018.7.2, owner-directed experiment).

Division of labour: the team plan chose each combatant's target and a rough intent.
Here ONE combatant at a time resolves its precise destination, in order, with a
read-only geometry tool that reports exactly where it would stop along a path.
Python validates the final answer; it never chooses a destination, reroutes or
retargets. Earlier combatants' resolved destinations are fixed and act as
obstacles for later ones (the same swept batch the engine executes).

Experimental: not yet wired into the combat session or the prompt registry.
"""
from __future__ import annotations

import json
from math import dist
from time import perf_counter

from aidm.geometry import SpatialError
from aidm.movement import MoveIntent

TOLERANCE_FT = 1e-6
FULL_ALLOWANCE_SLACK_FT = 0.05
MAX_TOOL_CALLS = 8

STEP_INSTRUCTIONS = (
    "You plan the movement of ONE hostile combatant for this round. The team plan already chose its target; "
    "team_intent shows that target and a rough intended destination (it may be imprecise or wrong). "
    "Use the stop_point tool to find exactly where this combatant stops along a path you propose: "
    "it reports the exact stop point, the distance travelled, what stopped it (DESTINATION_REACHED, ALLOWANCE, "
    "BLOCKED by a creature or object, or an error such as bounds) and whether melee contact with the target is achieved. "
    "Earlier combatants' destinations in fixed_earlier_destinations are already decided and are obstacles for you: "
    "never choose a destination that overlaps them or needs to pass through them. "
    "Aggressive combatants advance directly toward their target, avoiding obstacles, using the full movement allowance "
    "unless melee contact is reached sooner. Do not calculate distances yourself; the tool measures. "
    "Call stop_point as often as you need (at most 8 times), trying alternative routes or waypoints around blockers. "
    "Every result has a result_number and includes answer_if_chosen (the exact destination and waypoints for that stop point) "
    "and would_be_accepted with its validation. Your final answer is the result_number of the tool result whose route you "
    "choose, plus a tactical_reason; you cannot supply coordinates yourself, so make sure you have a result you want. "
    "Prefer a result with would_be_accepted true. If none reaches melee contact, a route that uses the full allowance toward the "
    "target (stopped_by ALLOWANCE) is accepted; vary your destination rather than repeating similar routes. "
    "If a validation_failure is shown, correct that specific problem."
)

TOOL = {
    "type": "function", "name": "stop_point", "strict": True,
    "description": ("Read-only measurement for this combatant. Given a proposed destination and optional waypoints "
                    "(absolute feet, same z), returns the exact point where the combatant would stop along that path, "
                    "the distance travelled, what stopped it and whether melee contact with the target is achieved."),
    "parameters": {"type": "object", "additionalProperties": False, "required": ["destination", "waypoints"],
        "properties": {
            "destination": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "waypoints": {"type": "array", "maxItems": 8,
                          "items": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}}}},
}

RESULT_SCHEMA = {"type": "object", "additionalProperties": False,
    "required": ["chosen_result", "tactical_reason"],
    "properties": {"chosen_result": {"type": "integer", "description": "result_number of the stop_point result you choose"},
                   "tactical_reason": {"type": "string"}}}


class Step:
    """Geometry for one combatant, given earlier combatants' fixed intents."""

    def __init__(self, engine, context, actor_id, target_id, earlier):
        self.engine, self.context = engine, context
        self.actor_id, self.target_id, self.earlier = actor_id, target_id, tuple(earlier)
        self.graph = engine.spatial_provider
        self.grants = engine.current_movement_grants()
        grant = next((g for g in self.grants if g.actor_id == actor_id), None)
        self.allowance = None if grant is None else grant.feet
        row = next(a for a in context["collective_tactics"]["actors"] if a["actor_id"] == actor_id)
        self.start = tuple(row["position_ft"])
        self.calls = []

    def _intent(self, destination, waypoints):
        return MoveIntent(self.actor_id, tuple(destination), "NORMAL", approach_target=self.target_id,
                          waypoints=tuple(tuple(w) for w in waypoints), coordinated=True)

    def _points(self, destination, waypoints):
        z = self.start[2]
        pts = [self.start, *[(w[0], w[1], z) for w in waypoints], (destination[0], destination[1], z)]
        return pts

    def _preview(self, destination, waypoints):
        intent = self._intent(destination, waypoints)
        receipts, facts = self.graph.preview_batch((*self.earlier, intent), self.grants,
            expected_version=self.context["graph_version"], round_index=self.engine.round_index)
        return receipts[-1], facts.get((self.actor_id, self.target_id))

    def stop_point(self, destination, waypoints):
        """The measuring tool. Pure measurement: nothing is committed."""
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
        end, bends = clipped[-1], clipped[1:-1]
        if dist(self.start, end) < 1e-9:
            return {"stop_point": list(self.start), "travelled_ft": 0.0, "stopped_by": "NO_MOVEMENT",
                    "blocker_ids": [], "melee_contact_with_target": False}
        try:
            receipt, fact = self._preview(end, bends)
        except SpatialError as exc:
            return {"error": str(exc)}
        proposed = sum(dist(a, b) for a, b in zip(clipped, clipped[1:]))
        if receipt.actual_feet < proposed - 1e-6:
            stopped_by = "BLOCKED"
            bends = self._bends_before(clipped, receipt.actual_feet)
        stop = [float(x) for x in receipt.destination]
        reason, _ = self.validate(stop, bends)
        return {"stop_point": stop, "travelled_ft": float(receipt.actual_feet),
                "allowance_ft": self.allowance, "stopped_by": stopped_by, "blocker_ids": list(receipt.contact_ids),
                "melee_contact_with_target": bool(fact and fact.melee_eligible and fact.has_line_of_sight),
                "answer_if_chosen": {"destination": stop, "waypoints": [list(w) for w in bends]},
                "would_be_accepted": reason is None, "validation": reason or "OK"}

    @staticmethod
    def _bends_before(points, feet):
        """Bends of the polyline that lie strictly before the given distance along it."""
        bends, walked = [], 0.0
        for a, b in zip(points, points[1:]):
            walked += dist(a, b)
            if walked < feet - 1e-6 and b is not points[-1]:
                bends.append(b)
        return bends

    def validate(self, destination, waypoints):
        """Returns (None, intent) when legal, else (reason string, None)."""
        pts = self._points(destination, waypoints)
        length = sum(dist(a, b) for a, b in zip(pts, pts[1:]))
        try:
            receipt, fact = self._preview(destination, waypoints)
        except SpatialError as exc:
            return f"PATH_ILLEGAL: {exc}", None
        if dist(receipt.destination, pts[-1]) > TOLERANCE_FT:
            return ("DESTINATION_BLOCKED: the route stops at "
                    f"{[round(x, 4) for x in receipt.destination]} (blocked by {list(receipt.contact_ids)}), "
                    "not at the proposed destination; choose the stop point the tool reports or a route around the blocker"), None
        eligible = bool(fact and fact.melee_eligible and fact.has_line_of_sight)
        if not eligible:
            if dist(pts[-1], self._pos(self.target_id)) >= dist(self.start, self._pos(self.target_id)):
                return "NO_PROGRESS: the destination is not closer to the target", None
            if self.allowance is not None and length < self.allowance - FULL_ALLOWANCE_SLACK_FT:
                return (f"SHORT_OF_CONTACT: melee contact with {self.target_id} is not achieved and the route uses "
                        f"{length:.2f} of {self.allowance} ft; advance with the full allowance or reach contact"), None
        return None, self._intent(destination, waypoints)

    def _pos(self, ident):
        return tuple(next(a for a in self.context["collective_tactics"]["actors"]
                          if a["actor_id"] == ident)["position_ft"])


def step_context(engine, context, actor_id, intent_row, earlier):
    ct = context["collective_tactics"]
    actors = {a["actor_id"]: a for a in ct["actors"]}
    fixed = {m.actor_id for m in earlier}
    return {
        "round": engine.round_index, "frame": ct["frame"], "bounds_ft": context["environment"]["bounds_ft"],
        "combatant": actors[actor_id], "target": actors[intent_row["target_id"]],
        "team_intent": {k: intent_row[k] for k in ("target_id", "weapon_ref", "team_destination", "tactical_reason")},
        "fixed_earlier_destinations": [{"actor_id": m.actor_id, "destination": list(m.destination),
                                        "footprint_ft": actors[m.actor_id]["footprint_ft"]} for m in earlier],
        "other_creatures_current_positions": [a for k, a in actors.items()
                                              if k not in fixed and k not in (actor_id, intent_row["target_id"])],
        "objects": ct["objects"],
    }


def _text(response):
    return "\n".join(c.get("text", "") for i in response.get("output", ()) if i.get("type") == "message"
                     for c in i.get("content", ()) if c.get("type") == "output_text").strip()


def run_step(transport, key, model, step, ctx, failure=None, timeout=30):
    """One combatant: bounded tool loop then structured answer. Returns (answer|None, log)."""
    user = {"context": ctx}
    if failure:
        user["validation_failure"] = failure
    items = [{"role": "user", "content": json.dumps(user, separators=(",", ":"))}]
    log = {"requests": [], "tool_calls": [], "input_tokens": 0, "output_tokens": 0, "latency_s": 0.0}
    for round_no in range(MAX_TOOL_CALLS + 2):
        body = {"model": model, "instructions": STEP_INSTRUCTIONS, "input": items, "store": False,
                "max_output_tokens": 1500,
                "text": {"format": {"type": "json_schema", "name": "destination_step", "strict": True,
                                    "schema": RESULT_SCHEMA}}}
        if len(log["tool_calls"]) < MAX_TOOL_CALLS:
            body["tools"] = [TOOL]
        started = perf_counter()
        response = transport(json.dumps(body, separators=(",", ":")).encode(), key, timeout)
        log["latency_s"] += perf_counter() - started
        usage = response.get("usage") or {}
        log["input_tokens"] += usage.get("input_tokens", 0)
        log["output_tokens"] += usage.get("output_tokens", 0)
        log["requests"].append(body if round_no == 0 else {"input_len": len(items)})
        calls = [i for i in response.get("output", ()) if i.get("type") == "function_call"]
        if not calls:
            try:
                chosen = json.loads(_text(response))
                picked = log["tool_calls"][chosen["chosen_result"] - 1]["result"]
                ready = picked["answer_if_chosen"]
            except (ValueError, KeyError, IndexError, TypeError):
                return None, {**log, "error": "NO_USABLE_RESULT_CHOSEN"}
            return {"destination": ready["destination"], "waypoints": ready["waypoints"],
                    "tactical_reason": chosen.get("tactical_reason"), "chosen_result": chosen["chosen_result"]}, log
        items.extend(response.get("output", ()))
        for call in calls:
            try:
                args = json.loads(call["arguments"])
                result = step.stop_point(args["destination"], args["waypoints"])
            except (KeyError, ValueError, TypeError) as exc:
                result = {"error": f"BAD_TOOL_ARGUMENTS: {exc}"}
            result["result_number"] = len(log["tool_calls"]) + 1
            result["tool_calls_remaining"] = MAX_TOOL_CALLS - len(log["tool_calls"]) - 1
            log["tool_calls"].append({"arguments": call.get("arguments"), "result": result})
            items.append({"type": "function_call_output", "call_id": call["call_id"],
                          "output": json.dumps(result)})
    return None, {**log, "error": "TOO_MANY_TOOL_ROUNDS"}


def resolve_side(transport, key, model, engine, context, team_rows, order):
    """Sequential resolution. team_rows: actor_id -> intent row. One revision per combatant."""
    earlier, results = [], []
    for ident in order:
        row = team_rows[ident]
        step = Step(engine, context, ident, row["target_id"], earlier)
        ctx = step_context(engine, context, ident, row, earlier)
        outcome = {"actor_id": ident, "target_id": row["target_id"], "attempts": []}
        failure, accepted = None, None
        for attempt in (1, 2):
            answer, log = run_step(transport, key, model, step, ctx, failure)
            record = {"attempt": attempt, "answer": answer, **log}
            outcome["attempts"].append(record)
            if answer is None:
                failure = f"UNPARSEABLE: {log.get('error')}"
                record["validation"] = failure
                continue
            reason, intent = step.validate(answer["destination"], answer["waypoints"])
            record["validation"] = reason or "OK"
            if reason is None:
                accepted = intent
                break
            failure = reason
        outcome["accepted"] = accepted is not None
        if accepted is not None:
            earlier.append(accepted)
            outcome["destination"] = list(accepted.destination)
            outcome["waypoints"] = [list(w) for w in accepted.waypoints]
        results.append(outcome)
    return results, tuple(earlier)
