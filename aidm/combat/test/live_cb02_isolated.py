"""Isolated CB-02 capability test (DES-018.7.2): ONE hostile collective call, nothing else.

Builds the approved offline S25 six-goblin formation at Round 1, sends exactly one
CB-02 request through the configured provider and records the complete prompt, raw
response, per-actor geometry and an SVG of the proposed movements. There is no
retry, repair, fallback or Python correction: every deficiency is reported as is.

  python -m aidm.combat.test.live_cb02_isolated --approve-live --out DIR
  python -m aidm.combat.test.live_cb02_isolated --raw-response FILE --out DIR
      (offline analysis of a previously captured raw model text; no provider call)
"""
from __future__ import annotations

import argparse
from html import escape
import json
from math import atan2, cos, dist, pi, radians, sin
from pathlib import Path
from time import perf_counter

from aidm.b1_live import prepare_reviewed_battles
from aidm.combat.dice import FixedRollSource
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.party_plan import PartyPlanAgent, PlanError, plan_context, validate_order
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.session import CombatSessionService
from aidm.combat.test.test_combat_session import FakeLogger  # noqa: F401  (import parity)
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.config import load_config
from aidm.geometry import SpatialError
from aidm.movement_live import MOVEMENT_FIXTURE_ID, prepare_playable_fixtures
from aidm.test.test_all_b1_movement import OrdinaryModifierDouble, approved, inputs

COLOURS = ("#d62728", "#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#17becf")


def build(transport):
    query, base, config = inputs()

    def hostile_source(sql, params):
        rows = query(sql, params)
        return [dict(r, GeneralDescription="Aggressive towards opponents in active hostile combat.")
                if isinstance(r, dict) and "GeneralDescription" in r else r for r in rows]

    config = approved(config)
    _, reviews = prepare_reviewed_battles(hostile_source, config)
    fixtures = prepare_playable_fixtures(hostile_source, config, tuple(r.fixture for r in reviews))
    base.closed = True
    fixture = next(f for f in fixtures if f.source_id == "S25" and f.fixture_id != MOVEMENT_FIXTURE_ID)
    policy = OpenAIResponsesPolicy(api_key=transport[1], model=transport[2], transport=transport[0],
                                   timeout_seconds=30)
    agent = PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(policy), collective_enabled=True)
    svc = CombatSessionService(whole_party=True, party_plan_agent=agent, intent_policy=NarrationPolicy(),
        roll_source_factory=lambda: FixedRollSource((6, 3, *([1] * 40))), battle_fixtures=(fixture,),
        require_authoritative_rules=True, fixture_modifier_policy=OrdinaryModifierDouble())
    active = svc._fresh_encounter("cb02-isolated", fixture.fixture_id)
    foes = tuple(a.encounter_actor_id for a in fixture.definition.opposing_forces[0].side.members)
    return agent, active, foes


def polyline(start, move):
    pts = [tuple(start), *[tuple(w) for w in move["waypoints"]], tuple(move["destination"])]
    return pts, sum(dist(a, b) for a, b in zip(pts, pts[1:]))


