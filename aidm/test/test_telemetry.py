"""DES-035.2 offline model/tool telemetry and private trace tests."""
from decimal import Decimal
import hashlib
import json
import logging
from pathlib import Path

import pytest

from aidm.logging import close_logging, configure_logging, log, set_identity_provider
from aidm.telemetry import (
    ModelRequest, ModelResult, ResourceIdentity, TaskIdentity, TraceConfig, Usage,
    ValidationRejected, WorkflowTelemetry, UNAVAILABLE,
)


@pytest.fixture
def logs(tmp_path):
    human = tmp_path/"technical.log"
    structured = tmp_path/"technical.jsonl"
    configure_logging(path=human, json_path=structured)
    set_identity_provider(lambda: {"source_sha":"a"*40, "version":"0.3.2"})
    yield human, structured
    close_logging()
    set_identity_provider(None)


def events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def task(attempt=1, **kwargs):
    return TaskIdentity("CB-06","fake","offline-model","aidm/combat/modifiers.py",
                        "ModelModifierAgent.evaluate", contract="modifier-v1",
                        attempt=attempt, **kwargs)


def test_model_tool_metrics_and_correlation(logs):
    human, structured = logs
    clock = iter([1.0,1.125,2.0,2.25,3.0,3.5]).__next__
    wf = WorkflowTelemetry("turn-42", clock=clock)
    request = ModelRequest("Actual composed instructions π", {"kind":"ATTACK", "api_key":"FAKE-SECRET"})
    expected = ModelResult({"status":"OK"}, Usage(10,5,Decimal("0.001"),"ACTUAL"),1)
    with wf.scope():
        assert wf.model_call(task(), request, lambda actual: expected if actual is request else None,
                             validate=lambda result: result["status"] == "OK") is expected
        assert wf.tool_call("roll", {"faces":20}, lambda req: req["faces"], request_id="tool-1") == 20
        wf.model_call(task(2), request, lambda _: ModelResult({}, Usage(7,3,Decimal("0.002"),"ESTIMATED"),0))
    assert wf.trace_path is None
    rows = events(structured)
    assert [r["telemetry"]["event"] for r in rows] == ["llm.call","tool.call","llm.call","workflow.telemetry"]
    assert all(r["correlation_id"]=="turn-42" and r["source_sha"]=="a"*40 for r in rows)
    first = rows[0]["telemetry"]
    assert first["provider"]=="fake" and first["model"]=="offline-model"
    assert first["instruction_chars"]==len(request.instructions)
    assert first["instruction_sha256"]==hashlib.sha256(request.instructions.encode()).hexdigest()
    assert first["validation"]=="PASSED" and first["elapsed_ms"]==125
    assert first["persona"]==UNAVAILABLE and first["resource_set"]==UNAVAILABLE
    assert rows[1]["telemetry"]["elapsed_ms"]==250
    assert rows[2]["telemetry"]["attempt"]==2
    summary = rows[-1]["telemetry"]
    assert summary["input_tokens"]=={"known_total":17,"unknown_calls":0}
    assert summary["output_tokens"]=={"known_total":8,"unknown_calls":0}
    assert summary["reported_tool_calls"]=={"known_total":1,"unknown_calls":0}
    assert summary["cost_usd_known_total"]=="0.003" and summary["cost_kind"]=="MIXED"
    assert summary["tool_calls"]==1 and summary["failed_calls"]==0
    assert request.instructions not in human.read_text(encoding="utf-8")
    assert "FAKE-SECRET" not in structured.read_text(encoding="utf-8")


def test_opt_in_trace_exact_workflow_order_and_redaction(tmp_path, logs):
    directory = tmp_path/"logs"/"telemetry-traces"
    policy = TraceConfig("selected", directory,
                         frozenset(("kind","result","count","data","status")),
                         frozenset(("ATTACK","OK")))
    other = WorkflowTelemetry("other",trace=policy)
    with other.scope():
        other.model_call(task(), ModelRequest("other secret", {}), lambda _: ModelResult({}))
    assert not directory.exists()
    wf = WorkflowTelemetry("selected",trace=policy)
    request = ModelRequest("INSTRUCTION-SECRET", {"kind":"ATTACK",
                           "data":{"count":2,"authorization":"BEARER-SECRET",
                                   "result":"UNKNOWN-FREE-TEXT"},
                           "secret":"UNLISTED-SECRET","HIDDEN-KEY":123})
    with wf.scope():
        wf.model_call(task(),request,lambda _: ModelResult({"status":"OK","private":"SECRET-RESPONSE"}),
                      validate=lambda _: True)
        assert wf.tool_call("roll",{"count":1,"password":"SECRET-PASSWORD"},
                            lambda _: {"result":7,"cookie":"SECRET-COOKIE"},request_id="tool-1")=={"result":7,"cookie":"SECRET-COOKIE"}
    assert len(list(directory.glob("*.jsonl")))==1
    rows=events(wf.trace_path)
    assert [r["event"] for r in rows]==["llm.request","llm.response","llm.validation","llm.completed",
                                      "tool.request","tool.response","tool.completed","workflow.summary"]
    assert [r["sequence"] for r in rows]==list(range(1,9))
    assert all(r["correlation_id"]=="selected" for r in rows)
    assert rows[0]["payload"]=={"kind":"ATTACK","data":{"count":2,"result":"[REDACTED]"}}
    assert rows[1]["payload"]=={"status":"OK"}
    assert rows[2]["validation"]=="PASSED"
    assert rows[5]["payload"]=={"result":7}
    for p in (*logs,wf.trace_path):
        raw=p.read_text(encoding="utf-8")
        for forbidden in ("INSTRUCTION-SECRET","BEARER-SECRET","UNLISTED-SECRET",
                          "UNKNOWN-FREE-TEXT","SECRET-RESPONSE","SECRET-PASSWORD",
                          "SECRET-COOKIE","HIDDEN-KEY","other secret"):
            assert forbidden not in raw
    assert "payload" not in events(logs[1])[0]["telemetry"]
    assert wf._file is None


