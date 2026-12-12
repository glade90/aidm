"""DES-030.4 offline deployment tests; no GitHub, SQL or real model calls."""
from pathlib import Path
from types import SimpleNamespace
import json
import socket
import subprocess
import time

import pytest

from aidm import local_release as deploy


SHA = "a" * 40
OLD_SHA = "b" * 40


def target(**changes):
    return {"sha": SHA, "version": "0.3.1", "kind": "internal",
            "accepted_stories": ["AIDM-DES-030.4"], "ci_run": "123",
            "ci_attempt": "1", **changes}


def spec(tmp_path, **changes):
    return {**target(), "source": str(tmp_path), "python": "python",
            "runtime": str(tmp_path / "runtime"), **changes}


def approval_file(tmp_path, **changes):
    receipt = tmp_path / "ci-receipt.md"
    receipt.write_text(f"""# AIDM remote regression
- Tested SHA: {SHA}
- Expected SHA: {SHA}
- Git worktree dirty: False
- Focused tests: success
- Canonical Python + coverage gate: success
- Node browser tests: success
- Run: 123 (attempt 1)
""", encoding="utf-8")
    path = tmp_path / "approval.json"
    deploy.save_json(path, {"sha": SHA, "version": "0.3.1", "kind": "internal",
                           "accepted_stories": ["AIDM-DES-030.4"],
                           "ci_receipt": receipt.name, **changes})
    return path


def test_approved_nonpublished_checkpoint(tmp_path):
    path = approval_file(tmp_path)
    assert deploy.approval(path) == target()
    corrective = approval_file(tmp_path, version="0.3.3.1")
    assert deploy.approval(corrective) == target(version="0.3.3.1")
    # Neither internal tag nor public release is a prerequisite.
    formal = approval_file(tmp_path, version="0.4.0", kind="formal", owner_go=True)
    assert deploy.approval(formal)["kind"] == "formal"


@pytest.mark.parametrize("changes", [
    {"sha": "main"}, {"sha": OLD_SHA}, {"version": "0.3.13"}, {"version": "0.3.3.0"}, {"version": "0.3.13.1"}, {"version": "0.4.0.1"}, {"kind": "formal", "version": "0.3.3.1", "owner_go": True}, {"version": "v0.3.1"},
    {"accepted_stories": []}, {"accepted_stories": ["invalid secret string"]},
    {"kind": "formal", "version": "0.4.0"}, {"kind": "unapproved"},
    {"ci_receipt": "missing.md"},
])
def test_reject_invalid_approval(tmp_path, changes):
    with pytest.raises(deploy.Blocked, match="INVALID_APPROVAL"):
        deploy.approval(approval_file(tmp_path, **changes))


def test_reject_failing_ci(tmp_path):
    p = approval_file(tmp_path)
    receipt = tmp_path / "ci-receipt.md"
    receipt.write_text(receipt.read_text().replace("Node browser tests: success", "Node browser tests: failure"))
    with pytest.raises(deploy.Blocked):
        deploy.approval(p)


def test_provenance_requires_accepted_main_version_only(monkeypatch, tmp_path):
    calls = []
    def git(repo, *args):
        calls.append(args)
        return {"show": "0.3.1", "diff": "VERSION"}.get(args[0], "")
    monkeypatch.setattr(deploy, "git", git)
    deploy.provenance(tmp_path, target(), fetch=False)
    assert not any(c[0] == "fetch" for c in calls)
    assert ("merge-base", "--is-ancestor", SHA, "refs/remotes/origin/main") in calls
    deploy.provenance(tmp_path, target(), fetch=True)
    assert any(c[0] == "fetch" for c in calls)
    with pytest.raises(deploy.Blocked, match="VERSION_MISMATCH"):
        deploy.provenance(tmp_path, target(version="0.3.2"))
    monkeypatch.setattr(deploy, "git", lambda repo,*a: {"show":"0.3.1","diff":"VERSION\nother.py"}.get(a[0], ""))
    with pytest.raises(deploy.Blocked, match="VERSION_ONLY"):
        deploy.provenance(tmp_path, target())


