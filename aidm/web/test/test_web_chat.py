"""AIDM-DES-014.1 — Meta-served browser chat and real stub integration tests.

Purpose: Prove one local app, static page, and Browser/Meta/DM/Combat seam.
Usage: python -m pytest aidm/web/test/test_web_chat.py -q
Change Log: 2026-11-20 DAVOS — first HTML chat and stub roundtrip tests.
            2026-11-20 DAVOS — AIDM-DES-025.2 new combat session capability.
            2026-11-20 DAVOS — restrict unsafe HTML source check to property access.

Browser DOM/fetch contract tests are separate, offline Node built-in tests at
aidm/web/test/chat_client.test.mjs; pytest does not execute JavaScript.
"""

from __future__ import annotations

import importlib
import mimetypes
import pytest
from fastapi.testclient import TestClient

from braider import FakeModelRuntime, ModelChoice, ModelTarget
from aidm.combat import CombatAgent
from aidm.config import load_config
from aidm.internal_messages import ErrorCode, ResultStatus, safe_failure
from aidm.web import create_chat_app


class FakeLogger:
    def start(self, settings): pass
    def info(self, message): pass
    def error(self, message): pass
    def close(self): pass


def app(**overrides):
    settings = load_config(
        environ={"AIDM_MODE": "test"},
        dotenv_path="/definitely/missing/.env",
    )
    return create_chat_app(settings=settings, logger=FakeLogger(), **overrides)


def test_single_meta_app_serves_chat_and_same_origin_modules():
    instance = app()
    with TestClient(instance) as client:
        page = client.get("/chat")
        assert page.status_code == 200
        assert "<!doctype html>" in page.text
        assert 'id="transcript"' in page.text
        assert 'id="chat-form"' in page.text
        assert 'id="player-message"' in page.text
        assert 'id="send-button"' in page.text
        assert 'id="game-clock" class="game-clock" role="status"' in page.text
        assert "Game time: Unavailable" in page.text
        assert page.text.index('id="game-clock"') < page.text.index('id="journal-details"')
        assert 'src="./static/chat.mjs"' in page.text
        assert "/api/turn" not in page.text  # The JS module owns HTTP wiring.
        assert "default-src 'none'" in page.headers["content-security-policy"]
        assert page.headers["cache-control"] == "no-store"

        assert client.get("/").url.path == "/chat"
        for filename in ("client.mjs", "chat.mjs", "chat.css"):
            asset = client.get(f"/static/{filename}")
            assert asset.status_code == 200
        assert "javascript" in client.get("/static/client.mjs").headers["content-type"]
        assert client.get("/health").json() == {"state": "READY", "ready": True}
        assert client.get("/status").json()["capabilities"] == ["combat", "combat_session", "dm"]



def test_es_modules_ignore_host_windows_plain_text_mime_registry(monkeypatch):
    """The server must correct an OS registry mapping before StaticFiles serves ES modules."""
    mimetypes.init()
    monkeypatch.setitem(mimetypes.types_map, ".mjs", "text/plain")
    with TestClient(app()) as client:
        for name in ("client.mjs", "chat.mjs"):
            module = client.get(f"/static/{name}")
            assert module.status_code == 200
            assert module.headers["content-type"].startswith("text/javascript")


def test_frontend_only_references_existing_meta_turn_api_and_safe_text():
    with TestClient(app()) as client:
        js = client.get("/static/client.mjs").text
        ui = client.get("/static/chat.mjs").text
        assert 'endpoint = "/api/turn"' in js
        assert 'this.fetcher(this.endpoint,' in js
        assert "POST" in js and "session_id" in js and "correlation_id" in js
        assert "fetch(" not in ui and "/api/combat" not in (js + ui)
        assert "textContent" in ui
        # The source comment documents "never innerHTML"; reject actual
        # DOM property access rather than the harmless comment text.
        assert ".innerHTML" not in ui
        assert 'role="log"' in client.get("/chat").text
        assert "maxlength=\"4000\"" in client.get("/chat").text


def test_real_meta_dm_combat_chain_preserves_original_period_text_and_ids():
    combat_runtime = FakeModelRuntime("SECRET proposal never returned")
    targets = {ModelChoice.BALANCED: ModelTarget("offline-fake", "synthetic")}
    combat_agent = CombatAgent(
        runtime=combat_runtime, model_targets=targets,
        approved_encounter_context="Only synthetic test actors",
    )
    calls = []

    def spy_combat(request):
        calls.append(request)
        return combat_agent.handle(request)

    with TestClient(app(combat_handler=spy_combat)) as client:
        original = "I swing my sword at the orc."
        response = client.post("/api/turn", json={
            "message": original, "session_id": "browser-session",
            "correlation_id": "browser-correlation",
        })
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "COMPLETED"
        assert body["message"] == (
            "Simulation only: the combat intention was received; "
            "no dice were rolled, no damage was calculated, "
            "and no hit points or world state were changed."
        )
        assert body["session_id"] == "browser-session"
        assert body["correlation_id"] == "browser-correlation"
        assert body["request_id"].startswith("call-")
        assert body["simulated"] is True
        assert body["tool_outcome"] == {"mock": True}
        assert "SECRET" not in response.text
        assert "committed_effects" not in body and "event_refs" not in body

        assert len(calls) == 1 and len(combat_runtime.calls) == 1
        assert calls[0].payload["player_text"] == original
        assert calls[0].session_id == body["session_id"]
        assert calls[0].correlation_id == body["correlation_id"]
        assert calls[0].parent_request_id == body["request_id"]
        assert calls[0].request_id != body["request_id"]
        assert calls[0].encounter_id == "synthetic-combat-demo"
        assert combat_runtime.calls[0]["input_text"] == original


