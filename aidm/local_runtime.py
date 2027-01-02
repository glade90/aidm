"""DES-030.4 normal-user runtime entry point for staged, approved builds.

No elevation, permission changes, arbitrary SQL, or credentials in arguments.
The deployment controller owns staging, activation and rollback; this module
owns configuration, clean source validation, writable logs and graceful exit.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from uuid import uuid4

from aidm.config import ConfigError, load_config
from aidm.meta.runtime import SharedTechnicalLogger
from aidm.logging import configure_logging, set_identity_provider, log
from aidm.versioning import get_build_identity, parse_version, is_internal_version


class RuntimeBlocked(RuntimeError):
    """Safe diagnostic code; never include raw exception or private inputs."""

    def __init__(self, code, details=()):
        super().__init__(code)
        self.details = tuple(details)       # further safe lines for the operator


def verify_identity(expected_sha, expected_version):
    if not re.fullmatch(r"[a-f0-9]{40}", expected_sha):
        raise RuntimeBlocked("INVALID_TARGET_SHA")
    try:
        parse_version(expected_version)
    except ValueError:
        raise RuntimeBlocked("INVALID_TARGET_VERSION") from None
    identity = get_build_identity()
    if (identity.source_sha != expected_sha or identity.version != expected_version
            or identity.dirty is not False):
        raise RuntimeBlocked("SOURCE_OR_VERSION_MISMATCH")
    return identity


class RuntimeFileLogger(SharedTechnicalLogger):
    def __init__(self, directory: Path, identity=None):
        self.directory = directory
        self.identity = identity

    def start(self, settings):
        if self.identity is not None:
            set_identity_provider(self.identity.for_logging)
        human = self.directory / "logs" / "technical.log"
        structured = self.directory / "logs" / "technical.jsonl"
        named = logging.getLogger("aidm.technical")
        before = {"logger_disabled_before_config": named.disabled,
                  "effective_level_before_config": named.getEffectiveLevel(),
                  "configured_level": settings.log_level,
                  "global_disable_level": named.manager.disable}
        configure_logging(path=human, json_path=structured, level=settings.log_level)
        try:
            self.verify_receipt_sinks(human, structured, before)
        except Exception:
            self.close()
            print("BLOCKED TECHNICAL_AUDIT_SINK_UNAVAILABLE", file=sys.stderr)
            raise RuntimeBlocked("TECHNICAL_AUDIT_SINK_UNAVAILABLE") from None

    @staticmethod
    def verify_receipt_sinks(human: Path, structured: Path, before: dict):
        # Prove actual writes, not just handler existence or file creation.
        # Executed both at preflight and in the real server lifespan, after
        # Uvicorn logging configuration. No provider call or secret content.
        probe = uuid4().hex
        named = logging.getLogger("aidm.technical")
        log.event("runtime.audit_ready", {"probe_id": probe, **before,
                  "logger_disabled": named.disabled, "effective_level": named.getEffectiveLevel(),
                  "handler_count": len(named.handlers)})
        for path in (human, structured):
            with path.open("rb") as source:
                source.seek(max(0, path.stat().st_size - 8192))
                if probe.encode("ascii") not in source.read():
                    raise RuntimeBlocked("TECHNICAL_AUDIT_SINK_UNAVAILABLE")


def prepare_app(runtime_dir: Path, review: Path | None, driver: str, identity=None):
    # Never source secrets from the staged checkout. The optional normal-user
    # settings file is outside source; process environment takes precedence.
    settings = load_config(dotenv_path=runtime_dir / "settings.env")
    if settings.live_llm:
        settings = load_config(dotenv_path=runtime_dir / "settings.env",
                               required_secrets=("OPENAI_API_KEY",))
        if not settings.llm_model:
            raise RuntimeBlocked("MISSING_LLM_MODEL")
    logger = RuntimeFileLogger(runtime_dir, identity)
    # Configure before fixture preparation: no lazy logger may fall back
    # to the source checkout during SQL reads or application construction.
    logger.start(settings)
    try:
        return _compose_app(settings, logger, review, driver, identity)
    except BaseException:
        logger.close()
        raise


def _spatial_block(exc):
    """The first problem as the code the release controller reads; every problem, with its fix, for the operator."""
    return RuntimeBlocked(str(exc.issues[0]), [line for issue in exc.issues for line in issue.lines()])


def _compose_app(settings, logger, review, driver, identity):
    from aidm.web.app import create_chat_app
    fixtures = ()
    authoritative = review is not None
    if getattr(settings, "mode", None) == "production" and not authoritative:
        raise RuntimeBlocked("AUTHORITATIVE_REVIEW_REQUIRED")
    if settings.live_llm and not authoritative and not (getattr(settings, "lighting_lab", False)
                                                        or getattr(settings, "spell_lab", False)):
        # DES-018.7.4: a live game without the review file could only offer the stationary TEST_ONLY battle, which
        # looks like a working release. The lighting and spell labs are explicit test servers with their own fixtures.
        raise RuntimeBlocked("AUTHORITATIVE_REVIEW_REQUIRED")
    if review is not None:
        from aidm.b1_live import prepare_reviewed_battles, reviewed_reference_config
        from aidm.b1_fixtures import read_candidates
        if not settings.live_llm:
            raise RuntimeBlocked("REVIEWED_FIXTURES_REQUIRE_LIVE_LLM")
        from aidm.catalogue import SqlServerReader
        from aidm.reader_probe import _connect_integrated
        # Explicit local integrated-auth connection only. Catalogue adapter
        # checks the reviewed parameterised read contract before opening it.
        server = os.environ.get("COMPUTERNAME", "")
        if not server or not re.fullmatch(r"[A-Za-z0-9_-]+", server):
            raise RuntimeBlocked("LOCAL_SQL_SERVER_UNAVAILABLE")
        reader = SqlServerReader(lambda: _connect_integrated(server, driver))
        try:
            config = reviewed_reference_config(json.loads(review.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            raise RuntimeBlocked("REVIEWED_FIXTURE_CONFIG_INVALID") from None
        # DES-018.7.4: movement is mandatory. Say what spatial data is missing before any database read.
        from aidm.movement_live import prepare_playable_fixtures
        from aidm.spatial_config import SpatialDataRequired, require_spatial_config
        try:
            require_spatial_config(config)
        except SpatialDataRequired as exc:
            raise _spatial_block(exc) from None
        _, results = prepare_reviewed_battles(reader, config)
        fixtures = tuple(r.fixture for r in results if r.status == "READY")
        expected = {c.fixture_id for c in read_candidates()}
        if (len(fixtures) != len(expected)
                or {f.fixture_id for f in fixtures if f is not None} != expected):
            raise RuntimeBlocked("REVIEWED_FIXTURES_NOT_READY")
        try:
            fixtures = prepare_playable_fixtures(reader, config, fixtures)
        except SpatialDataRequired as exc:
            raise _spatial_block(exc) from None
        except (ValueError, TypeError, KeyError):
            raise RuntimeBlocked("REVIEWED_MOVEMENT_NOT_READY") from None
        # DES-018.2.3: reviewed light for every battle that has positions. Reads the lighting reference through the
        # same read-only reader and fails closed: until the reviewed migration is applied and approved, battles play
        # exactly as before. This never runs or requests the migration.
        from aidm.illumination.scenes import attach_reviewed_lighting
        fixtures, lighting_lines = attach_reviewed_lighting(reader, fixtures)
        # DES-001.4.2: the prepared spells of the reviewed battles, through the same reader. Fails closed in the same way.
        from aidm.reviewed_casting import attach_reviewed_casting
        fixtures, casting_lines = attach_reviewed_casting(reader, fixtures, acceptance_test=getattr(settings, "spell_lab", False))
        technical = logging.getLogger("aidm.technical")
        for line in (*lighting_lines, *casting_lines):
            technical.info(line)
    options = {"identity_provider": lambda: identity} if identity is not None else {}
    return create_chat_app(settings=settings, battle_fixtures=fixtures,
                           logger=logger, require_authoritative_rules=authoritative, **options)


def serve(app, port: int, stop_file: Path | None, ready_file: Path | None = None):
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                          access_log=False, timeout_graceful_shutdown=10))
    finished = threading.Event()
    if stop_file is not None:
        if stop_file.exists():
            return 2
        def watch():
            while not finished.wait(0.25):
                if stop_file.is_file():
                    server.should_exit = True
                    return
                if ready_file is not None and server.started:
                    # Unique, private per-launch heartbeat. Never an HTTP
                    # shutdown endpoint or a broad PID-based kill operation.
                    temporary = ready_file.with_suffix(".tmp")
                    try:
                        temporary.write_text(json.dumps({"pid": os.getpid(),
                                                         "time": time.time()}),
                                             encoding="utf-8")
                        temporary.replace(ready_file)
                    except OSError:
                        # Windows may briefly lock a file being read. Retry;
                        # the controller treats a stale heartbeat as unknown.
                        pass
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
    try:
        server.run()
        return 0 if server.started else 2
    finally:
        finished.set()
        if stop_file is not None:
            watcher.join(timeout=1)
        if ready_file is not None:
            ready_file.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--runtime-dir", type=Path, required=True)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--driver", default="ODBC Driver 17 for SQL Server")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--stop-file", type=Path)
    parser.add_argument("--ready-file", type=Path)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--internal-checkpoint", action="store_true")
    args = parser.parse_args(argv)
    try:
        verified = verify_identity(args.expected_sha, args.expected_version)
        if args.internal_checkpoint:
            if not is_internal_version(verified.version):
                raise RuntimeBlocked("INVALID_INTERNAL_CHECKPOINT_VERSION")
            verified = replace(verified, build_type="internal")
        root = Path(__file__).resolve().parents[1]
        runtime = args.runtime_dir.resolve()
        if runtime == root or root in runtime.parents:
            raise RuntimeBlocked("RUNTIME_MUST_BE_OUTSIDE_SOURCE")
        if not 1 <= args.port <= 65535:
            raise RuntimeBlocked("INVALID_PORT")
        runtime.mkdir(parents=True, exist_ok=True)
        app = prepare_app(runtime, args.review, args.driver,
                          verified if args.internal_checkpoint else None)
        try:
            if args.preflight:
                print("PREFLIGHT PASS")
                return 0
            return serve(app, args.port, args.stop_file, args.ready_file)
        finally:
            app.state.meta_runtime.logger.close()
    except ConfigError as exc:
        print("BLOCKED CONFIG_" + exc.key, file=sys.stderr)
    except RuntimeBlocked as exc:
        print("BLOCKED", str(exc), file=sys.stderr)
        for line in exc.details:
            print(line, file=sys.stderr)
    except Exception as exc:
        print("BLOCKED", type(exc).__name__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
