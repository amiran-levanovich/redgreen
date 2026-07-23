#!/usr/bin/env python3
"""Tests for release_audit.py — redgreen's enforced release checks.

Run: python3 -m unittest discover scripts/tests

Stdlib only. redgreen gets the three checks that fit a coding kit:
  C1  no agent runs on `model: inherit` (a model-tier leak)
  C4  a doc with review-loop language names continuation (continue, don't respawn)
  C7  each budgeted doc is at or under its TOKEN_ECONOMY.md §5 budget
The §5 budgets are parsed FROM TOKEN_ECONOMY.md so the doc stays the single source
of truth (the script never hard-codes a number). C3 (web-search budget) and C2
(per-item read loops) are not ported — no bounded-research loop here, and C2's
trigger words are too common in a doc set this size to flag usefully.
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


# -- C7: doc-weight budgets ------------------------------------------------
#
# The budgets are parsed from TOKEN_ECONOMY.md §5, never hard-coded here, so
# these tests also pin the single-source-of-truth mechanism.
TOKEN_ECON_SAMPLE = """\
# Token Economy

## 3. Budgets

| Metric | Target | Hard ceiling |
|---|---|---|
| diff-reviewer, first pass | <= 15 tool calls | 20 |

## 5. Doc weight budgets

Some prose about the sweep.

| File | Budget (tokens) |
|---|---|
| `.claude/skills/*/SKILL.md` (each) | 300 |
| `.claude/skills/workflow-init/SKILL.md` (one-time) | 1,150 |
| `agent_docs/*/building_the_project.md` (each) | 1,500 |
| `agent_docs/ruby/*.md` (each) | 1,000 |