def test_two_valid_browser_turns_use_same_session_distinct_correlations():
    with TestClient(app()) as client:
        bodies = [
            client.post("/api/turn", json={
                "message": "I swing my sword at the orc.",
                "session_id": "same-session",
                "correlation_id": f"turn-{i}",
            }).json()
            for i in (1, 2)
        ]
    assert [x["status"] for x in bodies] == ["COMPLETED", "COMPLETED"]
    assert [x["correlation_id"] for x in bodies] == ["turn-1", "turn-2"]
    assert [x["session_id"] for x in bodies] == ["same-session", "same-session"]
    assert bodies[0]["request_id"] != bodies[1]["request_id"]


def test_noncombat_turn_blocks_and_good_turn_afterwards_recovers():
    with TestClient(app()) as client:
        blocked = client.post("/api/turn", json={
            "message": "I open the chest", "session_id": "session-1",
            "correlation_id": "blocked-1",
        })
        assert blocked.status_code == 200
        assert blocked.json()["status"] == "BLOCKED"
        assert blocked.json()["error"]["code"] == "UNKNOWN_CAPABILITY"
        assert blocked.json()["simulated"] is False
        assert "hit points" not in blocked.text

        invalid = client.post("/api/turn", json={"message": ""})
        assert invalid.status_code == 422
        assert invalid.json()["status"] == "NEEDS_PLAYER_INPUT"

        good = client.post("/api/turn", json={
            "message": "I swing my sword at the orc.",
            "session_id": "session-1", "correlation_id": "good-2",
        })
        assert good.status_code == 200
        assert good.json()["status"] == "COMPLETED"
        assert client.get("/health").json()["ready"] is True


def test_unavailable_service_returns_safe_error_then_runtime_can_start():
    instance = app()
    # No lifespan context: same Meta app exists but is not yet ready.
    before = TestClient(instance).post(
        "/api/turn", json={"message": "I swing my sword at the orc."},
    )
    assert before.status_code == 503
    assert before.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    with TestClient(instance) as client:
        after = client.post(
            "/api/turn", json={"message": "I swing my sword at the orc."},
        )
        assert after.status_code == 200
        assert after.json()["status"] == "COMPLETED"


def test_handler_failure_is_safe_and_does_not_echo_raw_exception():
    calls = []

    def failing_combat(request):
        calls.append(request)
        raise RuntimeError("SECRET backend diagnostic")

    with TestClient(app(combat_handler=failing_combat)) as client:
        response = client.post(
            "/api/turn", json={
                "message": "I swing my sword at the orc.",
                "correlation_id": "error-trace", "session_id": "session-1",
            },
        )
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "ERROR"
        assert body["error"]["code"] == "INTERNAL_ERROR"
        assert body["correlation_id"] == "error-trace"
        assert "SECRET" not in response.text
        assert len(calls) == 1
        assert client.get("/health").json()["ready"] is True


