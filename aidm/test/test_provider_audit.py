"""DES-035.4 actual transport seam and server-only audit receipts; NO network."""
import hashlib
import io
import json
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from aidm.combat import live_policy
from aidm.combat.live_policy import OpenAIResponsesPolicy
from braider import ModelTransportUnavailable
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
    outcomes=[HTTPError("https://api.openai.com/v1/responses",401,"PRIVATE-ERROR",{"x-request-id":"req_rate1"},io.BytesIO(b"PRIVATE-BODY")),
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
                    with pytest.raises((ModelTransportUnavailable,ValueError)):
                        policy._invoke(instructions="PRIVATE-INSTRUCTIONS",input_text="PRIVATE-CONTEXT",response_schema={})
                    domain_validation("ERROR","MODIFIER")
                else:
                    policy._invoke(instructions="PRIVATE-INSTRUCTIONS",input_text="PRIVATE-CONTEXT",response_schema={})
                    domain_validation("REJECTED","MODIFIER")
    data=[r["telemetry"] for r in rows(logs,"llm.call")]
    assert len(calls)==len(data)==3
    assert [r["attempt"] for r in data]==[1,2,3]
    assert len({r["request_id"] for r in data})==3
    assert [r["http_status"] for r in data]==[401,200,200]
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


def test_real_uvicorn_launch_persists_receipts_with_and_without_trace(tmp_path):
    """A real loopback HTTP server and real RuntimeFileLogger, fake provider only.

    Exercise preflight-style logging, Uvicorn config, ASGI lifespan, threaded
    turn, subsequent turn after one-shot trace, VIEW_LOG, replay and shutdown.
    Separate process avoids changing pytest's logging handlers via Uvicorn.
    """
    import os
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path
    from urllib.request import build_opener, ProxyHandler, Request

    root = Path(__file__).resolve().parents[2]
    runtime = tmp_path/"runtime"
    runtime.mkdir()
    stop, ready = runtime/"stop", runtime/"ready.json"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]

    child = '''
import json, logging, sys
from pathlib import Path
from aidm.local_runtime import RuntimeFileLogger, serve
from aidm.combat import live_policy
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.session import CombatSessionService
from aidm.combat.dice import FixedRollSource
from aidm.combat.test.test_party_plan import ALHO, SHO, plan
from aidm.config import load_config
from aidm.web.app import create_chat_app

root=Path(sys.argv[1])
calls=root/"calls.jsonl"
def transport(body,key,timeout):
    obj=json.loads(body)
    name=obj.get("text",{}).get("format",{}).get("name")
    packet=json.loads(obj["input"])
    request=packet.get("request",packet.get("task",{}))
    if name=="dm_combat_conversation":
        result={"route":"ACTION","answer":"","evidence":[]}
    elif name=="combat_round_plan":
        result=plan(ALHO,SHO)
    else:
        assert request.get("task")=="NARRATE", request
        result={"narration":"The verified exchange concludes."}
    with calls.open("a",encoding="utf-8") as f:
        f.write(json.dumps({"schema":name,"task":request.get("task")})+"\\n")
    return {"id":"resp_fixture","model":"gpt-4.1-mini","status":"completed",
            "usage":{"input_tokens":10,"output_tokens":2,"total_tokens":12},
            "output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(result)}]}]}

settings=load_config(environ={"AIDM_MODE":"test","AIDM_LOG_LEVEL":"INFO"})
logger=RuntimeFileLogger(root)
logger.start(settings)
policy=OpenAIResponsesPolicy(api_key="FAKE-PRIVATE-KEY",model="gpt-4.1-mini",
    transport=transport,trace_directory=root/"logs"/"provider-traces")
specialist=CombatRoundAgent.from_live_policy(policy)
source=FixedRollSource((6,2,*([1]*6),6,2,*([1]*6)))
service=CombatSessionService(whole_party=True,intent_policy=specialist,
    roll_source_factory=lambda:source)
app=create_chat_app(settings=settings,logger=logger,combat_session_handler=service)
# Reproduce a disabled named logger at the transition from preparation to
# serving; the application lifespan must reclaim it.
logging.getLogger("aidm.technical").disabled=True
raise SystemExit(serve(app,int(sys.argv[2]),root/"stop",root/"ready.json"))
'''
    env=dict(os.environ)
    env["AIDM_MODE"]="test"
    env["AIDM_LIVE_LLM"]="0"
    env.pop("OPENAI_API_KEY",None)
    env.pop("AIDM_TRACE_NEXT_TURN",None)
    opener=build_opener(ProxyHandler({}))
    base=f"http://127.0.0.1:{port}"
    def http(path, body=None):
        request=Request(base+path,data=json.dumps(body).encode() if body is not None else None,
                        headers={"Content-Type":"application/json"})
        with opener.open(request,timeout=8) as res:
            return json.load(res)
    with (tmp_path/"server-output.txt").open("wb") as output:
        process=subprocess.Popen([sys.executable,"-B","-c",child,str(runtime),str(port)],
                                 cwd=root,env=env,stdout=output,stderr=output)
        try:
            deadline=time.monotonic()+20
            while not ready.exists() and process.poll() is None and time.monotonic()<deadline:
                time.sleep(.1)
            assert ready.exists(), (tmp_path/"server-output.txt").read_text(encoding="utf-8",errors="replace")
            assert http("/health")["ready"] is True
            structured=runtime/"logs"/"technical.jsonl"
            human=runtime/"logs"/"technical.log"
            assert len(rows(structured,"runtime.audit_ready"))==2
            assert "Meta Service READY" in human.read_text(encoding="utf-8")
            view=http("/api/turn",{"session_id":"audit","combat":{"kind":"START"}})["combat"]
            def declaration(v, ident):
                d=v["next_decision"]
                return {"session_id":"audit","correlation_id":"corr-"+ident,
                        "message":"Alho uses his flail on Orc 1 and Sho attacks Orc 2 with her axe.",
                        "combat":{"kind":"DECLARE","encounter_id":v["encounter_id"],
                                  "decision_token":d["decision_token"],
                                  "expected_encounter_version":v["state_version"],
                                  "client_action_id":ident,"log_since_sequence":v["log_next_cursor"]}}
            first=declaration(view,"one")
            v2=http("/api/turn",first)["combat"]
            assert v2["current_round"]==2
            receipt1=rows(structured,"llm.call")
            assert [r["telemetry"]["task"] for r in receipt1]==["DM-01","CB-01","CB-05"]
            assert all(r["telemetry"]["validation"]=="PASSED" for r in receipt1)
            assert all(r["correlation_id"]=="corr-one" for r in receipt1)
            assert all(r["telemetry"]["transport_mode"]=="INJECTED_TRANSPORT" for r in receipt1)
            traces=list((runtime/"logs"/"provider-traces").glob("*.telemetry.jsonl"))
            assert len(traces)==1
            assert all(r["correlation_id"]=="corr-one" for r in rows(traces[0]))
            v3=http("/api/turn",declaration(v2,"two"))["combat"]
            assert v3["current_round"]==3
            receipts=rows(structured,"llm.call")
            assert [r["telemetry"]["task"] for r in receipts[len(receipt1):]]==["DM-01","CB-01","CB-05"]
            assert all(r["telemetry"]["validation"]=="PASSED" for r in receipts)
            assert all(r["correlation_id"]=="corr-two" for r in receipts[len(receipt1):])
            assert len(list((runtime/"logs"/"provider-traces").glob("*.telemetry.jsonl")))==1
            assert len(receipts)==len((runtime/"calls.jsonl").read_text().splitlines())
            before=rows(structured)
            calls_before=(runtime/"calls.jsonl").read_bytes()
            http("/api/turn",{"session_id":"audit","combat":{"kind":"VIEW_LOG","encounter_id":v3["encounter_id"]}})
            assert http("/api/turn",first)["status"]=="BLOCKED"
            after=rows(structured)
            assert after[:len(before)]==before
            # HTTP lifecycle diagnostics are permitted for read-only/rejected
            # requests; neither operation may add any provider or game event.
            tail=after[len(before):]
            assert len(tail)==6
            for index in (0,3):
                group=tail[index:index+3]
                assert [r["telemetry"]["event"] for r in group]==[
                    "turn.worker.started","turn.worker.finished","turn.http.finished"]
                assert len({r["correlation_id"] for r in group})==1
                assert len({r["telemetry"]["request_id"] for r in group})==1
            assert (runtime/"calls.jsonl").read_bytes()==calls_before
            assert len(rows(structured,"llm.call"))==len(receipts)
            assert len(list((runtime/"logs"/"provider-traces").glob("*.telemetry.jsonl")))==1
            assert "FAKE-PRIVATE-KEY" not in human.read_text(encoding="utf-8")
            assert "FAKE-PRIVATE-KEY" not in structured.read_text(encoding="utf-8")
        finally:
            stop.touch()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        assert process.returncode==0


