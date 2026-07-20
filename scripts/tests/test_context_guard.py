#!/usr/bin/env python3
"""Regression tests for .claude/hooks/context-guard.sh.

Run: python3 -m unittest discover scripts/tests

The guard dispatches on hook_event_name (PreCompact / SessionStart /
UserPromptSubmit) and, for UserPromptSubmit, warns once context passes
CONTEXT_GUARD_PCT of CONTEXT_GUARD_WINDOW. These characterize each branch and
the threshold boundary. Requires bash + python3 (the guard is inert without
python3, so it's skipped there).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / ".claude" / "hooks" / "context-guard.sh"


@unittest.skipUnless(shutil.which("python3"), "context-guard needs python3")
class ContextGuardTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def run_guard(self, payload, env_extra=None):
        env = os.environ.copy()
        env.update(env_extra or {})
        proc = subprocess.run(
            ["bash", str(HOOK)], input=json.dumps(payload),
            capture_output=True, text=True, env=env,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def transcript(self, input_tokens):
        p = self.tmp / "transcript.jsonl"
        p.write_text(json.dumps({"message": {"usage": {"input_tokens": input_tokens}}}) + "\n",
                     encoding="utf-8")
        return p

    def prompt_payload(self, input_tokens):
        sid = f"test-{uuid.uuid4()}"
        marker = Path(tempfile.gettempdir()) / f"claude-context-guard-{sid}"
        self.addCleanup(lambda: marker.exists() and marker.unlink())
        return {
            "hook_event_name": "UserPromptSubmit",
            "session_id": sid,
            "transcript_path": str(self.transcript(input_tokens)),
        }

    # -- event dispatch ---------------------------------------------------
    def test_precompact_warns_on_stderr(self):
        code, _, err = self.run_guard({"hook_event_name": "PreCompact"})
        self.assertEqual(code, 0)
        self.assertIn("[context-guard]", err)

    def test_sessionstart_reanchors_on_stdout(self):
        code, out, _ = self.run_guard({"hook_event_name": "SessionStart"})
        self.assertEqual(code, 0)
        self.assertIn("compacted", out.lower())

    def test_prompt_without_transcript_is_silent(self):
        code, out, err = self.run_guard({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(code, 0)
        self.assertEqual(out, "")

    # -- threshold --------------------------------------------------------
    def test_below_threshold_is_silent(self):
        payload = self.prompt_payload(input_tokens=1000)  # ~1% of 100k
        code, out, _ = self.run_guard(payload, {"CONTEXT_GUARD_WINDOW": "100000", "CONTEXT_GUARD_PCT": "85"})
        self.assertEqual(code, 0)
        self.assertEqual(out, "")

    def test_above_threshold_warns(self):
        payload = self.prompt_payload(input_tokens=90000)  # 90% of 100k
        code, out, _ = self.run_guard(payload, {"CONTEXT_GUARD_WINDOW": "100000", "CONTEXT_GUARD_PCT": "85"})
        self.assertEqual(code, 0)
        self.assertIn("[context-guard]", out)
        self.assertIn("context window", out)


if __name__ == "__main__":
    unittest.main()
