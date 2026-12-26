"""DES-030.4 local-first deployment controller; normal user, no force-kills.

Run from the normal developer checkout with Python 3.12. An approval file
references the reviewed canonical CI receipt and accepted stories. This is an
operator-owned trust boundary, not a remote GitHub attestation service.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler
from urllib.parse import urlsplit
from uuid import uuid4

from aidm.versioning import parse_version, is_internal_version


MOVEMENT_BATTLES = 6      # the five B1 selectors and the reference (DES-018.7.4)


class Blocked(RuntimeError):
    """A safe reason code; `details` are further safe lines for the operator (what is wrong and how to fix it)."""

    def __init__(self, reason, details=()):
        super().__init__(reason)
        self.details = tuple(details)


# Reasons a staged build may report itself. Anything else is replaced by the caller's own generic reason. A spatial
# reason may carry a field path made of known names, e.g. "SPATIAL_POSITION_MISSING movement_reviews.S12.positions.alho".
_PREFLIGHT_REASON = re.compile(
    r"(?m)^BLOCKED (CONFIG_(?:OPENAI_API_KEY|CI|AIDM_[A-Z0-9_]+)|MISSING_LLM_MODEL|REVIEWED_FIXTURES_NOT_READY"
    r"|REVIEWED_FIXTURES_REQUIRE_LIVE_LLM|REVIEWED_FIXTURE_CONFIG_INVALID|REVIEWED_MOVEMENT_NOT_READY"
    r"|AUTHORITATIVE_REVIEW_REQUIRED|SPATIAL_[A-Z_]{1,40}(?: [A-Za-z0-9_./-]{1,120})?|LOCAL_SQL_SERVER_UNAVAILABLE"
    r"|SOURCE_OR_VERSION_MISMATCH|ModuleNotFoundError|PermissionError|ProbeBlocked)[ \t\r]*$")


def _spatial_details(reason):
    from aidm.spatial_config import REMEDIES
    remedy = REMEDIES.get(reason.split(" ")[0])
    return (remedy,) if remedy else ()


def command(args, cwd, timeout, reason):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "Never",
           "PIP_NO_INPUT": "1"}
    try:
        p = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                           errors="replace", timeout=timeout, check=True)
        return p.stdout.strip()
    except subprocess.CalledProcessError as exc:
        if reason.startswith("PREFLIGHT_FAILED"):
            match = _PREFLIGHT_REASON.search(exc.stderr or "")
            if match:
                raise Blocked(match.group(1), _spatial_details(match.group(1))) from None
        raise Blocked(reason) from None
    except (OSError, subprocess.SubprocessError):
        raise Blocked(reason) from None


def git(repo, *args):
    return command(["git", *args], repo, 60, "GIT_FAILED_OR_TIMED_OUT")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temporary.replace(path)


def approval(path):
    try:
        value = read_json(path)
        sha = value["sha"]
        version = parse_version(value["version"])
        kind = value["kind"]
        stories = value["accepted_stories"]
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError()
        if not isinstance(stories, list) or not stories or any(
            not isinstance(x, str) or not re.fullmatch(r"[A-Z0-9.-]{1,80}", x) for x in stories
        ):
            raise ValueError()
        if kind == "internal":
            if not is_internal_version(version):
                raise ValueError()
        elif kind == "formal":
            if version != "0.4.0" or value.get("owner_go") is not True:
                raise ValueError()
        else:
            raise ValueError()
        receipt = (path.parent / value["ci_receipt"]).read_text(encoding="utf-8-sig")
        lines = set(receipt.splitlines())
        required = {f"- Tested SHA: {sha}", f"- Expected SHA: {sha}",
                    "- Git worktree dirty: False", "- Focused tests: success",
                    "- Canonical Python + coverage gate: success", "- Node browser tests: success"}
        run = re.search(r"(?m)^- Run: ([0-9]+) \(attempt ([0-9]+)\)\s*$", receipt)
        if not required <= lines or not run:
            raise ValueError()
        return {"sha": sha, "version": version, "kind": kind, "accepted_stories": stories,
                "ci_run": run.group(1), "ci_attempt": run.group(2)}
    except (OSError, ValueError, KeyError, TypeError):
        raise Blocked("INVALID_APPROVAL_OR_SOURCE_MATCHED_CI_RECEIPT") from None


def provenance(repo, target, fetch=False):
    if fetch:
        git(repo, "fetch", "--no-tags", "origin", "refs/heads/main:refs/remotes/origin/main")
    sha = target["sha"]
    git(repo, "merge-base", "--is-ancestor", sha, "refs/remotes/origin/main")
    if git(repo, "show", f"{sha}:VERSION") != target["version"]:
        raise Blocked("VERSION_MISMATCH")
    if target["kind"] == "internal":
        if git(repo, "diff", "--name-only", f"{sha}^1", sha) != "VERSION":
            raise Blocked("CHECKPOINT_MUST_BE_VERSION_ONLY")
    else:
        if fetch:
            tag = f"refs/tags/v{target['version']}"
            git(repo, "fetch", "origin", f"{tag}:{tag}")
        if (git(repo, "cat-file", "-t", f"refs/tags/v{target['version']}") != "tag"
                or git(repo, "rev-parse", f"refs/tags/v{target['version']}^{{commit}}") != sha):
            raise Blocked("FORMAL_TAG_MISMATCH")


def python_in(venv):
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def stage(repo, root, target):
    if sys.version_info[:2] != (3, 12):
        raise Blocked("USE_NORMAL_USER_PYTHON_3_12")
    build = root / "builds" / target["sha"]
    build.mkdir(parents=True, exist_ok=True)
    source = build / "source"
    if not source.exists():
        git(repo, "clone", "--no-checkout", "--no-hardlinks", str(repo), str(source))
        git(source, "checkout", "--detach", target["sha"])
    if git(source, "rev-parse", "HEAD") != target["sha"] or git(source, "status", "--porcelain"):
        raise Blocked("STAGED_SOURCE_DIRTY_OR_WRONG_SHA")
    manifest = source / "requirements-local.txt"
    fingerprint = hashlib.sha256(
        manifest.read_bytes() + (source / "requirements.txt").read_bytes()
        + sys.version.encode() + sys.executable.encode()).hexdigest()[:20]
    stamp = build / "venv.json"
    existing = read_json(stamp) if stamp.exists() else {}
    venv = build / existing.get("directory", "missing")
    if existing.get("fingerprint") != fingerprint or not python_in(venv).is_file():
        venv = build / ("venv-" + fingerprint + "-" + uuid4().hex[:8])
        command([sys.executable, "-m", "venv", str(venv)], source, 120, "VENV_CREATION_FAILED")
        command([str(python_in(venv)), "-m", "pip", "install", "--disable-pip-version-check",
                 "-r", str(manifest)], source, 300, "PINNED_DEPENDENCY_INSTALL_FAILED")
        save_json(stamp, {"fingerprint": fingerprint, "directory": venv.name})
    runtime = build / "runtime"
    runtime.mkdir(exist_ok=True)
    return {**target, "source": str(source), "python": str(python_in(venv)),
            "runtime": str(runtime)}


def reviewed_spec(spec, review, driver, *, required=False):
    """Preserve the existing owner-reviewed configuration across releases."""
    resolved = spec.get("review") or review
    if required and not resolved:
        raise Blocked("REVIEWED_FIXTURE_CONFIG_REQUIRED")
    if not resolved:
        return spec
    path = Path(resolved).resolve()
    try:
        config = read_json(path)
        if not isinstance(config, dict) or set(config["reviews"]) != {"S12", "S15", "S16", "S20", "S25"}:
            raise ValueError()
    except (OSError, ValueError, KeyError, TypeError):
        raise Blocked("REVIEWED_FIXTURE_CONFIG_INVALID") from None
    # DES-018.7.4: checked here too, so a legacy file stops the operation before the running build is touched.
    from aidm.spatial_config import spatial_issues
    issues = spatial_issues(config)
    if issues:
        raise Blocked(str(issues[0]), [line for issue in issues for line in issue.lines()])
    return {**spec, "review": str(path),
            "driver": spec.get("driver") or driver or "ODBC Driver 17 for SQL Server"}


def runtime_args(spec, port, review=None, driver=None):
    review = spec.get("review") or review
    driver = spec.get("driver", driver or "ODBC Driver 17 for SQL Server")
    args = [spec["python"], "-B", "-m", "aidm.local_runtime",
            "--expected-sha", spec["sha"], "--expected-version", spec["version"],
            "--runtime-dir", spec["runtime"], "--port", str(port), "--driver", driver]
    if review:
        args += ["--review", str(review)]
    if spec.get("kind") == "internal":
        args += ["--internal-checkpoint"]
    return args


def preflight(spec, port, review, driver):
    command(runtime_args(spec, port, review, driver) + ["--preflight"],
            spec["source"], 90, "PREFLIGHT_FAILED_CHECK_CONFIG_DEPENDENCIES_OR_SQL")


def port_free(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def get_http(port, path, as_json=True):
    # Ignore system proxy settings: local health must remain local.
    url = f"http://127.0.0.1:{port}{path}"
    with build_opener(ProxyHandler({})).open(url, timeout=2) as response:
        if response.geturl() != url:
            raise ValueError("Unexpected health redirect")
        data = response.read(1024 * 1024)
        return json.loads(data) if as_json else data


def health(spec, port):
    try:
        h = get_http(port, "/health")
        b = get_http(port, "/status")
        return (h.get("ready") is True and b.get("ready") is True
                and b["build"]["version"] == spec["version"]
                and b["build"]["source_sha"] == spec["sha"]
                and b["build"]["dirty"] is False
                and (spec.get("kind") != "internal" or b["build"]["build_type"] == "internal"))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def movement_battles(port):
    """How many of the six reviewed battles the running build really offers with movement (labels only, no combat)."""
    from aidm.b1_fixtures import read_candidates
    page = get_http(port, "/chat", False).decode("utf-8")
    ready = sum(bool(re.search(rf'<option value="{re.escape(c.fixture_id)}">[^<]* — movement — READY</option>', page))
                for c in read_candidates())
    return ready + bool(re.search(r'<option value="reviewed-movement-v1">[^<]* — READY</option>', page))


def heartbeat(run):
    try:
        value = read_json(Path(run) / "ready.json")
        return type(value["pid"]) is int and 0 <= time.time() - value["time"] <= 3
    except (OSError, ValueError, KeyError, TypeError):
        return False


def wait_for(predicate, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.25)
    return False


def stop_run(run, port):
    # A unique run directory is consumed only by its own service. No arbitrary
    # PID is terminated, even if a PID has since been reused.
    (Path(run) / "stop").touch()
    if not wait_for(lambda: port_free(port) and not heartbeat(run), 15):
        raise Blocked("MANAGED_STOP_TIMEOUT_OR_PORT_STILL_OCCUPIED")


def launch(root, spec, port, review, driver):
    if not port_free(port):
        raise Blocked("PORT_OCCUPIED_UNMANAGED_OR_NOT_STOPPED")
    run = root / "runs" / uuid4().hex
    run.mkdir(parents=True)
    args = runtime_args(spec, port, review, driver) + [
        "--stop-file", str(run / "stop"), "--ready-file", str(run / "ready.json")]
    process = subprocess.Popen(args, cwd=spec["source"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    def ready():
        return heartbeat(run) and health(spec, port)
    try:
        if not wait_for(ready, 30):
            raise Blocked("STARTUP_OR_IDENTITY_TIMEOUT")
        if b'id="build-identity"' not in get_http(port, "/chat", False):
            raise Blocked("BROWSER_SMOKE_FAILED")
        if b"formatBuildIdentity" not in get_http(port, "/static/build-identity.mjs", False):
            raise Blocked("BROWSER_ASSET_SMOKE_FAILED")
        if spec.get("review") and movement_battles(port) != MOVEMENT_BATTLES:
            raise Blocked("MOVEMENT_SELECTORS_NOT_READY")
        return {"spec": spec, "run": str(run), "port": port}
    except Exception as exc:
        # Stop only the newly created process via its own marker; never
        # terminate unrelated listeners. Parent Popen handle is not persisted.
        (run / "stop").touch()
        if process.poll() is None and not wait_for(lambda: process.poll() is not None, 15):
            raise Blocked("CANDIDATE_STOP_NOT_CONFIRMED") from None
        raise Blocked("MOVEMENT_SELECTORS_NOT_READY" if str(exc) == "MOVEMENT_SELECTORS_NOT_READY"
                      else "CANDIDATE_START_OR_SMOKE_FAILED") from None


@contextmanager
def locked(root):
    root.mkdir(parents=True, exist_ok=True)
    lock = root / "deploy.lock"
    try:
        handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise Blocked("DEPLOYMENT_LOCKED") from None
    try:
        os.close(handle)
        yield
    finally:
        lock.unlink(missing_ok=True)


def activate(root, state, spec, port, review, driver, confirm_idle, restart=False):
    old = state.get("current")
    if old and old.get("port", port) != port:
        raise Blocked("USE_CONFIGURED_MANAGED_PORT")
    active = old and heartbeat(old["run"]) and health(old["spec"], port)
    if active and old["spec"]["sha"] == spec["sha"] and not restart:
        return "ALREADY_ACTIVE", "NOT_NEEDED", None
    if not port_free(port):
        if not active:
            raise Blocked("PORT_OCCUPIED_UNMANAGED")
        if not confirm_idle:
            raise Blocked("CONFIRM_IDLE_BEFORE_STOP")
        try:
            stop_run(old["run"], port)
        except Blocked as exc:
            return "DEGRADED", "RECOVERY_NOT_CONFIRMED", str(exc)
    current = None
    try:
        current = launch(root, spec, port, review, driver)
        save_json(root / "current.json", {"current": current,
                  "previous": (old["spec"] if old and old["spec"]["sha"] != spec["sha"]
                               else state.get("previous"))})
        return "READY", "NOT_NEEDED", None
    except Exception as exc:
        reason = str(exc) if isinstance(exc, Blocked) else type(exc).__name__
        if current:
            try:
                stop_run(current["run"], port)
            except Exception:
                return "DEGRADED", "RECOVERY_NOT_CONFIRMED", "CANDIDATE_STOP_NOT_CONFIRMED"
        if active and reason != "CANDIDATE_STOP_NOT_CONFIRMED" and port_free(port):
            try:
                recovered = launch(root, old["spec"], port, None, None)
                save_json(root / "current.json", {**state, "current": recovered})
                return "FAILED", "PREVIOUS_RESTORED", reason
            except Exception:
                pass
        return "DEGRADED", "RECOVERY_NOT_CONFIRMED", reason


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("deploy", "dry-run", "start", "restart", "stop", "status", "rollback"))
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--root", type=Path, default=Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "AIDM")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--review", type=Path, default=os.environ.get("AIDM_REVIEW_FILE"))
    parser.add_argument("--driver", default=os.environ.get("AIDM_ODBC_DRIVER", "ODBC Driver 17 for SQL Server"))
    parser.add_argument("--confirm-idle", action="store_true")
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[1]
    root = args.root.resolve()
    receipt = {"action": args.action, "timestamp": datetime.now(timezone.utc).isoformat(),
               "receipt_id": uuid4().hex,
               "local_url": f"http://127.0.0.1:{args.port}/chat", "rollback": "NOT_NEEDED"}
    private_url = os.environ.get("AIDM_PRIVATE_URL")
    if private_url:
        try:
            parsed = urlsplit(private_url)
            if (parsed.scheme == "https" and parsed.hostname and parsed.hostname.endswith(".ts.net")
                    and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment):
                receipt["private_url"] = private_url
        except ValueError:
            pass
    def state():
        p = root / "current.json"
        return read_json(p) if p.exists() else {}
    def details(current):
        if not current:
            return None
        item, port = current["spec"], current.get("port", args.port)
        result = {"sha": item["sha"], "version": item["version"],
                  "ci_run": item["ci_run"], "log": str(Path(item["runtime"]) / "logs" / "technical.log"),
                  "ready": bool(heartbeat(current["run"]) and health(item, port))}
        if item.get("review") and result["ready"]:
            try:
                result["movement_battles"] = f"{movement_battles(port)}/{MOVEMENT_BATTLES}"
            except (OSError, ValueError):
                result["movement_battles"] = "UNKNOWN"
        return result
    try:
        if not 1 <= args.port <= 65535 or root == repo or repo in root.parents:
            raise Blocked("INVALID_PORT_OR_DATA_ROOT_INSIDE_SOURCE")
        if args.action in ("deploy", "dry-run"):
            if not args.approval:
                raise Blocked("APPROVAL_REQUIRED")
            target = approval(args.approval.resolve())
            receipt["target"] = target
        if args.action == "dry-run":
            provenance(repo, target)
            receipt.update(status="DRY_RUN_PASS", active=details(state().get("current")))
        elif args.action == "status":
            current = details(state().get("current"))
            receipt.update(status="READY" if current and current["ready"] else "NOT_READY", active=current)
        else:
            with locked(root):
                old = state()
                if args.action == "deploy":
                    provenance(repo, target, fetch=True)
                    spec = stage(repo, root, target)
                    existing = (old.get("current") or {}).get("spec") or {}
                    spec.update(review=str(args.review.resolve()) if args.review else existing.get("review"),
                                driver=existing.get("driver") or args.driver)
                elif args.action == "stop":
                    current = old.get("current")
                    if not current or current.get("port", args.port) != args.port:
                        raise Blocked("NO_MANAGED_BUILD_ON_CONFIGURED_PORT")
                    if not heartbeat(current["run"]) or not health(current["spec"], args.port):
                        raise Blocked("MANAGED_IDENTITY_UNCONFIRMED")
                    if not args.confirm_idle:
                        raise Blocked("CONFIRM_IDLE_BEFORE_STOP")
                    stop_run(current["run"], args.port)
                    receipt.update(status="STOPPED", active=details(current))
                    spec = None
                else:
                    spec = (old.get("previous") if args.action == "rollback"
                            else (old.get("current") or {}).get("spec"))
                    if not spec:
                        raise Blocked("NO_KNOWN_GOOD_BUILD")
                if spec is not None:
                    current = old.get("current")
                    prior = (current or {}).get("spec") or {}
                    spec = reviewed_spec(spec, args.review or prior.get("review"),
                                         prior.get("driver") or args.driver,
                                         required=bool(prior.get("review") or args.review))
                    if prior.get("review") and spec.get("review") != prior.get("review"):
                        raise Blocked("REVIEWED_FIXTURE_CONFIG_CHANGED")
                    if spec.get("review") and args.action == "rollback" and not (old.get("previous") or {}).get("review"):
                        raise Blocked("PREVIOUS_REVIEWED_FIXTURE_CONFIG_UNVERIFIED")
                    if (args.action == "restart" or not (current
                            and current.get("port", args.port) == args.port
                            and current["spec"]["sha"] == spec["sha"]
                            and heartbeat(current["run"]) and health(current["spec"], args.port))):
                        preflight(spec, args.port, args.review, args.driver)
                    status, rollback, reason = activate(
                        root, old, spec, args.port, args.review, args.driver,
                        args.confirm_idle, restart=args.action == "restart")
                    receipt.update(status=status, rollback=rollback, reason=reason,
                                   active=details(state().get("current")))
    except Blocked as exc:
        receipt.update(status="BLOCKED", reason=str(exc))
        if exc.details:
            receipt["diagnostics"] = list(exc.details)
    except Exception as exc:
        receipt.update(status="BLOCKED", reason=type(exc).__name__)
    exit_status = 0 if receipt["status"] in ("READY", "ALREADY_ACTIVE", "DRY_RUN_PASS", "STOPPED") else 2
    receipt["exit_status"] = exit_status
    if args.action in ("deploy", "start", "restart", "stop", "rollback") and root != repo and repo not in root.parents:
        try:
            receipts = root / "receipts"
            receipts.mkdir(parents=True, exist_ok=True)
            save_json(receipts / (receipt["receipt_id"] + ".json"), receipt)
        except OSError:
            receipt["receipt_write"] = "FAILED"
    print(json.dumps(receipt, indent=2))
    return exit_status


if __name__ == "__main__":
    raise SystemExit(main())