def test_dm_validation_reason_correlated_in_normal_and_restricted_receipts(logs,tmp_path):
    from aidm.dm.combat_queries import CombatConversationAgent, DecisionError
    proposals=[
        {"route":"INFORMATION","answer":None,"evidence":["PRIVATE-CITATION"]},
        {"route":"ACTION","answer":None,"evidence":["scope"]},
    ]
    requests=[]
    def transport(body,key,timeout):
        requests.append(json.loads(body))
        return ProviderResponse(response(json.dumps(proposals.pop(0))),"req_fixture123",200)
    policy=OpenAIResponsesPolicy(api_key="PRIVATE-API-KEY",model="gpt-4.1-mini",
                                 transport=transport,trace_directory=tmp_path/"dm-trace")
    dm=CombatConversationAgent.from_live_policy(policy)
    with audit_turn("dm-reason","turn-dm-reason"):
        audit_round("enc-fixture",1)
        assert dm.interpret(text="PRIVATE-UTTERANCE",facts={"scope":{"input_kind":"PARTY_DECLARATION"}},trace_id="dm-reason").route=="ACTION"
    calls=[r["telemetry"] for r in rows(logs,"llm.call")]
    validations=[r["telemetry"] for r in rows(logs,"llm.domain_validation")]
    assert len(requests)==len(calls)==len(validations)==2
    assert [v.get("validation_reason") for v in validations]==["ANSWER_REQUIRED",None]
    assert [v["request_id"] for v in validations]==[c["request_id"] for c in calls]
    assert [v["attempt"] for v in validations]==[1,2]
    assert [v["validation"] for v in validations]==["REJECTED","PASSED"]
    assert all(v["validation_layer"]=="DM_ROUTE" for v in validations)
    trace=next((tmp_path/"dm-trace").glob("*.telemetry.jsonl"))
    trace_validations=[v for v in rows(trace) if v["event"]=="llm.domain_validation"]
    assert [v.get("validation_reason") for v in trace_validations]==["ANSWER_REQUIRED",None]
    for p in (logs,logs.with_name("technical.log"),trace):
        data=p.read_text(encoding="utf-8")
        assert "PRIVATE-" not in data


