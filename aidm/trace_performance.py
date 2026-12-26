"""Owner-operated, read-only timing analysis of HTML trace sessions (DES-035.8.1).

Reads the `summary.json` and `comment-*.html` pages that the HTML trace already wrote. No engine, SQL connection,
provider call, game state or credential is involved, and nothing is written except the optional report files.

It separates what the provider took from what the application took, and lists each model task's calls, tokens and
time, so a performance statement about a session can be checked by anyone holding that session's folder.

    python -m aidm.trace_performance <trace session folder> [--json out.json] [--markdown out.md]

Definitions (all in seconds unless stated):
  wall          the worker's duration for the operation (`duration_ms` in summary.json)
  model_wall    time during which at least one recorded model call was in flight (overlapping calls counted once)
  model_sum     the provider time of every recorded model call added together (more than model_wall when calls overlap)
  app           wall - model_wall: application processing, including trace capture, plus any model call the build did not
                record. Builds before DES-035.8.1 did not record the per-combatant movement-step calls; `plan_gap`
                shows that case: time on a side-plan thread outside any recorded model call.
"""
from __future__ import annotations

import argparse
from html import unescape
import json
from pathlib import Path
import re
import statistics

_ROW = re.compile(r'<details class="call (llm|python)" style="margin-left:([\d.]+)rem"><summary><b>(\d+)\. (.*?)</b>'
                  r'<span>(?:LLM|Python) · \+([\d.]+) ms(?: · ([\d.]+) ms)? · (.*?)</span></summary>')
_SHORT = re.compile(r"<h4>(.*?)</h4><pre>(.*?)</pre>", re.S)
_LONG = re.compile(r"<details class='payload'><summary>Expand (.*?) \(\d+ characters\)</summary><pre>(.*?)</pre></details>", re.S)
_SECTION = re.compile(r'<section id="comment-(\d+)"[^>]*>(.*?)</section>', re.S)
_LABEL = re.compile(r"^LLM (\S+) · attempt (\d+)$")
STAGES = {"CombatConversationAgent.interpret": "interpret", "independent_orders": "side_plans",
          "resolve_routes": "movement_stage", "BatchModifierLedger.prepare_round": "round_assessment",
          "CombatSessionService._execute_managed_round": "execution", "CombatSessionService._result": "result"}


def _json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return {}


def read_rows(page):
    """Every call row of one comment page: kind, depth, label, start/elapsed (ms), thread and its payload sections."""
    section = _SECTION.search(page)
    body = section.group(2) if section else page
    marks = list(_ROW.finditer(body))
    flow_end = body.find("</div><h3>Position graph")
    rows = []
    for i, m in enumerate(marks):
        text = body[m.end():marks[i + 1].start() if i + 1 < len(marks) else (flow_end if flow_end >= 0 else len(body))]
        sections = {a: unescape(b) for a, b in _SHORT.findall(text)}
        sections.update({a: unescape(b) for a, b in _LONG.findall(text)})
        rows.append({"n": int(m.group(3)), "kind": m.group(1), "depth": round(float(m.group(2)) / 1.25),
                     "label": unescape(m.group(4)), "start_ms": float(m.group(5)),
                     "elapsed_ms": float(m.group(6)) if m.group(6) else None, "thread": unescape(m.group(7)),
                     "sections": sections})
    return rows