def test_formal_tag_requires_annotated_exact_match(monkeypatch, tmp_path):
    t = target(kind="formal", version="0.4.0")
    monkeypatch.setattr(deploy, "git", lambda repo,*a: {"show":"0.4.0","cat-file":"tag","rev-parse":SHA}.get(a[0], ""))
    deploy.provenance(tmp_path, t, fetch=True)
    monkeypatch.setattr(deploy, "git", lambda repo,*a: {"show":"0.4.0","cat-file":"commit","rev-parse":SHA}.get(a[0], ""))
    with pytest.raises(deploy.Blocked, match="FORMAL_TAG_MISMATCH"):
        deploy.provenance(tmp_path, t)


def test_bounded_noninteractive_command_and_redaction(monkeypatch, tmp_path):
    def ok(args, **kw):
        assert kw["timeout"] == 60 and kw["stdin"] == subprocess.DEVNULL
        assert kw["env"]["GIT_TERMINAL_PROMPT"] == "0"
        return SimpleNamespace(stdout="ok\n")
    monkeypatch.setattr(deploy.subprocess, "run", ok)
    assert deploy.git(tmp_path, "status") == "ok"
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["python"], stderr="private data\nBLOCKED CONFIG_OPENAI_API_KEY\n")
    monkeypatch.setattr(deploy.subprocess, "run", fail)
    with pytest.raises(deploy.Blocked, match="^CONFIG_OPENAI_API_KEY$"):
        deploy.command(["python"], tmp_path, 90, "PREFLIGHT_FAILED")
    with pytest.raises(deploy.Blocked, match="^GIT_FAILED_OR_TIMED_OUT$"):
        deploy.git(tmp_path, "status")


def test_clean_stage_and_fingerprint_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(deploy.sys, "version_info", (3,12,0))
    calls = []
    def git(repo, *args):
        calls.append(args[0])
        if args[0] == "clone":
            path = Path(args[-1])
            path.mkdir()
            (path/"requirements-local.txt").write_text("-r requirements.txt\npyodbc==5.2.0")
            (path/"requirements.txt").write_text("fastapi==0.128.2")
        return SHA if args[0] == "rev-parse" else ""
    def command(args, *other):
        calls.append(args)
        if args[2] == "venv":
            exe = deploy.python_in(Path(args[3]))
            exe.parent.mkdir(parents=True)
            exe.touch()
        return ""
    monkeypatch.setattr(deploy, "git", git)
    monkeypatch.setattr(deploy, "command", command)
    first = deploy.stage(tmp_path, tmp_path/"data", target())
    assert Path(first["runtime"]).is_dir()
    assert len([x for x in calls if isinstance(x,list)]) == 2
    assert deploy.stage(tmp_path, tmp_path/"data", target()) == first
    assert len([x for x in calls if isinstance(x,list)]) == 2
    monkeypatch.setattr(deploy, "git", lambda repo,*a: SHA if a[0]=="rev-parse" else " M VERSION")
    with pytest.raises(deploy.Blocked, match="DIRTY"):
        deploy.stage(tmp_path, tmp_path/"data", target())


def test_runtime_arguments_and_preflight(monkeypatch, tmp_path):
    s = spec(tmp_path, review="private.json", driver="configured driver")
    args = deploy.runtime_args(s, 8000)
    assert args[0] == "python" and "--internal-checkpoint" in args
    assert args[args.index("--review")+1] == "private.json"
    seen = []
    monkeypatch.setattr(deploy, "command", lambda *a: seen.append(a))
    deploy.preflight(s, 8000, None, None)
    assert seen[0][0][-1] == "--preflight"


def test_health_exact_identity_and_classification(monkeypatch, tmp_path):
    b = {"version":"0.3.1","source_sha":SHA,"dirty":False,"build_type":"internal"}
    monkeypatch.setattr(deploy, "get_http", lambda *a: {"ready":True,"build":b})
    assert deploy.health(spec(tmp_path),8000)
    b["build_type"]="development"
    assert not deploy.health(spec(tmp_path),8000)
    b["build_type"]="internal"
    b["source_sha"]=OLD_SHA
    assert not deploy.health(spec(tmp_path),8000)
    monkeypatch.setattr(deploy, "get_http", lambda *a: {})
    assert not deploy.health(spec(tmp_path),8000)