def test_unapproved_domain_validation_reason_is_not_logged(logs):
    policy=OpenAIResponsesPolicy(api_key="fake",model="fixture-model",
                                 transport=lambda *args: response("{}"))
    with audit_turn("unapproved-reason","turn-1"):
        with provider_task("INTERPRET"):
            policy._invoke(instructions="private",input_text="private",response_schema={})
            domain_validation("REJECTED","DM_ROUTE",reason="PRIVATE-ARBITRARY-REASON")
    value=rows(logs,"llm.domain_validation")[0]["telemetry"]
    assert "validation_reason" not in value
    assert "PRIVATE-ARBITRARY-REASON" not in logs.read_text(encoding="utf-8")


def test_why_the_host_refused_an_order_is_logged_as_its_code_and_nothing_else(logs):
    """BON, 30 December: the log said PASSED for a plan whose spell could not be cast, and nobody could see why the DM asked again."""
    policy=OpenAIResponsesPolicy(api_key="fake",model="fixture-model",transport=lambda *args: response("{}"))
    with audit_turn("host-refusal","turn-1"):
        for code in ("OUT_OF_RANGE",None,"Orc 2 is just over 120 ft away"):
            with provider_task("PLAN"):
                policy._invoke(instructions="private",input_text="private",response_schema={})
                domain_validation("PASSED","ROUND_PLAN",host_refusal=code)
    assert [r["telemetry"].get("host_refusal") for r in rows(logs,"llm.domain_validation")]==["OUT_OF_RANGE",None,None]
    assert "120 ft" not in logs.read_text(encoding="utf-8")