def test_specialist_clarification_remains_safe_under_injected_handler():
    def needs_input(request):
        return safe_failure(request, ErrorCode.INVALID_INPUT,
                            status=ResultStatus.NEEDS_PLAYER_INPUT)

    with TestClient(app(combat_handler=needs_input)) as client:
        response = client.post(
            "/api/turn", json={"message": "I swing my sword at the orc."},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "NEEDS_PLAYER_INPUT"
        assert response.json()["error"]["code"] == "INVALID_INPUT"
        assert response.json()["simulated"] is False


@pytest.mark.parametrize("mode, env_override, expected", [
    ("development", None, "LIVE_LLM"),
    ("development", "0", "OFFLINE_SCRIPTED"),
    ("test", None, "OFFLINE_SCRIPTED"),
    ("ci", None, "OFFLINE_SCRIPTED"),
    ("production", None, "OFFLINE_SCRIPTED"),
])
def test_live_llm_dotenv_opt_in_and_mode_isolation(
    tmp_path, monkeypatch, mode, env_override, expected,
):
    """A .env setting must work in dev but not opt a CI/test app into paid calls."""
    tmp_path.joinpath(".env").write_text(
        "AIDM_LIVE_LLM=1\nAIDM_LLM_MODEL=gpt-4.1-mini\n"
        "OPENAI_API_KEY=synthetic-test-credential\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AIDM_MODE", mode)
    monkeypatch.setenv("CI", "false")
    for key in ("AIDM_LIVE_LLM", "AIDM_LLM_MODEL", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    if env_override is not None:
        monkeypatch.setenv("AIDM_LIVE_LLM", env_override)

    policy_inits = []
    class FakeLivePolicy:
        mode = "LIVE_LLM"

        def __init__(self, *, api_key, model):
            policy_inits.append((api_key, model))

        def propose(self, *, player_text, actor_id, allowed_targets):
            return ("NEEDS_CLARIFICATION", None)

        def narrate(self, *, verified_events):
            return None

    module = importlib.import_module("aidm.web.app")
    monkeypatch.setattr(module, "OpenAIResponsesPolicy", FakeLivePolicy)

    with TestClient(create_chat_app(logger=FakeLogger())) as client:
        result = client.post("/api/turn", json={
            "session_id": f"env-{mode}",
            "correlation_id": f"env-corr-{mode}",
            "combat": {"kind": "START"},
        })
        assert result.status_code == 200, result.text
        data = result.json()
        assert data["combat"]["intent_mode"] == expected
        assert "synthetic-test-credential" not in result.text

    if expected == "LIVE_LLM":
        assert policy_inits == [("synthetic-test-credential", "gpt-4.1-mini")]
    else:
        assert policy_inits == []


def test_process_llm_model_override_wins_over_development_dotenv(tmp_path, monkeypatch):
    tmp_path.joinpath(".env").write_text(
        "AIDM_LIVE_LLM=1\nAIDM_LLM_MODEL=model-from-dotenv\n"
        "OPENAI_API_KEY=synthetic-dotenv-key\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AIDM_MODE", "development")
    monkeypatch.setenv("CI", "false")
    monkeypatch.delenv("AIDM_LIVE_LLM", raising=False)
    monkeypatch.setenv("AIDM_LLM_MODEL", "model-from-process")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-process-key")
    collected = []

    class FakeLivePolicy:
        mode = "LIVE_LLM"

        def __init__(self, *, api_key, model):
            collected.append((api_key, model))

        def propose(self, *, player_text, actor_id, allowed_targets):
            return ("NEEDS_CLARIFICATION", None)

        def narrate(self, *, verified_events):
            return None

    module = importlib.import_module("aidm.web.app")
    monkeypatch.setattr(module, "OpenAIResponsesPolicy", FakeLivePolicy)
    with TestClient(create_chat_app(logger=FakeLogger())) as client:
        response = client.post("/api/turn", json={
            "session_id": "env-precedence", "combat": {"kind": "START"},
        })
        assert response.status_code == 200
        assert response.json()["combat"]["intent_mode"] == "LIVE_LLM"
        assert "synthetic-process-key" not in response.text
    assert collected == [("synthetic-process-key", "model-from-process")]


def test_live_llm_dotenv_missing_key_fails_without_secret_echo(tmp_path, monkeypatch):
    tmp_path.joinpath(".env").write_text(
        "AIDM_LIVE_LLM=1\nAIDM_LLM_MODEL=gpt-4.1-mini\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AIDM_MODE", "development")
    monkeypatch.setenv("CI", "false")
    for key in ("AIDM_LIVE_LLM", "AIDM_LLM_MODEL", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        create_chat_app(logger=FakeLogger())




def test_fixed_aidm_prefix_reuses_single_app_and_contract():
    from urllib.parse import urljoin
    import re
    with TestClient(app()) as client:
        for entry in ("/aidm", "/aidm/"):
            redirect = client.get(entry, follow_redirects=False)
            assert redirect.status_code == 307
            assert redirect.headers["location"] == "/aidm/chat"
        page = client.get("/aidm/chat")
        assert page.status_code == 200
        assert page.text == client.get("/chat").text
        assert page.headers["content-security-policy"] == client.get("/chat").headers["content-security-policy"]
        for asset in re.findall(r'(?:src|href)="(\./static/[^"]+)"', page.text):
            url = urljoin(str(page.url), asset)
            assert "/aidm/static/" in url
            response = client.get(url)
            assert response.status_code == 200
        for name in ("client.mjs", "chat.mjs", "build-identity.mjs", "chat.css"):
            response = client.get("/aidm/static/" + name)
            assert response.content == client.get("/static/" + name).content
            if name.endswith(".mjs"):
                assert "javascript" in response.headers["content-type"]
        assert client.get("/aidm/health").json() == client.get("/health").json()
        assert client.get("/aidm/status").json()["build"] == client.get("/status").json()["build"]
        for prefix in ("/aidm", ""):
            result = client.post(prefix + "/api/turn", json={
                "message": "I swing my sword at the orc.",
                "session_id": "prefix-session", "correlation_id": "test-" + (prefix.strip("/") or "bare"),
            })
            assert result.status_code == 200
            assert result.json()["status"] == "COMPLETED"
            assert result.json()["session_id"] == "prefix-session"
        for path in ("/aidm/docs", "/aidm/unknown", "/aidm/aidm/chat", "/aidmish/chat"):
            assert client.get(path).status_code == 404
        assert client.post("/aidm", json={}).status_code == 404


def test_live_trace_disabled_by_default():
    with TestClient(app()) as client:
        page = client.get("/chat").text
        assert 'id="trace-sidebar" hidden' in page
        assert 'class="trace-sidebar is-collapsed"' in page
        assert 'id="trace-body" class="trace-body" hidden' in page
        assert 'id="trace-toggle" type="button" aria-expanded="false" aria-controls="trace-body">▶ Show trace' in page
        assert client.get("/api/live-trace",headers={"X-AIDM-Trace-Key":"a"*32}).status_code==404


def test_live_trace_is_incremental_while_turn_is_running_and_capability_scoped(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from aidm.turn_trace import TraceArchive, traced
    entered=Event()
    release=Event()

    @traced("value")
    def observed(value):
        entered.set()
        if not release.wait(10):
            raise RuntimeError("Test synchronization failed")
        return value

    def handler(request):
        observed("sk-aaaaaaaaaaaaaaaaaaaa")
        return safe_failure(request,ErrorCode.UNSUPPORTED_RULE,status=ResultStatus.BLOCKED)

    instance=app(dm_handler=handler)
    instance.state.html_trace_archive=TraceArchive(tmp_path/"private")
    key="a"*32
    headers={"X-AIDM-Trace-Key":key}
    with TestClient(instance) as client, ThreadPoolExecutor(max_workers=1) as pool:
        # Both route forms reveal only the authorised collapsed toggle. The
        # primary chat/battlefield remain present; arming still admits traces.
        for route in ("/chat", "/aidm/chat"):
            page = client.get(route).text
            assert 'id="trace-sidebar" hidden' not in page
            assert 'id="trace-sidebar" aria-label="Private operator diagnostics" class="trace-sidebar is-collapsed"' in page
            assert 'id="trace-body" class="trace-body" hidden' in page
            assert 'id="trace-toggle" type="button" aria-expanded="false" aria-controls="trace-body">▶ Show trace' in page
            assert '<main class="chat-app" aria-labelledby="app-title">' in page
            assert '<aside id="geo-column" class="geo-column"' in page
            assert '<form id="chat-form" class="chat-composer">' in page
        assert client.get("/static/live-trace.mjs").status_code==200
        pending=pool.submit(client.post,"/api/turn",headers=headers,json={
            "message":"Inspect", "session_id":"trace-test", "correlation_id":"trace-turn"})
        try:
            assert entered.wait(5)
            assert not pending.done()
            response=client.get("/aidm/api/live-trace",headers=headers)
            assert response.status_code==200
            assert response.headers["cache-control"]=="no-store"
            first=response.json()
            assert first["complete"] is False
            assert first["steps"][1]["parent"]==first["steps"][0]["id"]
            assert "sk-aaaaaaaaaaaaaaaaaaaa" not in response.text
            assert client.get("/api/live-trace").status_code==404
            assert client.get("/api/live-trace",headers={"X-AIDM-Trace-Key":"b"*32}).status_code==404
        finally:
            release.set()
        pending.result(timeout=10)
        last=client.get("/api/live-trace",headers=headers,params={"after":first["revision"]}).json()
        assert last["complete"] is True
        assert any(s["elapsed_ms"] is not None for s in last["steps"])
        assert "sk-aaaaaaaaaaaaaaaaaaaa" not in str(last)



def test_trace_export_api_only_serves_capability_scoped_completed_comments(tmp_path):
    from zipfile import ZipFile
    from io import BytesIO
    from aidm.turn_trace import TraceArchive, traced

    @traced("value")
    def observed(value):
        return value

    def handler(request):
        observed("sk-aaaaaaaaaaaaaaaaaaaa")
        return safe_failure(request,ErrorCode.UNSUPPORTED_RULE,status=ResultStatus.BLOCKED)

    instance=app(dm_handler=handler)
    archive=instance.state.html_trace_archive=TraceArchive(tmp_path/"private")
    old={"X-AIDM-Trace-Session-Key":"a"*32}
    new={"X-AIDM-Trace-Session-Key":"b"*32}
    with TestClient(instance) as client:
        for i,headers in ((1,old),(2,old),(3,old),(4,new)):
            result=client.post("/api/turn",headers=headers,json={
                "message":f"Private comment {i}","session_id":"trace-game","correlation_id":f"trace-{i}"})
            assert result.json()["status"]=="BLOCKED"
        summary=client.get("/aidm/api/trace-session",headers=old)
        assert summary.status_code==200
        assert [c["comment_id"] for c in summary.json()["comments"]]==[1,2,3]
        assert "Private comment" not in summary.text
        assert client.get("/api/trace-session",headers=new).json()["comments"][0]["correlation_id"]=="trace-4"
        for headers in ({},{"X-AIDM-Trace-Session-Key":"c"*32},
                        {"X-AIDM-Trace-Session-Key":summary.json()["trace_session"]}):
            assert client.get("/api/trace-session",headers=headers).status_code==404
            assert client.post("/api/trace-export",headers=headers,json={"mode":"entire"}).status_code==404
        single=client.post("/api/trace-export",headers=old,json={"mode":"selected","selected":[1]})
        assert single.status_code==200
        assert "attachment" in single.headers["content-disposition"]
        assert single.headers["cache-control"]=="no-store"
        assert "Private comment 1" in single.text and "Private comment 2" not in single.text
        assert "sk-aaaaaaaaaaaaaaaaaaaa" not in single.text
        zipped=client.post("/aidm/api/trace-export",headers=old,json={"mode":"selected","selected":[3,1]})
        assert zipped.status_code==200
        with ZipFile(BytesIO(zipped.content)) as z:
            assert set(z.namelist())=={"index.html","summary.json","comment-000001.html","comment-000003.html"}
        assert client.post("/api/trace-export",headers=new,json={"mode":"selected","selected":[3]}).status_code==400
        assert client.post("/api/trace-export",headers=old,json={"mode":"entire","selected":[1]}).status_code==400
        assert len(archive.session("a"*32).summary()["comments"])==3
    with TestClient(app()) as client:
        assert client.get("/api/trace-session",headers=old).status_code==404
        assert client.post("/api/trace-export",headers=old,json={"mode":"entire"}).status_code==404


def test_speaker_claim_must_be_current_typed_encounter_message():
    with TestClient(app()) as client:
        for body in (
            {"message":"I hold","speaker_actor_id":"alho"},
            {"combat":{"kind":"START"},"speaker_actor_id":"alho"},
            {"message":"I hold","speaker_actor_id":"<script>"},
        ):
            assert client.post("/api/turn",json=body).status_code==422


def test_reply_attribution_contract_rejects_non_npc_and_action_labels():
    import json
    from aidm.dm.combat_queries import DecisionError, validate_decision
    facts={"active_speaker":{"actor_id":"p1","name":"PC"},
           "available_npc_speakers":[{"actor_id":"npc1","name":"Retainer"}]}
    reply={"route":"INFORMATION","answer":"I am ready.","evidence":[],"statistic_refs":[],
           "reply_actor_id":"npc1"}
    assert validate_decision(json.dumps(reply),facts).reply_actor_id=="npc1"
    for bad in ({**reply,"reply_actor_id":"p1"},{**reply,"reply_actor_id":"enemy"},
                {**reply,"route":"ACTION","intent_updates":[]}):
        with pytest.raises(DecisionError,match="INVALID_REPLY_SPEAKER"):
            validate_decision(json.dumps(bad),facts)


@pytest.mark.parametrize("trace_enabled", [False, True])
def test_late_declaration_reconciles_exact_original_round_without_replay(tmp_path, trace_enabled):
    """DES-014.1.1: a real engine round finishes after Meta's HTTP deadline."""
    from threading import Event
    from time import monotonic, sleep
    from aidm.combat.test.test_party_plan import make, plan, ALHO, SHO, start, state, events
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.config import load_config
    from aidm.web.app import create_chat_app
    from aidm.turn_trace import TraceArchive

    _, service, model, dice, narration, _ = make(
        [plan(ALHO, SHO)], faces=(6,2,1,1,1,18,2,1,1))
    entered, release = Event(), Event()
    dispatched = []

    def delayed_session(request):
        kind = request.payload["combat"]["kind"]
        dispatched.append(kind)
        if kind == "DECLARE":
            entered.set()
            if not release.wait(10):
                raise RuntimeError("Controlled worker was not released")
        return service.handle(request)

    app = create_chat_app(settings=load_config(environ={
        "AIDM_MODE":"test", "AIDM_REQUEST_TIMEOUT_SECONDS":"0.5"}),
        logger=FakeLogger(), combat_session_handler=delayed_session)
    if trace_enabled:
        app.state.html_trace_archive = TraceArchive(tmp_path / "private")
    key = "a"*32
    headers = {"X-AIDM-Trace-Key":key,"X-AIDM-Trace-Session-Key":key} if trace_enabled else {}
    with TestClient(app) as client:
        initial = start(client)
        active = service._sessions["s1"]
        engine = active.engine
        before = state(active, dice)
        declaration = {
            "session_id":"s1", "correlation_id":"original-declaration",
            "message":"Alho uses her flail against Orc 1 and Sho attacks Orc 2 with her handaxe.",
            "combat":{"kind":"DECLARE","encounter_id":initial["encounter_id"],
                "decision_token":initial["next_decision"]["decision_token"],
                "expected_encounter_version":initial["state_version"],
                "client_action_id":"original-action","log_since_sequence":initial["log_next_cursor"]},
        }

        def recover(correlation_id="recovery-1", original="original-declaration",
                    session="s1", encounter=None):
            return client.post("/api/turn",json={
                "session_id":session,"correlation_id":correlation_id,
                "combat":{"kind":"VIEW_LOG","encounter_id":encounter or initial["encounter_id"],
                          "log_since_sequence":0,"reconcile_correlation_id":original}},
                headers=headers)

        try:
            timeout = client.post("/api/turn",json=declaration,headers=headers)
            assert timeout.status_code == 504
            assert entered.is_set()
            assert timeout.json()["error"]["code"] == "TIMEOUT"
            pending = recover().json()
            assert pending["recovery"] == {"correlation_id":"original-declaration","state":"PENDING"}
            assert pending["status"] == "BLOCKED" and pending["combat"] is None
            assert recover(original="different-turn").json()["recovery"]["state"] == "UNAVAILABLE"
            assert recover(session="different-session").json()["recovery"]["state"] == "UNAVAILABLE"
            assert recover(encounter="different-encounter").json()["recovery"]["state"] == "UNAVAILABLE"
            replay = client.post("/api/turn",json=declaration).json()
            assert replay["status"] == "BLOCKED"
            reset = client.post("/api/turn",json={"session_id":"s1","combat":{
                "kind":"RESET","encounter_id":initial["encounter_id"]}}).json()
            assert reset["status"] == "BLOCKED"
            assert state(active,dice) == before and dice.cursor == 0
            assert dispatched == ["START","DECLARE"] and not model.calls
        finally:
            release.set()

        deadline = monotonic()+10
        while True:
            result = recover("recovery-final").json()
            if result["recovery"]["state"] != "PENDING":
                break
            assert monotonic() < deadline
            sleep(0.01)
        assert result["recovery"] == {"correlation_id":"original-declaration","state":"RESOLVED"}, result
        assert result["correlation_id"] == "recovery-final"
        assert result["status"] == "NEEDS_PLAYER_INPUT", result
        view = result["combat"]
        assert view["current_round"] == 2
        assert view["clock"]["completed_combat_rounds"] == 1
        assert view["state_version"] > initial["state_version"]
        assert view["next_decision"]["decision_token"] != initial["next_decision"]["decision_token"]
        assert view["party_status"] != initial["party_status"]
        assert view["new_log_entries"] and "The verified exchange concludes." in result["message"]
        assert len(events(engine,"SIDE_INITIATIVE")) == 1
        assert len(model.calls) == len(narration.calls) == 1
        assert dispatched == ["START","DECLARE"] and dice.cursor == 9
        after = state(active,dice)
        again = recover("recovery-repeat").json()
        assert again["combat"] == view and again["message"] == result["message"]
        assert state(active,dice) == after and dispatched == ["START","DECLARE"]
        if trace_enabled:
            trace = client.get("/api/live-trace",headers=headers)
            assert trace.status_code == 200 and trace.json()["complete"] is True
        full = client.post("/api/turn",json={"session_id":"s1","combat":{
            "kind":"VIEW_LOG","encounter_id":initial["encounter_id"],"log_since_sequence":0}}).json()
        assert full["combat"]["party_status"] == view["party_status"]
        assert full["combat"]["clock"] == view["clock"]
        assert full["combat"]["state_version"] == view["state_version"]
        assert full["combat"]["next_decision"] == view["next_decision"]
        assert full["combat"]["log_next_cursor"] == view["log_next_cursor"]
        assert [e for e in full["combat"]["new_log_entries"] if e["seq"] > initial["log_next_cursor"]] == view["new_log_entries"]
        assert state(active,dice) == after
        assert dispatched == ["START","DECLARE","VIEW_LOG"]
        # Explicit restart/next mutation invalidates the old snapshot. A
        # delayed browser cannot recover an obsolete turn and act on it.
        assert client.post("/api/turn",json={"session_id":"s1","combat":{
            "kind":"START"}}).status_code == 200
        assert recover("old-recovery").json()["recovery"]["state"] == "UNAVAILABLE"
        assert state(active,dice) == after


def test_reconciliation_contract_is_read_only():
    from aidm.meta.turn import TurnRequest
    from pydantic import ValidationError
    for body in (
        {"kind":"RESET","encounter_id":"e","reconcile_correlation_id":"old"},
        {"kind":"VIEW_LOG","encounter_id":"e","reconcile_correlation_id":"old","client_action_id":"x"},
    ):
        with pytest.raises(ValidationError):
            TurnRequest.model_validate({"session_id":"s","combat":body})
    with pytest.raises(ValidationError):
        TurnRequest.model_validate({"combat":{"kind":"VIEW_LOG","encounter_id":"e","reconcile_correlation_id":"old"}})


def test_late_selected_speaker_receipt_preserves_npc_identity_and_next_round(tmp_path):
    """Integrated 014.1.1/.3: real HTTP, delayed model reply, and combat engine."""
    import json
    from threading import Event
    from time import monotonic, sleep
    from aidm.combat.dice import FixedRollSource
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.combat.round_agent import CombatRoundAgent
    from aidm.combat.session import CombatSessionService
    from aidm.turn_trace import TraceArchive

    entered, release = Event(), Event()
    transport_calls = []

    def transport(body, key, timeout):
        wire = json.loads(body)
        ctx = json.loads(wire["input"])
        transport_calls.append((body, ctx))
        if "facts" in ctx:
            text = ctx["request"]["utterance"]
            speaker = ctx["facts"]["active_speaker"]
            assert "reply_actor_id" in wire["text"]["format"]["schema"]["required"]
            if text == "Evro, are you ready?":
                assert speaker == {"actor_id": "alho", "name": "Alho"}
                if len(transport_calls) == 1:
                    entered.set()
                    assert release.wait(10), "controlled transport not released"
                reply = {"route": "INFORMATION", "answer": "I am ready.",
                         "evidence": [], "statistic_refs": [], "intent_updates": [],
                         "reply_actor_id": "evro"}
            else:
                assert text == "I hold"
                reply = {"route": "ACTION", "answer": None, "evidence": [],
                         "statistic_refs": [], "reply_actor_id": None,
                         "intent_updates": [{"actor_id": speaker["actor_id"], "quote": text,
                             "weapon_ref": None, "weapon_quote": None, "ordinary_attack": False,
                             "target_id": None, "target_alternatives": []}]}
            raw = json.dumps(reply)
        elif ctx.get("request", {}).get("operation") == "HUMAN":
            raw = json.dumps({"status": "PLAN", "orders": [
                {"actor_id": actor["actor_id"], "action": "HOLD", "weapon_ref": None,
                 "target_id": None, "provenance": "EXPLICIT", "inherit_round": None,
                 "delay_source": None} for actor in ctx["actors"]],
                "clarify_actor": None, "message": None})
        else:
            raw = "The combatants trade blows."
        return {"status": "completed", "output": [{"type": "message",
            "content": [{"type": "output_text", "text": raw}]}]}

    dice = FixedRollSource((6, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1))
    specialist = CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
        api_key="offline-speaker-receipt", model="fixture-model", transport=transport))
    service = CombatSessionService(whole_party=True, intent_policy=specialist,
                                   roll_source_factory=lambda: dice)
    instance = create_chat_app(settings=load_config(environ={
        "AIDM_MODE": "test", "AIDM_REQUEST_TIMEOUT_SECONDS": "0.5"}),
        logger=FakeLogger(), combat_session_handler=service)
    archive = instance.state.html_trace_archive = TraceArchive(tmp_path / "private")
    trace_key = "a" * 32

    def submit(client, view, text, speaker, correlation, action):
        decision = view["next_decision"]
        return client.post("/api/turn", json={"session_id": "s1",
            "correlation_id": correlation, "speaker_actor_id": speaker, "message": text,
            "combat": {"kind": "DECLARE", "encounter_id": view["encounter_id"],
                "actor_id": decision["actor_id"], "decision_token": decision["decision_token"],
                "expected_encounter_version": view["state_version"], "client_action_id": action,
                "log_since_sequence": view["log_next_cursor"]}})

    def recover(client, view, original, correlation):
        return client.post("/api/turn", json={"session_id": "s1", "correlation_id": correlation,
            "combat": {"kind": "VIEW_LOG", "encounter_id": view["encounter_id"],
                       "reconcile_correlation_id": original, "log_since_sequence": 0}}).json()

    with TestClient(instance) as client:
        client.headers["X-AIDM-Trace-Session-Key"] = trace_key
        first = client.post("/api/turn", json={"session_id": "s1", "correlation_id": "start",
            "combat": {"kind": "START"}}).json()["combat"]
        active = service._sessions["s1"]
        engine = active.engine

        def authority():
            return (engine.snapshot(), engine.journal(), dice.cursor, tuple(active.round_draft),
                    active.round_token, tuple(active.round_history), dict(active.round_weapon_choices),
                    frozenset(active.seen_actions))

        before = authority()
        try:
            timed = submit(client, first, "Evro, are you ready?", "alho", "late-npc", "late-action")
            assert timed.status_code == 504 and timed.json()["error"]["code"] == "TIMEOUT"
            assert entered.is_set() and len(transport_calls) == 1
            pending = recover(client, first, "late-npc", "poll-pending")
            assert pending["recovery"]["state"] == "PENDING" and pending["player_speaker"] is None
            assert submit(client, first, "I hold", "sho-rembo", "blocked", "other-action").json()["status"] == "BLOCKED"
            assert authority() == before and len(transport_calls) == 1
        finally:
            release.set()

        deadline = monotonic() + 10
        while True:
            result = recover(client, first, "late-npc", "poll-result")
            if result["recovery"]["state"] != "PENDING":
                break
            assert monotonic() < deadline
            sleep(0.01)
        assert result["recovery"] == {"correlation_id": "late-npc", "state": "RESOLVED"}, result
        assert result["correlation_id"] == "poll-result"
        assert result["player_speaker"] == {"actor_id": "alho", "name": "Alho"}
        assert result["response_speaker"] == {"actor_id": "evro", "name": "Evro"}
        assert result["message"] == "I am ready."
        assert len(transport_calls) == 1
        assert authority() == before
        reread = recover(client, first, "late-npc", "poll-again")
        assert reread["response_speaker"] == result["response_speaker"]
        assert reread["combat"] == result["combat"] and len(transport_calls) == 1
        assert authority() == before

        # The late read-only dialogue neither commits an intention nor
        # consumes the current decision. A new scoped declaration still works.
        accepted = submit(client, first, "I hold", "alho", "next-declaration", "next-action").json()
        assert recover(client, first, "late-npc", "stale")["recovery"]["state"] == "UNAVAILABLE"
        assert accepted["status"] == "NEEDS_PLAYER_INPUT", accepted
        assert len(active.round_draft) == 1 and active.round_draft[0].actor_id == "alho"
        assert dice.cursor == before[2]
        follow = submit(client, accepted["combat"], "I hold", "sho-rembo", "finish", "finish-action").json()
        assert follow["combat"]["current_round"] == 2, follow
        assert follow["player_speaker"]["actor_id"] == "sho-rembo"
        assert len(active.round_history) == 1 and dice.cursor > before[2]
        summary = archive.session(trace_key).summary()["comments"]
        assert not any(c["correlation_id"].startswith("poll-") for c in summary)
        original = next(c for c in summary if c["correlation_id"] == "late-npc")
        html = (archive.session(trace_key).path / original["file"]).read_text(encoding="utf-8")
        assert "Player input / operation — Alho (alho)" in html
        assert "Late worker NPC response — Evro (evro)" in html
        assert "<h3>DM response to player</h3>" in html and "HTTP 504" in html
        assert "<h3>NPC response — Evro (evro)</h3>" not in html


def test_transport_timeout_receipt_preserves_selected_speaker_and_confirmed_retry(tmp_path):
    """Integrated 014.1.1/.2/.3: actual HTTP, model adapter and combat engine."""
    import json
    from threading import Event
    from time import monotonic, sleep
    from aidm.combat.dice import FixedRollSource
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.combat.round_agent import CombatRoundAgent
    from aidm.combat.session import CombatSessionService
    from aidm.turn_trace import TraceArchive

    entered, release = Event(), Event()
    transport_calls = []
    fail_declaration = True

    def transport(body, key, timeout):
        nonlocal fail_declaration
        wire = json.loads(body)
        ctx = json.loads(wire["input"])
        transport_calls.append((body, ctx))
        if "facts" in ctx:
            text = ctx["request"]["utterance"]
            speaker = ctx["facts"]["active_speaker"]
            assert "reply_actor_id" in wire["text"]["format"]["schema"]["required"]
            if text == "Evro, are you ready?":
                assert speaker == {"actor_id": "alho", "name": "Alho"}
                if len(transport_calls) == 1:
                    entered.set()
                    assert release.wait(10), "controlled transport not released"
                    raise TimeoutError("injected transient timeout")
                reply = {"route": "INFORMATION", "answer": "I am ready.",
                         "evidence": [], "statistic_refs": [], "intent_updates": [],
                         "reply_actor_id": "evro"}
            else:
                assert text == "I hold"
                if fail_declaration:
                    raise TimeoutError("injected persistent timeout")
                reply = {"route": "ACTION", "answer": None, "evidence": [],
                         "statistic_refs": [], "reply_actor_id": None,
                         "intent_updates": [{"actor_id": speaker["actor_id"], "quote": text,
                             "weapon_ref": None, "weapon_quote": None, "ordinary_attack": False,
                             "target_id": None, "target_alternatives": []}]}
            raw = json.dumps(reply)
        elif ctx.get("request", {}).get("operation") == "HUMAN":
            raw = json.dumps({"status": "PLAN", "orders": [
                {"actor_id": actor["actor_id"], "action": "HOLD", "weapon_ref": None,
                 "target_id": None, "provenance": "EXPLICIT", "inherit_round": None,
                 "delay_source": None} for actor in ctx["actors"]],
                "clarify_actor": None, "message": None})
        else:
            raw = "The combatants trade blows."
        return {"status": "completed", "output": [{"type": "message",
            "content": [{"type": "output_text", "text": raw}]}]}

    dice = FixedRollSource((6, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1))
    specialist = CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
        api_key="offline-integrated-transport", model="fixture-model", transport=transport))
    service = CombatSessionService(whole_party=True, intent_policy=specialist,
                                   roll_source_factory=lambda: dice)
    instance = create_chat_app(settings=load_config(environ={
        "AIDM_MODE": "test", "AIDM_REQUEST_TIMEOUT_SECONDS": "0.5"}),
        logger=FakeLogger(), combat_session_handler=service)
    archive = instance.state.html_trace_archive = TraceArchive(tmp_path / "private")
    trace_key = "a" * 32

    def submit(client, view, text, speaker, correlation, action):
        decision = view["next_decision"]
        return client.post("/api/turn", json={"session_id": "s1",
            "correlation_id": correlation, "speaker_actor_id": speaker, "message": text,
            "combat": {"kind": "DECLARE", "encounter_id": view["encounter_id"],
                "actor_id": decision["actor_id"], "decision_token": decision["decision_token"],
                "expected_encounter_version": view["state_version"], "client_action_id": action,
                "log_since_sequence": view["log_next_cursor"]}})

    def recover(client, view, original, correlation):
        return client.post("/api/turn", json={"session_id": "s1", "correlation_id": correlation,
            "combat": {"kind": "VIEW_LOG", "encounter_id": view["encounter_id"],
                       "reconcile_correlation_id": original, "log_since_sequence": 0}}).json()

    with TestClient(instance) as client:
        client.headers["X-AIDM-Trace-Session-Key"] = trace_key
        first = client.post("/api/turn", json={"session_id": "s1", "correlation_id": "start",
            "combat": {"kind": "START"}}).json()["combat"]
        active = service._sessions["s1"]
        engine = active.engine

        def authority():
            return (engine.snapshot(), engine.journal(), dice.cursor, tuple(active.round_draft),
                    active.round_token, tuple(active.round_history), dict(active.round_weapon_choices),
                    frozenset(active.seen_actions))

        before = authority()
        try:
            timed = submit(client, first, "Evro, are you ready?", "alho", "late-npc", "late-action")
            assert timed.status_code == 504 and timed.json()["error"]["code"] == "TIMEOUT"
            assert entered.is_set() and len(transport_calls) == 1
            pending = recover(client, first, "late-npc", "poll-pending")
            assert pending["recovery"]["state"] == "PENDING" and pending["player_speaker"] is None
            assert submit(client, first, "I hold", "sho-rembo", "blocked", "other-action").json()["status"] == "BLOCKED"
            assert authority() == before and len(transport_calls) == 1
        finally:
            release.set()

        deadline = monotonic() + 10
        while True:
            result = recover(client, first, "late-npc", "poll-result")
            if result["recovery"]["state"] != "PENDING":
                break
            assert monotonic() < deadline
            sleep(0.01)
        assert result["recovery"] == {"correlation_id": "late-npc", "state": "RESOLVED"}, result
        assert result["correlation_id"] == "poll-result"
        assert result["player_speaker"] == {"actor_id": "alho", "name": "Alho"}
        assert result["response_speaker"] == {"actor_id": "evro", "name": "Evro"}
        assert result["message"] == "I am ready."
        assert len(transport_calls) == 2 and transport_calls[0][0] == transport_calls[1][0]
        assert authority() == before
        reread = recover(client, first, "late-npc", "poll-again")
        assert reread["response_speaker"] == result["response_speaker"]
        assert reread["combat"] == result["combat"] and len(transport_calls) == 2
        assert authority() == before

        # Exhaustion gives a confirmed non-commit, not an unknown outcome or
        # a semantic repair. Same action ID/token can be submitted again.
        blocked = submit(client, first, "I hold", "alho", "failed", "retry-action").json()
        assert blocked["status"] == "BLOCKED" and blocked["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert blocked["player_speaker"]["actor_id"] == "alho"
        assert blocked["combat"]["next_decision"] == first["next_decision"]
        assert len(transport_calls) == 4 and transport_calls[2][0] == transport_calls[3][0]
        assert authority() == before
        confirmed = recover(client, first, "failed", "poll-failed")
        assert confirmed["recovery"]["state"] == "RESOLVED"
        assert confirmed["error"]["code"] == "DEPENDENCY_UNAVAILABLE" and authority() == before
        assert recover(client, first, "late-npc", "stale")["recovery"]["state"] == "UNAVAILABLE"
        fail_declaration = False
        accepted = submit(client, first, "I hold", "alho", "retry", "retry-action").json()
        assert accepted["status"] == "NEEDS_PLAYER_INPUT", accepted
        assert len(active.round_draft) == 1 and active.round_draft[0].actor_id == "alho"
        assert dice.cursor == before[2]
        follow = submit(client, accepted["combat"], "I hold", "sho-rembo", "finish", "finish-action").json()
        assert follow["combat"]["current_round"] == 2, follow
        assert follow["player_speaker"]["actor_id"] == "sho-rembo"
        assert len(active.round_history) == 1 and dice.cursor > before[2]
        summary = archive.session(trace_key).summary()["comments"]
        assert not any(c["correlation_id"].startswith("poll-") for c in summary)
        original = next(c for c in summary if c["correlation_id"] == "late-npc")
        html = (archive.session(trace_key).path / original["file"]).read_text(encoding="utf-8")
        assert "Player input / operation — Alho (alho)" in html
        assert "Late worker NPC response — Evro (evro)" in html
        assert "<h3>DM response to player</h3>" in html and "HTTP 504" in html
        assert "<h3>NPC response — Evro (evro)</h3>" not in html
