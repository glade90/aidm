"""DES-030.8: conservative, exact-tree CI routing and evidence checks.

Usage: python scripts/ci_policy.py route; python scripts/ci_policy.py gate
Change log: 2026-12-23 DAVOS — initial change-aware infrastructure policy.
"""
from __future__ import annotations

import io
import json
import os
import posixpath
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}\Z")
DOC_DIRS = {"standards", "requirements", "process", "database"}
# Only prose Markdown in audited documentation areas is eligible. Prompts,
# fixtures, data, script/config files and novel directory layouts are not prose.
RESOURCE = re.compile(r"(?:^|[-_.])(?:prompt[s]?|resource[s]?|fixture[s]?|config(?:uration)?|runtime|template[s]?|data|script[s]?)(?:[-_.]|$)", re.I)
# These named top-level guides describe (rather than supply) runtime resources.
PROSE_GUIDES = {"CONFIGURATION.md", "META_RUNTIME.md", "PROMPT_REGISTRY.md", "MOCK_COMBAT_STATE.md", "B1_FIRST_FIVE_SOURCE_FIXTURES.md", "LOCAL_RELEASE_DES_030_4.md"}
FULL_STEPS = {"Confirm exact source identity and clean tree", "Focused Python regression",
              "Full Python regression and coverage >=90%", "Browser JavaScript regression",
              "Emit auditable source and test receipt", "Upload durable regression evidence",
              "Enforce combined gate"}
FULL_JOBS = {"Python 3.12 + browser Node regression", "Full Windows deterministic regression"}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=60).stdout


def exact_sha(value: str) -> str:
    if not SHA.fullmatch(value) or value == "0" * 40:
        raise ValueError("Missing or invalid exact SHA")
    return value


def prose(path: str) -> bool:
    parts = path.split("/")
    if len(parts) not in (2, 3) or parts[0] != "docs" or not parts[-1].endswith(".md"):
        return False
    if len(parts) == 3 and parts[1] not in DOC_DIRS:
        return False
    if len(parts) == 2 and parts[-1] in PROSE_GUIDES:
        return True
    return not RESOURCE.search(parts[-1]) and all(re.fullmatch(r"[A-Za-z0-9_.-]+", p) for p in parts)


def classify(raw: bytes) -> str:
    """Raw NUL-separated diff with renames disabled: both old and new paths.

    Non-regular modes, malformed records and unrecognised statuses are FULL.
    VERSION must be a regular-file modification, never an add/delete/rename.
    """
    if not raw or not raw.endswith(b"\0"):
        return "full"
    entries = raw[:-1].split(b"\0")
    if len(entries) % 2:
        return "full"
    kinds = set()
    for meta, name in zip(entries[::2], entries[1::2]):
        match = re.fullmatch(rb":(000000|100644) (000000|100644) [0-9a-f]+ [0-9a-f]+ ([AMD])", meta)
        if not match:
            return "full"
        old, new, status = match.groups()
        if (old, new) != {b"A": (b"000000", b"100644"), b"D": (b"100644", b"000000"),
                          b"M": (b"100644", b"100644")}[status]:
            return "full"
        try:
            path = name.decode("utf-8", errors="strict")
        except UnicodeError:
            return "full"
        if path == "VERSION" and status == b"M":
            kinds.add("version")
        elif prose(path):
            kinds.add("docs")
        else:
            return "full"
    return {frozenset({"docs"}): "docs", frozenset({"version"}): "version",
            frozenset({"docs", "version"}): "combined"}.get(frozenset(kinds), "full")


def referenced_by_runtime(sha: str, path: str) -> bool:
    """Protect Markdown consumed by code, even inside audited prose folders.

    Check the full path and basename to catch literal and Path-joined resource
    references. Index tooling and non-runtime test/policy code are not consumers.
    Runtime dependencies computed dynamically must also be excluded by policy
    when introduced (see engineering standard).
    """
    args = ["git", "grep", "-I", "-l", "-F", "-e", path, "-e", posixpath.basename(path),
            sha, "--", "aidm", "braider", "scripts", "Database",
            ":!**/test/**", ":!scripts/ci_policy.py", ":!scripts/update_doc_indices.py"]
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    if result.returncode not in (0, 1):
        raise subprocess.CalledProcessError(result.returncode, args)
    return result.returncode == 0