@pytest.mark.parametrize("full", [False, True])
def test_explicit_full_trace_replays_exact_dm_payload_and_all_attempts(logs,tmp_path,monkeypatch,full):
    from aidm.dm.combat_queries import CombatConversationAgent, DecisionError, validate_decision
    # First response lacks the message required for a non-action route.
    rejected='{"route":"INFORMATION","answer":null,"evidence":["EXACT-ANSWER"]}'
    accepted='{"route":"CLARIFY","answer":"EXACT-QUESTION","evidence":[]}'
    raw_bodies=[json.dumps(response(text),indent=2).encode("utf-8") for text in (rejected,accepted)]
    captured=[]
    class Reply:
        status=200
        headers={"x-request-id":"req_debug"}
        def __init__(self,raw): self.raw=raw
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self,n): return self.raw
    queue=list(raw_bodies)+[raw_bodies[1]]
    def once(request,timeout):
        captured.append(request.data)
        return Reply(queue.pop(0))
    monkeypatch.setattr(live_policy,"urlopen",once)
    policy=OpenAIResponsesPolicy(api_key="EXACT-PRIVATE-KEY",model="gpt-4.1-mini",
        trace_directory=tmp_path/"private",trace_full_payload=full)
    dm=CombatConversationAgent.from_live_policy(policy)
    facts={"scope":{"visible":"EXACT-CONTEXT"}}
    with audit_turn("debug-turn","debug-request"):
        audit_round("enc-fixture",1)
        result=dm.interpret(text="EXACT-UTTERANCE",facts=facts,trace_id="debug-turn")
    assert result.route=="CLARIFY" and len(captured)==2
    path=next((tmp_path/"private").glob("*.telemetry.jsonl"))
    trace=rows(path)
    debug=[r for r in trace if r["event"].startswith("llm.debug.")]
    if full:
        req=[r for r in debug if r["event"]=="llm.debug.request"]
        resp=[r for r in debug if r["event"]=="llm.debug.response"]
        parsed=[r for r in debug if r["event"]=="llm.debug.extracted"]
        assert len(req)==len(resp)==len(parsed)==2
        for i in range(2):
            body=json.loads(captured[i])
            assert req[i]["payload"]["request_body"]==captured[i].decode()
            assert req[i]["payload"]["rendered_instructions"]==body["instructions"]
            assert req[i]["payload"]["input_text"]==body["input"]
            assert resp[i]["payload"]["raw_response_body"]==raw_bodies[i].decode()
            assert parsed[i]["payload"]["extracted_text"]==(rejected,accepted)[i]
            assert parsed[i]["payload"]["decoded_proposal"]==json.loads((rejected,accepted)[i])
            assert parsed[i]["request_id"]==req[i]["request_id"]==resp[i]["request_id"]
            assert req[i]["attempt"]==i+1 and req[i]["task"]=="DM-01"
        with pytest.raises(DecisionError,match="ANSWER_REQUIRED"):
            validate_decision(parsed[0]["payload"]["extracted_text"],facts)
        assert validate_decision(parsed[1]["payload"]["extracted_text"],facts)==result
    else:
        assert not debug
        assert "EXACT-UTTERANCE" not in path.read_text(encoding="utf-8")
    with audit_turn("next-turn","next-request"):
        dm.interpret(text="SECOND-PRIVATE-TURN",facts=facts,trace_id="next-turn")
    assert len(captured)==3 and len(list((tmp_path/"private").glob("*.telemetry.jsonl")))==1
    assert "SECOND-PRIVATE-TURN" not in path.read_text(encoding="utf-8")
    for file in (logs,logs.with_name("technical.log")):
        assert "EXACT-UTTERANCE" not in file.read_text(encoding="utf-8")
        assert "EXACT-CONTEXT" not in file.read_text(encoding="utf-8")
        assert "EXACT-ANSWER" not in file.read_text(encoding="utf-8")
    assert "EXACT-PRIVATE-KEY" not in path.read_text(encoding="utf-8")
    outcomes=[r for r in trace if r["event"]=="llm.domain_validation"]
    assert outcomes[0]["validation_reason"]=="ANSWER_REQUIRED"
    assert outcomes[1]["validation"]=="PASSED"