def analyse(engine, active, foes, context, proposal, request_body, response_json, latency):
    from aidm.combat.collective import review_collective
    ctx = context["collective_tactics"]
    actors = {a["actor_id"]: a for a in ctx["actors"]}
    rows = []
    orders = {o.actor_id: o for o in proposal.orders}
    graph = engine.spatial_provider
    version = context["graph_version"]
    grants = engine.current_movement_grants()
    for ident in foes:
        o = orders.get(ident)
        info = actors[ident]
        row = {"actor_id": ident, "start_ft": info["position_ft"], "allowance_ft": info["allowance_ft"],
               "footprint_ft": info["footprint_ft"]}
        if o is None:
            row["error"] = "NO_ORDER"
            rows.append(row)
            continue
        row.update(action=o.action, target_id=o.target_id, weapon_ref=o.weapon_ref, approach_flag=o.approach,
                   tactical_reason=o.tactical_reason)
        m = o.movement
        if m is None:
            row["movement"] = None
        else:
            row["movement"] = {"destination": list(m.destination), "waypoints": [list(w) for w in m.waypoints],
                               "maneuver": m.maneuver, "contact_arc_degrees": m.contact_arc_degrees}
            row["llm_distance_ft"] = m.claimed_feet
            if m.contact_arc_degrees is None:
                pts, length = polyline(info["position_ft"], {"waypoints": m.waypoints, "destination": m.destination})
                row["python_path_points"] = [list(p) for p in pts]
                row["python_distance_ft"] = length
                row["distance_claim_error_ft"] = None if m.claimed_feet is None else m.claimed_feet - length
                row["within_allowance"] = length <= (info["allowance_ft"] or 0) + 1e-7
        try:
            validate_order(engine, o, allowed=foes, human=False, bundles=active.round_bundles)
            row["validate_order"] = "OK"
        except PlanError as exc:
            row["validate_order"] = f"{exc.code}: {exc.detail}" if getattr(exc, "detail", None) else exc.code
        if m is not None:
            try:
                receipts, _ = graph.preview_batch((m,), grants, expected_version=version, round_index=engine.round_index)
                row["solo_preview"] = {"actual_feet": receipts[0].actual_feet,
                                       "actual_destination": list(receipts[0].destination),
                                       "contact_ids": list(receipts[0].contact_ids)}
            except SpatialError as exc:
                row["solo_preview"] = f"REJECTED: {exc}"
        rows.append(row)
    batch = {}
    try:
        _, feedback = review_collective(engine, proposal, tuple(orders.values()), context)
        batch["obstruction_feedback"] = feedback
    except PlanError as exc:
        batch["rejected"] = f"{exc.code}: {getattr(exc, 'detail', None)}"
    dests = {r["actor_id"]: r["movement"]["destination"] for r in rows if r.get("movement")}
    batch["destination_separation_ft"] = {f"{a}|{b}": dist(dests[a], dests[b])
        for i, a in enumerate(dests) for b in list(dests)[i + 1:]}
    usage = (response_json or {}).get("usage")
    return {"actors": rows, "batch": batch, "latency_s": latency, "usage": usage,
            "assessment": proposal.assessment, "status": proposal.status}