def diff_class(base: str, head: str) -> str:
    exact_sha(base)
    exact_sha(head)
    # A stale/non-ancestor base requires integrated full review, never a shortcut.
    git("merge-base", "--is-ancestor", base, head)
    raw = git("diff", "--raw", "-z", "--no-renames", "--no-ext-diff", base, head, "--")
    kind = classify(raw)
    if kind in {"docs", "combined"}:
        for name in raw[:-1].split(b"\0")[1::2]:
            path = name.decode("utf-8")
            if path != "VERSION" and (referenced_by_runtime(base, path) or referenced_by_runtime(head, path)):
                return "full"
    return kind


def version_route(base: str, head: str) -> str:
    # Reuse runtime syntax contract; it is not changed by a lightweight diff.
    from aidm.versioning import parse_version
    def number(sha):
        raw = git("show", f"{sha}:VERSION").decode("utf-8-sig")
        if not re.fullmatch(r"[0-9.]+\r?\n?", raw):
            raise ValueError("VERSION must contain one version number")
        return tuple(map(int, parse_version(raw.strip()).split(".")))
    before, after = number(base), number(head)
    if len(after) == 3 and after[:2] == before[:2] and after[2] == before[2] + 1:
        return "light"
    if len(after) == 4 and after[:3] == before[:3] and after[3] == (before[3] if len(before) == 4 else 0) + 1:
        return "light"
    # Formal milestone transitions never use the patch shortcut.
    if len(after) == 3 and (after == (before[0], before[1] + 1, 0) or after == (before[0] + 1, 0, 0)):
        return "full"
    raise ValueError("VERSION is not the next patch/corrective version or formal milestone")


def routing(event: str, kind: str, version_mode: str = "light") -> str:
    if event == "pull_request" and kind in {"docs", "version", "combined"}:
        return "full" if version_mode == "full" else "light"
    if event == "push" and kind == "docs":
        return "light"
    return "full"


# Conservative Markdown reference validation: check local targets (not URL
# availability or heading fragments); ignore fenced code, compare to baseline
# so historic broken links do not block unrelated documentation corrections.
LINK = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^\s)]+))|^\s*\[[^\]\n]+\]:\s*(?:<([^>\n]+)>|([^\s]+))", re.M)


def broken_links(sha: str) -> set[tuple[str, str]]:
    paths = {x.decode("utf-8") for x in git("ls-tree", "-r", "--name-only", "-z", sha).split(b"\0") if x}
    dirs = {posixpath.dirname(p) for p in paths}
    dirs |= {parent for d in list(dirs) for parent in _parents(d)}
    broken = set()
    for path in sorted(p for p in paths if p.startswith("docs/") and p.endswith(".md")):
        source = git("show", f"{sha}:{path}").decode("utf-8")
        source = re.sub(r"(?ms)^\s*(```+|~~~+).*?^\s*\1\s*$", "", source)
        for match in LINK.finditer(source):
            target = next(x for x in match.groups() if x is not None)
            url = urllib.parse.urlsplit(target)
            if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), urllib.parse.unquote(url.path)))
            if resolved not in paths and resolved not in dirs:
                broken.add((path, target))
    return broken


def _parents(path: str):
    while path:
        path = posixpath.dirname(path)
        yield path


def check_docs(base: str, head: str) -> None:
    subprocess.run([sys.executable, "scripts/update_doc_indices.py", "--check"], check=True)
    failures = broken_links(head) - broken_links(base)
    if failures:
        for path, target in sorted(failures):
            print(f"New broken local reference: {path!r} -> {target!r}")
        raise ValueError("New broken documentation references")
    print("Documentation indices and new local references: PASS")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHub:
    def __init__(self):
        self.api = os.environ["GITHUB_API_URL"].rstrip("/") + "/repos/" + os.environ["GITHUB_REPOSITORY"]
        self.token = os.environ["GH_TOKEN"]
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, path):
        return self.opener.open(urllib.request.Request(self.api + path, headers={
            "Authorization": "Bearer " + self.token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}), timeout=25)

    def json(self, path):
        with self.request(path) as reply:
            return json.load(reply)

    def receipt(self, artifact_id):
        if type(artifact_id) is not int:
            raise ValueError("Invalid artifact identity")
        try:
            with self.request(f"/actions/artifacts/{artifact_id}/zip") as response:
                body = response.read(100_000_001)
        except urllib.error.HTTPError as error:
            location = error.headers.get("Location", "")
            if error.code != 302 or urllib.parse.urlsplit(location).scheme != "https":
                raise
            # Signed artifact URL: do not forward the GitHub Authorization header.
            with urllib.request.urlopen(location, timeout=60) as response:
                body = response.read(100_000_001)
        if len(body) > 100_000_000:
            raise ValueError("Artifact exceeds safety limit")
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            matches = [i for i in archive.infolist() if i.filename in {"ci-receipt.md", "reports/ci-receipt.md"}]
            if len(matches) != 1 or matches[0].file_size > 64_000:
                raise ValueError("Missing or ambiguous full receipt")
            return archive.read(matches[0]).decode("utf-8-sig")


