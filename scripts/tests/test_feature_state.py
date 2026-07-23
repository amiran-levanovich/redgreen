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


class TestWrongAnswersAreWorseThanNone(TmpMixin):
    """The caller acts on these, so a wrong answer beats an empty one for harm.

    `coding_workflow.md` never lets the loop end with an open finding, so a
    helper that reports `last_clean=True` while a BLOCKER is open causes the
    exact failure the rule exists to prevent.
    """

    def state(self, text):
        return feature_state.read_state(self.write("docs/features/f.md", text))

    LOG = "## Feature: x\n**Branch:** feature/x\n\n### Review log\n"

    def test_findings_nested_under_a_round_header_are_seen(self):
        # The shape Phase 4 step 3 prescribes: "round number, then a
        # severity-ordered list".
        st = self.state(self.LOG + "- round 1: clean\n- round 2\n"
                        "  - BLOCKER app/x.rb:10 — nil deref — add a guard\n")
        self.assertEqual(st["round"], 2)
        self.assertFalse(st["last_clean"])
        self.assertEqual(st["open_findings"],
                         ["BLOCKER app/x.rb:10 — nil deref — add a guard"])

    def test_prose_beginning_with_clean_is_not_clean(self):
        st = self.state(self.LOG + "- round 2: clean except the logging nit\n")
        self.assertFalse(st["last_clean"])
        self.assertEqual(st["open_findings"], ["clean except the logging nit"])

    def test_bare_clean_is_clean(self):
        self.assertTrue(self.state(self.LOG + "- round 3: clean\n")["last_clean"])

    def test_confirmation_pass_is_clean(self):
        self.assertTrue(
            self.state(self.LOG + "- round 3: clean (confirmation)\n")["last_clean"])

    def test_round_header_with_nothing_under_it_is_not_clean(self):
        # An opened round that recorded nothing is in progress, not clean.
        st = self.state(self.LOG + "- round 1: clean\n- round 2\n")
        self.assertEqual(st["round"], 2)
        self.assertFalse(st["last_clean"])

    def test_fenced_code_blocks_are_not_parsed(self):
        # The feature-doc template itself is a fenced block full of `- [ ]`
        # lines, so any doc quoting it would otherwise be poisoned.
        st = self.state("## Feature: y\n\n```\n### Task list\n- [ ] spec: TEMPLATE\n"
                        "### Review log\n- round 9: clean\n```\n\n"
                        "### Task list\n- [ ] spec: real\n")
        self.assertEqual(st["next_task"], "spec: real")
        self.assertEqual(st["tasks_total"], 1)
        self.assertEqual(st["round"], 0)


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

    def test_merged_branch_deleted_upstream_is_still_caught(self):
        # GitHub auto-deletes merged branches, so `git branch --merged` goes
        # blind exactly when the sweep matters most. The merged-PR list covers it.
        self.write("docs/features/gone.md", DOC)
        stale = feature_state.sweep(self.root, merged_branches={"feature/order-cancellation"})
        self.assertEqual([p.name for p in stale], ["gone.md"])

    def test_merged_branches_combines_git_and_gh(self):
        def runner(cmd):
            if cmd[0] == "git":
                return (0, "main\n")
            return (0, '[{"headRefName":"feature/deleted-after-merge"}]')
        self.assertEqual(
            feature_state.merged_branches(self.root, runner=runner),
            {"main", "feature/deleted-after-merge"},
        )

    def test_merged_branches_survives_gh_being_absent(self):
        def runner(cmd):
            if cmd[0] == "gh":
                raise FileNotFoundError("gh")
            return (0, "main\nfeature/x\n")
        self.assertEqual(feature_state.merged_branches(self.root, runner=runner),
                         {"main", "feature/x"})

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