def model_calls(rows):
    """One record per recorded model call (a row that was sent), with tokens when the response carried them."""
    calls = []
    for r in rows:
        label = _LABEL.match(r["label"]) if r["kind"] == "llm" else None
        if label is None:
            continue
        meta = _json(r["sections"].get("Call metadata"))
        receipt = _json(r["sections"].get("Provider receipt"))
        response = _json(r["sections"].get("llm.debug.response"))
        decoded = response.get("decoded_response") if isinstance(response.get("decoded_response"), dict) else \
            _json(response.get("raw_response_body"))
        usage = decoded.get("usage") if isinstance(decoded, dict) and isinstance(decoded.get("usage"), dict) else {}
        elapsed = r["elapsed_ms"] if r["elapsed_ms"] is not None else receipt.get("provider_elapsed_ms")
        status = (decoded.get("status") if isinstance(decoded, dict) else None) or receipt.get("provider_status")
        calls.append({
            "task": label.group(1), "attempt": int(label.group(2)), "thread": r["thread"],
            "start_s": r["start_ms"] / 1000, "duration_s": (elapsed or 0) / 1000,
            "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
            "cached_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens"),
            "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
            "status": status, "step_round": meta.get("step_round"), "actor_id": meta.get("actor_id"),
            "failed": "llm.debug.parse_failure" in r["sections"]})
    return calls


def _union(intervals):
    total, end = 0.0, None
    for a, b in sorted(intervals):
        if end is None or a > end:
            total, end = total + (b - a), b
        elif b > end:
            total, end = total + (b - end), b
    return total


def _plan_gap(rows, calls):
    """Largest time, over side-plan threads, outside any recorded model call on that thread."""
    gaps = []
    for thread in {r["thread"] for r in rows if r["thread"].startswith("combat-plan")}:
        mine = [r for r in rows if r["thread"] == thread]
        span = max(r["start_ms"] + (r["elapsed_ms"] or 0) for r in mine) - min(r["start_ms"] for r in mine)
        gaps.append(span / 1000 - sum(c["duration_s"] for c in calls if c["thread"] == thread))
    return max(gaps) if gaps else 0.0


def analyze_comment(summary, rows):
    calls = model_calls(rows)
    wall = (summary.get("duration_ms") or 0) / 1000
    model_wall = _union([(c["start_s"], c["start_s"] + c["duration_s"]) for c in calls])
    stages = {}
    for r in rows:
        name = STAGES.get(r["label"])
        if name and r["elapsed_ms"] is not None:
            stages[name] = max(stages.get(name, 0.0), r["elapsed_ms"] / 1000)
    human = [r["elapsed_ms"] / 1000 for r in rows if r["label"] == "ask_plan" and not r["thread"].startswith("combat-plan")
             and r["elapsed_ms"] is not None]
    if human:
        stages["human_plan"] = sum(human)
    narration = sum(c["duration_s"] for c in calls if c["task"] == "CB-05")
    if narration:
        stages["narration"] = narration
    recorded_step = any(c["task"] == "CB-02S" for c in calls)
    return {
        "comment_id": summary.get("comment_id"), "operation": summary.get("operation"), "outcome": summary.get("outcome"),
        "http_status": summary.get("http_status"), "worker_outcome": summary.get("worker_outcome"),
        "is_round": any(r["label"] == "CombatSessionService._declare" for r in rows),
        "wall_s": wall, "http_s": (summary.get("http_elapsed_ms") or 0) / 1000,
        "model_calls": len(calls), "model_wall_s": model_wall, "model_sum_s": sum(c["duration_s"] for c in calls),
        "app_s": max(wall - model_wall, 0.0), "stages": stages, "step_calls_recorded": recorded_step,
        "plan_gap_s": 0.0 if recorded_step else _plan_gap(rows, calls),
        "tasks": [f'{c["task"]}#{c["attempt"]}' for c in calls],
        "incomplete": [c["task"] for c in calls if c["status"] == "incomplete"],
        "failed_calls": sum(c["failed"] for c in calls), "omitted_rows": summary.get("omitted"),
        "calls": calls}


def percentile(values, q):
    values = sorted(values)
    if not values:
        return None
    k = (len(values) - 1) * q
    low = int(k)
    return values[low] + (values[min(low + 1, len(values) - 1)] - values[low]) * (k - low)