def test_heartbeat_and_serial_lock(tmp_path):
    assert not deploy.heartbeat(tmp_path)
    deploy.save_json(tmp_path/"ready.json", {"pid":12,"time":time.time()})
    assert deploy.heartbeat(tmp_path)
    deploy.save_json(tmp_path/"ready.json", {"pid":12,"time":time.time()-10})
    assert not deploy.heartbeat(tmp_path)
    with deploy.locked(tmp_path):
        with pytest.raises(deploy.Blocked, match="LOCKED"):
            with deploy.locked(tmp_path):
                pytest.fail("second deployment entered")
    assert not (tmp_path/"deploy.lock").exists()


def test_port_detection():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        sock.listen()
        assert not deploy.port_free(sock.getsockname()[1])


def old_state(tmp_path):
    return {"current":{"run":str(tmp_path/"old"),"spec":spec(tmp_path,sha=OLD_SHA),"port":8000}}


def test_activation_refuses_unmanaged_port_and_requires_idle(monkeypatch,tmp_path):
    monkeypatch.setattr(deploy,"port_free",lambda port:False)
    with pytest.raises(deploy.Blocked,match="UNMANAGED"):
        deploy.activate(tmp_path,{},spec(tmp_path),8000,None,None,True)
    monkeypatch.setattr(deploy,"heartbeat",lambda run:True)
    monkeypatch.setattr(deploy,"health",lambda *a:True)
    with pytest.raises(deploy.Blocked,match="CONFIRM_IDLE"):
        deploy.activate(tmp_path,old_state(tmp_path),spec(tmp_path),8000,None,None,False)
    old=old_state(tmp_path)
    assert deploy.activate(tmp_path,old,old["current"]["spec"],8000,None,None,False)[0]=="ALREADY_ACTIVE"


@pytest.mark.parametrize("candidate_ok,recovery_ok,expected",[
    (True,True,("READY","NOT_NEEDED")),
    (False,True,("FAILED","PREVIOUS_RESTORED")),
    (False,False,("DEGRADED","RECOVERY_NOT_CONFIRMED")),
])
def test_activation_and_recovery(monkeypatch,tmp_path,candidate_ok,recovery_ok,expected):
    old=old_state(tmp_path)
    monkeypatch.setattr(deploy,"heartbeat",lambda run:True)
    monkeypatch.setattr(deploy,"health",lambda *a:True)
    free=[False]
    monkeypatch.setattr(deploy,"port_free",lambda port:free[0])
    def stop(run,port):
        free[0]=True
    monkeypatch.setattr(deploy,"stop_run",stop)
    def launch(root,s,port,*a):
        ok = candidate_ok if s["sha"]==SHA else recovery_ok
        if not ok:
            raise deploy.Blocked("STARTUP_FAILED")
        return {"run":"new","spec":s,"port":port}
    monkeypatch.setattr(deploy,"launch",launch)
    assert deploy.activate(tmp_path,old,spec(tmp_path),8000,None,None,True)[:2]==expected
    if candidate_ok or recovery_ok:
        saved=deploy.read_json(tmp_path/"current.json")
        assert saved["current"]["spec"]["sha"]==(SHA if candidate_ok else OLD_SHA)
    else:
        assert not (tmp_path/"current.json").exists()


def test_launch_smoke_and_failed_candidate_stops_only_own_run(monkeypatch,tmp_path):
    monkeypatch.setattr(deploy,"port_free",lambda port:True)
    monkeypatch.setattr(deploy,"wait_for",lambda f,t:True)
    monkeypatch.setattr(deploy.subprocess,"Popen",lambda *a,**kw:SimpleNamespace(poll=lambda:0))
    monkeypatch.setattr(deploy,"get_http",lambda port,path,*a:b'id="build-identity" formatBuildIdentity')
    r=deploy.launch(tmp_path,spec(tmp_path),8000,None,None)
    assert Path(r["run"]).is_dir()
    monkeypatch.setattr(deploy,"get_http",lambda *a:b"wrong")
    with pytest.raises(deploy.Blocked,match="CANDIDATE_START_OR_SMOKE_FAILED"):
        deploy.launch(tmp_path,spec(tmp_path),8000,None,None)
    assert len(list((tmp_path/"runs").glob("*/stop")))==1


