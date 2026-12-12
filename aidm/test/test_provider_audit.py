"""DES-035.4 actual transport seam and server-only audit receipts; NO network."""
import hashlib
import io
import json
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from aidm.combat import live_policy
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.test.test_combat_session import make_app, start, act, log as view_log
from aidm.logging import configure_logging, close_logging, set_identity_provider, log
from aidm.provider_audit import (
    ProviderResponse, ProviderResponseError, audit_turn, audit_round,
    begin_attempt, domain_validation, provider_receipt, provider_task,
)


@pytest.fixture
def logs(tmp_path):
    target=tmp_path/"technical.jsonl"
    configure_logging(path=tmp_path/"technical.log",json_path=target)
    set_identity_provider(lambda:{"source_sha":"a"*40,"version":"0.3.3.1"})
    yield target
    close_logging()
    set_identity_provider(None)


def rows(path,event=None):
    data=[json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [r for r in data if event is None or r.get("telemetry",{}).get("event")==event]


def response(text="{}"):
    return {"id":"resp_fixture123","model":"gpt-4.1-mini-2025-04-14",
            "status":"completed","created_at":1760000000,
            "usage":{"input_tokens":42,"output_tokens":9,"total_tokens":51,
                     "input_tokens_details":{"cached_tokens":12},"output_tokens_details":{"reasoning_tokens":3}},
            "output":[{"type":"message","content":[{"type":"output_text","text":text}]}]}


def test_real_transport_header_seam_no_store_and_redaction(monkeypatch,logs,tmp_path):
    seen=[]
    class Reply:
        headers={"x-request-id":"req_fixture123"}
        status=200
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self,n): return json.dumps(response('{"kind":"HOLD","target_id":null}')).encode()
    def open_once(request,timeout):
        seen.append((request,timeout))
        return Reply()
    monkeypatch.setattr(live_policy,"urlopen",open_once)
    policy=OpenAIResponsesPolicy(api_key="FAKE-AUTH-SECRET",model="gpt-4.1-mini",
                                 trace_directory=tmp_path/"trace")
    agent=CombatRoundAgent.from_live_policy(policy)
    with audit_turn("corr-1","turn-1"):
        audit_round("enc-1",3)
        assert agent.propose_scoped(player_text="PRIVATE-PLAYER-TEXT",actor_id="pc",
                                   allowed_targets=("target",),trace_id="corr-1")==("HOLD",None)
    assert len(seen)==1
    payload=json.loads(seen[0][0].data)
    assert payload["store"] is False
    assert seen[0][0].get_header("Authorization")=="Bearer FAKE-AUTH-SECRET"
    receipt=rows(logs,"llm.call")[0]
    d=receipt["telemetry"]
    assert receipt["source_sha"]=="a"*40 and receipt["correlation_id"]=="corr-1"
    assert d["transport_mode"]=="INJECTED_TRANSPORT" # patched HTTPS seam is not live proof
    assert d["provider_request_id"]=="req_fixture123" and d["provider_response_id"]=="resp_fixture123"
    assert d["provider_status"]=="completed" and d["http_status"]==200
    assert d["returned_model"]=="gpt-4.1-mini-2025-04-14"
    assert d["provider_created_at"]==1760000000
    assert (d["input_tokens"],d["output_tokens"],d["provider_total_tokens"])==(42,9,51)
    assert d["cost_kind"]=="UNAVAILABLE" and d["provider_elapsed_ms"]>=0
    assert d["provider_cached_tokens"]==12 and d["provider_reasoning_tokens"]==3
    assert d["store"] is False and d["max_output_tokens"]==250 and d["response_text_chars"]>0
    assert d["instruction_sha256"]==hashlib.sha256(payload["instructions"].encode()).hexdigest()
    assert d["task"]=="CB-03" and d["task_operation"]=="INTENT" and d["round_index"]==3 and d["turn_request_id"]=="turn-1"
    validation=rows(logs,"llm.domain_validation")[0]["telemetry"]
    assert validation["request_id"]==d["request_id"] and validation["validation"]=="PASSED"
    trace=list((tmp_path/"trace").glob("*.telemetry.jsonl"))
    assert len(trace)==1
    data=rows(trace[0])
    assert [r["sequence"] for r in data]==list(range(1,len(data)+1))
    assert all(r["correlation_id"]=="corr-1" for r in data)
    assert any(r["event"]=="llm.domain_validation" for r in data)
    for p in (logs,logs.with_name("technical.log"),trace[0]):
        raw=p.read_text(encoding="utf-8")
        assert "FAKE-AUTH-SECRET" not in raw and "PRIVATE-PLAYER-TEXT" not in raw
        assert payload["instructions"] not in raw
    with audit_turn("other","turn-2"):
        agent.propose_scoped(player_text="hold",actor_id="pc",allowed_targets=("target",))
    assert len(seen)==2 and len(list((tmp_path/"trace").glob("*")))==1


