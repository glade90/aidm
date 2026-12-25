"""Run base and build on the same recorded requests, turn about, and measure the difference (AIDM-DES-035.8.1).

Each repeat of each case is a pair: one base call and one build call, back to back, in a seeded random order, one call
at a time. Provider speed drifts through the day and thinking length varies from call to call, so pairs and repeats
are what make a difference believable. The reported saving is the mean over pairs of (base seconds - build seconds);
its 95% range is a bootstrap that resamples cases, not calls, because repeats of one case are not independent evidence.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import random
import re
import statistics
import threading
from time import perf_counter
from urllib.error import HTTPError
from uuid import uuid4

from aidm.trace_performance import percentile

from .cases import PROMPT_NAMES, answer_text, usage_of
from .checks import judge
from .tweaks import cost_usd, describe, prepare

CALL_TIMEOUT_S = 60             # long enough to measure a slow answer the application would have abandoned
MAX_CALLS, MAX_SPEND_USD, MAX_REPEATS = 600, 5.0, 20
FATAL_HTTP = {400, 401, 403, 404, 422}
ARMS = ("base", "build")
_KEY = re.compile(r"sk-[A-Za-z0-9_*.\-]+")


class RunError(ValueError):
    pass


def results_root():
    """Beside the application's own trace folder, outside the repository."""
    base = Path(os.environ["LOCALAPPDATA"]) / "AIDM" if os.environ.get("LOCALAPPDATA") else Path.home() / ".local/state/aidm"
    return base / "diagnostics" / "prompt-lab"


def worst_cost(body):
    """An upper bound for one call: about 2.5 characters per token in, the whole ceiling out."""
    tokens = len(json.dumps(body, ensure_ascii=False)) / 2.5
    return cost_usd(body["model"], {"input_tokens": tokens, "cached_tokens": 0, "cache_write_tokens": tokens,
                                    "output_tokens": body.get("max_output_tokens") or 4096})


def recorded_cost(case):
    return cost_usd(case.body["model"], case.recorded) if case.recorded["input_tokens"] else worst_cost(case.body)


def app_timeout_s(case):
    """The per-call socket limit the live application uses for this prompt."""
    return 15 if case.prompt in ("CB-02 hostile", "CB-06") else 10


def _explain(exc, key):
    """(short reason, stop the run?) for a failed call. Never contains the credential."""
    if isinstance(exc, HTTPError):
        detail = ""
        if exc.code not in (401, 403):
            try:
                detail = str(json.loads(exc.read(20000))["error"]["message"])[:300]
            except Exception:
                detail = ""
        words = {401: "the provider refused the API key", 403: "the provider refused access",
                 429: "rate or quota limit at the provider"}.get(exc.code, "")
        text = f"HTTP {exc.code} {words or detail}".strip()
    else:
        text = "timed out" if isinstance(exc, TimeoutError) or "timed out" in str(exc) else type(exc).__name__
    text = _KEY.sub("[key]", text.replace(key, "[key]") if key else text)
    return text, isinstance(exc, HTTPError) and exc.code in FATAL_HTTP


