# CLAUDE.md — maintaining the `redgreen` repo

This file is **memory for working *on* this repo**, not guidance for a project that uses the kit. Read it before editing.

## What this repo is
`redgreen` (after TDD's red-green-refactor) is a **self-hosting Claude Code plugin repo**: `.claude-plugin/marketplace.json` is a single-entry marketplace whose one plugin (`source: "./"`) is this repo itself. Method: discovery → plan → **criteria-first** → produce → review-loop until clean.

## This is a docs/plugin repo with a thin deterministic helper layer
Markdown, shell, and JSON — no `Gemfile`, no `pyproject.toml`. The one code exception is `scripts/` — small, dependency-free Python helpers for the **mechanical, no-judgment** coordination steps of the workflow (review-scale sizing, commit-message linting). They exist so the model spends tokens only on judgment; they never make review or design judgments — that stays with the agents. Rule: a helper may only replace a deterministic step (git plumbing, counting, regex, file/state parsing); anything requiring judgment stays an LLM step, and a missing helper degrades gracefully to doing the step by hand. Consequences when working here:
- The **pre-commit hook is inert** in this repo (it keys off a language marker file that doesn't exist here). Do **not** apply the Ruby/Python TDD gate, RuboCop, RSpec, or `bundle`/`rails` commands to maintaining this repo — those govern *projects that install the kit*, not the kit itself. (The context guard *does* run in maintainer sessions — the shipped `.claude/settings.json` resolves at repo root.)
- Verification = `python3 -m unittest discover -s scripts/tests` passes, JSON validates (`python3 -c 'import json…'`), shell passes `bash -n`, markdown links resolve, and a stale-reference sweep is clean. `scripts/` uses the standard library only — no third-party test framework, no runtime dependencies. CI (`.github/workflows/ci.yml`) runs these on every PR.

## Layout
```
.claude-plugin/
├── marketplace.json         # single-entry marketplace, source "./"
└── plugin.json              # the plugin manifest (name: redgreen)
.claude/
├── skills/                  # thin routers: greenfield-setup · tdd-workflow · schema-migrations · testing · workflow-init
├── agents/                  # rubocop-fixer · ruff-fixer · diff-reviewer
├── commands/                # transfer-context
├── hooks/                   # pre-commit-gate.sh (commit gate) · context-guard.sh (auto-compact guard)
└── settings.json            # hook registration (drop-in mode; also active in maintainer sessions)
hooks/hooks.json             # hook registration (plugin mode, ${CLAUDE_PLUGIN_ROOT})
scripts/                     # deterministic helpers: commit_lint · review_scope · feature_state · actual_state · release_audit (+ stdlib tests/)
agent_docs/
├── core/                    # coding_workflow.md (spine) · feature_closeout.md (post-merge) · orchestration.md (advised tools) · quickref.md (11-rule floor)
├── ruby/                    # building_the_project · code_conventions · database_schema · running_tests · toolchain
└── python/                  # same five files
README.md                    # detailed guide    CLAUDE.md  # this file
TOKEN_ECONOMY.md             # cost-maintenance doc; its §5 table is the doc-weight budget source of truth
```
Skills detect language by marker file (`Gemfile` / `pyproject.toml`…) and route to the matching pack; enforcement = the pre-commit hook + the fixer agents.

## Maintenance conventions
- **Skills are thin pointers**, not content: a skill's `SKILL.md` detects context and routes to the authoritative `agent_docs/` file. Put substance in the docs, not the skill. Path resolution: project-root copy first, else `../../../agent_docs/…` relative to the skill dir.
- **Helper path resolution**: `scripts/` sits *beside* the `agent_docs/` the agent just resolved — project root on a drop-in install, plugin root on a plugin install, and those two only. Doc resolution and helper resolution therefore never diverge, so `${CLAUDE_PLUGIN_ROOT}` (unavailable inside a doc anyway) is not needed. Agents get the rule once, as the `<scripts>` placeholder under **HELPERS** in `core/coding_workflow.md`; every call site writes `<scripts>/…` and substitutes, exactly as `<lang>` works for pack docs. Never write a bare `scripts/…` command — that is the drop-in path hard-coded, and it breaks plugin installs silently. The drop-in install instructions must copy `scripts/` for this to hold; keep them in step.
- **A missing helper degrades, a missing doc breaks.** Pack docs resolve from two locations or the install is broken — report and stop. Helpers are the opposite: every call site ships the by-hand equivalent, so an absent or failing script is a fallback, never an error. Keep that asymmetry when adding either.
- **Doc weight is a per-run tax.** Every token in a skill, agent, or `agent_docs/` file is read on every run in every project that installs the kit. Budgets are in tokens, not words, because a table row of backticked paths costs ~4 tokens per word where prose costs ~1.3 — the count is a documented estimate (`release_audit.estimate_tokens`), deliberately a drift detector rather than a billing meter. Budgets live in `TOKEN_ECONOMY.md` §5 and are enforced by `release_audit.py` C7, which parses that table rather than hard-coding it — edit the doc, never the script. Needing more room means cutting old substance or moving it to a doc that isn't read every run, not raising the number.
- **Versioning**: bump `version` in `plugin.json` on a meaningful change (breaking → major; currently 4.x). Bump with a targeted line edit — a JSON load/dump round-trip reformats the manifest. After the bump's PR merges, tag `main` as `v<version>` and publish a GitHub release; notes end with the consumer update commands (`/plugin marketplace update redgreen`, `/plugin update redgreen@redgreen`). Pre-split history carries `v3.x` tags migrated from `dev-workflow-v3.x`.
- **Git**: feature branch → PR into `main` (never commit to `main`); [Conventional Commits](https://www.conventionalcommits.org), subject ≤ 60 chars; end commit messages with the `Co-Authored-By` trailer.
- When editing a pack doc, update README.md and this layout if the structure changed; run the verification checks above before committing.
