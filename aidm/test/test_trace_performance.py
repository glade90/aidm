"""DES-035.8.1 trace timing analysis: parsing of real trace pages, and the arithmetic on hand-built rows."""
import json

import pytest

from aidm import trace_performance as tp
from aidm.turn_trace import TraceArchive, trace_turn, traced


class CombatSessionService:
    @traced()
    def _declare(self):
        return "ok"


def _row(label, kind, start_ms, elapsed_ms, thread="asyncio_1", sections=None):
    return {"n": 1, "kind": kind, "depth": 0, "label": label, "start_ms": start_ms, "elapsed_ms": elapsed_ms,
            "thread": thread, "sections": sections or {}}


def _model_row(task, start_ms, elapsed_ms, thread="asyncio_1", output=None, status="completed"):
    usage = {"input_tokens": 1000, "output_tokens": output, "input_tokens_details": {"cached_tokens": 640},
             "output_tokens_details": {"reasoning_tokens": (output or 0) // 2}}
    return _row(f"LLM {task} · attempt 1", "llm", start_ms, elapsed_ms, thread, {
        "Call metadata": json.dumps({"task": task}),
        "llm.debug.response": json.dumps({"decoded_response": {"status": status, "usage": usage}})})


def _record(trace, request_id, task, *, seconds, output, status="completed", raw=False, failed=False, attempt=1):
    meta = {"request_id": request_id, "task": task, "attempt": attempt, "step_round": 2, "actor_id": "goblin-1"}
    usage = {"input_tokens": 1000, "output_tokens": output, "input_tokens_details": {"cached_tokens": 640},
             "output_tokens_details": {"reasoning_tokens": output // 2}}
    body = {"id": "resp_1", "status": status, "usage": usage}
    trace.provider("llm.debug.request", meta, {"capture_status": "CAPTURED", "rendered_instructions": "<b>x</b>"})
    trace.provider("llm.debug.response", meta, {"raw_response_body": json.dumps(body)} if raw else {"decoded_response": body})
    if failed:
        trace.provider("llm.debug.parse_failure", meta, {"stage": "OUTPUT_EXTRACTION"})
    trace.provider("Provider receipt", meta, {"provider_elapsed_ms": seconds * 1000, "provider_status": status})


def test_a_real_trace_page_is_read_back_with_tokens_threads_and_failures(tmp_path):
    archive = TraceArchive(tmp_path / "t")
    with trace_turn("page", True, archive=archive, operation="DECLARE") as trace:
        CombatSessionService()._declare()
        _record(trace, "r-1", "CB-02", seconds=2.5, output=400)
        _record(trace, "r-2", "DM-01", seconds=7.5, output=800, status="incomplete", raw=True, failed=True)
        _record(trace, "r-3", "CB-02S", seconds=1.25, output=100, attempt=2)
    page = (archive.default.path / "comment-000001.html").read_text(encoding="utf-8")
    rows = tp.read_rows(page)
    assert [r["label"] for r in rows] == ["CombatSessionService._declare", "LLM CB-02 · attempt 1",
                                          "LLM DM-01 · attempt 1", "LLM CB-02S · attempt 2"]
    assert rows[1]["sections"]["Call metadata"].count("CB-02") and "<b>x</b>" in rows[1]["sections"]["llm.debug.request"]
    calls = tp.model_calls(rows)
    assert [(c["task"], c["attempt"], c["duration_s"]) for c in calls] == [("CB-02", 1, 2.5), ("DM-01", 1, 7.5), ("CB-02S", 2, 1.25)]
    first, second, third = calls
    assert (first["input_tokens"], first["cached_tokens"], first["output_tokens"], first["reasoning_tokens"]) == (1000, 640, 400, 200)
    assert second["status"] == "incomplete" and second["failed"] and not first["failed"]       # the raw-body form is read too
    assert third["step_round"] == 2 and third["actor_id"] == "goblin-1"
    analysis = tp.analyze_session(archive.default.path)
    assert analysis["comments"] == 1 and analysis["incomplete_calls"] == [(1, "DM-01")]
    assert analysis["tasks"]["CB-02"]["reasoning_tokens"] == 200 and analysis["tasks"]["DM-01"]["incomplete"] == 1
    assert analysis["per_comment"][0]["step_calls_recorded"] is True and analysis["per_comment"][0]["is_round"] is True


def test_overlapping_calls_count_once_in_model_wall_and_the_rest_is_application_time():
    rows = [_row("CombatSessionService._declare", "python", 0, 10_000),
            _model_row("CB-02", 1_000, 4_000, "combat-plan_0", 300), _model_row("CB-02", 2_000, 2_000, "combat-plan_1", 200),
            _model_row("CB-06", 6_000, 1_000, "asyncio_1", 100),
            _row("BatchModifierLedger.prepare_round", "python", 5_900, 1_100), _row("CombatSessionService._result", "python", 7_000, 50)]
    done = tp.analyze_comment({"comment_id": 4, "duration_ms": 10_000, "operation": "DECLARE", "http_status": 200}, rows)
    assert done["model_sum_s"] == 7.0 and done["model_wall_s"] == 5.0           # [1,5] and [2,4] overlap; [6,7] is apart
    assert done["app_s"] == 5.0 and done["model_calls"] == 3 and done["is_round"]
    assert done["stages"] == {"round_assessment": 1.1, "result": 0.05}
    assert done["tasks"] == ["CB-02#1", "CB-02#1", "CB-06#1"] and done["incomplete"] == []


def test_time_on_a_plan_thread_outside_any_recorded_call_is_reported_unless_steps_are_recorded():
    plan = [_row("ask_plan", "python", 100, 20_000, "combat-plan_1"), _model_row("CB-02", 150, 5_000, "combat-plan_1", 300)]
    old = tp.analyze_comment({"duration_ms": 20_500}, [*plan])
    assert old["plan_gap_s"] == pytest.approx(15.0) and old["step_calls_recorded"] is False
    new = tp.analyze_comment({"duration_ms": 20_500}, [*plan, _model_row("CB-02S", 5_200, 14_000, "combat-step_0", 900)])
    assert new["plan_gap_s"] == 0.0 and new["step_calls_recorded"] is True
    assert new["model_wall_s"] == pytest.approx(19.0)                           # the step calls now explain the wait


def test_stages_use_the_critical_path_and_human_plan_is_the_main_thread_only():
    rows = [_row("CombatConversationAgent.interpret", "python", 0, 1_800), _row("ask_plan", "python", 1_800, 900, "asyncio_1"),
            _row("ask_plan", "python", 2_700, 9_000, "combat-plan_0"), _row("resolve_routes", "python", 3_000, 6_000, "combat-plan_0"),
            _row("resolve_routes", "python", 3_000, 8_000, "combat-plan_1"), _model_row("CB-05", 11_000, 1_300, "asyncio_1", 150)]
    stages = tp.analyze_comment({"duration_ms": 13_000}, rows)["stages"]
    assert stages == {"interpret": 1.8, "movement_stage": 8.0, "human_plan": 0.9, "narration": 1.3}


def test_latency_fit_recovers_a_line_and_declines_when_it_cannot():
    calls = [{"output_tokens": n, "duration_s": 0.5 + 0.005 * n, "status": "completed"} for n in (100, 200, 300, 400)]
    fit = tp.fit_latency(calls)
    assert fit["fixed_s"] == pytest.approx(0.5) and fit["s_per_output_token"] == pytest.approx(0.005) and fit["r_squared"] == pytest.approx(1)
    assert tp.fit_latency(calls[:2]) is None
    assert tp.fit_latency([{"output_tokens": 50, "duration_s": d, "status": "completed"} for d in (1, 2, 3)]) is None
    assert tp.fit_latency([*calls, {"output_tokens": 800, "duration_s": 9.0, "status": "incomplete"}])["calls"] == 4   # budget-exhausted calls are left out
    assert tp.percentile([], 0.5) is None and tp.percentile([4], 0.95) == 4
    assert tp.percentile([1, 2, 3, 4], 0.5) == 2.5 and tp.percentile([1, 2, 3, 4], 1) == 4


def test_command_line_writes_json_and_markdown_for_one_or_several_sessions(tmp_path, capsys):
    folders = []
    for name in ("one", "two"):
        archive = TraceArchive(tmp_path / name)
        with trace_turn(name, True, archive=archive, operation="DECLARE") as trace:
            CombatSessionService()._declare()
            for i, (seconds, output) in enumerate(((1.0, 100), (2.0, 300), (3.0, 500))):
                _record(trace, f"{name}-{i}", "CB-02", seconds=seconds, output=output)
        folders.append(str(archive.default.path))
    assert tp.main([folders[0], "--json", str(tmp_path / "a.json"), "--markdown", str(tmp_path / "a.md")]) == 0
    assert json.loads((tmp_path / "a.json").read_text())["tasks"]["CB-02"]["calls"] == 3
    assert "| CB-02 | 3 |" in (tmp_path / "a.md").read_text() and "Latency model over 3 calls" in (tmp_path / "a.md").read_text()
    assert tp.main(folders) == 0
    printed = capsys.readouterr().out
    assert printed.count("# Trace performance:") == 2 and "All 2 sessions together" in printed
    assert tp.main([folders[0], "--json", str(tmp_path / "b.json")]) == 0 and json.loads((tmp_path / "b.json").read_text())["comments"] == 1


def test_an_empty_or_missing_folder_is_reported_not_raised(tmp_path):
    empty = tp.analyze_session(tmp_path)
    assert empty["comments"] == 0 and empty["rounds"] == 0 and empty["round_wall_s"]["median"] is None and empty["latency_fit"] is None
    assert "0 comments" in tp.render_markdown(empty)


def test_markdown_calls_out_deadline_hits_exhausted_budgets_and_dropped_rows():
    result = tp.analyze_session("/nonexistent-folder")
    result.update(deadline_hits=[7, 11], incomplete_calls=[(6, "DM-01")], rows_omitted={3: 24})
    text = tp.render_markdown(result)
    assert "HTTP deadline (504) hit in comments: 7, 11." in text
    assert "ran out of output budget: c6 DM-01." in text and "dropped by the page limit: c3: 24." in text
