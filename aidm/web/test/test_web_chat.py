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
        assert 'id="trace-sidebar" hidden' in client.get("/chat").text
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
        assert 'id="trace-sidebar" hidden' not in client.get("/chat").text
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



@pytest.mark.parametrize("trace_enabled", [False, True])
def test_delayed_real_round_reconciles_by_read_only_journal_without_replaying(tmp_path, trace_enabled):
    """Real Meta/DM/session/clock/dice path; no provider or live database."""
    from threading import Event
    from time import monotonic, sleep
    from aidm.combat.dice import FixedRollSource
    from aidm.combat.session import CombatSessionService
    from aidm.combat.test.test_party_plan import (
        ALHO, SHO, NarrationPolicy, Transport, events, plan, start, state,
    )
    from aidm.turn_trace import TraceArchive

    entered, release = Event(), Event()
    calls = []
    # Party misses; the first hostile lands a deterministic hit.
    dice = FixedRollSource((6, 2, 1, 1, 1, 20, 2, 1, 1))
    planning = Transport([plan(ALHO, SHO)])
    narration = NarrationPolicy()
    service = CombatSessionService(
        whole_party=True, party_plan_agent=planning.agent(), intent_policy=narration,
        roll_source_factory=lambda: dice,
    )

    def delay_handler(request):
        kind = request.payload["combat"]["kind"]
        calls.append(kind)
        if kind == "DECLARE":
            entered.set()
            if not release.wait(10):
                raise RuntimeError("Test synchronization failed")
        return service.handle(request)

    settings = load_config(environ={"AIDM_MODE": "test", "AIDM_REQUEST_TIMEOUT_SECONDS": "0.5"})
    instance = create_chat_app(settings=settings, logger=FakeLogger(),
                               combat_session_handler=delay_handler)
    archive = TraceArchive(tmp_path / "trace") if trace_enabled else None
    instance.state.html_trace_archive = archive
    headers = {"X-AIDM-Trace-Key": "a" * 32} if trace_enabled else {}
    with TestClient(instance) as client:
        initial = start(client)
        active = service._sessions["s1"]
        engine = active.engine
        before = state(active, dice)
        declaration = {
            "kind": "DECLARE", "encounter_id": initial["encounter_id"],
            "decision_token": initial["next_decision"]["decision_token"],
            "expected_encounter_version": initial["state_version"],
            "client_action_id": "late-round-1", "log_since_sequence": initial["log_next_cursor"],
        }

        def read():
            return client.post("/api/turn", json={"session_id": "s1",
                "combat": {"kind": "VIEW_LOG", "encounter_id": initial["encounter_id"],
                           "log_since_sequence": 0}})

        try:
            timed_out = client.post("/api/turn", headers=headers, json={
                "session_id": "s1", "correlation_id": "late-round-1",
                "message": "Alho attacks Orc 1. Sho attacks Orc 2.",
                "combat": declaration})
            assert timed_out.status_code == 504
            assert timed_out.json()["error"]["code"] == "TIMEOUT"
            assert timed_out.json()["correlation_id"] == "late-round-1"
            assert entered.is_set()
            for _ in range(2):
                pending = read()
                assert pending.status_code == 200
                assert pending.json()["status"] == "BLOCKED"
                assert pending.json()["error"]["code"] == "TIMEOUT"
                assert pending.json()["combat"] is None
            assert calls == ["START", "DECLARE"]
            assert state(active, dice) == before
            if trace_enabled:
                live = client.get("/api/live-trace", headers=headers).json()
                assert live["complete"] is False
                assert archive.next_sequence == 1
        finally:
            release.set()

        deadline = monotonic() + 10
        while True:
            response = read()
            body = response.json()
            if body["status"] != "BLOCKED":
                break
            assert body["error"]["code"] == "TIMEOUT"
            assert monotonic() < deadline
            sleep(0.02)
        assert response.status_code == 200, body
        assert body["status"] == "NEEDS_PLAYER_INPUT", body
        recovered = body["combat"]
        assert recovered["encounter_id"] == initial["encounter_id"]
        assert recovered["state_version"] > initial["state_version"]
        assert recovered["current_round"] == 2
        assert recovered["next_decision"]["decision_token"] != initial["next_decision"]["decision_token"]
        assert recovered["clock"] == engine.clock_runtime.player_clock()
        assert recovered["clock"]["completed_combat_rounds"] == 1
        assert recovered["clock"]["elapsed_game_seconds"] == initial["clock"]["elapsed_game_seconds"] + 10
        initial_hp = {a["actor_id"]: a["hp_current"] for a in initial["party_status"]}
        assert any(a["hp_current"] < initial_hp[a["actor_id"]] for a in recovered["party_status"])
        assert len(events(engine, "SIDE_INITIATIVE")) == 1
        assert dice.cursor == 9 and len(planning.calls) == len(narration.calls) == 1
        assert len({e["seq"] for e in recovered["new_log_entries"]}) == len(recovered["new_log_entries"])
        committed = state(active, dice)
        again = read().json()
        assert again["combat"] == recovered
        assert state(active, dice) == committed
        assert calls == ["START", "DECLARE", "VIEW_LOG", "VIEW_LOG"]
        assert service._sessions["s1"] is active
        if trace_enabled:
            assert client.get("/api/live-trace", headers=headers).json()["complete"] is True
            assert archive.next_sequence == 1  # readback never adds trace tabs