def svg(context, report, path):
    ctx = context["collective_tactics"]
    lo, hi = context["environment"]["bounds_ft"]
    pad = 10
    x0, y0 = lo[0] - pad, lo[1] - pad
    w, h = hi[0] - lo[0] + 2 * pad, hi[1] - lo[1] + 2 * pad
    k = min(1100 / w, 800 / h)
    X = lambda v: (v - x0) * k
    Y = lambda v: (hi[1] + pad - v) * k  # y up
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w*k:.0f}" height="{h*k+40:.0f}" font-family="sans-serif" font-size="11">',
           f'<rect width="100%" height="100%" fill="#fff"/>',
           f'<rect x="{X(lo[0]):.1f}" y="{Y(hi[1]):.1f}" width="{(hi[0]-lo[0])*k:.1f}" height="{(hi[1]-lo[1])*k:.1f}" fill="#fafafa" stroke="#999"/>']
    for o in ctx["objects"]:
        fp = o.get("footprint")
        px, py, _ = o["position_ft"]
        if fp:
            out.append(f'<rect x="{X(px-fp["width_ft"]/2):.1f}" y="{Y(py+fp["depth_ft"]/2):.1f}" width="{fp["width_ft"]*k:.1f}" height="{fp["depth_ft"]*k:.1f}" fill="#bbb" stroke="#555"/>')
        out.append(f'<text x="{X(px):.1f}" y="{Y(py):.1f}" text-anchor="middle" fill="#333">{escape(o["object_id"])}</text>')
    for a in ctx["actors"]:
        px, py, _ = a["position_ft"]
        r = a["footprint_ft"][0] / 2 * k
        own = a["relationship"] == "ALLY"
        out.append(f'<circle cx="{X(px):.1f}" cy="{Y(py):.1f}" r="{r:.1f}" fill="{"#fde" if own else "#def"}" stroke="#333"/>')
        out.append(f'<text x="{X(px):.1f}" y="{Y(py)+4:.1f}" text-anchor="middle">{escape(a["actor_id"])}</text>')
    for i, row in enumerate(report["actors"]):
        m = row.get("movement")
        if not m:
            continue
        col = COLOURS[i % len(COLOURS)]
        pts = row.get("python_path_points") or [row["start_ft"], m["destination"]]
        d = " ".join(f'{X(p[0]):.1f},{Y(p[1]):.1f}' for p in pts)
        ok = row.get("within_allowance", True) and row.get("validate_order") == "OK"
        dash = "" if ok else 'stroke-dasharray="6 4"'
        out.append(f'<polyline points="{d}" fill="none" stroke="{col}" stroke-width="2" {dash}/>')
        dx, dy = m["destination"][0], m["destination"][1]
        out.append(f'<circle cx="{X(dx):.1f}" cy="{Y(dy):.1f}" r="{row["footprint_ft"][0]/2*k:.1f}" fill="none" stroke="{col}" stroke-dasharray="3 3"/>')
        out.append(f'<text x="{X(dx):.1f}" y="{Y(dy)-6:.1f}" fill="{col}" text-anchor="middle">{escape(row["actor_id"])}→{escape(str(row.get("target_id")))}</text>')
    out.append(f'<text x="8" y="{h*k+26:.0f}">solid = valid, dashed = over allowance or rejected; dotted circle = destination footprint</text></svg>')
    Path(path).write_text("\n".join(out), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-live", action="store_true")
    parser.add_argument("--raw-response", type=Path, help="offline: raw model text instead of a provider call")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stepwise", action="store_true",
                        help="after the team call, resolve each goblin's destination one at a time with the stop_point tool")
    parser.add_argument("--reasoning-effort", help="optional reasoning.effort for models that take it (both the team call and the steps)")
    parser.add_argument("--max-tool-calls", type=int, help="override the per-step tool-call cap for this test only")
    parser.add_argument("--max-output-tokens", type=int,
                        help="override the per-request output cap of each step (reasoning tokens count against it)")
    parser.add_argument("--escalate-after-blocked", metavar="EFFORT",
                        help="raise reasoning.effort for the rest of a step once a stop_point result is BLOCKED")
    parser.add_argument("--escalate-revision", metavar="EFFORT",
                        help="use this reasoning.effort for the revision attempt (after a validation failure)")
    parser.add_argument("--model", help="override the configured model for this test only")
    parser.add_argument("--repeat", type=int, default=1, help="independent runs (each in its own run NN folder) with a summary")
    args = parser.parse_args()
    if not args.approve_live and args.raw_response is None:
        parser.error("Explicit --approve-live required for a paid provider call (or use --raw-response).")
    if args.repeat <= 1:
        return execute(args, parser, args.out)
    summaries = []
    for n in range(1, args.repeat + 1):
        out = args.out / f"run{n:02d}"
        print(f"=== RUN {n}/{args.repeat}", flush=True)
        execute(args, parser, out)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        sw = report.get("stepwise")
        summaries.append({"run": n, "parse_error": report.get("parse_error"),
            "accepted": sw and sw["accepted"], "legal_first_attempt": sw and sw["legal_first_attempt"],
            "combatants": sw and sw["combatants"], "final_batch_legal": sw and sw["final_batch"].get("legal"),
            "tool_calls": sw and sw["tool_calls"], "input_tokens": sw and sw["input_tokens"],
            "output_tokens": sw and sw["output_tokens"], "step_latency_s": sw and sw["latency_s"], "step_wall_s": sw and sw["wall_latency_s"],
            "waves": sw and [len(w["actors"]) for w in sw["waves"]],
            "deferrals": sw and sum(len(r.get("deferrals", [])) for r in sw["results"]),
            "team_latency_s": report.get("latency_s")})
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    print("SUMMARY")
    for r in summaries:
        print(json.dumps(r))
    done = [r for r in summaries if r["combatants"]]
    if done:
        full = sum(1 for r in done if r["accepted"] == r["combatants"] and r["final_batch_legal"])
        print(f"RUNS COMPLETE {len(done)}/{args.repeat}; ALL COMBATANTS PLACED AND BATCH LEGAL {full}/{len(done)}; "
              f"first-attempt legal {sum(r['legal_first_attempt'] for r in done)}/{sum(r['combatants'] for r in done)}; "
              f"mean latency {sum(r['step_wall_s'] + (r['team_latency_s'] or 0) for r in done)/len(done):.1f}s wall; "
              f"mean input tokens {sum(r['input_tokens'] for r in done)/len(done):.0f}")
    return 0


