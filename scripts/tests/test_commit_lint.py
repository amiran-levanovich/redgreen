#!/usr/bin/env python3
"""Tests for commit_lint.py — the Conventional Commit subject validator.

Run: python3 -m unittest discover scripts/tests

Stdlib only. The rules come from coding_workflow.md Phase 1: `<type>(<scope>):
<description>`, types feat|fix|test|refactor|chore|docs|perf, subject <= 60
chars, description lowercase + no trailing period, breaking marked with `!`.
These tests are the contract.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import commit_lint  # noqa: E402


class TestLint(unittest.TestCase):
    def test_valid_forms(self):
        for s in [
            "feat(order): add cancellation",
            "fix: handle nil gateway timeout",
            "feat(api)!: drop the v1 endpoint",
            "test: add failing spec for refunds",
            "perf: batch the n+1 order queries",
            "refactor(billing): extract a service object",
            "chore: bump rubocop",
            "docs: clarify the tdd gate",
        ]:
            with self.subTest(s=s):
                self.assertEqual(commit_lint.lint(s), [], f"should be clean: {s}")

    def test_unknown_type(self):
        errs = commit_lint.lint("feature: add cancellation")
        self.assertTrue(any("type" in e for e in errs))

    def test_missing_type_prefix(self):
        self.assertTrue(commit_lint.lint("just a plain message"))

    def test_subject_over_60_chars(self):
        long = "feat: " + "x" * 60  # 66 chars
        errs = commit_lint.lint(long)
        self.assertTrue(any("60" in e for e in errs))

    def test_subject_exactly_60_is_ok(self):
        s = "feat: " + "x" * 54  # exactly 60
        self.assertEqual(len(s), 60)
        self.assertEqual(commit_lint.lint(s), [])

    def test_trailing_period(self):
        errs = commit_lint.lint("fix: handle the timeout.")
        self.assertTrue(any("period" in e for e in errs))

    def test_uppercase_description(self):
        errs = commit_lint.lint("fix: Handle the timeout")
        self.assertTrue(any("lowercase" in e for e in errs))

    def test_empty_description(self):
        self.assertTrue(commit_lint.lint("fix: "))

    def test_scope_allows_hyphen_and_digits(self):
        self.assertEqual(commit_lint.lint("fix(order-2): handle timeout"), [])


class TestParse(unittest.TestCase):
    def test_parses_components(self):
        p = commit_lint.parse_subject("feat(api)!: drop v1")
        self.assertEqual(p["type"], "feat")
        self.assertEqual(p["scope"], "api")
        self.assertTrue(p["breaking"])
        self.assertEqual(p["description"], "drop v1")

    def test_none_on_malformed(self):
        self.assertIsNone(commit_lint.parse_subject("nope"))


class TestMain(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, text):
        p = self.root / "COMMIT_EDITMSG"
        p.write_text(text, encoding="utf-8")
        return p

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = commit_lint.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_valid_file_exit_zero(self):
        p = self.write("feat(order): add cancellation\n\nlonger body ignored.\n")
        code, _, _ = self.run_main([str(p)])
        self.assertEqual(code, 0)

    def test_invalid_file_exit_one(self):
        p = self.write("Fix things.\n")
        code, _, err = self.run_main([str(p)])
        self.assertEqual(code, 1)
        self.assertTrue(err.strip())

    def test_only_first_line_is_the_subject(self):
        # a valid subject with a body that would fail if treated as subject
        p = self.write("feat: add cancellation\n\nBody line with a Period.\n")
        code, _, _ = self.run_main([str(p)])
        self.assertEqual(code, 0)

    def test_message_flag(self):
        code, _, _ = self.run_main(["--message", "feat: add thing"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
