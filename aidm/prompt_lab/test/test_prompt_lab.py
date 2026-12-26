"""AIDM-DES-035.8.1 prompt lab: replay is exact, tweaks are reversible, runs are bounded, the key never leaves."""
from copy import deepcopy
import csv
import io
import json
from pathlib import Path
import shutil
import subprocess
from urllib.error import HTTPError

from fastapi.testclient import TestClient
import pytest

from aidm.combat.party_plan import COLLECTIVE_SCHEMA
from aidm.prompt_lab import runner as rn
from aidm.prompt_lab import tweaks as tw
from aidm.prompt_lab.app import create_app
from aidm.prompt_lab.cases import Case, cases_from_page, list_sessions, load_folder
from aidm.prompt_lab.checks import judge
from aidm.combat.batch_modifiers import batch_schema
from aidm.dm.combat_queries import SCHEMA as DM_SCHEMA
from aidm.turn_trace import TraceArchive, trace_turn

KEY = "sk-test-placeholder-not-a-key"


def _body(packet, schema, name="combat_round_plan", ceiling=4096):
    body = {"model": "gpt-6-luna", "instructions": "Plan the round. Café.", "input": json.dumps(packet, separators=(",", ":")),
            "max_output_tokens": ceiling, "store": False}
    if schema:
        body["text"] = {"format": {"type": "json_schema", "name": name, "strict": True, "schema": deepcopy(schema)}}
    return body


def _goblin(n, x):
    seen = [{"actor_id": "alho", "position_ft": [4, 0, 0], "observation": "DIRECT", "relationship": "OPPONENT",
             "apparent_height_ft": 5.5, "apparent_wielded_weapon": "Flail", "sight_basis": "LIGHT"}]
    if n == 2:
        seen[0]["apparent_wielded_weapon"] = None                       # one observer sees less than the other
        seen.append({"actor_id": "stranger", "position_ft": [1, 1, 0], "observation": "HEARD"})     # not in the table
    return {"actor_id": f"goblin-{n}", "options": [{"action": "ATTACK_MELEE", "weapon_ref": "spear", "engagement_target_ids": ["alho"]}],
            "movement": {"position_ft": [x, 0, 0], "allowance_ft": 30.0, "visible_actor_positions": seen}, "own_current_hp": n}


PLAN_PACKET = {"round": 1, "actors": [_goblin(1, 29), _goblin(2, 34)], "collective_tactics": {
    "assessment_required": False, "actors": [{"actor_id": "alho", "relationship": "OPPONENT", "position_ft": [4, 0, 0], "height_ft": 5.5}]}}


def _order(n, target="alho"):
    return {"actor_id": f"goblin-{n}", "action": "ATTACK_MELEE", "weapon_ref": "spear", "target_id": target, "provenance": "AGENT",
            "inherit_round": None, "delay_source": None, "movement": None, "approach": False, "tactical_reason": "Nearest foe.",
            "target_only": False}


def _plan(*orders):
    return json.dumps({"assessment": None, "status": "PLAN", "orders": list(orders), "clarify_actor": None, "message": None})


def _case(i=1, seconds=5.0, answer=None):
    return Case(f"c{i}.1", "CB-02", "CB-02 hostile", i, 1, _body(PLAN_PACKET, COLLECTIVE_SCHEMA), {
        "duration_s": seconds, "status": "completed", "effort": "medium", "answer": answer or _plan(_order(1), _order(2)),
        "app_validation": "PASSED", "input_tokens": 1000, "cached_tokens": 0, "cache_write_tokens": 1000, "output_tokens": 500,
        "reasoning_tokens": 300})


