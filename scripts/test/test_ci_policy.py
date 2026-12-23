"""DES-030.8 offline acceptance: real Git trees and mocked Actions evidence.

Usage: python -B -m unittest discover -s scripts/test -p test_ci_policy.py -v
Change log: 2026-12-23 DAVOS — route, failure, evidence and gate scenarios.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import ci_policy as ci

BASE = "a" * 40
OTHER = "b" * 40


class GitScenarios(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        previous = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, previous)
        ci.git("init", "-q")
        ci.git("config", "user.email", "ci@example.invalid")
        ci.git("config", "user.name", "CI policy test")
        self.write("VERSION", "0.3.5.13\n")
        self.write("docs/guide.md", "# Guide\n")
        self.write("docs/other.md", "[guide](guide.md)\n")
        self.write("src/code.py", "pass\n")
        self.write("aidm/resource_reader.py", 'path = "docs/standards/consumed.md"\n')
        self.write("docs/standards/consumed.md", "runtime data\n")
        self.write("docs/prompts/runtime.md", "# Prompt\n")
        self.write("docs/resources/known.md", "runtime input\n")
        self.write("docs/standards/engineering.md", "# Engineering\n")
        self.base = self.commit()

    def write(self, name, content):
        destination = Path(name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")

    def commit(self):
        ci.git("add", "-A")
        ci.git("commit", "-qm", "fixture")
        return ci.git("rev-parse", "HEAD").decode().strip()

    def assert_kind(self, kind):
        head = self.commit()
        self.assertEqual(ci.diff_class(self.base, head), kind)
        return head

    def test_documentation_only(self):
        self.write("docs/guide.md", "# Revised\n")
        self.assert_kind("docs")

    def test_new_prose(self):
        self.write("docs/standards/new.md", "# New\n")
        self.assert_kind("docs")

    def test_version_only_corrective(self):
        self.write("VERSION", "0.3.5.14\n")
        head = self.assert_kind("version")
        self.assertEqual(ci.version_route(self.base, head), "light")

    def test_version_plus_docs(self):
        self.write("VERSION", "0.3.6\n")
        self.write("docs/guide.md", "# New\n")
        head = self.assert_kind("combined")
        self.assertEqual(ci.version_route(self.base, head), "light")

    def test_formal_bump_full(self):
        self.write("VERSION", "0.4.0\n")
        head = self.assert_kind("version")
        self.assertEqual(ci.version_route(self.base, head), "full")

    def test_invalid_version(self):
        for value in ["v0.3.6\n", "0.3.9\n", "0.3.5.12\n", "0.3.5.14\nextra", "0.3.05\n"]:
            with self.subTest(value=value):
                ci.git("reset", "--hard", self.base)
                self.write("VERSION", value)
                head = self.assert_kind("version")
                with self.assertRaises(ValueError):
                    ci.version_route(self.base, head)

    def test_ordinary_code(self):
        self.write("src/code.py", "x = 1\n")
        self.assert_kind("full")

    def test_runtime_docs_resources(self):
        for path in ("docs/prompts/runtime.md", "docs/resources/known.md", "docs/config.json",
                     "docs/guide.sql", "docs/guide.ps1", "docs/guide.py",
                     "docs/guide.yml", "docs/requirements/runtime-prompt.md"):
            with self.subTest(path=path):
                ci.git("reset", "--hard", self.base)
                self.write(path, "changed\n")
                self.assert_kind("full")

    def test_markdown_runtime_reference_in_prose_folder(self):
        self.write("docs/standards/consumed.md", "updated runtime data")
        self.assert_kind("full")

    def test_workflow_config_dependencies(self):
        for path in (".github/workflows/check.yml", "requirements-dev.txt", ".env.example", "pyproject.toml"):
            with self.subTest(path=path):
                ci.git("reset", "--hard", self.base)
                self.write(path, "changed\n")
                self.assert_kind("full")

    def test_cross_boundary_rename_into_docs(self):
        ci.git("mv", "src/code.py", "docs/renamed.md")
        self.assert_kind("full")

    def test_cross_boundary_rename_out_of_docs(self):
        ci.git("mv", "docs/guide.md", "src/renamed.py")
        self.assert_kind("full")

    def test_docs_rename_and_links(self):
        ci.git("mv", "docs/guide.md", "docs/new.md")
        head = self.assert_kind("docs")
        self.assertEqual(ci.broken_links(head) - ci.broken_links(self.base),
                         {("docs/other.md", "guide.md")})

    def test_docs_deletion(self):
        Path("docs/guide.md").unlink()
        head = self.assert_kind("docs")
        self.assertEqual(ci.broken_links(head) - ci.broken_links(self.base),
                         {("docs/other.md", "guide.md")})

    def test_functional_deletion(self):
        Path("src/code.py").unlink()
        self.assert_kind("full")

    def test_version_deletion(self):
        Path("VERSION").unlink()
        self.assert_kind("full")

    def test_executable_markdown(self):
        ci.git("update-index", "--chmod=+x", "docs/guide.md")
        ci.git("commit", "-qm", "mode change")
        head = ci.git("rev-parse", "HEAD").decode().strip()
        self.assertEqual(ci.diff_class(self.base, head), "full")

    def test_symlink_markdown(self):
        Path("docs/fake.md").symlink_to("../src/code.py")
        self.assert_kind("full")

    def test_dirty_non_ancestor_and_unknown(self):
        self.assertEqual(ci.diff_class(self.base, self.base), "full")
        with self.assertRaises(ValueError):
            ci.diff_class("0" * 40, self.base)
        self.write("docs/guide.md", "changed")
        head = self.commit()
        with self.assertRaises(subprocess.CalledProcessError):
            ci.diff_class(head, self.base)
        self.assertEqual(ci.classify(b"malformed"), "full")

    def test_reference_checks(self):
        self.write("docs/guide.md", "[ok](other.md#heading)\n[bad](missing.md)\n[ref]: lost.md\n```md\n[example](not-real.md)\n```\n")
        head = self.assert_kind("docs")
        self.assertEqual(ci.broken_links(head) - ci.broken_links(self.base),
                         {("docs/guide.md", "missing.md"), ("docs/guide.md", "lost.md")})

    def test_index_failure_blocks_docs(self):
        with patch.object(ci.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "index")):
            with self.assertRaises(subprocess.CalledProcessError):
                ci.check_docs(self.base, self.base)


class Matrix(unittest.TestCase):
    def test_all_routes(self):
        for kind, pr, push in (("docs", "light", "light"), ("version", "light", "full"),
                               ("combined", "light", "full"), ("full", "full", "full"),
                               ("unknown", "full", "full")):
            with self.subTest(kind=kind):
                self.assertEqual(ci.routing("pull_request", kind), pr)
                self.assertEqual(ci.routing("push", kind), push)
                self.assertEqual(ci.routing("workflow_dispatch", kind), "full")
        self.assertEqual(ci.routing("pull_request", "version", "full"), "full")

    def test_gate_failure_and_missing(self):
        self.assertTrue(ci.gate_ok("success", "light", "skipped"))
        self.assertTrue(ci.gate_ok("success", "full", "success"))
        for classifier, mode, regression in [
            ("failure", "light", "skipped"), ("cancelled", "full", "success"),
            ("success", "full", "failure"), ("success", "full", "skipped"),
            ("success", "full", "cancelled"), ("success", "", "skipped"),
            ("success", "unknown", "success"), ("success", "light", "failure"),
            ("success", "light", "success"), ("skipped", "full", "success")]:
            with self.subTest(values=(classifier, mode, regression)):
                self.assertFalse(ci.gate_ok(classifier, mode, regression))


def receipt(sha=BASE, attempt=2):
    return f"""# AIDM remote regression