def test_actual_session_view_log_and_replay_no_call_or_receipt(logs,tmp_path):
    calls=[]
    def transport(body,key,timeout):
        calls.append(body)
        # Legacy policy uses deterministic HOLDs; only existing narration calls.
        return ProviderResponse(response("The party holds."),"req_fake1",200)
    policy=OpenAIResponsesPolicy(api_key="FAKE",model="fixture-model",transport=transport,
                                 trace_directory=tmp_path/"trace")
    app,service,_=make_app(policy=policy)
    with TestClient(app) as client:
        initial=start(client)["combat"]
        acted=act(client,initial,"HOLD",action_id="audit-action")
        assert acted["combat"]["state_version"]>initial["state_version"]
        count=len(calls)
        assert count>0
        assert len(rows(logs,"llm.call"))==count
        view_log(client,acted["combat"])
        act(client,initial,"HOLD",action_id="audit-action")
        assert len(calls)==count and len(rows(logs,"llm.call"))==count
    assert all(r["telemetry"]["transport_mode"]=="INJECTED_TRANSPORT" for r in rows(logs,"llm.call"))


def test_failed_attempts_and_invalid_payload_preserve_single_invocation(logs,tmp_path):
    calls=[]
    outcomes=[HTTPError("https://api.openai.com/v1/responses",429,"PRIVATE-ERROR",{"x-request-id":"req_rate1"},io.BytesIO(b"PRIVATE-BODY")),
              ProviderResponse({"status":"incomplete","id":"resp_incomplete","usage":{"input_tokens":4,"output_tokens":2}},"req_incomplete",200),
              ProviderResponse(response('{"kind":"HOLD","target_id":null}'),"req_success",200)]
    def transport(body,key,timeout):
        calls.append(body)
        item=outcomes.pop(0)
        if isinstance(item,Exception): raise item
        return item
    policy=OpenAIResponsesPolicy(api_key="PRIVATE-KEY",model="gpt-4.1-mini",transport=transport)
    with audit_turn("retry","turn-3"):
        for attempt in (1,2,3):
            begin_attempt(attempt)
            with provider_task("EVALUATE_MELEE_MODIFIERS"):
                if attempt<3:
                    with pytest.raises((HTTPError,ValueError)):
                        policy._invoke(instructions="PRIVATE-INSTRUCTIONS",input_text="PRIVATE-CONTEXT",response_schema={})
                    domain_validation("ERROR","MODIFIER")
                else:
                    policy._invoke(instructions="PRIVATE-INSTRUCTIONS",input_text="PRIVATE-CONTEXT",response_schema={})
                    domain_validation("REJECTED","MODIFIER")
    data=[r["telemetry"] for r in rows(logs,"llm.call")]
    assert len(calls)==len(data)==3
    assert [r["attempt"] for r in data]==[1,2,3]
    assert len({r["request_id"] for r in data})==3
    assert [r["http_status"] for r in data]==[429,200,200]
    assert [r["provider_status"] for r in data]==["UNAVAILABLE","incomplete","completed"]
    assert data[0]["provider_request_id"]=="req_rate1"
    assert data[1]["input_tokens"]==4 and data[1]["validation"]=="ERROR"
    assert data[2]["validation"]=="PASSED"
    assert rows(logs,"llm.domain_validation")[-1]["telemetry"]["validation"]=="REJECTED"
    assert rows(logs,"workflow.telemetry")[-1]["telemetry"]["input_tokens"]=={"known_total":46,"unknown_calls":1}
    assert "PRIVATE-" not in logs.read_text(encoding="utf-8")


def test_trace_and_logger_failure_never_reexecutes_provider(monkeypatch,tmp_path,logs):
    blocked=tmp_path/"not-a-directory"
    blocked.write_text("file")
    calls=[]
    def transport(*args):
        calls.append(1)
        return response("text")
    policy=OpenAIResponsesPolicy(api_key="fake",model="fixture",transport=transport,trace_directory=blocked)
    def fail(*args,**kwargs):
        raise OSError("PRIVATE DIAGNOSTIC FAILURE")
    monkeypatch.setattr(log,"event",fail)
    with audit_turn("safe","turn"):
        assert policy._invoke(instructions="private",input_text="private")=="text"
        domain_validation("PASSED","NARRATION")
    assert calls==[1]


@pytest.mark.parametrize("bad",[{},{"id":"sk-private","status":["completed"],"created_at":float("nan"),
                                 "model":"PRIVATE_MODEL","usage":{"input_tokens":True,"output_tokens":-1}},
                               {"created_at":10**400,"usage":None,"output":None}])
def test_unavailable_and_malformed_provider_metadata(bad):
    meta,usage,count=provider_receipt(bad)
    assert meta["provider_response_id"]=="UNAVAILABLE" and meta["returned_model"]=="UNAVAILABLE"
    assert meta["provider_created_at"]=="UNAVAILABLE"
    assert usage.input_tokens is None and usage.output_tokens is None
    assert count is None


@pytest.mark.parametrize("bad",[b"not JSON",b"[]",b"x"*262145], ids=["invalid-json","non-object","oversize"])
def test_invalid_wire_response_preserves_only_header(monkeypatch,bad):
    class Reply:
        headers={"x-request-id":"req_invalid"}
        status=200
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self,n): return bad
    monkeypatch.setattr(live_policy,"urlopen",lambda *a,**k:Reply())
    with pytest.raises(ProviderResponseError) as e:
        live_policy._post_json(b"{}","fake",1)
    assert provider_receipt(error=e.value)[0]["provider_request_id"]=="req_invalid"
