"""The prompt lab's local web server (AIDM-DES-035.8.1).

Loopback only. Every request must name this host, and every change must carry the page's own header, so another site
open in the same browser cannot start a paid run. The provider key is read from the environment when a run starts; it
is never sent to the page, logged or written to a result.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from time import sleep
from urllib.parse import quote
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from aidm.config import ConfigError, load_config
from aidm.versioning import _git, get_build_identity

from .cases import PROMPT_NAMES, cases_from_page, list_sessions, load_folder
from .checks import judge
from .runner import (MAX_CALLS, MAX_REPEATS, MAX_SPEND_USD, Experiment, RunError, calls_csv, recorded_cost,
                     results_root, saved_runs, sheet_csv, worst_cost)
from .tweaks import EFFORTS, PRESETS, PRICES, STRUCTURAL, VERBOSITY, TweakError, clean, describe, prepare

STATIC = Path(__file__).with_name("static")
ASSETS = {"index.html": "text/html", "prompt-lab.mjs": "text/javascript", "prompt-lab.css": "text/css"}
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
           "Content-Security-Policy": "default-src 'self'; img-src data:; frame-ancestors 'none'"}
MAX_JSON, MAX_PAGE, KEPT_TRACES = 400_000, 64 * 1024 * 1024, 6
KEY_NAME = "OPENAI_API_KEY"


def trace_root():
    return results_root().with_name("turn-traces")


def provider_key():
    """The configured key, or None. Development configuration only, as for every other owner-run live tool."""
    try:
        settings = load_config(optional_secrets=(KEY_NAME,))
        return settings.get_secret(KEY_NAME) if settings.mode == "development" else None
    except (ConfigError, KeyError, ValueError):
        return None


def _prune(value, schema):
    """Keep only what a schema allows, so a practice answer has the format the tweak asked for."""
    if isinstance(value, dict) and schema.get("properties"):
        return {k: _prune(v, schema["properties"][k]) for k, v in value.items() if k in schema["properties"]}
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [_prune(v, schema["items"]) for v in value]
    return value


def practice_sender(cases, tweaks, speed=40):
    """A stand-in provider: the recorded answers, with made-up timing. Its numbers mean nothing outside a rehearsal."""
    answers = {json.dumps(prepare(c, t).body["input"]): c for c in cases for t in ({}, tweaks)}

    def send(payload, key, timeout):
        body = json.loads(payload)
        recorded = answers[json.dumps(body["input"])].recorded
        thinking = int((recorded["reasoning_tokens"] or 100) * {"none": 0, "low": 0.4}.get((body.get("reasoning") or {}).get("effort"), 1))
        text = recorded["answer"]
        schema = ((body.get("text") or {}).get("format") or {}).get("schema")
        if schema and text:
            try:
                text = json.dumps(_prune(json.loads(text), schema), separators=(",", ":"))
            except ValueError:
                pass
        out = thinking + len(text) // 4
        full = text and recorded["status"] == "completed" and out <= body.get("max_output_tokens", 4096)
        sleep((0.65 + 0.0051 * out) / speed)
        return {"status": "completed" if full else "incomplete", "reasoning": body.get("reasoning") or {"effort": "medium"},
                "output": [{"type": "message", "content": [{"type": "output_text", "text": text if full else ""}]}],
                "usage": {"input_tokens": len(payload) // 4, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                          "output_tokens": out, "output_tokens_details": {"reasoning_tokens": thinking}}}
    return send


def create_app(*, traces=None, results=None, practice=False, send=None, key=provider_key):
    from aidm.combat.live_policy import _post_json      # the application's own transport, so timing is like for like
    app = FastAPI(title="AIDM prompt lab", docs_url=None, redoc_url=None, openapi_url=None)
    traces, results = Path(traces or trace_root()), Path(results or results_root())
    opened, state = {}, {"run": None}
    root = Path(__file__).resolve().parents[2]

    def source():
        build = get_build_identity(root).as_dict()
        return {"branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD") or "", "sha": build["source_sha"], "dirty": build["dirty"]}

    def answer(value, status=200):
        return JSONResponse(value, status_code=status, headers=HEADERS)

    def refuse(message, status=400):
        return answer({"error": message}, status)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return refuse("This page is only served to this computer", 403)
        if request.method != "GET" and request.headers.get("x-aidm-prompt-lab") != "1":
            return refuse("Missing page header", 403)
        return await call_next(request)

    async def body_of(request, limit=MAX_JSON):
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise RunError("That is too large")
            chunks.append(chunk)
        return b"".join(chunks)

    async def json_of(request):
        try:
            value = json.loads(await body_of(request))
        except ValueError as exc:
            raise exc if isinstance(exc, RunError) else RunError("Invalid request") from None
        if not isinstance(value, dict):
            raise RunError("Invalid request")
        return value

    def keep(token, name, cases):
        opened.pop(token, None)
        opened[token] = {"name": name, "cases": cases}
        while len(opened) > KEPT_TRACES:
            opened.pop(next(iter(opened)))

    def show(token):
        trace, prompts = opened[token], {}
        for c in trace["cases"]:
            r, check = c.recorded, judge(c, c.recorded["answer"], c.recorded["status"])
            group = prompts.setdefault(c.prompt, {"prompt": c.prompt, "name": PROMPT_NAMES.get(c.prompt, ""), "task": c.task,
                "instructions": c.body.get("instructions") or "", "one_text": True, "ceiling": c.body.get("max_output_tokens"),
                "effort": r["effort"], "model": c.body["model"], "structural": [k for k, v in STRUCTURAL.items() if c.prompt in v[1]],
                "cases": []})
            group["one_text"] &= group["instructions"] == (c.body.get("instructions") or "")
            group["cases"].append({"id": c.id, "comment": c.comment, "attempt": c.attempt, "seconds": r["duration_s"],
                "status": r["status"], "input_tokens": r["input_tokens"], "reasoning_tokens": r["reasoning_tokens"],
                "output_tokens": r["output_tokens"], "usable": check["usable"], "reason": check["reason"],
                "summary": check["summary"][:160]})
        return {"trace": token, "name": trace["name"], "prompts": sorted(prompts.values(), key=lambda p: p["prompt"])}

    def chosen(request):
        trace = opened.get(request.get("trace"))
        if trace is None:
            raise RunError("Open the trace again")
        wanted = request.get("cases")
        if not isinstance(wanted, list) or not wanted:
            raise RunError("Choose at least one recorded call")
        by_id = {c.id: c for c in trace["cases"]}
        if any(not isinstance(w, str) or w not in by_id for w in wanted) or len(set(wanted)) != len(wanted):
            raise RunError("Unknown recorded call")
        tweaks = clean(request.get("tweaks") or {})
        cases = [by_id[w] for w in wanted]
        if "instructions" in tweaks and len({c.body.get("instructions") for c in cases}) != 1:
            raise RunError("The chosen calls do not share one prompt text, so it cannot be edited for all of them")
        return trace["name"], cases, tweaks

    def find(run_id):
        run = state["run"]
        if run is not None and run.id == run_id:
            return run.report()
        return next((r for r in saved_runs(results) if r["id"] == run_id), None)

    def download(text, name):
        return Response(text.encode("utf-8"), media_type="text/csv; charset=utf-8",
                        headers={**HEADERS, "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    @app.exception_handler(RunError)
    @app.exception_handler(TweakError)
    async def plain_refusal(_, exc):
        return refuse(str(exc))

    @app.get("/")
    def page():
        return Response((STATIC / "index.html").read_bytes(), media_type="text/html; charset=utf-8", headers=HEADERS)

    @app.get("/assets/{name}")
    def asset(name: str):
        if name not in ASSETS:
            return refuse("Not found", 404)
        return Response((STATIC / name).read_bytes(), media_type=ASSETS[name] + "; charset=utf-8", headers=HEADERS)

    @app.get("/api/status")
    def status():
        run = state["run"]
        return answer({"practice": practice, "key_present": practice or bool(key()), "key_name": KEY_NAME, "source": source(),
                       "sessions": list_sessions(traces), "trace_folder": str(traces), "results_folder": str(results),
                       "presets": PRESETS, "efforts": EFFORTS, "verbosity": VERBOSITY, "models": list(PRICES),
                       "limits": {"calls": MAX_CALLS, "repeats": MAX_REPEATS, "spend": MAX_SPEND_USD},
                       "running": run.id if run is not None and run.state == "RUNNING" else None})

    @app.post("/api/trace/open")
    async def open_trace(request: Request):
        name = (await json_of(request)).get("name")
        if name not in {s["name"] for s in list_sessions(traces)}:
            return refuse("No such trace session", 404)
        cases = await run_in_threadpool(load_folder, traces / name)
        if not cases:
            return refuse("That trace holds no complete model requests, so there is nothing to replay")
        keep(name, name, cases)
        return answer(await run_in_threadpool(show, name))

    @app.post("/api/trace/upload")
    async def upload(request: Request, name: str = "", into: str = ""):
        """One HTML page of a trace. Pages after the first name the set they join."""
        if into and into not in opened:
            return refuse("Start the upload again")
        page = (await body_of(request, MAX_PAGE)).decode("utf-8", errors="replace")
        previous = opened[into]["cases"] if into else []
        found = await run_in_threadpool(cases_from_page, page)
        known = {c.id for c in previous}
        if any(c.id in known for c in found):           # two files with the same comment number: keep both apart
            found = await run_in_threadpool(cases_from_page, page, f"{len(previous)}-")
        token = into or "upload-" + uuid4().hex[:8]
        keep(token, opened[into]["name"] if into else re.sub(r"[^\w .()-]", "_", name)[:80] or "Uploaded trace", previous + found)
        return answer({"trace": token, "added": len(found)})

    @app.get("/api/trace/{token}")
    def trace(token: str):
        if token not in opened:
            return refuse("Open the trace again", 404)
        return answer(show(token))

    @app.post("/api/preview")
    async def preview(request: Request):
        """What the build would send, and what the run would cost. Sends nothing."""
        asked = await json_of(request)
        _, cases, tweaks = chosen(asked)
        repeats = asked.get("repeats", 1)
        if type(repeats) is not int or not 1 <= repeats <= MAX_REPEATS:
            raise RunError(f"Repeats must be from 1 to {MAX_REPEATS}")
        built = [(c, prepare(c, tweaks)) for c in cases]
        likely = [recorded_cost(c) for c in cases]
        worst = [worst_cost(b) for c, p in built for b in (c.body, p.body)]
        size = lambda b: len(json.dumps(b, ensure_ascii=False, separators=(",", ":")))
        sample = asked.get("show") if asked.get("show") in {c.id for c in cases} else cases[0].id
        case, prepared = next(x for x in built if x[0].id == sample)
        return answer({"calls": len(cases) * repeats * 2, "solution": describe(tweaks),
                       "likely_usd": None if None in likely else sum(likely) * 2 * repeats,
                       "most_usd": None if None in worst else sum(worst) * repeats,
                       "minutes": sum(c.recorded["duration_s"] for c in cases) * 2 * repeats / 60,
                       "base_chars": sum(size(c.body) for c in cases) / len(cases),
                       "build_chars": sum(size(p.body) for _, p in built) / len(cases),
                       "show": sample, "base_request": case.body, "build_request": prepared.body})

    @app.post("/api/run")
    async def start(request: Request):
        asked = await json_of(request)
        name, cases, tweaks = chosen(asked)
        if state["run"] is not None and state["run"].state == "RUNNING":
            return refuse("A run is already going; stop it first", 409)
        secret = "practice" if practice else key()
        if not secret:
            return refuse(f"{KEY_NAME} is not set for this program. Set it in the same window and start the lab again.", 409)
        text = {k: v if isinstance(v := asked.get(k), str) else "" for k in ("label", "issue", "notes")}
        run = Experiment(cases, tweaks, send=send or (practice_sender(cases, tweaks) if practice else _post_json), key=secret,
                         repeats=asked.get("repeats", 3), max_calls=asked.get("max_calls", 200),
                         spend_cap=asked.get("spend_cap", 0.5), trace=name, source=source(), practice=practice,
                         root=results, **text)
        state["run"] = run
        run.start()
        return answer({"id": run.id})

    @app.post("/api/run/stop")
    def stop():
        if state["run"] is not None:
            state["run"].stop()
        return answer({"ok": True})

    @app.get("/api/runs")
    def runs():
        return answer({"runs": [{k: r[k] for k in ("id", "label", "prompt", "solution", "started_at", "state", "practice", "trace")}
                                | {"result": {k: r["result"].get(k) for k in ("saving_s", "saving_pct", "verdict", "pairs")}}
                                for r in reversed(saved_runs(results))]})

    @app.get("/api/runs/{run_id}")
    def one(run_id: str, answers: int = 1):
        run = state["run"]
        if run is not None and run.id == run_id:
            return answer(run.report(with_answers=bool(answers)))
        found = find(run_id)
        return answer(found) if found else refuse("No such run", 404)

    @app.get("/api/csv/sheet")
    def all_rows():
        return download(sheet_csv(saved_runs(results)), "AIDM_prompt_tests_results.csv")

    @app.get("/api/csv/calls/{run_id}")
    def call_rows(run_id: str):
        found = find(run_id)
        return download(calls_csv(found), f"AIDM_prompt_test_calls_{run_id}.csv") if found else refuse("No such run", 404)

    return app
