#!/usr/bin/env python3
"""Tests for actual_state.py — the "act on checked state, not claims" snapshot.

Run: python3 -m unittest discover scripts/tests

Stdlib only, and hermetic: the command runner is injected, so no test shells out
to git or gh. `coding_workflow.md` Phase 1 requires verifying a claimed git/CI
state against the real system before anything builds on it. Doing that is three
or four commands the model currently orchestrates and interprets; the reading is
mechanical, the decision is not.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import actual_state  # noqa: E402


def fake_runner(responses):
    """Build a runner returning canned (returncode, stdout) by command prefix."""
    def run(cmd):
        for key, value in responses.items():
            if key in " ".join(cmd):
                return value
        return (1, "")
    return run


BRANCH_FEATURE = {
    "rev-parse --abbrev-ref": (0, "feature/order-cancellation\n"),
    "rev-list --left-right --count": (0, "2\t3\n"),
    "status --porcelain": (0, ""),
    "fetch": (0, ""),
}


class TestCollect(unittest.TestCase):
    def test_reads_current_branch(self):
        st = actual_state.collect(runner=fake_runner(BRANCH_FEATURE))
        self.assertEqual(st["branch"], "feature/order-cancellation")
        self.assertFalse(st["on_main"])

    def test_detects_main(self):
        r = fake_runner({**BRANCH_FEATURE, "rev-parse --abbrev-ref": (0, "main\n")})
        self.assertTrue(actual_state.collect(runner=r)["on_main"])

    def test_ahead_behind_split(self):
        st = actual_state.collect(runner=fake_runner(BRANCH_FEATURE))
        self.assertEqual((st["behind"], st["ahead"]), (2, 3))

    def test_clean_tree_when_status_empty(self):
        self.assertTrue(actual_state.collect(runner=fake_runner(BRANCH_FEATURE))["clean_tree"])

    def test_dirty_tree_reported(self):
        r = fake_runner({**BRANCH_FEATURE, "status --porcelain": (0, " M a.rb\n")})
        self.assertFalse(actual_state.collect(runner=r)["clean_tree"])

    def test_pr_state_and_ci_from_gh(self):
        r = fake_runner({**BRANCH_FEATURE,
                         "gh pr view": (0, '{"state":"OPEN","mergeable":"MERGEABLE",'
                                           '"statusCheckRollup":[{"conclusion":"SUCCESS"}]}')})
        st = actual_state.collect(runner=r)
        self.assertEqual(st["pr_state"], "OPEN")
        self.assertEqual(st["ci"], "passing")

    def test_ci_failing_when_any_check_failed(self):
        r = fake_runner({**BRANCH_FEATURE,
                         "gh pr view": (0, '{"state":"OPEN","statusCheckRollup":'
                                           '[{"conclusion":"SUCCESS"},{"conclusion":"FAILURE"}]}')})
        self.assertEqual(actual_state.collect(runner=r)["ci"], "failing")

    def test_ci_pending_when_a_check_has_no_conclusion(self):
        r = fake_runner({**BRANCH_FEATURE,
                         "gh pr view": (0, '{"state":"OPEN","statusCheckRollup":'
                                           '[{"conclusion":""}]}')})
        self.assertEqual(actual_state.collect(runner=r)["ci"], "pending")

    def test_merged_pr_is_reported_as_merged(self):
        r = fake_runner({**BRANCH_FEATURE,
                         "gh pr view": (0, '{"state":"MERGED","statusCheckRollup":[]}')})
        st = actual_state.collect(runner=r)
        self.assertEqual(st["pr_state"], "MERGED")
        self.assertTrue(st["merged"])

    def test_no_pr_is_unknown_not_an_error(self):
        # gh exits non-zero when the branch has no PR. That is a fact, not a crash.
        st = actual_state.collect(runner=fake_runner(BRANCH_FEATURE))
        self.assertIsNone(st["pr_state"])
        self.assertFalse(st["merged"])
        self.assertEqual(st["ci"], "unknown")

    def test_gh_absent_degrades_to_unknown(self):
        def runner(cmd):
            if cmd[0] == "gh":
                raise FileNotFoundError("gh")
            return fake_runner(BRANCH_FEATURE)(cmd)
        st = actual_state.collect(runner=runner)
        self.assertEqual(st["ci"], "unknown")
        self.assertEqual(st["branch"], "feature/order-cancellation")


class TestStaleness(unittest.TestCase):
    """`behind` against an unfetched local main can confirm the very claim
    ("the branch is up to date") this helper exists to disprove. The snapshot
    has to say whether it is comparing against fresh refs."""

    def test_fetches_before_comparing_and_says_so(self):
        seen = []

        def runner(cmd):
            seen.append(" ".join(cmd))
            return fake_runner(BRANCH_FEATURE)(cmd)

        st = actual_state.collect(runner=runner)
        self.assertTrue(any("fetch" in c for c in seen))
        self.assertTrue(st["fetched"])

    def test_failed_fetch_reports_unfetched_rather_than_pretending(self):
        def runner(cmd):
            if "fetch" in cmd:
                return (1, "")
            return fake_runner(BRANCH_FEATURE)(cmd)

        st = actual_state.collect(runner=runner)
        self.assertFalse(st["fetched"])
        self.assertEqual(st["ahead"], 3)  # still reported, just not authoritative

    def test_no_fetch_flag_skips_the_network(self):
        seen = []

        def runner(cmd):
            seen.append(" ".join(cmd))
            return fake_runner(BRANCH_FEATURE)(cmd)

        st = actual_state.collect(runner=runner, fetch=False)
        self.assertFalse(any("fetch" in c for c in seen))
        self.assertFalse(st["fetched"])


class TestMain(unittest.TestCase):
    def run_main(self, argv, runner):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = actual_state.main(argv, runner=runner)
        return code, out.getvalue(), err.getvalue()

    def test_reports_on_stderr_and_exits_zero(self):
        code, _, err = self.run_main([], fake_runner(BRANCH_FEATURE))
        self.assertEqual(code, 0)
        self.assertIn("ACTUAL-STATE", err)
        self.assertIn("feature/order-cancellation", err)

    def test_json_goes_to_stdout(self):
        code, out, _ = self.run_main(["--json"], fake_runner(BRANCH_FEATURE))
        import json
        self.assertEqual(json.loads(out)["ahead"], 3)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