def test_full_trace_omits_credential_containing_payload_and_handles_parse_failure(logs,tmp_path):
    secret="SYNTHETIC-EXACT-CREDENTIAL"
    def transport(body,key,timeout):
        return ProviderResponse(response(secret),"req_secret",200)
    policy=OpenAIResponsesPolicy(api_key=secret,model="fixture-model",transport=transport,
        trace_directory=tmp_path/"private",trace_full_payload=True)
    with audit_turn("secret-debug","request"):
        with provider_task("INTERPRET"):
            assert policy._invoke(instructions="private",input_text=secret,response_schema={})==secret
            domain_validation("REJECTED","DM_ROUTE",reason="INVALID_JSON")
    p=next((tmp_path/"private").glob("*.telemetry.jsonl"))
    debug=[r for r in rows(p) if r["event"].startswith("llm.debug.")]
    assert len(debug)==3 and all(r["payload"]=={"capture_status":"SECRET_OMITTED"} for r in debug)
    assert secret not in p.read_text(encoding="utf-8")
    assert secret not in logs.read_text(encoding="utf-8")


def test_full_trace_captures_bounded_invalid_wire_body_not_http_error_body(logs,tmp_path,monkeypatch):
    raw=b"{invalid-json-body"
    class Reply:
        headers={"x-request-id":"req_invalid"}
        status=200
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self,n): return raw
    monkeypatch.setattr(live_policy,"urlopen",lambda *a,**k:Reply())
    policy=OpenAIResponsesPolicy(api_key="TEST-PRIVATE-KEY",model="fixture-model",
        trace_directory=tmp_path/"private",trace_full_payload=True)
    with audit_turn("decode-debug","request"):
        with provider_task("INTERPRET"):
            with pytest.raises(ProviderResponseError):
                policy._invoke(instructions="private",input_text="request",response_schema={})
    trace=rows(next((tmp_path/"private").glob("*.telemetry.jsonl")))
    failure=next(r for r in trace if r["event"]=="llm.debug.parse_failure")
    assert failure["payload"]["raw_response_body"]==raw.decode()
    assert failure["payload"]["stage"]=="TRANSPORT_OR_WIRE_DECODE"
    assert raw.decode() not in logs.read_text(encoding="utf-8")


def test_full_trace_sink_failure_does_not_retry_completed_call(logs,tmp_path):
    blocked=tmp_path/"not-directory"
    blocked.write_text("blocked")
    calls=[]
    def transport(*args):
        calls.append(1)
        return response("valid")
    policy=OpenAIResponsesPolicy(api_key="TEST-PRIVATE-KEY",model="fixture-model",
        transport=transport,trace_directory=blocked,trace_full_payload=True)
    with audit_turn("failed-debug","request"):
        assert policy._invoke(instructions="private",input_text="private")=="valid"
    assert calls==[1]