def receipt_matches(receipt: str, sha: str, run: int, attempt: int) -> bool:
    required = {f"- Tested SHA: {sha}", f"- Expected SHA: {sha}", "- Git worktree dirty: False",
                "- Focused tests: success", "- Canonical Python + coverage gate: success",
                "- Node browser tests: success", f"- Run: {run} (attempt {attempt})"}
    lines = receipt.splitlines()
    # Reject ambiguous repeated receipt fields, including conflicting SHA lines.
    prefixes = tuple(line.split(": ", 1)[0] + ": " for line in required)
    actual = [line for line in lines if line.startswith(prefixes)]
    return set(actual) == required and len(actual) == len(required)


def exact_base_evidence(api, base: str) -> tuple[int, int]:
    exact_sha(base)
    # Workflow-specific endpoint, exact main head, successful push or dispatch.
    # Dispatch inputs are NOT implied by head_sha: verify the actual receipt.
    query = urllib.parse.urlencode({"head_sha": base, "branch": "main", "status": "success", "per_page": 100})
    runs = api.json("/actions/workflows/windows-regression.yml/runs?" + query)["workflow_runs"]
    for run in runs:
        if not (run.get("head_sha") == base and run.get("head_branch") == "main"
                and run.get("event") in {"push", "workflow_dispatch"}
                and run.get("status") == "completed" and run.get("conclusion") == "success"):
            continue
        rid, attempt = run["id"], run["run_attempt"]
        if type(rid) is not int or type(attempt) is not int or min(rid, attempt) < 1:
            continue
        jobs = api.json(f"/actions/runs/{rid}/attempts/{attempt}/jobs?per_page=100")["jobs"]
        if not any(j.get("name") in FULL_JOBS and j.get("conclusion") == "success"
                   and FULL_STEPS <= {s["name"] for s in j.get("steps", []) if s.get("conclusion") == "success"}
                   for j in jobs):
            continue
        artifacts = api.json(f"/actions/runs/{rid}/artifacts?per_page=100")["artifacts"]
        matches = [a for a in artifacts if a.get("name") == f"aidm-regression-{rid}-{attempt}" and a.get("expired") is False]
        if len(matches) == 1 and receipt_matches(api.receipt(matches[0]["id"]), base, rid, attempt):
            return rid, attempt
    raise ValueError("Missing successful exact-base FULL Windows receipt; run manual full regression on current main base")


def gate_ok(classifier: str, mode: str, regression: str) -> bool:
    return classifier == "success" and ((mode == "full" and regression == "success") or
                                        (mode == "light" and regression == "skipped"))


def route() -> None:
    event = os.environ["CI_EVENT"]
    head = exact_sha(os.environ["CI_HEAD"])
    if git("rev-parse", "HEAD").decode().strip() != head or git("status", "--porcelain"):
        raise ValueError("Classifier source identity failed")
    base = os.environ.get("CI_BASE", "")
    kind = "full"
    if event in {"push", "pull_request"}:
        try:
            kind = diff_class(base, head)
        except (ValueError, subprocess.SubprocessError, OSError):
            print("Uncertain Git ancestry/diff: full regression required")
    version_mode = version_route(base, head) if kind in {"version", "combined"} else "light"
    mode = routing(event, kind, version_mode)
    print(f"CI event={event} base={base!r} head={head} classification={kind} route={mode}")
    if event == "pull_request" and kind in {"version", "combined"} and mode == "light":
        run, attempt = exact_base_evidence(GitHub(), base)
        print(f"Exact base full regression: PASS run={run} attempt={attempt} SHA={base}")
    if mode == "light" and kind in {"docs", "combined"}:
        check_docs(base, head)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"mode={mode}\n")


def main() -> int:
    try:
        if sys.argv[1:] == ["route"]:
            route()
        elif sys.argv[1:] == ["gate"]:
            if not gate_ok(os.environ.get("CLASSIFIER_RESULT", ""), os.environ.get("CI_MODE", ""), os.environ.get("REGRESSION_RESULT", "")):
                raise ValueError("Applicable CI did not succeed")
            print("AIDM applicable CI gate: PASS")
        else:
            raise ValueError("Unknown CI policy command")
        return 0
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        # API errors can include signed artifact URLs. Never print raw exceptions.
        print(f"CI policy BLOCKED ({type(exc).__name__}): " + (str(exc) if type(exc) is ValueError else "check Git/API/evidence availability"))
        return 1


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    raise SystemExit(main())