def fit_latency(calls):
    """Least squares: duration = fixed + per_output_token * output_tokens, over calls that report output tokens."""
    pts = [(c["output_tokens"], c["duration_s"]) for c in calls if c["output_tokens"] is not None and c["status"] != "incomplete"]
    if len(pts) < 3:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in pts) / sxx
    fixed = my - slope * mx
    ss_res = sum((y - (fixed + slope * x)) ** 2 for x, y in pts)
    ss_tot = sum((y - my) ** 2 for y in ys)
    return {"calls": len(pts), "fixed_s": fixed, "s_per_output_token": slope, "r_squared": 1 - ss_res / ss_tot if ss_tot else 1.0}


def per_task(calls):
    out = {}
    for task in sorted({c["task"] for c in calls}):
        mine = [c for c in calls if c["task"] == task]
        durations = [c["duration_s"] for c in mine]
        total = lambda key: sum(c[key] or 0 for c in mine)
        out[task] = {"calls": len(mine), "sum_s": sum(durations), "mean_s": statistics.fmean(durations),
                     "median_s": statistics.median(durations), "p95_s": percentile(durations, 0.95), "max_s": max(durations),
                     "input_tokens": total("input_tokens"), "cached_tokens": total("cached_tokens"),
                     "output_tokens": total("output_tokens"), "reasoning_tokens": total("reasoning_tokens"),
                     "incomplete": sum(c["status"] == "incomplete" for c in mine), "failed": sum(c["failed"] for c in mine)}
    return out


def _summary(folder):
    path = Path(folder) / "summary.json"
    return _json(path.read_text(encoding="utf-8")) if path.exists() else {}


def _comments(folder):
    comments = []
    for row in _summary(folder).get("comments", []):
        page = Path(folder) / (row.get("file") or "")
        if page.is_file():
            comments.append(analyze_comment(row, read_rows(page.read_text(encoding="utf-8"))))
    return comments


def analyze_session(folder):
    folder = Path(folder)
    summary = _summary(folder)
    comments = _comments(folder)
    calls = [c for k in comments for c in k["calls"]]
    rounds = [k for k in comments if k["is_round"]]
    walls = [k["wall_s"] for k in rounds]
    app = [max(k["app_s"] - k["plan_gap_s"], 0.0) for k in rounds]      # application time; the plan gap is model time
    reasoning = sum(c["reasoning_tokens"] or 0 for c in calls)
    output = sum(c["output_tokens"] or 0 for c in calls)
    fit = fit_latency(calls)
    return {
        "session": summary.get("trace_session") or folder.name, "comments": len(comments), "rounds": len(rounds),
        "round_wall_s": {"mean": statistics.fmean(walls) if walls else None, "median": percentile(walls, 0.5),
                         "p95": percentile(walls, 0.95), "max": max(walls) if walls else None},
        "round_app_s": {"median": percentile(app, 0.5), "max": max(app, default=None)},
        "deadline_hits": [k["comment_id"] for k in comments if k["http_status"] == 504],
        "incomplete_calls": [(k["comment_id"], t) for k in comments for t in k["incomplete"]],
        "rows_omitted": {k["comment_id"]: k["omitted_rows"] for k in comments if k["omitted_rows"]},
        "tasks": per_task(calls), "latency_fit": fit,
        "reasoning_share_of_output": reasoning / output if output else None,
        "reasoning_seconds_estimate": reasoning * fit["s_per_output_token"] if fit else None,
        "model_seconds": sum(c["duration_s"] for c in calls),
        "per_comment": [{k: v for k, v in c.items() if k != "calls"} for c in comments]}