## 6. Release audit
"""


class TestParseBudgets(unittest.TestCase):
    def test_parses_only_section5_backticked_rows(self):
        budgets = dict(release_audit.parse_budgets(TOKEN_ECON_SAMPLE))
        self.assertEqual(budgets[".claude/skills/*/SKILL.md"], 300)
        self.assertEqual(budgets["agent_docs/ruby/*.md"], 1000)

    def test_excludes_section3_prose_rows(self):
        globs = [g for g, _ in release_audit.parse_budgets(TOKEN_ECON_SAMPLE)]
        # "diff-reviewer, first pass" has no backticked path -> not a doc budget.
        self.assertTrue(all("diff-reviewer" not in g for g in globs))
        self.assertEqual(len(globs), 4)

    def test_strips_thousands_separator(self):
        budgets = dict(release_audit.parse_budgets(TOKEN_ECON_SAMPLE))
        self.assertEqual(budgets[".claude/skills/workflow-init/SKILL.md"], 1150)


class TestEstimateTokens(unittest.TestCase):
    """Budgets are in tokens because tokens are what a run actually pays.

    No stdlib tokenizer exists and `scripts/` takes no dependencies, so this is
    a documented estimate. What it must be: deterministic, monotonic, anchored
    to the known ~1.3 tokens-per-word ratio for English prose, and — the whole
    reason for moving off word counts — sensitive to density, so a line of
    backticked paths costs more than a line of prose with the same word count.
    """

    PROSE = ("The quick brown fox jumps over the lazy dog and then considers "
             "whether the arrangement was truly necessary at all.")
    DENSE = "| `agent_docs/*/building_the_project.md` (each pack) | 1,500 |"

    def test_empty_is_zero(self):
        self.assertEqual(release_audit.estimate_tokens(""), 0)

    def test_deterministic(self):
        self.assertEqual(release_audit.estimate_tokens(self.PROSE),
                         release_audit.estimate_tokens(self.PROSE))

    def test_monotonic(self):
        more = release_audit.estimate_tokens(self.PROSE + " one more clause here")
        self.assertGreater(more, release_audit.estimate_tokens(self.PROSE))

    def test_whitespace_is_not_free(self):
        # A budget with a zero-cost character class can be padded around.
        self.assertGreater(release_audit.estimate_tokens(" " * 10000), 0)
        self.assertGreater(release_audit.estimate_tokens("\t" * 500), 0)

    def test_monotonic_under_whitespace_too(self):
        # The property has to hold for all text, not just the text that is words.
        padded = release_audit.estimate_tokens("a" + " " * 5000 + "b")
        self.assertGreater(padded, release_audit.estimate_tokens("a b"))

    def test_single_spaces_between_words_stay_free(self):
        # BPE folds a leading space into the following token, so ordinary prose
        # must not be surcharged for being spaced.
        self.assertEqual(release_audit.estimate_tokens("alpha beta gamma"),
                         release_audit.estimate_tokens("alpha|beta|gamma") - 2)

    def test_prose_lands_near_the_known_ratio(self):
        ratio = release_audit.estimate_tokens(self.PROSE) / len(self.PROSE.split())
        self.assertGreater(ratio, 1.1)
        self.assertLess(ratio, 1.6)

    def test_dense_markup_costs_more_per_word_than_prose(self):
        # The point of the switch: word count says this line is cheap, and it is not.
        prose_ratio = release_audit.estimate_tokens(self.PROSE) / len(self.PROSE.split())
        dense_ratio = release_audit.estimate_tokens(self.DENSE) / len(self.DENSE.split())
        self.assertGreater(dense_ratio, prose_ratio * 2)

    def test_long_words_cost_more_than_short_ones(self):
        self.assertGreater(release_audit.estimate_tokens("internationalization"),
                           release_audit.estimate_tokens("cat"))

    def test_newlines_are_counted(self):
        self.assertGreater(release_audit.estimate_tokens("a\n\n\nb"),
                           release_audit.estimate_tokens("a b"))


class TestDocWeights(TmpMixin):
    def budgets(self):
        return [("agent_docs/core/*.md", 5), ("agent_docs/core/coding_workflow.md", 20)]

    def test_flags_over_budget(self):
        self.write("agent_docs/core/quickref.md", "one two three four five six")  # 6 > 5
        v = release_audit.check_doc_weights(self.budgets(), self.root)
        self.assertEqual([x.check for x in v], ["C7"])
        self.assertIn("quickref.md", v[0].path)

    def test_clean_when_under_budget(self):
        self.write("agent_docs/core/quickref.md", "one two three")
        self.assertEqual(release_audit.check_doc_weights(self.budgets(), self.root), [])

    def test_more_specific_row_wins(self):
        # 10 words: over the *.md group budget of 5, under its own row's 20.
        self.write("agent_docs/core/coding_workflow.md", "word " * 10)
        self.assertEqual(release_audit.check_doc_weights(self.budgets(), self.root), [])

    def test_specific_row_still_flags_when_it_is_exceeded(self):
        self.write("agent_docs/core/coding_workflow.md", "word " * 25)  # 25 > 20
        v = release_audit.check_doc_weights(self.budgets(), self.root)
        self.assertEqual(len(v), 1)
        self.assertIn("coding_workflow.md", v[0].message + v[0].path)
        self.assertIn("budget 20", v[0].message)

    def test_group_row_still_applies_to_uncarved_files(self):
        self.write("agent_docs/core/coding_workflow.md", "word " * 10)   # own row, ok
        self.write("agent_docs/core/quickref.md", "word " * 10)          # group row, over
        v = release_audit.check_doc_weights(self.budgets(), self.root)
        self.assertEqual([x.path.split("/")[-1] for x in v], ["quickref.md"])

    def test_wildcard_count_beats_pattern_length(self):
        # One wildcard beats two, even though the two-wildcard pattern is longer.
        budgets = [("agent_docs/*/building_the_project.md", 20), ("agent_docs/*/*.md", 5)]
        self.write("agent_docs/ruby/building_the_project.md", "word " * 10)
        self.assertEqual(release_audit.check_doc_weights(budgets, self.root), [])

    def test_missing_budgeted_file_is_not_a_violation(self):
        self.assertEqual(release_audit.check_doc_weights(self.budgets(), self.root), [])

    def test_message_names_the_governing_row(self):
        self.write("agent_docs/core/quickref.md", "word " * 10)
        v = release_audit.check_doc_weights(self.budgets(), self.root)
        self.assertIn("agent_docs/core/*.md", v[0].message)


# -- C7: the budget table must not fail silently ---------------------------
#
# C1 and C4 cannot silently vanish — their inputs are the repo itself. C7's
# input is a parsed table, so every way that table can go wrong is a way the
# check disappears while still exiting 0. These pin the loud failures.
class TestBudgetTableIntegrity(TmpMixin):
    def test_missing_token_economy_is_a_violation_not_silence(self):
        self.write(".claude/agents/a.md", "---\nmodel: sonnet\n---\nbody")
        v = release_audit.check_budget_table(self.root)
        self.assertEqual([x.check for x in v], ["C7"])
        self.assertIn("TOKEN_ECONOMY.md", v[0].message + v[0].path)

    def test_budget_cell_with_trailing_prose_is_rejected_not_concatenated(self):
        # "600 (was 500)" must not silently become 600500, which disables the row.
        self.assertEqual(release_audit.parse_budgets(
            "## 5\n| `a/*.md` | 600 (was 500) |\n## 6"), [])

    def test_malformed_budget_row_is_reported(self):
        self.write("TOKEN_ECONOMY.md", "## 5\n| `a/*.md` | 600 (was 500) |\n## 6")
        v = release_audit.check_budget_table(self.root)
        self.assertEqual(len(v), 1)
        self.assertIn("a/*.md", v[0].message)

    def test_thousands_separator_still_parses(self):
        self.assertEqual(release_audit.parse_budgets(
            "## 5\n| `a/*.md` | 1,150 |\n## 6"), [("a/*.md", 1150)])

    def test_well_formed_table_is_clean(self):
        self.write("TOKEN_ECONOMY.md", "## 5\n| `a/*.md` | 600 |\n## 6")
        self.assertEqual(release_audit.check_budget_table(self.root), [])


class TestDocWeightsAuditOk(TmpMixin):
    """§6 documents `audit-ok: C7`; it has to actually do something."""

    def test_audit_ok_marker_skips_c7(self):
        self.write("agent_docs/core/quickref.md",
                   "word " * 10 + "\n<!-- audit-ok: C7 — deliberately long -->")
        budgets = [("agent_docs/core/*.md", 5)]
        self.assertEqual(release_audit.check_doc_weights(budgets, self.root), [])

    def test_unmarked_file_still_flags(self):
        self.write("agent_docs/core/quickref.md", "word " * 10)
        budgets = [("agent_docs/core/*.md", 5)]
        self.assertEqual(len(release_audit.check_doc_weights(budgets, self.root)), 1)

    def test_marker_for_another_check_does_not_skip_c7(self):
        self.write("agent_docs/core/quickref.md",
                   "word " * 10 + "\n<!-- audit-ok: C4 — different check -->")
        budgets = [("agent_docs/core/*.md", 5)]
        self.assertEqual(len(release_audit.check_doc_weights(budgets, self.root)), 1)


# -- run_audit + main ------------------------------------------------------
class TestMain(TmpMixin):
    def _repo(self, model="sonnet"):
        self.write(".claude/agents/reviewer.md",
                   f"---\nmodel: {model}\n---\nRe-review continues via SendMessage.")
        # A clean repo now needs a budget source: C7 treats a missing
        # TOKEN_ECONOMY.md as a violation rather than skipping silently.
        self.write("TOKEN_ECONOMY.md", "## 5\n\n| File | Budget |\n|---|---|\n| `.claude/agents/*.md` | 800 |\n\n## 6\n")

    def test_missing_budget_source_fails_the_gate(self):
        self.write(".claude/agents/reviewer.md", "---\nmodel: sonnet\n---\nbody")
        code, _, err = self.run_main(["--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertIn("C7", err)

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


# -- the opt-out marker must be anchored to an HTML comment ----------------
#
# Unanchored, any prose mentioning the marker silences the check — and
# TOKEN_ECONOMY.md teaches maintainers to write that exact string, so a doc
# explaining the marker would exempt itself from the check it was explaining.
class TestAuditOkAnchoring(TmpMixin):
    def test_marker_in_an_html_comment_opts_out(self):
        self.assertTrue(release_audit._audit_ok("<!-- audit-ok: C7 — why -->", "C7"))

    def test_marker_in_plain_prose_does_not_opt_out(self):
        self.assertFalse(release_audit._audit_ok("see the audit-ok: C7 marker", "C7"))

    def test_marker_quoted_in_a_code_fence_does_not_opt_out(self):
        self.assertFalse(release_audit._audit_ok("```\naudit-ok: C7\n```", "C7"))

    def test_multi_check_marker_covers_each_listed_check(self):
        text = "<!-- audit-ok: C2 C4 C7 — kernel -->"
        for check in ("C2", "C4", "C7"):
            self.assertTrue(release_audit._audit_ok(text, check), check)

    def test_marker_does_not_cover_an_unlisted_check(self):
        self.assertFalse(release_audit._audit_ok("<!-- audit-ok: C4 -->", "C7"))

    def test_comment_spanning_lines_still_works(self):
        self.assertTrue(release_audit._audit_ok(
            "<!--\naudit-ok: C7 — deliberately over budget\n-->", "C7"))

    def test_prose_mention_does_not_silence_a_real_check(self):
        self.write("agent_docs/core/x.md",
                   "word " * 40 + "\nAdd `audit-ok: C7` to opt a doc out.")
        v = release_audit.check_doc_weights([("agent_docs/core/*.md", 5)], self.root)
        self.assertEqual(len(v), 1)