def test_full_trace_captures_dm_to_cb01_same_turn_and_invalid_extraction(logs,tmp_path):
    from aidm.dm.combat_queries import CombatConversationAgent
    from aidm.combat.party_plan import PartyPlanAgent, PlanError
    raw_action='{"route":"ACTION","answer":null,"evidence":["scope"]}'
    raw_plan='{"status":"UNSUPPORTED","orders":[],"clarify_actor":null,"message":"Not available."}'
    queue=[response(raw_action),response(raw_plan),response("")]
    calls=[]
    def transport(body,key,timeout):
        calls.append(json.loads(body))
        return queue.pop(0)
    policy=OpenAIResponsesPolicy(api_key="TEST-PRIVATE-KEY",model="fixture-model",
        transport=transport,trace_directory=tmp_path/"private",trace_full_payload=True)
    dm=CombatConversationAgent.from_live_policy(policy)
    cb=PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(policy))
    utterance="EXACT-PARTY-DECLARATION"
    with audit_turn("shared-debug","shared-request"):
        assert dm.interpret(text=utterance,facts={"scope":{}},trace_id="shared-debug").route=="ACTION"
        assert cb.propose_plan(operation="HUMAN",text=utterance,context={},
            repair_reason=None,trace_id="shared-debug").status=="UNSUPPORTED"
        domain_validation("PASSED","ROUND_PLAN")
        with provider_task("HUMAN"):
            with pytest.raises(ValueError):
                policy._invoke(instructions="private",input_text="private",response_schema={})
            domain_validation("ERROR","ROUND_PLAN",reason="MODEL_UNAVAILABLE")
    trace=rows(next((tmp_path/"private").glob("*.telemetry.jsonl")))
    reqs=[r for r in trace if r["event"]=="llm.debug.request"]
    assert [r["task"] for r in reqs]==["DM-01","CB-01","CB-01"]
    assert json.loads(reqs[1]["payload"]["input_text"])["request"]["original_player_text"]==utterance
    assert len(calls)==3
    failed=next(r for r in trace if r["event"]=="llm.debug.parse_failure")
    assert failed["payload"]["stage"]=="OUTPUT_EXTRACTION"
    assert failed["request_id"]==reqs[2]["request_id"]
    last=[r for r in trace if r["event"]=="llm.domain_validation"][-1]
    assert last["validation_reason"]=="MODEL_UNAVAILABLE"
    assert last["request_id"]==failed["request_id"]
    assert utterance not in logs.read_text(encoding="utf-8")



@pytest.mark.parametrize("failure", ["timeout", "rate_limit", "connection"])
def test_transient_provider_retry_is_same_wire_and_separate_receipt(logs, failure):
    calls = []
    def transport(body, key, timeout):
        calls.append((body, timeout))
        if len(calls) == 1:
            if failure == "timeout":
                raise TimeoutError("PRIVATE-TIMEOUT")
            if failure == "rate_limit":
                raise HTTPError("https://api.openai.com/v1/responses", 429,
                                "PRIVATE-ERROR", {"x-request-id":"req_rate"}, None)
            raise ConnectionResetError("PRIVATE-CONNECTION")
        return response('{"kind":"HOLD","target_id":null}')
    policy = OpenAIResponsesPolicy(api_key="PRIVATE-KEY", model="fixture", transport=transport)
    with audit_turn("technical-retry","request-retry"):
        begin_attempt(3)
        with provider_task("EVALUATE_BATCH_MODIFIERS"):
            assert policy._invoke(instructions="PRIVATE-INSTRUCTIONS", input_text="PRIVATE-INPUT")
    assert len(calls) == 2 and calls[0][0] == calls[1][0]
    assert all(0 < timeout <= policy.timeout_seconds for _,timeout in calls)
    data = [r["telemetry"] for r in rows(logs,"llm.call")]
    assert len(data) == 2
    assert [r["attempt"] for r in data] == [3,3]
    assert [r["transport_attempt"] for r in data] == [1,2]
    assert data[0]["request_id"] != data[1]["request_id"]
    assert "PRIVATE-" not in logs.read_text(encoding="utf-8")


def test_retry_respects_elapsed_deadline(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(live_policy, "monotonic", lambda: now[0])
    timeouts = []
    def transport(body, key, timeout):
        timeouts.append(timeout)
        now[0] += 15
        raise TimeoutError("private")
    policy = OpenAIResponsesPolicy(api_key="test",model="fixture",transport=transport)
    with pytest.raises(ModelTransportUnavailable):
        policy._invoke(instructions="instructions",input_text="original")
    assert timeouts == [10,5]
    now[0] = 100
    timeouts.clear()
    def late(body,key,timeout):
        timeouts.append(timeout)
        now[0] += 21
        raise TimeoutError()
    policy = OpenAIResponsesPolicy(api_key="test",model="fixture",transport=late)
    with pytest.raises(ModelTransportUnavailable):
        policy._invoke(instructions="instructions",input_text="original")
    assert timeouts == [10]
