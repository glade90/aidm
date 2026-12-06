"""DES-030.4 offline tests for the runtime boundary."""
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
    runtime.RuntimeFileLogger(tmp_path).start(SimpleNamespace(log_level="INFO"))
    assert calls == [{"path": tmp_path/"logs"/"technical.log", "level": "INFO"}]


def test_offline_preflight_and_secret_redaction(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(runtime, "get_build_identity", lambda: identity())
    monkeypatch.setenv("AIDM_MODE", "test")
    monkeypatch.setenv("AIDM_LIVE_LLM", "0")
    args = ["--expected-sha", SHA, "--expected-version", VERSION,
            "--runtime-dir", str(tmp_path), "--preflight"]
    assert runtime.main(args) == 0
    assert (tmp_path/"logs"/"technical.log").is_file()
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