class Experiment:
    """One run. `send(payload bytes, key, timeout)` is the application's own transport, or a stand-in for practice."""

    def __init__(self, cases, tweaks, *, send, key, repeats=3, max_calls=200, spend_cap=0.50, label="", issue="", notes="",
                 trace="", source=None, practice=False, root=None, seed=None):
        if not cases:
            raise RunError("Choose at least one recorded call")
        if len({c.prompt for c in cases}) != 1:
            raise RunError("Test one prompt at a time")
        if type(repeats) is not int or not 1 <= repeats <= MAX_REPEATS:
            raise RunError(f"Repeats must be from 1 to {MAX_REPEATS}")
        if type(max_calls) is not int or not 2 <= max_calls <= MAX_CALLS:
            raise RunError(f"The call limit must be from 2 to {MAX_CALLS}")
        if type(spend_cap) not in (int, float) or not 0 < spend_cap <= MAX_SPEND_USD:
            raise RunError(f"The spend limit must be above 0 and at most ${MAX_SPEND_USD:.2f}")
        self.cases, self.tweaks = {c.id: c for c in cases}, tweaks
        self.prepared = {(c.id, arm): prepare(c, tweaks if arm == "build" else {}) for c in cases for arm in ARMS}
        if any(worst_cost(p.body) is None for p in self.prepared.values()):
            raise RunError("No listed price for this trace's model, so the spend limit could not be kept")
        if len(cases) * repeats * 2 > max_calls:
            raise RunError(f"{len(cases)} calls x {repeats} repeats x 2 is {len(cases) * repeats * 2} calls, "
                           f"above the limit of {max_calls}")
        self._send, self._key = send, key
        self.repeats, self.max_calls, self.spend_cap = repeats, max_calls, spend_cap
        self.seed = seed if seed is not None else random.randrange(1 << 30)
        self.practice, self.prompt = practice, cases[0].prompt
        self.id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:6]
        self.folder = Path(root or results_root()) / self.id
        self.meta = {"id": self.id, "label": label[:40], "issue": issue[:200], "notes": notes[:500], "prompt": self.prompt,
                     "prompt_name": PROMPT_NAMES.get(self.prompt, ""), "tweaks": tweaks, "solution": describe(tweaks),
                     "trace": trace, "model": cases[0].body["model"], "repeats": repeats, "cases": len(cases),
                     "practice": practice, "seed": self.seed, "source": source or {},
                     "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        self.calls, self.spent, self.state, self.message = [], 0.0, "READY", ""
        self._stop, self._lock, self._thread = threading.Event(), threading.Lock(), None

    @property
    def planned(self):
        return len(self.cases) * self.repeats * 2

    def start(self):
        self.state = "RUNNING"
        self._thread = threading.Thread(target=self._run, name="prompt-lab", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def join(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    def _schedule(self):
        rng = random.Random(self.seed)
        for repeat in range(1, self.repeats + 1):
            order = list(self.cases)
            rng.shuffle(order)
            for case_id in order:
                arms = list(ARMS)
                rng.shuffle(arms)
                for arm in arms:
                    yield case_id, repeat, arm

    def _run(self):
        errors, state, message = 0, "FINISHED", ""
        try:
            self.folder.mkdir(parents=True, mode=0o700)
            for case_id, repeat, arm in self._schedule():
                if self._stop.is_set():
                    state, message = "STOPPED", "Stopped by you; the results cover the finished pairs."
                    break
                body = self.prepared[case_id, arm].body
                if self.spent + worst_cost(body) > self.spend_cap:
                    state, message = "STOPPED", f"Spend limit of ${self.spend_cap:.2f} reached; the results cover the finished pairs."
                    break
                call, fatal = self._call(self.cases[case_id], repeat, arm)
                with self._lock:
                    self.calls.append(call)
                    self.spent += call["cost_usd"]
                with open(self.folder / "calls.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(call, ensure_ascii=False) + "\n")
                errors = errors + 1 if call["error"] else 0
                if fatal or errors >= 3:
                    state = "FAILED"
                    message = (f"The provider refused the {arm} request: {call['error']}" if fatal
                               else f"Three calls in a row failed: {call['error']}")
                    break
        except Exception as exc:                        # a local fault; keep what was measured and say so
            state, message = "FAILED", f"The harness stopped: {type(exc).__name__}"
        self.meta["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            saved = {**self.report(), "state": state, "message": message}
            (self.folder / "run.json").write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            message = f"{message} The result file could not be saved ({type(exc).__name__}).".strip()
        self.state, self.message = state, message

    def _call(self, case, repeat, arm):
        prepared = self.prepared[case.id, arm]
        payload = json.dumps(prepared.body, separators=(",", ":")).encode("utf-8")
        call = {"case": case.id, "comment": case.comment, "repeat": repeat, "arm": arm, "error": None,
                "started_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds")}
        fatal, began = False, perf_counter()
        try:
            reply = self._send(payload, self._key, CALL_TIMEOUT_S)
            seconds = perf_counter() - began
        except Exception as exc:
            seconds = perf_counter() - began
            call["error"], fatal = _explain(exc, self._key)
            reply = {}
        call["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        usage, status, text = usage_of(reply), reply.get("status"), answer_text(reply)
        call.update(seconds=round(seconds, 3), status=status, **usage, over_app_timeout=seconds > app_timeout_s(case),
                    effort=(reply.get("reasoning") or {}).get("effort"), answer=text)
        # A refused request is not billed. A lost one might have been, so it counts at its upper bound.
        call["cost_usd"] = (cost_usd(prepared.body["model"], usage) if usage["input_tokens"]
                            else 0.0 if fatal else worst_cost(prepared.body))
        if call["error"]:
            call["check"] = {"usable": None, "reason": "CALL_FAILED", "same": None, "summary": ""}
        else:
            try:
                text = prepared.restore(text) if status == "completed" else text
                call["check"] = judge(case, text, status)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                call["check"] = {"usable": False, "reason": f"COULD_NOT_RESTORE ({type(exc).__name__})", "same": None,
                                 "summary": ""}
        return call, fatal

    def report(self, with_answers=True):
        with self._lock:
            calls = list(self.calls)
        shown = calls if with_answers else [{k: v for k, v in c.items() if k != "answer"} for c in calls]
        return {**self.meta, "state": self.state, "message": self.message, "planned": self.planned,
                "spent_usd": self.spent, "spend_cap": self.spend_cap, "calls": shown, "result": summarize(calls)}


# ---- statistics ----------------------------------------------------------------------------------------------------

def _arm(calls):
    ok = [c for c in calls if not c["error"]]
    if not ok:
        return {"n": 0, "failed": len(calls)}
    secs = [c["seconds"] for c in ok]
    checked = [c for c in ok if c["check"]["usable"] is not None]
    compared = [c for c in ok if c["check"]["same"] is not None]
    first = [c["cost_usd"] for c in ok if c["repeat"] == 1]
    mean = lambda key: statistics.fmean(c[key] for c in ok)
    return {"n": len(ok), "failed": len(calls) - len(ok), "mean_s": statistics.fmean(secs),
            "median_s": statistics.median(secs), "p95_s": percentile(secs, 0.95), "max_s": max(secs),
            "input_tokens": mean("input_tokens"), "cached_tokens": mean("cached_tokens"),
            "cache_write_tokens": mean("cache_write_tokens"), "output_tokens": mean("output_tokens"),
            "reasoning_tokens": mean("reasoning_tokens"), "cost_usd": mean("cost_usd"),
            "first_pass_cost_usd": statistics.fmean(first) if first else None,
            "ran_out": sum(c["status"] == "incomplete" for c in ok), "over_app_timeout": sum(c["over_app_timeout"] for c in ok),
            "checked": len(checked), "usable": sum(bool(c["check"]["usable"]) for c in checked),
            "compared": len(compared), "same": sum(bool(c["check"]["same"]) for c in compared)}


def summarize(calls, resamples=4000):
    arms = {a: _arm([c for c in calls if c["arm"] == a]) for a in ARMS}
    halves = {}
    for c in calls:
        if not c["error"]:
            halves.setdefault((c["case"], c["repeat"]), {})[c["arm"]] = c
    by_case = {}
    for (case, _), pair in sorted(halves.items()):
        if len(pair) == 2:
            by_case.setdefault(case, []).append((pair["base"]["seconds"], pair["build"]["seconds"]))
    pairs = [p for v in by_case.values() for p in v]
    result = {"arms": arms, "pairs": len(pairs), "cases": len(by_case)}
    if not pairs:
        return {**result, "verdict": "NO_PAIRS", "words": "No finished base and build pair yet."}
    base, build = statistics.fmean(p[0] for p in pairs), statistics.fmean(p[1] for p in pairs)
    saving = base - build
    low = high = None
    if len(by_case) >= 4:
        rng, groups, means = random.Random(1), list(by_case.values()), []
        for _ in range(resamples):
            picked = [p for g in rng.choices(groups, k=len(groups)) for p in g]
            means.append(statistics.fmean(a - b for a, b in picked))
        low, high = percentile(means, 0.025), percentile(means, 0.975)
    result.update(base_s=base, build_s=build, saving_s=saving, saving_pct=saving / base if base else None,
                  low_s=low, high_s=high)
    if low is None:
        verdict, words = "INDICATIVE", "Fewer than 4 different recorded calls: treat this as a first look, not a result."
    elif low > 0:
        verdict, words = "FASTER", "The build is faster; the whole 95% range is above zero."
    elif high < 0:
        verdict, words = "SLOWER", "The build is slower; the whole 95% range is below zero."
    else:
        verdict, words = "UNCLEAR", "No clear time difference: the 95% range includes zero."
    a, b = arms["base"], arms["build"]
    if a.get("checked") and b.get("checked") and b["usable"] / b["checked"] < a["usable"] / a["checked"]:
        words += " The build gave fewer usable answers than base."
    return {**result, "verdict": verdict, "words": words}


# ---- saved runs and spreadsheet rows -------------------------------------------------------------------------------

def saved_runs(root=None):
    """Every finished run on this computer, oldest first; unreadable files are skipped."""
    found = []
    root = Path(root or results_root())
    for path in sorted(root.glob("*/run.json")) if root.is_dir() else ():
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(run, dict) and run.get("id") == path.parent.name:
                found.append(run)
        except (OSError, ValueError):
            continue
    return found


SHEET = ["Test number", "Issue", "Attempt", "Prompt id", "Solution", "Time start base (s)", "Time finish base (s)",
         "Time start fix (s)", "Time finish fix (s)", "Base duration (s)", "Fix duration (s)", "Savings (s)", "Savings %",
         "Estimated saving (s)", "Test branch", "Decision", "Notes"]


def _cell(value):
    """Text a spreadsheet will not run as a formula."""
    return "'" + value if isinstance(value, str) and value[:1] in "=+-@\t\r" and value else value


def sheet_csv(runs):
    """One row per run in the owner's spreadsheet columns. Attempt counts live runs of the same test."""
    out, seen = io.StringIO(), {}
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(SHEET)
    for run in runs:
        r, label = run["result"], run["label"] or "(no number)"
        kind = (label, run["practice"])
        seen[kind] = seen.get(kind, 0) + 1
        if not r["pairs"]:
            continue
        a, b = r["arms"]["base"], r["arms"]["build"]
        spread = (f"95% range {r['low_s']:.2f} to {r['high_s']:.2f} s" if r["low_s"] is not None else "too few calls for a range")
        notes = (("SIMULATED PRACTICE RUN, NOT EVIDENCE. " if run["practice"] else "")
                 + f"{r['pairs']} pairs over {r['cases']} recorded calls; {spread}. Usable base {a['usable']}/{a['checked']}, "
                 f"fix {b['usable']}/{b['checked']}. Ran out of room base {a['ran_out']}, fix {b['ran_out']}. "
                 f"Thinking tokens {a['reasoning_tokens']:.0f} to {b['reasoning_tokens']:.0f}. {run['state'].lower()}. "
                 f"Run {run['id']}. {run['notes']}").strip()
        writer.writerow([_cell(x) for x in (
            label, run.get("issue", ""), seen[kind], run["prompt"], run["solution"], 0, round(r["base_s"], 3), 0,
            round(r["build_s"], 3), round(r["base_s"], 3), round(r["build_s"], 3), round(r["saving_s"], 3),
            f"{r['saving_pct']:.1%}" if r["saving_pct"] is not None else "", "", run["source"].get("branch", ""),
            "Not decided", notes)])
    return "\ufeff" + out.getvalue()


CALL_FIELDS = ["case", "comment", "repeat", "arm", "started_at", "finished_at", "seconds", "status", "error", "usable",
               "reason", "same_decision", "input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens",
               "reasoning_tokens", "cost_usd", "over_app_timeout", "summary"]


def calls_csv(run):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CALL_FIELDS)
    for c in run["calls"]:
        row = {**c, **c["check"], "same_decision": c["check"]["same"]}
        writer.writerow([_cell(row.get(k)) for k in CALL_FIELDS])
    return "\ufeff" + out.getvalue()
