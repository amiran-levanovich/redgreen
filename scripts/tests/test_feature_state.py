#!/usr/bin/env python3
"""Tests for feature_state.py — the feature-doc / review-loop state reader.

Run: python3 -m unittest discover scripts/tests

Stdlib only. `coding_workflow.md` is explicit that loop state lives in the
feature doc and "the conversation does not carry loop state", so a resumed
session re-derives the same mechanical facts every time: does the doc exist,
which task is next, which review round are we in, what findings are open, was
the last round clean. That derivation is parsing, not judgment.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import feature_state  # noqa: E402


DOC = """\
## Feature: order cancellation
**Branch:** feature/order-cancellation
**Review pacing:** per-cycle

### Task list
- [x] spec: cancelling a pending order refunds it
- [x] impl: Order#cancel refunds via the gateway
- [ ] spec: cancelling a shipped order is rejected
- [ ] impl: guard Order#cancel on shipped

### Decisions
- Refund through the gateway, not the ledger — gateway owns idempotency.

### Review log
- round 1: app/models/order.rb:42 — nil guard missing — add a presence check
- round 2: clean
"""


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


class TestReadState(TmpMixin):
    def state(self, text=DOC, name="order-cancellation.md"):
        p = self.write(f"docs/features/{name}", text)
        return feature_state.read_state(p)

    def test_missing_doc_reports_absent_not_an_error(self):
        st = feature_state.read_state(self.root / "docs/features/nope.md")
        self.assertFalse(st["exists"])
        self.assertIsNone(st["next_task"])

    def test_finds_first_unchecked_task(self):
        self.assertEqual(
            self.state()["next_task"],
            "spec: cancelling a shipped order is rejected",
        )

    def test_next_task_is_none_when_all_checked(self):
        text = DOC.replace("- [ ]", "- [x]")
        self.assertIsNone(self.state(text)["next_task"])

    def test_counts_tasks_done_and_total(self):
        st = self.state()
        self.assertEqual((st["tasks_done"], st["tasks_total"]), (2, 4))

    def test_round_is_the_highest_logged_round(self):
        self.assertEqual(self.state()["round"], 2)

    def test_round_is_zero_with_no_review_log(self):
        text = DOC.split("### Review log")[0]
        self.assertEqual(self.state(text)["round"], 0)

    def test_last_clean_true_when_final_round_is_clean(self):
        self.assertTrue(self.state()["last_clean"])

    def test_last_clean_false_when_final_round_has_findings(self):
        text = DOC.replace("- round 2: clean", "- round 2: app/x.rb:9 — bad — fix")
        self.assertFalse(self.state(text)["last_clean"])

    def test_confirmation_pass_counts_as_clean(self):
        text = DOC.replace("- round 2: clean", "- round 2: clean (confirmation)")
        self.assertTrue(self.state(text)["last_clean"])

    def test_open_findings_are_the_unresolved_last_round(self):
        text = DOC.replace("- round 2: clean", "- round 2: app/x.rb:9 — bad — fix it")
        st = self.state(text)
        self.assertEqual(st["open_findings"], ["app/x.rb:9 — bad — fix it"])

    def test_no_open_findings_after_a_clean_round(self):
        self.assertEqual(self.state()["open_findings"], [])

    def test_reads_the_branch_name(self):
        self.assertEqual(self.state()["branch"], "feature/order-cancellation")

    def test_reads_review_pacing(self):
        self.assertEqual(self.state()["pacing"], "per-cycle")


class TestSweep(TmpMixin):
    """G: docs/features/ must list only in-flight work."""

    def test_flags_doc_whose_branch_already_merged(self):
        self.write("docs/features/done.md", DOC)
        stale = feature_state.sweep(self.root, merged_branches={"feature/order-cancellation"})
        self.assertEqual([p.name for p in stale], ["done.md"])

    def test_ignores_doc_whose_branch_is_still_open(self):
        self.write("docs/features/wip.md", DOC)
        self.assertEqual(feature_state.sweep(self.root, merged_branches=set()), [])

    def test_no_features_dir_is_clean(self):
        self.assertEqual(feature_state.sweep(self.root, merged_branches={"x"}), [])

    def test_doc_without_a_branch_line_is_never_stale(self):
        self.write("docs/features/odd.md", "## Feature: x\n\n### Task list\n- [ ] spec: y\n")
        self.assertEqual(feature_state.sweep(self.root, merged_branches={"x"}), [])


class TestMain(TmpMixin):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = feature_state.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_reports_state_and_exits_zero(self):
        self.write("docs/features/f.md", DOC)
        code, _, err = self.run_main([str(self.root / "docs/features/f.md")])
        self.assertEqual(code, 0)
        self.assertIn("round=2", err)

    def test_json_goes_to_stdout(self):
        self.write("docs/features/f.md", DOC)
        code, out, _ = self.run_main([str(self.root / "docs/features/f.md"), "--json"])
        import json
        self.assertEqual(json.loads(out)["next_task"],
                         "spec: cancelling a shipped order is rejected")
        self.assertEqual(code, 0)

    def test_missing_doc_is_not_a_failure(self):
        code, _, err = self.run_main([str(self.root / "docs/features/gone.md")])
        self.assertEqual(code, 0)
        self.assertIn("no feature doc", err.lower())


if __name__ == "__main__":
    unittest.main()