- Tested SHA: {sha}
- Expected SHA: {sha}
- Git worktree dirty: False
- Focused tests: success
- Canonical Python + coverage gate: success
- Node browser tests: success
- Run: 123 (attempt {attempt})
"""


class FakeAPI:
    def __init__(self, *, head=BASE, event="push", full=True, artifact=True,
                 receipt_text=None, conclusion="success"):
        self.run = {"id": 123, "run_attempt": 2, "head_sha": head,
                    "head_branch": "main", "event": event, "status": "completed",
                    "conclusion": conclusion}
        self.job = {"name": "Full Windows deterministic regression",
                    "conclusion": "success",
                    "steps": [{"name": n, "conclusion": "success"} for n in ci.FULL_STEPS] if full else []}
        self.artifacts = [{"id": 12, "name": "aidm-regression-123-2", "expired": False}] if artifact else []
        self.receipt_text = receipt() if receipt_text is None else receipt_text

    def json(self, path):
        if path.startswith("/actions/workflows/windows-regression.yml/runs?"):
            assert "head_sha=" + BASE in path and "branch=main" in path
            return {"workflow_runs": [self.run]}
        if path == "/actions/runs/123/attempts/2/jobs?per_page=100":
            return {"jobs": [self.job]}
        if path == "/actions/runs/123/artifacts?per_page=100":
            return {"artifacts": self.artifacts}
        raise AssertionError(path)

    def receipt(self, artifact_id):
        assert artifact_id == 12
        return self.receipt_text


class Evidence(unittest.TestCase):
    def test_exact_full_push_and_dispatch_and_legacy(self):
        for event in ("push", "workflow_dispatch"):
            api = FakeAPI(event=event)
            self.assertEqual(ci.exact_base_evidence(api, BASE), (123, 2))
        api.job["name"] = "Python 3.12 + browser Node regression"
        self.assertEqual(ci.exact_base_evidence(api, BASE), (123, 2))

    def test_wrong_missing_failed_or_lightweight_evidence(self):
        for api in (FakeAPI(head=OTHER), FakeAPI(event="pull_request"), FakeAPI(full=False),
                    FakeAPI(artifact=False), FakeAPI(conclusion="failure"),
                    FakeAPI(event="workflow_dispatch", receipt_text=receipt(OTHER)),
                    FakeAPI(receipt_text=receipt(attempt=1)),
                    FakeAPI(receipt_text=receipt().replace("Node browser tests: success", "Node browser tests: failure")),
                    FakeAPI(receipt_text=receipt().replace("dirty: False", "dirty: True"))):
            with self.subTest(api=api.run, full=bool(api.job["steps"]), artifact=bool(api.artifacts)):
                with self.assertRaisesRegex(ValueError, "Missing successful exact-base"):
                    ci.exact_base_evidence(api, BASE)

    def test_expired_artifact_or_failed_step(self):
        api = FakeAPI()
        api.artifacts[0]["expired"] = True
        with self.assertRaises(ValueError):
            ci.exact_base_evidence(api, BASE)
        api = FakeAPI()
        api.job["steps"][0]["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            ci.exact_base_evidence(api, BASE)

    def test_missing_api_evidence_fail_closed(self):
        api = FakeAPI()
        with patch.object(api, "json", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                ci.exact_base_evidence(api, BASE)


if __name__ == "__main__":
    unittest.main()