def execute(args, parser, out):
    out.mkdir(parents=True, exist_ok=True)
    captured = {}

    if args.raw_response is not None:
        raw_text = args.raw_response.read_text(encoding="utf-8")

        def transport(body, key, timeout):
            captured["body"] = json.loads(body)
            captured["t"] = 0.0
            reply = {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": raw_text}]}]}
            captured["response"] = reply
            return reply
        key, model = "offline", "offline-replay"
    else:
        from aidm.combat.live_policy import _post_json
        settings = load_config(required_secrets=("OPENAI_API_KEY",))
        if settings.mode != "development" or not settings.live_llm or not settings.llm_model:
            parser.error("Use the configured development live provider.")
        key, model = settings.get_secret("OPENAI_API_KEY"), args.model or settings.llm_model

        from aidm.combat import destination_step as _ds
        if args.reasoning_effort:
            _ds.EXTRA_BODY["reasoning"] = {"effort": args.reasoning_effort}
        if args.max_output_tokens:
            _ds.MAX_OUTPUT_TOKENS = args.max_output_tokens
        if args.max_tool_calls:
            _ds.MAX_TOOL_CALLS = args.max_tool_calls
        if args.escalate_after_blocked:
            _ds.ESCALATION["after_blocked"] = args.escalate_after_blocked
        if args.escalate_revision:
            _ds.ESCALATION["revision"] = args.escalate_revision

        def transport(body, key, timeout):
            if args.reasoning_effort and "reasoning" not in json.loads(body):   # team call; steps set their own
                body = json.dumps({**json.loads(body), "reasoning": {"effort": args.reasoning_effort}},
                                  separators=(",", ":")).encode()
            captured["body"] = json.loads(body)
            started = perf_counter()
            try:
                reply = _post_json(body, key, timeout)
            except Exception as exc:  # record the provider's own error, then let the policy see it
                captured["t"] = perf_counter() - started
                detail = ""
                if hasattr(exc, "read"):
                    try:
                        detail = exc.read(4000).decode("utf-8", "replace")
                    except Exception:
                        detail = ""
                captured["provider_error"] = f"{type(exc).__name__}: {exc} {detail}".strip()
                raise
            captured["t"] = perf_counter() - started
            captured["response"] = reply
            return reply

    agent, active, foes = build((transport, key, model))
    engine = active.engine
    context = plan_context(engine, foes, human=False, bundles=active.round_bundles, collective=True)
    error = None
    proposal = None
    try:
        proposal = agent.propose_plan(operation="INDEPENDENT", text="", context=context,
                                      repair_reason=None, trace_id="cb02-isolated")
    except PlanError as exc:
        error = f"{exc.code}: {getattr(exc, 'detail', None)}"
    body = captured.get("body")
    if body is not None:
        (out / "request.json").write_text(json.dumps(body, indent=2), encoding="utf-8")
        (out / "prompt.md").write_text(
            "# Instructions\n\n" + str(body.get("instructions")) + "\n\n# Input\n\n```json\n"
            + json.dumps(json.loads(body["input"]), indent=2) + "\n```\n", encoding="utf-8")
    if captured.get("response") is not None:
        (out / "raw_response.json").write_text(json.dumps(captured["response"], indent=2), encoding="utf-8")
    print("MODEL", model)
    if proposal is None:
        (out / "report.json").write_text(json.dumps({"parse_error": error, "latency_s": captured.get("t"),
            "provider_error": captured.get("provider_error")}, indent=2))
        print("FIRST RESPONSE REJECTED BY PARSER:", error)
        print("PROVIDER ERROR:", captured.get("provider_error"))
        print("LATENCY_S", captured.get("t"))
        return 1
    report = analyse(engine, active, foes, context, proposal, body, captured.get("response"), captured.get("t"))
    if args.stepwise:
        from aidm.combat import destination_step as ds
        rows = {o.actor_id: {"target_id": o.target_id, "weapon_ref": o.weapon_ref,
                             "team_destination": list(o.movement.destination) if o.movement else None,
                             "tactical_reason": o.tactical_reason} for o in proposal.orders
                if o.target_id is not None and o.action != "HOLD"}
        stepper = transport if args.raw_response is None else None
        if stepper is None:
            parser.error("--stepwise requires a live provider call")
        from aidm.combat.live_policy import _post_json
        results, final, waves = ds.resolve_side(_post_json, key, model, engine, context, rows, [f for f in foes if f in rows])
        from dataclasses import replace as _replace
        moves = {m.actor_id: m for m in final}
        route_check = {}
        for o in proposal.orders:
            if o.actor_id in moves:
                try:
                    validate_order(engine, _replace(o, movement=moves[o.actor_id]), allowed=foes, human=False,
                                   bundles=active.round_bundles)
                    route_check[o.actor_id] = "OK"
                except PlanError as exc:
                    route_check[o.actor_id] = exc.code
        report["validate_order_with_step_route"] = route_check
        print("VALIDATE_ORDER WITH STEP ROUTE", json.dumps({k[-2:]: v for k, v in route_check.items()}))
        batch = {}
        try:
            receipts, facts = engine.spatial_provider.preview_batch(final, engine.current_movement_grants(),
                expected_version=context["graph_version"], round_index=engine.round_index)
            batch = {"legal": True, "receipts": [{"actor_id": r.actor_id, "destination": list(r.destination),
                     "actual_feet": r.actual_feet, "contact_ids": list(r.contact_ids),
                     "melee_with_target": bool((f := facts.get((r.actor_id, rows[r.actor_id]["target_id"]))) and f.melee_eligible)}
                     for r in receipts]}
        except SpatialError as exc:
            batch = {"legal": False, "reason": str(exc)}
        report["stepwise"] = {"model": model, "results": results, "final_batch": batch, "waves": waves,
            "wall_latency_s": sum(w["wall_s"] for w in waves),
            "legal_first_attempt": sum(1 for r in results if r["attempts"][0].get("validation") == "OK"),
            "accepted": sum(1 for r in results if r["accepted"]), "combatants": len(results),
            "tool_calls": sum(len(a["tool_calls"]) for r in results for a in r["attempts"]),
            "input_tokens": sum(a["input_tokens"] for r in results for a in r["attempts"]),
            "output_tokens": sum(a["output_tokens"] for r in results for a in r["attempts"]),
            "latency_s": sum(a["latency_s"] for r in results for a in r["attempts"])}  # summed model time, not wall time
        sw = report["stepwise"]
        print("STEPWISE", json.dumps({k: sw[k] for k in ("model", "accepted", "legal_first_attempt", "combatants",
              "tool_calls", "input_tokens", "output_tokens", "latency_s", "wall_latency_s")}))
        print("WAVES", json.dumps([{"wave": w["wave"], "actors": [a[-2:] for a in w["actors"]], "deferred": [a[-2:] for a in w.get("deferred", [])], "wall_s": round(w["wall_s"], 1)} for w in waves]))
        for r in results:
            print(r["actor_id"], "->", r["target_id"], "accepted" if r["accepted"] else "FAILED",
                  [a["validation"] for a in r["attempts"]], "slot", r.get("goal_slot"), r.get("destination"))
        print("FINAL BATCH", json.dumps(batch)[:500])
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    if "stepwise" in report:
        starts = {a["actor_id"]: a for a in context["collective_tactics"]["actors"]}
        drawn = []
        for r in report["stepwise"]["results"]:
            a = starts[r["actor_id"]]
            row = {"actor_id": r["actor_id"], "target_id": r["target_id"], "footprint_ft": a["footprint_ft"],
                   "start_ft": a["position_ft"]}
            if r["accepted"]:
                row["movement"] = {"destination": r["destination"]}
                row["python_path_points"] = [a["position_ft"], *r["waypoints"], r["destination"]]
                row["validate_order"] = "OK"
            drawn.append(row)
        svg(context, {"actors": drawn}, out / "movements_stepwise.svg")
    svg(context, report, out / "movements.svg")
    for r in report["actors"]:
        print(r["actor_id"], "->", r.get("target_id"), "llm", r.get("llm_distance_ft"), "python",
              None if r.get("python_distance_ft") is None else round(r["python_distance_ft"], 3),
              "allow", r["allowance_ft"], r.get("validate_order"))
    print("BATCH", json.dumps(report["batch"], default=str)[:600])
    print("LATENCY_S", report["latency_s"], "USAGE", report["usage"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