def test_main_dry_run_has_no_mutations_and_start_has_receipt(monkeypatch,tmp_path,capsys):
    p=approval_file(tmp_path)
    root=tmp_path/"data"
    monkeypatch.setattr(deploy,"provenance",lambda *a,**kw:None)
    assert deploy.main(["dry-run","--approval",str(p),"--root",str(root)])==0
    assert not root.exists()
    assert json.loads(capsys.readouterr().out)["status"]=="DRY_RUN_PASS"
    assert deploy.main(["start","--root",str(root)])==2
    receipt=json.loads(capsys.readouterr().out)
    assert receipt["reason"]=="NO_KNOWN_GOOD_BUILD"
    assert len(list((root/"receipts").glob("*.json")))==1


@pytest.mark.parametrize("fault", ["missing_path", "missing_file", "invalid_json", "missing_id", "wrong_id", None])
def test_reviewed_spec_fails_closed_or_preserves_config(tmp_path, fault):
    review = tmp_path / "review.json"
    data = {"reviews": {key: {} for key in ("S12", "S15", "S16", "S20", "S25")}}
    if fault == "missing_id":
        del data["reviews"]["S12"]
    if fault == "wrong_id":
        data["reviews"]["S12-other"] = data["reviews"].pop("S12")
    if fault != "missing_file":
        review.write_text("not JSON" if fault == "invalid_json" else json.dumps(data))
    s = spec(tmp_path, review=None)
    if fault:
        with pytest.raises(deploy.Blocked, match="REVIEWED_FIXTURE_CONFIG"):
            deploy.reviewed_spec(s, None if fault == "missing_path" else review, "driver", required=True)
    else:
        result = deploy.reviewed_spec(s, review, "driver", required=True)
        assert result["review"] == str(review.resolve())
        assert result["driver"] == "driver"
        assert deploy.runtime_args(result, 8000)[-3:-1] == ["--review", str(review.resolve())]
        assert deploy.reviewed_spec(result, None, None, required=True) == result
    assert deploy.reviewed_spec(s, None, None) == s


def test_unreviewed_previous_blocked_before_activation(monkeypatch, tmp_path, capsys):
    root = tmp_path/"data"
    root.mkdir()
    review = tmp_path/"review.json"
    review.write_text(json.dumps({"reviews": {k: {} for k in ("S12","S15","S16","S20","S25")}}))
    old = old_state(tmp_path)
    old["current"]["spec"]["review"] = str(review.resolve())
    old["previous"] = spec(tmp_path, review=None)
    deploy.save_json(root/"current.json", old)
    monkeypatch.setattr(deploy, "activate", lambda *a, **kw: pytest.fail("activation attempted"))
    monkeypatch.setattr(deploy, "preflight", lambda *a, **kw: pytest.fail("preflight attempted"))
    assert deploy.main(["rollback", "--root", str(root), "--confirm-idle"]) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "PREVIOUS_REVIEWED_FIXTURE_CONFIG_UNVERIFIED"


def test_deploy_inherits_review_and_driver_before_preflight(monkeypatch, tmp_path, capsys):
    root = tmp_path/"data"
    root.mkdir()
    review = tmp_path/"review.json"
    review.write_text(json.dumps({"reviews": {k: {} for k in ("S12","S15","S16","S20","S25")}}))
    old = old_state(tmp_path)
    old["current"]["spec"].update(review=str(review.resolve()), driver="reviewed driver")
    deploy.save_json(root/"current.json", old)
    monkeypatch.setattr(deploy, "provenance", lambda *a, **kw: None)
    monkeypatch.setattr(deploy, "stage", lambda *a: spec(tmp_path))
    seen = []
    monkeypatch.setattr(deploy, "preflight", lambda s,*a: seen.append(s))
    monkeypatch.setattr(deploy, "activate", lambda *a, **kw: ("READY","NOT_NEEDED",None))
    monkeypatch.setattr(deploy, "heartbeat", lambda *a: False)
    assert deploy.main(["deploy", "--root", str(root), "--approval", str(approval_file(tmp_path)), "--confirm-idle"]) == 0
    assert seen[0]["review"] == str(review.resolve()) and seen[0]["driver"] == "reviewed driver"
