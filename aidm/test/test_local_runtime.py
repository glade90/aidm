"""DES-030.4 offline tests for the runtime boundary."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from aidm import local_runtime as runtime


SHA = "a" * 40
VERSION = "0.3.1"


def identity(**changes):
    return SimpleNamespace(**({"source_sha": SHA, "version": VERSION, "dirty": False} | changes))


@pytest.mark.parametrize("sha,version", [("main", VERSION), (SHA, "v0.3.1")])
def test_explicit_target_required(sha, version):
    with pytest.raises(runtime.RuntimeBlocked):
        runtime.verify_identity(sha, version)


@pytest.mark.parametrize("changes", [{"dirty": True}, {"dirty": None}, {"source_sha": "b"*40}, {"version": "0.3.0"}])
def test_mismatching_build_rejected(monkeypatch, changes):
    monkeypatch.setattr(runtime, "get_build_identity", lambda: identity(**changes))
    with pytest.raises(runtime.RuntimeBlocked, match="SOURCE_OR_VERSION_MISMATCH"):
        runtime.verify_identity(SHA, VERSION)


def test_exact_build(monkeypatch):
    expected = identity()
    monkeypatch.setattr(runtime, "get_build_identity", lambda: expected)
    assert runtime.verify_identity(SHA, VERSION) is expected


def test_logger_uses_runtime_directory(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(runtime, "configure_logging", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(runtime.RuntimeFileLogger, "verify_receipt_sinks", staticmethod(lambda *paths: None))
    runtime.RuntimeFileLogger(tmp_path).start(SimpleNamespace(log_level="INFO"))
    assert calls == [{"path": tmp_path/"logs"/"technical.log", "json_path": tmp_path/"logs"/"technical.jsonl", "level": "INFO"}]


def test_offline_preflight_and_secret_redaction(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(runtime, "get_build_identity", lambda: identity())
    monkeypatch.setenv("AIDM_MODE", "test")
    monkeypatch.setenv("AIDM_LIVE_LLM", "0")
    args = ["--expected-sha", SHA, "--expected-version", VERSION,
            "--runtime-dir", str(tmp_path), "--preflight"]
    assert runtime.main(args) == 0
    assert "runtime.audit_ready" in (tmp_path/"logs"/"technical.log").read_text(encoding="utf-8")
    assert "runtime.audit_ready" in (tmp_path/"logs"/"technical.jsonl").read_text(encoding="utf-8")
    monkeypatch.setenv("AIDM_LIVE_LLM", "1")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert runtime.main(args) == 2
    assert "CONFIG_OPENAI_API_KEY" in capsys.readouterr().err


def test_invalid_port_and_inside_source(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(runtime, "get_build_identity", lambda: identity())
    args = ["--expected-sha", SHA, "--expected-version", VERSION]
    assert runtime.main(args + ["--runtime-dir", str(tmp_path), "--port", "0"]) == 2
    assert "INVALID_PORT" in capsys.readouterr().err
    assert runtime.main(args + ["--runtime-dir", str(Path(runtime.__file__).resolve().parents[1])]) == 2
    assert "RUNTIME_MUST_BE_OUTSIDE_SOURCE" in capsys.readouterr().err


def test_server_exit_status(monkeypatch):
    import uvicorn
    class Fake:
        def __init__(self, config):
            self.started = False
        def run(self):
            self.started = True
    monkeypatch.setattr(uvicorn, "Server", Fake)
    assert runtime.serve(object(), 8000, None) == 0


def _complete_config():
    from aidm.test.test_all_b1_movement import approved, inputs
    return approved(inputs()[2])


def _movement(monkeypatch, extra=()):
    """The movement builder replaced by a double that returns its input (these tests are about composition)."""
    from aidm import movement_live
    monkeypatch.setattr(movement_live, "prepare_playable_fixtures", lambda reader, config, fixtures: (*fixtures, *extra))


def test_reviewed_runtime_requires_explicit_live_mode(tmp_path):
    with pytest.raises(runtime.RuntimeBlocked, match="REVIEWED_FIXTURES_REQUIRE_LIVE_LLM"):
        runtime._compose_app(SimpleNamespace(live_llm=False), None, tmp_path/"review.json", "driver", None)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "substitute", "invalid_json", "missing_file", None])
def test_reviewed_runtime_checks_exact_fixture_identity(monkeypatch, tmp_path, fault):
    from aidm.b1_fixtures import read_candidates
    from aidm import b1_live, catalogue, web
    from aidm.web import app
    candidates = read_candidates()
    results = [SimpleNamespace(status="READY", fixture=SimpleNamespace(fixture_id=c.fixture_id))
               for c in candidates]
    if fault == "missing":
        results.pop()
    elif fault == "duplicate":
        results[-1] = results[0]
    elif fault == "substitute":
        results[-1] = SimpleNamespace(status="READY", fixture=SimpleNamespace(fixture_id="unexpected"))
    monkeypatch.setenv("COMPUTERNAME", "PEQUOD")
    monkeypatch.setattr(catalogue, "SqlServerReader", lambda factory: object())
    monkeypatch.setattr(b1_live, "prepare_reviewed_battles", lambda reader, config: (None, results))
    monkeypatch.setattr(app, "create_chat_app", lambda **kw: kw["battle_fixtures"])
    _movement(monkeypatch)
    review = tmp_path/"review.json"
    if fault != "missing_file":
        review.write_text("invalid json" if fault == "invalid_json" else json.dumps(_complete_config()), encoding="utf-8")
    if fault:
        reason = "REVIEWED_FIXTURE_CONFIG_INVALID" if fault in ("missing_file", "invalid_json") else "REVIEWED_FIXTURES_NOT_READY"
        with pytest.raises(runtime.RuntimeBlocked, match=reason):
            runtime._compose_app(SimpleNamespace(live_llm=True), None, review, "driver", None)
    else:
        assert len(runtime._compose_app(SimpleNamespace(live_llm=True), None, review, "driver", None)) == 5


def test_internal_corrective_preflight(monkeypatch, tmp_path, capsys):
    # Runtime changes classification using dataclasses.replace; exercise the real identity.
    from aidm.versioning import BuildIdentity
    monkeypatch.setattr(runtime, "get_build_identity", lambda: BuildIdentity(
        "0.3.3.1", SHA, "development", "test-build", "UNKNOWN", False))
    monkeypatch.setenv("AIDM_MODE", "test")
    monkeypatch.setenv("AIDM_LIVE_LLM", "0")
    assert runtime.main(["--expected-sha", SHA, "--expected-version", "0.3.3.1",
                         "--runtime-dir", str(tmp_path), "--internal-checkpoint", "--preflight"]) == 0
    assert "PREFLIGHT PASS" in capsys.readouterr().out


def test_preflight_blocks_if_receipt_sink_silently_drops_write(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(runtime,"get_build_identity",lambda: identity())
    monkeypatch.setenv("AIDM_MODE","test")
    monkeypatch.setenv("AIDM_LIVE_LLM","0")
    monkeypatch.setattr(runtime.log,"event",lambda *a,**kw: None)
    assert runtime.main(["--expected-sha",SHA,"--expected-version",VERSION,
                         "--runtime-dir",str(tmp_path),"--preflight"])==2
    assert "TECHNICAL_AUDIT_SINK_UNAVAILABLE" in capsys.readouterr().err


@pytest.mark.parametrize("fault",[None,"rejected","other"])
def test_movement_is_always_composed_and_its_failure_blocks_the_start(monkeypatch,tmp_path,fault):
    from aidm.b1_fixtures import read_candidates
    from aidm import b1_live,catalogue,movement_live
    from aidm.spatial_config import SpatialDataRequired,SpatialIssue
    from aidm.web import app
    base=tuple(SimpleNamespace(fixture_id=c.fixture_id) for c in read_candidates())
    results=tuple(SimpleNamespace(status="READY",fixture=f) for f in base)
    extra=SimpleNamespace(fixture_id=movement_live.MOVEMENT_FIXTURE_ID)
    monkeypatch.setenv("COMPUTERNAME","PEQUOD")
    monkeypatch.setattr(catalogue,"SqlServerReader",lambda factory: object())
    monkeypatch.setattr(b1_live,"prepare_reviewed_battles",lambda reader,config:(None,results))
    def prepare(reader,config,fixtures):
        assert fixtures==base
        if fault=="rejected":
            raise SpatialDataRequired((SpatialIssue("SPATIAL_REVIEW_REJECTED","movement_reviews.S12","Invalid dimensions"),))
        if fault=="other": raise catalogue.NotPlayable("missing approved input")
        return (*fixtures,extra)
    monkeypatch.setattr(movement_live,"prepare_playable_fixtures",prepare)
    monkeypatch.setattr(app,"create_chat_app",lambda **kw:kw["battle_fixtures"])
    review=tmp_path/"review.json"
    review.write_text(json.dumps(_complete_config()),encoding="utf-8")
    if fault is None:
        assert runtime._compose_app(SimpleNamespace(live_llm=True),None,review,"driver",None)==(*base,extra)
    else:
        reason="SPATIAL_REVIEW_REJECTED movement_reviews.S12" if fault=="rejected" else "REVIEWED_MOVEMENT_NOT_READY"
        with pytest.raises(runtime.RuntimeBlocked,match="^"+reason+"$") as blocked:
            runtime._compose_app(SimpleNamespace(live_llm=True),None,review,"driver",None)
        if fault=="rejected":
            assert "  reason: Invalid dimensions" in blocked.value.details
            assert any(line.startswith("  fix: ") for line in blocked.value.details)


def _reviewed_runtime_doubles(monkeypatch, tmp_path):
    """The SQL-facing pieces of the reviewed runtime replaced by doubles; returns (reader, the five fixtures)."""
    from aidm.b1_fixtures import read_candidates
    from aidm import b1_live, catalogue
    from aidm.web import app
    base = tuple(SimpleNamespace(fixture_id=c.fixture_id) for c in read_candidates())
    reader = object()
    monkeypatch.setenv("COMPUTERNAME", "PEQUOD")
    monkeypatch.setattr(catalogue, "SqlServerReader", lambda factory: reader)
    monkeypatch.setattr(b1_live, "prepare_reviewed_battles",
                        lambda r, config: (None, [SimpleNamespace(status="READY", fixture=f) for f in base]))
    monkeypatch.setattr(app, "create_chat_app", lambda **kw: kw["battle_fixtures"])
    _movement(monkeypatch)
    review = tmp_path / "review.json"
    review.write_text(json.dumps(_complete_config()), encoding="utf-8")
    return reader, base, review


class _Lines:
    """Collects the technical log lines the runtime writes (that logger does not propagate, so caplog cannot see it)."""

    def __enter__(self):
        import logging
        self.lines = []
        outer = self

        class Handler(logging.Handler):
            def emit(self, record):
                outer.lines.append(record.getMessage())

        self._logger, self._handler = logging.getLogger("aidm.technical"), Handler(level=logging.INFO)
        self._level = self._logger.level
        self._logger.addHandler(self._handler)
        self._logger.setLevel(logging.INFO)
        return self

    def __exit__(self, *exc):
        self._logger.removeHandler(self._handler)
        self._logger.setLevel(self._level)


def test_reviewed_runtime_hands_the_battles_to_the_lighting_step_with_the_same_read_only_reader(monkeypatch, tmp_path):
    from aidm.illumination import scenes
    reader, base, review = _reviewed_runtime_doubles(monkeypatch, tmp_path)
    seen = []

    def attach(r, fixtures):
        seen.append((r, tuple(fixtures)))
        return tuple(SimpleNamespace(fixture_id=f.fixture_id, lit=True) for f in fixtures), ("LIGHTING ACTIVE (double)",)

    monkeypatch.setattr(scenes, "attach_reviewed_lighting", attach)
    with _Lines() as logged:
        served = runtime._compose_app(SimpleNamespace(live_llm=True), None, review, "driver", None)
    assert seen == [(reader, base)], "the same reader, the five reviewed battles"
    assert [f.fixture_id for f in served] == [f.fixture_id for f in base] and all(f.lit for f in served)
    assert logged.lines[0] == "LIGHTING ACTIVE (double)"
    assert [x.split(":")[0] for x in logged.lines[1:]] == ["SPELLCASTING NOT ACTIVE"]      # DES-001.4.2, texts not approved


def test_reviewed_runtime_logs_that_lighting_is_not_active_and_serves_the_battles_unchanged(monkeypatch, tmp_path):
    reader, base, review = _reviewed_runtime_doubles(monkeypatch, tmp_path)
    with _Lines() as logged:
        served = runtime._compose_app(SimpleNamespace(live_llm=True), None, review, "driver", None)
    assert served == base and all(a is b for a, b in zip(served, base))
    assert len(logged.lines) == 2 and logged.lines[0].startswith("LIGHTING NOT ACTIVE: the reviewed reference could not be read")