def _reply(text, out=400, status="completed"):
    return {"status": status, "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
            "reasoning": {"effort": "medium"}, "usage": {"input_tokens": 1000, "output_tokens": out,
            "input_tokens_details": {"cached_tokens": 200, "cache_write_tokens": 700}, "output_tokens_details": {"reasoning_tokens": out // 2}}}


@pytest.fixture
def session(tmp_path):
    """A real trace folder, written by the application's own trace writer."""
    archive, case = TraceArchive(tmp_path / "traces"), _case()
    for n in range(5):
        with trace_turn(f"r{n}", True, archive=archive, operation="DECLARE") as trace:
            meta = {"request_id": f"q{n}", "task": "CB-02", "attempt": 1}
            trace.provider("llm.debug.request", meta, {"capture_status": "CAPTURED", "request_body": json.dumps(case.body, separators=(",", ":"))})
            trace.provider("llm.debug.response", meta, {"raw_response_body": json.dumps(_reply(case.recorded["answer"]))})
            trace.provider("Domain validation", meta, {"validation": "PASSED"})
            trace.provider("Provider receipt", meta, {"provider_elapsed_ms": 1000 * (n + 1), "provider_status": "completed"})
    return archive.default.path


# ---- reading a trace -----------------------------------------------------------------------------------------------

def test_a_real_trace_becomes_cases_whose_base_request_is_byte_identical(session):
    cases = load_folder(session)
    assert [(c.prompt, c.comment, c.recorded["duration_s"]) for c in cases] == [("CB-02 hostile", n, float(n)) for n in range(1, 6)]
    sent = json.dumps(tw.prepare(cases[0], {}).body, separators=(",", ":"))
    assert sent == json.dumps(_case().body, separators=(",", ":"))
    assert judge(cases[0], cases[0].recorded["answer"])["same"] is True
    assert list_sessions(session.parent) == [{"name": session.name, "pages": 5}]
    assert list_sessions(session / "missing") == [] and cases_from_page("<html>not a trace</html>") == []


# ---- tweaks --------------------------------------------------------------------------------------------------------

def test_request_settings_change_only_what_was_asked():
    case = _case()
    before = deepcopy(case.body)
    body = tw.prepare(case, {"effort": "low", "max_output_tokens": 900, "verbosity": "low", "temperature": 0, "model": "gpt-6-sol"}).body
    assert body["reasoning"] == {"effort": "low"} and body["max_output_tokens"] == 900 and body["temperature"] == 0
    assert body["text"]["verbosity"] == "low" and body["text"]["format"] == before["text"]["format"] and body["model"] == "gpt-6-sol"
    assert body["input"] == before["input"] and body["instructions"] == before["instructions"]
    assert case.body == before                                              # the recorded request is never altered


def test_dropped_constants_leave_the_schema_and_come_back_in_the_answer():
    case = _case()
    made = tw.prepare(case, {"drop_constants": True})
    schema = made.body["text"]["format"]["schema"]
    row = schema["properties"]["orders"]["items"]
    assert set(row["required"]) == set(row["properties"]) == {"actor_id", "action", "weapon_ref", "target_id", "tactical_reason"}
    assert set(schema["required"]) == set(schema["properties"])             # strict schemas must require every property
    short = json.loads(case.recorded["answer"])
    short.pop("clarify_actor")
    short["orders"] = [{k: o[k] for k in row["properties"]} for o in short["orders"]]
    assert judge(case, made.restore(json.dumps(short)))["same"] is True


def test_factored_packet_is_smaller_and_expands_to_exactly_the_original():
    made = tw.prepare(_case(), {"factor_packet": True})
    packet = json.loads(made.body["input"])
    assert len(made.body["input"]) < len(_case().body["input"])
    assert packet["actors"][0]["movement"]["visible_actor_positions"][0] == ["alho", "DIRECT", "Flail", "LIGHT"]
    assert tw.expand_packet(packet) == PLAN_PACKET


def test_distances_are_arithmetic_on_recorded_positions():
    packet = json.loads(tw.prepare(_case(), {"distances": True}).body["input"])
    assert [a["movement"]["opponent_distance_ft"] for a in packet["actors"]] == [{"alho": 25.0}, {"alho": 30.0}]


def _modifier_case():
    baseline = [{"operation": "MELEE_TO_HIT", "amount": 0, "source_id": "s1", "already_applied": False}]
    subjects = [{"evaluation_id": f"ROUND:{a}", "actor_id": a, "target_id": None, "source_ids": ["s1"], "candidate_defender_ids": [],
                 "target_predicates": {}, "facts": {}, "state": {"action": "ATTACK_MELEE", "baseline": [["MELEE_TO_HIT", 0, "s1"]]},
                 "baseline": baseline, "standing_effects": [], "standing_totals": [0, 0]} for a in ("a", "b", "c")]
    packet = {"assessment_scope": "ROUND", "evaluation_ids": [s["evaluation_id"] for s in subjects], "shared_facts": {"DARK": True},
              "authoritative_rules": [{"source_id": "s1", "rules": "In the dark this creature strikes at +1.", "actor_ids": ["a", "b", "c"]}],
              "subjects": subjects}
    empty = lambda a: {"evaluation_id": f"ROUND:{a}", "status": "OK", "reason": "", "effects": [], "reassess_on": []}
    effect = {"operation": "MELEE_TO_HIT", "amount": 1, "source_id": "s1", "source_excerpt": "strikes at +1",
              "requires": [{"fact": "DARK", "value": True}]}
    answer = {"evaluation_ids": packet["evaluation_ids"], "hit_modifiers": [0, 1, 0], "damage_modifiers": [0, 0, 0],
              "rows": [empty("a"), {**empty("b"), "effects": [effect]}, empty("c")]}
    return Case("c1.1", "CB-06", "CB-06", 1, 1, _body(packet, batch_schema(3), "batch_melee_modifiers"),
                {"status": "completed", "answer": json.dumps(answer), "duration_s": 3.0, "input_tokens": 0}), answer


def test_sparse_modifier_rows_are_restored_and_judged_by_the_real_validator():
    case, answer = _modifier_case()
    assert judge(case, json.dumps(answer)) == {"usable": True, "reason": "", "same": True, "summary": "ROUND:b hit +1 damage +0"}
    made = tw.prepare(case, {"sparse_rows": True, "dedupe_subjects": True})
    schema = made.body["text"]["format"]["schema"]
    assert "evaluation_ids" not in schema["properties"] and "minItems" not in schema["properties"]["rows"]
    subject = json.loads(made.body["input"])["subjects"][0]
    assert "baseline" not in subject["state"] and "target_id" not in subject and subject["baseline"]
    sparse = {"hit_modifiers": [0, 1, 0], "damage_modifiers": [0, 0, 0], "rows": [answer["rows"][1]]}
    assert judge(case, made.restore(json.dumps(sparse)))["same"] is True
    lost = judge(case, made.restore(json.dumps({**sparse, "rows": []})))    # a claimed +1 without its evidence row
    assert lost["usable"] is False and "Totals contradict" in lost["reason"]
    with pytest.raises(ValueError):
        made.restore(json.dumps({**sparse, "rows": [{**answer["rows"][1], "evaluation_id": "ROUND:nobody"}]}))


def test_cache_breakpoint_moves_the_prompt_into_the_input_unchanged():
    case = _case()
    body = tw.prepare(case, {"explicit_cache": True}).body
    developer, user = body["input"]
    assert "instructions" not in body and developer["content"][0]["text"] == case.body["instructions"]
    assert developer["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"} == body["prompt_cache_options"]
    assert user["content"][0] == {"type": "input_text", "text": case.body["input"]}


def test_prompt_text_can_come_from_the_page_or_from_this_checkout():
    from aidm.prompt_registry import instructions_for
    assert tw.prepare(_case(), {"instructions": "Be brief."}).body["instructions"] == "Be brief."
    assert tw.prepare(_case(), {"branch_prompt": True}).body["instructions"] == instructions_for("CB-02")


def test_fields_can_be_removed_and_a_path_that_matches_nothing_is_refused():
    packet = json.loads(tw.prepare(_case(), {"remove_fields": ["actors.*.own_current_hp"]}).body["input"])
    assert all("own_current_hp" not in a for a in packet["actors"])
    with pytest.raises(tw.TweakError, match="nothing found at actors.0.nope"):
        tw.prepare(_case(), {"remove_fields": ["actors.0.nope"]})


@pytest.mark.parametrize("bad", [{"x": 1}, {"effort": "huge"}, {"max_output_tokens": 0}, {"max_output_tokens": 99999}, {"temperature": 3},
                                 {"model": "other"}, {"drop_constants": "yes"}, {"sparse_rows": True}, {"remove_fields": "facts"},
                                 {"branch_prompt": True, "instructions": "x"}, {"instructions": 4}, []])
def test_unusable_tweaks_are_refused(bad):
    with pytest.raises(tw.TweakError):
        tw.prepare(_case(), bad)


def test_every_preset_is_a_valid_selection_in_plain_words():
    assert [p["id"] for p in tw.PRESETS] == [f"T{n:02d}" for n in range(1, 14)]
    assert all(tw.describe(p["tweaks"]) for p in tw.PRESETS) and tw.describe({}).startswith("no change")


# ---- checks --------------------------------------------------------------------------------------------------------

def test_plan_check_rejects_what_the_packet_did_not_offer():
    case = _case()
    assert judge(case, _plan(_order(1)))["reason"] == "ACTORS_MISSING_OR_EXTRA"
    assert judge(case, _plan(_order(1), _order(2, "evro")))["reason"] == "TARGET_OR_WEAPON_NOT_OFFERED"
    assert judge(case, "{")["reason"] == "INVALID_JSON"
    assert judge(case, "", "incomplete")["reason"] == "RAN_OUT_OF_OUTPUT"
    case.recorded["app_validation"] = "REJECTED"
    assert judge(case, case.recorded["answer"])["reason"] == "SAME_DECISION_THE_ENGINE_REJECTED"


def test_interpretation_narration_and_unknown_prompts():
    say = {"route": "UNKNOWN", "answer": "I do not know.", "evidence": [], "statistic_refs": []}
    dm = Case("c1.1", "DM-01", "DM-01", 1, 1, _body({"facts": {}}, DM_SCHEMA), {"status": "completed", "answer": json.dumps(say)})
    assert judge(dm, json.dumps(say))["same"] is True and judge(dm, "{}")["reason"] == "RESPONSE_SHAPE"
    tale = Case("c1.1", "CB-05", "CB-05", 1, 1, _body({}, None), {})
    assert judge(tale, '{"narration":"Orc 1 falls."}') == {"usable": True, "reason": "", "same": None, "summary": "Orc 1 falls."}
    assert judge(tale, '{"narration":')["usable"] is False
    assert judge(Case("c1.1", "CB-02S", "CB-02S", 1, 1, {}, {}), "x")["usable"] is None


# ---- running -------------------------------------------------------------------------------------------------------

def _experiment(tmp_path, send, cases=None, tweaks=None, **kw):
    run = rn.Experiment(cases or [_case(n) for n in range(1, 6)], tweaks or {"effort": "low"}, send=send, key=KEY, root=tmp_path, **kw)
    run.start()
    run.join(20)
    return run


def test_a_run_pairs_base_and_build_measures_both_and_saves_everything(tmp_path):
    sent = []

    def send(payload, key, timeout):
        assert key == KEY and timeout == rn.CALL_TIMEOUT_S
        sent.append(json.loads(payload))
        return _reply(_plan(_order(1), _order(2)), out=100 if "reasoning" in sent[-1] else 400)
    run = _experiment(tmp_path, send, repeats=2, label="T07", issue="Long thinking", source={"branch": "test/x"})
    report = run.report()
    assert (report["state"], len(report["calls"]), run.planned) == ("FINISHED", 20, 20)
    assert [sum("reasoning" in b for b in sent[i:i + 2]) for i in range(0, 20, 2)] == [1] * 10        # one of each, back to back
    base, build = report["result"]["arms"]["base"], report["result"]["arms"]["build"]
    assert (base["reasoning_tokens"], build["reasoning_tokens"], base["usable"], build["same"]) == (200, 50, 10, 10)
    assert run.spent == pytest.approx(10 * (tw.cost_usd("gpt-6-luna", rn.usage_of(_reply("", 400))) + tw.cost_usd("gpt-6-luna", rn.usage_of(_reply("", 100)))))
    saved = rn.saved_runs(tmp_path)
    assert len(saved) == 1 and saved[0]["state"] == "FINISHED" and len((run.folder / "calls.jsonl").read_text().splitlines()) == 20
    assert KEY not in "".join(p.read_text(encoding="utf-8") for p in run.folder.iterdir())
    rows = list(csv.DictReader(io.StringIO(rn.sheet_csv(saved + saved).lstrip("\ufeff"))))
    assert list(rows[0]) == rn.SHEET and [r["Attempt"] for r in rows] == ["1", "2"]
    assert (rows[0]["Test number"], rows[0]["Issue"], rows[0]["Test branch"], rows[0]["Decision"]) == ("T07", "Long thinking", "test/x", "Not decided")
    assert len(list(csv.DictReader(io.StringIO(rn.calls_csv(saved[0]).lstrip("\ufeff"))))) == 20


def test_the_spend_limit_stops_before_it_is_passed(tmp_path):
    one = rn.worst_cost(_case().body)
    run = _experiment(tmp_path, lambda *a: _reply("x", out=4096), spend_cap=one * 3)
    assert run.state == "STOPPED" and "Spend limit" in run.message and run.spent <= one * 3 and 0 < len(run.calls) < run.planned


def test_a_refused_request_stops_the_run_at_once_and_hides_the_key(tmp_path):
    def send(*_):
        raise HTTPError("u", 400, "bad", {}, io.BytesIO(json.dumps({"error": {"message": f"Unsupported value; key {KEY}"}}).encode()))
    run = _experiment(tmp_path, send)
    assert run.state == "FAILED" and len(run.calls) == 1 and run.spent == 0
    assert "Unsupported value" in run.message and KEY not in json.dumps(run.report()) and run.report()["result"]["verdict"] == "NO_PAIRS"


def test_three_lost_calls_in_a_row_stop_the_run_and_are_charged_at_their_upper_bound(tmp_path):
    def send(*_):
        raise TimeoutError()
    run = _experiment(tmp_path, send)
    assert run.state == "FAILED" and [c["error"] for c in run.calls] == ["timed out"] * 3 and run.spent > 0


def test_stop_keeps_what_was_measured(tmp_path):
    holder = {}

    def send(*_):
        holder["n"] = holder.get("n", 0) + 1
        if holder["n"] == 4:
            holder["run"].stop()
        return _reply(_plan(_order(1), _order(2)))
    run = rn.Experiment([_case(n) for n in range(1, 6)], {}, send=send, key=KEY, root=tmp_path)
    holder["run"] = run
    run.start()
    run.join(20)
    assert run.state == "STOPPED" and len(run.calls) == 4 and run.report()["result"]["pairs"] == 2


@pytest.mark.parametrize("kw", [{"cases": []}, {"repeats": 0}, {"repeats": 21}, {"max_calls": 9}, {"max_calls": 5000}, {"spend_cap": 0}, {"spend_cap": 50}])
def test_runs_outside_the_limits_are_refused(tmp_path, kw):
    cases = kw.pop("cases", [_case(n) for n in range(1, 6)])
    with pytest.raises(rn.RunError):
        rn.Experiment(cases, {}, send=None, key=KEY, root=tmp_path, **kw)


def _calls(rows):
    ok = {"usable": True, "same": True, "reason": "", "summary": ""}
    return [{"case": c, "repeat": r, "arm": arm, "seconds": s, "error": None, "status": "completed", "cost_usd": 0.001, "over_app_timeout": False,
             "input_tokens": 1, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 1, "reasoning_tokens": 1, "check": dict(ok)}
            for c, r, a, b in rows for arm, s in (("base", a), ("build", b))]


def test_saving_and_its_range_follow_the_paired_differences():
    faster = rn.summarize(_calls([(f"c{i}", 1, 5.0 + i, 3.0 + i) for i in range(6)]))
    assert faster["saving_s"] == pytest.approx(2) and faster["low_s"] == pytest.approx(2) and faster["verdict"] == "FASTER"
    assert rn.summarize(_calls([(f"c{i}", 1, 3.0, 5.0) for i in range(6)]))["verdict"] == "SLOWER"
    mixed = rn.summarize(_calls([(f"c{i}", 1, 5.0, 5.0 + (-1) ** i) for i in range(6)]))
    assert mixed["verdict"] == "UNCLEAR" and mixed["low_s"] < 0 < mixed["high_s"]
    assert rn.summarize(_calls([("c1", r, 5.0, 3.0) for r in range(1, 9)]))["verdict"] == "INDICATIVE"      # eight repeats of one call
    calls = _calls([(f"c{i}", 1, 5.0, 3.0) for i in range(6)])
    calls[1]["check"]["usable"] = False
    assert "fewer usable answers" in rn.summarize(calls)["words"]


def test_an_unpaired_call_counts_for_its_side_but_not_for_the_saving():
    r = rn.summarize(_calls([(f"c{i}", 1, 5.0, 3.0) for i in range(4)])[:-1])
    assert r["pairs"] == 3 and r["arms"]["base"]["n"] == 4 and r["arms"]["build"]["n"] == 3


# ---- the page's server ---------------------------------------------------------------------------------------------

@pytest.fixture
def lab(session, tmp_path):
    def make(**kw):
        app = create_app(traces=session.parent, results=tmp_path / "results", **kw)
        return TestClient(app, base_url="http://127.0.0.1:8123", headers={"X-AIDM-Prompt-Lab": "1"})
    return make


def _wait(client, run_id):
    from time import sleep
    for _ in range(400):
        run = client.get(f"/api/runs/{run_id}").json()
        if run["state"] != "RUNNING":
            return run
        sleep(0.02)
    raise AssertionError("run did not finish")


def test_open_preview_run_and_export_in_practice_mode(lab, session):
    client = lab(practice=True)
    status = client.get("/api/status").json()
    assert status["practice"] and status["sessions"][0]["name"] == session.name
    trace = client.post("/api/trace/open", json={"name": session.name}).json()
    prompt = trace["prompts"][0]
    assert prompt["prompt"] == "CB-02 hostile" and prompt["structural"] == ["drop_constants", "distances", "factor_packet"]
    ask = {"trace": trace["trace"], "cases": [c["id"] for c in prompt["cases"]], "repeats": 1, "tweaks": {"drop_constants": True, "effort": "low"}}
    seen = client.post("/api/preview", json=ask).json()
    assert seen["calls"] == 10 and 0 < seen["likely_usd"] < seen["most_usd"] and "reasoning" not in seen["base_request"]
    run = _wait(client, client.post("/api/run", json={**ask, "label": "=T06"}).json()["id"])
    assert run["state"] == "FINISHED" and run["practice"] and run["result"]["arms"]["build"]["usable"] == 5
    assert client.get("/api/runs").json()["runs"][0]["id"] == run["id"]
    sheet = client.get("/api/csv/sheet").text
    assert "SIMULATED PRACTICE RUN" in sheet and "'=T06" in sheet           # never a live formula
    assert client.get(f"/api/csv/calls/{run['id']}").status_code == 200 and client.get("/api/csv/calls/none").status_code == 404


def test_uploaded_pages_can_be_replayed_and_do_not_collide(lab, session):
    client, page = lab(practice=True), (session / "comment-000001.html").read_bytes()
    first = client.post("/api/trace/upload?name=a.html", content=page).json()
    again = client.post(f"/api/trace/upload?name=b.html&into={first['trace']}", content=page).json()
    assert (first["added"], again["added"]) == (1, 1)
    cases = client.get(f"/api/trace/{first['trace']}").json()["prompts"][0]["cases"]
    assert len({c["id"] for c in cases}) == 2
    assert client.post("/api/trace/upload?into=gone", content=page).status_code == 400


def test_without_a_key_nothing_is_sent_and_the_key_is_never_shown(lab, session):
    def never(*_):
        raise AssertionError("sent")
    client = lab(send=never, key=lambda: None)
    trace = client.post("/api/trace/open", json={"name": session.name}).json()
    ask = {"trace": trace["trace"], "cases": [trace["prompts"][0]["cases"][0]["id"]], "tweaks": {}}
    refused = client.post("/api/run", json=ask)
    assert refused.status_code == 409 and "OPENAI_API_KEY is not set" in refused.json()["error"]
    client = lab(send=lambda *_: _reply(_plan(_order(1), _order(2))), key=lambda: KEY)
    client.post("/api/trace/open", json={"name": session.name})
    run = _wait(client, client.post("/api/run", json={**ask, "repeats": 1}).json()["id"])
    assert run["practice"] is False and KEY not in json.dumps(run) + client.get("/api/status").text


def test_other_sites_and_other_hosts_are_refused(lab, session):
    client = lab(practice=True)
    assert client.get("/api/status", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/run", json={}, headers={"X-AIDM-Prompt-Lab": ""}).status_code == 403
    assert client.post("/api/trace/open", json={"name": "../" + session.name}).status_code == 404
    assert client.get("/assets/app.py").status_code == 404 and client.get("/assets/prompt-lab.mjs").status_code == 200
    page = client.get("/")
    assert page.status_code == 200 and "default-src 'self'" in page.headers["content-security-policy"]


@pytest.mark.parametrize("change", [{"trace": "none"}, {"cases": []}, {"cases": ["c9.9"]}, {"tweaks": {"effort": "huge"}}, {"repeats": 99}])
def test_bad_requests_are_explained(lab, session, change):
    client = lab(practice=True)
    trace = client.post("/api/trace/open", json={"name": session.name}).json()
    ask = {"trace": trace["trace"], "cases": [trace["prompts"][0]["cases"][0]["id"]], "tweaks": {}, "repeats": 1, **change}
    for path in ("/api/preview", "/api/run"):
        answer = client.post(path, json=ask)
        assert answer.status_code == 400 and answer.json()["error"]
    assert client.post("/api/preview", content=b"nonsense").status_code == 400


def test_launcher_keeps_practice_results_apart(monkeypatch, tmp_path, capsys):
    import uvicorn
    from aidm.prompt_lab.__main__ import main
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("AIDM_MODE", "test")
    started = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: started.append(kw))
    main(["--practice", "--port", "9000"])
    main([])
    out = capsys.readouterr().out
    assert "prompt-lab-practice" in out and "NOT FOUND" in out and all(kw["host"] == "127.0.0.1" for kw in started)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")
def test_page_logic_in_node():
    here = Path(__file__).with_name("prompt_lab.test.mjs")
    done = subprocess.run(["node", "--test", str(here)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
