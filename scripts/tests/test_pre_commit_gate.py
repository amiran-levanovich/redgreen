#!/usr/bin/env python3
"""Regression tests for .claude/hooks/pre-commit-gate.sh.

Run: python3 -m unittest discover scripts/tests

The gate is a security-sensitive PreToolUse hook (JSON on stdin, `.tool_input
.command`; exit 2 blocks) with careful anti-bypass parsing — and it had no
tests. These characterize the branches that resolve BEFORE any linter runs, so
they need no RuboCop/Ruff and are hermetic in CI: escape hatch, commit
detection + anti-bypass, commit-on-main block, marker-inert, greenfield, and
`git -C`. The linter branch itself is left to manual/integration runs.

Requires only `bash` and `git`. Each fixture builds a throwaway git repo; the
redgreen gate is a Claude Code hook, not a `.git/hooks/` hook, so the fixtures'
own `git commit`s do not trigger it.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / ".claude" / "hooks" / "pre-commit-gate.sh"


class GateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    # -- helpers -----------------------------------------------------------
    def _git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True,
                       capture_output=True, text=True)

    def repo(self, branch, marker=None, commit=True):
        d = self.tmp / branch.replace("/", "_")
        d.mkdir(parents=True)
        self._git(d, "init", "-q")
        self._git(d, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
        self._git(d, "config", "user.email", "t@t")
        self._git(d, "config", "user.name", "t")
        if marker:
            (d / marker).write_text("x\n", encoding="utf-8")
        if commit:
            self._git(d, "add", "-A")
            self._git(d, "commit", "-q", "--allow-empty", "-m", "init")
        return d

    def run_gate(self, command, cwd, skip=False):
        payload = json.dumps({"tool_input": {"command": command}})
        env = os.environ.copy()
        if skip:
            env["SKIP_COMMIT_GATE"] = "1"
        proc = subprocess.run(
            ["bash", str(HOOK)], input=payload, cwd=str(cwd),
            capture_output=True, text=True, env=env,
        )
        return proc.returncode, proc.stderr

    # -- allow / inert (exit 0) -------------------------------------------
    def test_non_commit_command_is_ignored(self):
        code, _ = self.run_gate("git status", self.tmp)
        self.assertEqual(code, 0)

    def test_no_marker_is_inert(self):
        # a real `git commit`, but no Gemfile/pyproject -> not our project
        code, _ = self.run_gate("git commit -m x", self.tmp)
        self.assertEqual(code, 0)

    def test_skip_escape_hatch(self):
        d = self.repo("main", marker="Gemfile")
        code, _ = self.run_gate("git commit -m x", d, skip=True)
        self.assertEqual(code, 0)  # SKIP wins even on main

    def test_greenfield_zero_commit_repo(self):
        d = self.repo("feature/x", marker="Gemfile", commit=False)
        code, _ = self.run_gate("git commit -m x", d)
        self.assertEqual(code, 0)

    def test_feature_branch_no_lintable_files(self):
        # ruby project, on a feature branch, nothing changed vs HEAD -> exit 0
        d = self.repo("feature/x", marker="Gemfile")
        code, _ = self.run_gate("git commit -m x", d)
        self.assertEqual(code, 0)

    # -- block (exit 2) ---------------------------------------------------
    def test_commit_on_main_blocked(self):
        d = self.repo("main", marker="Gemfile")
        code, err = self.run_gate("git commit -m x", d)
        self.assertEqual(code, 2)
        self.assertIn("main", err)

    def test_commit_on_master_blocked(self):
        d = self.repo("master", marker="pyproject.toml")
        code, err = self.run_gate("git commit -m x", d)
        self.assertEqual(code, 2)

    def test_bypass_with_global_flags_still_detected(self):
        # `git -c ...=... commit` must not slip past the detector
        d = self.repo("main", marker="Gemfile")
        code, err = self.run_gate("git -c core.hooksPath=/dev/null commit -m x", d)
        self.assertEqual(code, 2)
        self.assertIn("main", err)

    def test_git_C_unresolvable_path_blocks(self):
        code, err = self.run_gate("git -C /no/such/redgreen/dir commit -m x", self.tmp)
        self.assertEqual(code, 2)
        self.assertIn("git -C", err)


if __name__ == "__main__":
    unittest.main()