def test_errors_rejections_and_unknown_usage(logs):
    wf=WorkflowTelemetry("failed")
    request=ModelRequest("secret instructions",{})
    def bad(_):
        raise RuntimeError("SECRET ERROR MESSAGE")
    with wf.scope():
        with pytest.raises(RuntimeError, match="SECRET ERROR MESSAGE"):
            wf.model_call(task(),request,bad)
        with pytest.raises(ValidationRejected):
            wf.model_call(task(2),request,lambda _: ModelResult({},Usage(4,None)),validate=lambda _: False)
        with pytest.raises(TypeError):
            wf.model_call(task(3),request,lambda _: None)
        with pytest.raises(RuntimeError):
            wf.tool_call("test",{},bad,request_id="tool-2")
    rows=[r["telemetry"] for r in events(logs[1])]
    assert [r["outcome"] for r in rows[:-1]]==["ERROR","REJECTED","ERROR","ERROR"]
    assert rows[1]["validation"]=="REJECTED"
    assert rows[0]["exception_type"]=="RuntimeError"
    assert rows[-1]["input_tokens"]=={"known_total":4,"unknown_calls":2}
    assert rows[-1]["cost_kind"]==UNAVAILABLE and rows[-1]["cost_usd_known_total"]==UNAVAILABLE
    assert rows[-1]["cost_unknown_calls"]==3 and rows[-1]["failed_calls"]==4
    assert "SECRET ERROR MESSAGE" not in logs[0].read_text(encoding="utf-8")
    assert "secret instructions" not in logs[1].read_text(encoding="utf-8")


@pytest.mark.parametrize("kwargs", [
    {"input_tokens":-1},{"output_tokens":True},{"cost_kind":"ACTUAL"},
    {"cost_usd":Decimal("NaN"),"cost_kind":"ACTUAL"},
    {"cost_usd":Decimal("-1"),"cost_kind":"ESTIMATED"},
    {"cost_usd":Decimal("1")},{"cost_kind":"GUESS"},
])
def test_invalid_usage_rejected(kwargs):
    with pytest.raises(ValueError):
        Usage(**kwargs)


def test_scoping_and_sensitive_fields(tmp_path, logs):
    with pytest.raises(ValueError):
        TraceConfig("x",tmp_path, frozenset(("api_key",)))
    with pytest.raises(ValueError):
        TaskIdentity("x","fake","model","untrusted free text","symbol")
    wf=WorkflowTelemetry("x")
    with pytest.raises(RuntimeError):
        wf.tool_call("x",{},lambda _: None,request_id="y")
    with wf.scope():
        pass
    with pytest.raises(ValueError):
        with wf.scope():
            pass
    log.info("outside")
    assert events(logs[1])[-1]["correlation_id"] is None


def test_explicit_resource_refs_are_versioned_and_not_inferred(logs):
    ref=ResourceIdentity("SK-01","v1.2","f"*64)
    with pytest.raises(ValueError):
        ResourceIdentity("SK-01","v1","wrong")
    ident=task(agent="CombatAgent",skills=(ref,),resource_set=ref,persona=ref,
               instruction_origin="RESOURCE",rule_refs=("rule-1",),tool_refs=("tool-1",))
    wf=WorkflowTelemetry("versioned")
    with wf.scope():
        wf.model_call(ident,ModelRequest("instructions",{}),lambda _:ModelResult({}))
    row=events(logs[1])[0]["telemetry"]
    assert row["agent"]=="CombatAgent" and row["instruction_origin"]=="RESOURCE"
    assert row["resource_set"]==row["persona"]==row["skills"][0]==ref.fields()
    assert row["rule_refs"]==["rule-1"] and row["tool_refs"]==["tool-1"]


def test_validation_exception_and_trace_without_response(tmp_path,logs):
    wf=WorkflowTelemetry("x",trace=TraceConfig("x",tmp_path/"traces"))
    def fail(_):
        raise ValueError("SECRET VALIDATION DETAILS")
    with wf.scope():
        with pytest.raises(ValueError):
            wf.model_call(task(),ModelRequest("private",{}),lambda _:ModelResult({}),validate=fail)
        with pytest.raises(ValueError):
            wf.model_call(task(2),ModelRequest("private",{}),fail)
    rows=events(wf.trace_path)
    assert [r["event"] for r in rows]==["llm.request","llm.response","llm.validation","llm.completed",
                                      "llm.request","llm.completed","workflow.summary"]
    assert rows[2]["validation"]=="ERROR"
    assert "SECRET VALIDATION DETAILS" not in wf.trace_path.read_text(encoding="utf-8")
