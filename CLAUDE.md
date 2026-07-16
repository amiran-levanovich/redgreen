# CLAUDE.md — maintaining the `redgreen` repo

This file is **memory for working *on* this repo**, not guidance for a project that uses the kit. Read it before editing.

## What this repo is
`redgreen` (after TDD's red-green-refactor) is a **self-hosting Claude Code plugin repo**: `.claude-plugin/marketplace.json` is a single-entry marketplace whose one plugin (`source: "./"`) is this repo itself. Formerly `dev-workflow` in the retired `claude_setup` multi-plugin marketplace.

Sibling plugins, same method (discovery → plan → **criteria-first** → produce → review-loop until clean), separate repos:
- [`atelier`](https://github.com/amiran-levanovich/atelier) — non-code deliverables (design, content, research)
- [`dossier`](https://github.com/amiran-levanovich/dossier) — job search (knowledge base + tailored applications)

## This is a docs/plugin repo, NOT an app
Markdown, shell, and JSON — no `Gemfile`, no `pyproject.toml`. Consequences when working here:
- The **pre-commit hook is inert** in this repo (it keys off a language marker file that doesn't exist here). Do **not** apply the Ruby/Python TDD gate, RuboCop, RSpec, or `bundle`/`rails` commands to maintaining this repo — those govern *projects that install the kit*, not the kit itself. (The context guard *does* run in maintainer sessions — the shipped `.claude/settings.json` resolves at repo root.)
- There is no test suite. Verification = JSON validates (`python3 -c 'import json…'`), shell passes `bash -n`, markdown links resolve, and a stale-reference sweep is clean.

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
agent_docs/
├── core/                    # coding_workflow.md (spine) · feature_closeout.md (post-merge) · orchestration.md (advised tools) · quickref.md (11-rule floor)
├── ruby/                    # building_the_project · code_conventions · database_schema · running_tests · toolchain
└── python/                  # same five files
README.md                    # detailed guide    CLAUDE.md  # this file
```
Skills detect language by marker file (`Gemfile` / `pyproject.toml`…) and route to the matching pack; enforcement = the pre-commit hook + the fixer agents.

## Maintenance conventions
- **Skills are thin pointers**, not content: a skill's `SKILL.md` detects context and routes to the authoritative `agent_docs/` file. Put substance in the docs, not the skill. Path resolution: project-root copy first, else `../../../agent_docs/…` relative to the skill dir.
- **Method changes may want siblings.** The three plugins share a design (a `core/` kernel, `orchestration.md` with an availability check, a `quickref.md` floor, thin skill routers). A structural change here usually wants a parallel PR in `atelier` and `dossier` — note it in the PR description if you don't do it immediately. The siblings deliberately have **no hook and no fixer agents** — don't export those to them.
- **Versioning**: bump `version` in `plugin.json` on a meaningful change (breaking → major; currently 4.x). Bump with a targeted line edit — a JSON load/dump round-trip reformats the manifest. After the bump's PR merges, tag `main` as `v<version>` and publish a GitHub release; notes end with the consumer update commands (`/plugin marketplace update redgreen`, `/plugin update redgreen@redgreen`). Pre-split history carries `v3.x` tags migrated from `dev-workflow-v3.x`.
- **Git**: feature branch → PR into `main` (never commit to `main`); [Conventional Commits](https://www.conventionalcommits.org), subject ≤ 60 chars; end commit messages with the `Co-Authored-By` trailer.
- When editing a pack doc, update README.md and this layout if the structure changed; run the verification checks above before committing.