def render_markdown(result):
    f = lambda v, d=1: "–" if v is None else f"{v:.{d}f}"
    out = [f'# Trace performance: {result["session"]}', "",
           f'{result["comments"]} comments, {result["rounds"]} combat rounds. Round wall time (s): mean {f(result["round_wall_s"]["mean"])}, '
           f'median {f(result["round_wall_s"]["median"])}, p95 {f(result["round_wall_s"]["p95"])}, max {f(result["round_wall_s"]["max"])}. '
           f'Application time per round (s, outside model calls and the plan gap): median {f(result["round_app_s"]["median"], 2)}, max {f(result["round_app_s"]["max"], 2)}.', ""]
    if result["deadline_hits"]:
        out += [f'HTTP deadline (504) hit in comments: {", ".join(map(str, result["deadline_hits"]))}.', ""]
    if result["incomplete_calls"]:
        out += ["Responses that ran out of output budget: " + ", ".join(f"c{c} {t}" for c, t in result["incomplete_calls"]) + ".", ""]
    if result["rows_omitted"]:
        out += ["Trace rows dropped by the page limit: " + ", ".join(f"c{c}: {n}" for c, n in result["rows_omitted"].items()) + ".", ""]
    out += ["| task | calls | sum s | mean s | median s | p95 s | max s | input | cached | output | reasoning | incomplete |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for t, s in sorted(result["tasks"].items(), key=lambda kv: -kv[1]["sum_s"]):
        out.append(f'| {t} | {s["calls"]} | {f(s["sum_s"])} | {f(s["mean_s"], 2)} | {f(s["median_s"], 2)} | {f(s["p95_s"], 2)} | {f(s["max_s"], 2)} | '
                   f'{s["input_tokens"]} | {s["cached_tokens"]} | {s["output_tokens"]} | {s["reasoning_tokens"]} | {s["incomplete"]} |')
    fit = result["latency_fit"]
    if fit:
        out += ["", f'Latency model over {fit["calls"]} calls: {fit["fixed_s"]:.2f} s + {fit["s_per_output_token"] * 1000:.2f} ms per output token '
                    f'(R² {fit["r_squared"]:.2f}). Reasoning is {100 * (result["reasoning_share_of_output"] or 0):.0f}% of output tokens, '
                    f'about {f(result["reasoning_seconds_estimate"], 0)} of {f(result["model_seconds"], 0)} model seconds.']
    out += ["", "| comment | op | wall s | model wall s | model sum s | app s | calls | plan gap s | stages (s) |", "|---|---|---|---|---|---|---|---|---|"]
    for k in result["per_comment"]:
        stages = ", ".join(f"{n} {v:.1f}" for n, v in k["stages"].items())
        out.append(f'| {k["comment_id"]} | {k["operation"]}{"*" if k["is_round"] else ""} | {f(k["wall_s"])} | {f(k["model_wall_s"])} | '
                   f'{f(k["model_sum_s"])} | {f(k["app_s"], 2)} | {k["model_calls"]} | {f(k["plan_gap_s"])} | {stages} |')
    out += ["", "`*` combat round. `plan gap`: time on a side-plan thread outside any recorded model call (movement-step model calls in "
                "builds before DES-035.8.1, which did not record them)."]
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", nargs="+", help="trace session folder(s) holding summary.json and comment-*.html")
    parser.add_argument("--json", help="write the full analysis as JSON")
    parser.add_argument("--markdown", help="write the tables as Markdown (printed when omitted)")
    args = parser.parse_args(argv)
    results = [analyze_session(folder) for folder in args.folder]
    if args.json:
        Path(args.json).write_text(json.dumps(results[0] if len(results) == 1 else results, indent=1), encoding="utf-8")
    text = "\n".join(render_markdown(result) for result in results)
    if len(results) > 1:
        pooled = fit_latency([c for folder in args.folder for k in _comments(folder) for c in k["calls"]])
        if pooled:
            text += (f'\nAll {len(results)} sessions together: {pooled["fixed_s"]:.2f} s + {pooled["s_per_output_token"] * 1000:.2f} ms per '
                     f'output token over {pooled["calls"]} calls (R² {pooled["r_squared"]:.2f}).\n')
    if args.markdown:
        Path(args.markdown).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
