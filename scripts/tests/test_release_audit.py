#!/usr/bin/env python3
"""Tests for release_audit.py — redgreen's enforced release checks.

Run: python3 -m unittest discover scripts/tests

Stdlib only. redgreen gets the two checks that fit a coding kit:
  C1  no agent runs on `model: inherit` (a model-tier leak)
  C4  a doc with review-loop language names continuation (continue, don't respawn)
C3 (web-search budget) and C7 (doc-weight budgets) are dossier-specific — redgreen
has no bounded-research loop and no TOKEN_ECONOMY.md — so they are not ported.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import release_audit  # noqa: E402


class TmpMixin(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p


# -- C1: model-tier leak ---------------------------------------------------
class TestModelInherit(TmpMixin):
    def test_flags_inherit(self):
        self.write(".claude/agents/reviewer.md", "---\nname: reviewer\nmodel: inherit\n---\nbody")
        v = release_audit.check_model_inherit(self.root)
        self.assertEqual([x.check for x in v], ["C1"])

    def test_clean_when_pinned(self):
        self.write(".claude/agents/reviewer.md", "---\nmodel: sonnet\n---\nbody")
        self.assertEqual(release_audit.check_model_inherit(self.root), [])

    def test_no_agents_dir_is_clean(self):
        self.assertEqual(release_audit.check_model_inherit(self.root), [])


# -- C4: review-loop continuation -----------------------------------------
class TestLoopContinuation(TmpMixin):
    def test_flags_review_loop_without_continuation(self):
        # redgreen's term is "re-review"
        self.write(".claude/agents/reviewer.md", "You loop review then re-review until clean.")
        v = release_audit.check_loop_continuation(self.root)
        self.assertEqual([x.check for x in v], ["C4"])

    def test_clean_when_continuation_named(self):
        self.write(".claude/agents/reviewer.md",
                   "Re-review rounds continue the same reviewer via SendMessage.")
        self.assertEqual(release_audit.check_loop_continuation(self.root), [])

    def test_checks_core_docs(self):
        self.write("agent_docs/core/coding_workflow.md", "The fix round repeats; relaunch each time.")
        self.assertEqual(len(release_audit.check_loop_continuation(self.root)), 1)

    def test_no_trigger_is_clean(self):
        self.write("agent_docs/core/x.md", "This doc has no loop language.")
        self.assertEqual(release_audit.check_loop_continuation(self.root), [])

    def test_audit_ok_marker_skips_c4(self):
        self.write("agent_docs/core/x.md",
                   "the review -> re-review loop runs until clean.\n<!-- audit-ok: C4 — overview -->")
        self.assertEqual(release_audit.check_loop_continuation(self.root), [])


# -- run_audit + main ------------------------------------------------------
class TestMain(TmpMixin):
    def _repo(self, model="sonnet"):
        self.write(".claude/agents/reviewer.md",
                   f"---\nmodel: {model}\n---\nRe-review continues via SendMessage.")

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = release_audit.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_clean_repo_exit_zero(self):
        self._repo(model="sonnet")
        code, _, err = self.run_main(["--root", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("pass", err.lower())

    def test_violation_exit_one(self):
        self._repo(model="inherit")
        code, _, err = self.run_main(["--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertIn("C1", err)

    def test_json_output(self):
        self._repo(model="inherit")
        code, out, _ = self.run_main(["--root", str(self.root), "--json"])
        self.assertEqual(code, 1)
        import json
        self.assertTrue(any(v["check"] == "C1" for v in json.loads(out)))


if __name__ == "__main__":
    unittest.main()
