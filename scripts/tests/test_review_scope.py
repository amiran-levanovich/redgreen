#!/usr/bin/env python3
"""Tests for review_scope.py — Phase-4 review-scale + diff-scope computer.

Run: python3 -m unittest discover scripts/tests

Stdlib only. coding_workflow.md Phase 4 says: count changed lines outside docs/
and lockfiles, and pick a combined pass (<= ~200) vs a per-dimension fan-out.
That arithmetic is pure mechanism; these tests fix the contract.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import review_scope  # noqa: E402


STAT = """\
 app/models/order.rb       | 12 ++++++------
 docs/features/orders.md   |  5 +++++
 Gemfile.lock              | 30 ++++++++++++++++
 spec/models/order_spec.rb |  8 ++++++++
 4 files changed, 20 insertions(+), 5 deletions(-)
"""


class TestParseStat(unittest.TestCase):
    def test_parses_files_and_counts(self):
        rows = dict(review_scope.parse_stat(STAT))
        self.assertEqual(rows["app/models/order.rb"], 12)
        self.assertEqual(rows["spec/models/order_spec.rb"], 8)

    def test_skips_summary_line(self):
        paths = [p for p, _ in review_scope.parse_stat(STAT)]
        self.assertTrue(all("files changed" not in p for p in paths))

    def test_skips_binary(self):
        rows = dict(review_scope.parse_stat(" logo.png | Bin 0 -> 512 bytes\n"))
        self.assertNotIn("logo.png", rows)


class TestExclusionAndTests(unittest.TestCase):
    def test_docs_excluded(self):
        self.assertTrue(review_scope.is_excluded("docs/features/orders.md"))

    def test_lockfiles_excluded(self):
        for f in ["Gemfile.lock", "poetry.lock", "package-lock.json", "yarn.lock", "uv.lock"]:
            with self.subTest(f=f):
                self.assertTrue(review_scope.is_excluded(f))

    def test_source_not_excluded(self):
        self.assertFalse(review_scope.is_excluded("app/models/order.rb"))

    def test_test_file_detection(self):
        self.assertTrue(review_scope.is_test("spec/models/order_spec.rb"))
        self.assertTrue(review_scope.is_test("tests/test_orders.py"))
        self.assertFalse(review_scope.is_test("app/models/order.rb"))


class TestScope(unittest.TestCase):
    def test_changed_lines_excludes_docs_and_lockfiles(self):
        s = review_scope.scope(STAT)
        self.assertEqual(s["changed_lines"], 20)  # 12 + 8, not docs(5) or lock(30)

    def test_small_diff_is_combined(self):
        self.assertEqual(review_scope.scope(STAT)["dispatch"], "combined")

    def test_large_diff_is_fanout(self):
        big = " app/huge.rb | 250 " + "+" * 250 + "\n"
        self.assertEqual(review_scope.scope(big)["dispatch"], "fanout")

    def test_threshold_boundary(self):
        at = " app/x.rb | 200 \n"
        over = " app/x.rb | 201 \n"
        self.assertEqual(review_scope.scope(at)["dispatch"], "combined")   # <= 200
        self.assertEqual(review_scope.scope(over)["dispatch"], "fanout")

    def test_reports_tests_touched(self):
        self.assertTrue(review_scope.scope(STAT)["tests_touched"])
        self.assertFalse(review_scope.scope(" app/x.rb | 5 \n")["tests_touched"])

    def test_lists_counted_and_excluded(self):
        s = review_scope.scope(STAT)
        self.assertIn("app/models/order.rb", s["files"])
        self.assertIn("Gemfile.lock", s["excluded"])


class TestMain(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = review_scope.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_stat_file_json_output(self):
        p = self.root / "stat.txt"
        p.write_text(STAT, encoding="utf-8")
        code, out, _ = self.run_main(["--stat-file", str(p), "--json"])
        self.assertEqual(code, 0)
        import json
        data = json.loads(out)
        self.assertEqual(data["changed_lines"], 20)
        self.assertEqual(data["dispatch"], "combined")


if __name__ == "__main__":
    unittest.main()
