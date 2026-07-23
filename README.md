# redgreen

> Sibling plugins, same method, separate repos: [**atelier**](https://github.com/amiran-levanovich/atelier) (non-code deliverables) · [**dossier**](https://github.com/amiran-levanovich/dossier) (job search). Formerly `dev-workflow` in the `claude_setup` marketplace.

A Claude Code configuration kit for **Ruby on Rails and Python** projects — installable as a **plugin** (`redgreen`, after TDD's red-green-refactor) or usable as a **drop-in copy**.

Enforces one opinionated development workflow across both languages: structured greenfield setup, a TDD lifecycle, database safety standards, and automated code style. A **language-agnostic spine** (`agent_docs/core/`) drives the process; **per-language packs** (`agent_docs/ruby/`, `agent_docs/python/`) supply the concrete tools. Two layers of enforcement: a shared knowledge base surfaced through auto-triggering skills, and a deterministic pre-commit hook that dispatches on the project's marker file and blocks commits to `main` or with linter/security failures — independent of whether the agent remembers the rules.

| Language   | Frameworks      | Linter / format           | Security | Tests  | N+1 / perf             |
| :--------- | :-------------- | :------------------------ | :------- | :----- | :--------------------- |
| **Ruby**   | Rails           | RuboCop (+ rubocop-rails) | Brakeman | RSpec  | Bullet                 |
| **Python** | Django, FastAPI | Ruff (lint + format)      | Bandit   | pytest | query-count assertions |

---

## What's inside

All paths below are relative to the repo root, which is also the plugin root (the repo self-hosts a single-entry marketplace at `.claude-plugin/marketplace.json`).

```
.claude-plugin/
├── marketplace.json              # Single-entry marketplace, source "./"
└── plugin.json                   # Plugin manifest (name: redgreen)

hooks/
└── hooks.json                    # Plugin-mode registration of the pre-commit hook

.claude/
├── agents/
│   ├── rubocop-fixer.md          # Sub-agent: fixes RuboCop offenses rubocop -A can't auto-correct
│   ├── ruff-fixer.md             # Sub-agent: fixes Ruff offenses ruff --fix can't auto-correct
│   └── diff-reviewer.md          # Sub-agent: fresh-context Phase 4 review — one dimension, or `all` for small diffs
├── commands/
│   └── transfer-context.md       # Slash command: compress session into a handoff file for a new chat
├── hooks/
│   ├── pre-commit-gate.sh        # Deterministic gate: dispatches on marker file (Ruby vs Python)
│   └── context-guard.sh          # Warns near auto-compact, prompts transfer-context, re-anchors after compaction
├── skills/                       # Thin auto-triggering pointers into agent_docs/ (language-detecting)
│   ├── greenfield-setup/
│   ├── tdd-workflow/
│   ├── schema-migrations/
│   ├── testing/
│   └── workflow-init/            # Onboarding: detect repo state, scan or scaffold, audit tooling
└── settings.json                 # Registers the PreToolUse commit hook

agent_docs/                       # Knowledge base — single source of truth, read before acting
├── core/
│   ├── coding_workflow.md        # Language-agnostic TDD lifecycle, Git hygiene, conventional commits
│   ├── feature_closeout.md       # Post-merge close-out: promote decisions, capture lessons, delete feature doc
│   ├── orchestration.md          # Advised-tools registry + availability check (run by workflow-init)
│   └── quickref.md               # 11-rule floor + "when lost" protocol — cheap re-anchor for tight context
├── ruby/
│   ├── building_the_project.md   # Rails greenfield playbook (Phases G0–G4)
│   ├── code_conventions.md       # Ruby/Rails conventions a linter can't check
│   ├── database_schema.md        # ActiveRecord migration safety, indexing (PostgreSQL)
│   ├── running_tests.md          # RSpec hierarchy, FactoryBot, mocking
│   └── toolchain.md              # RuboCop/Brakeman/Bullet/RSpec bindings + gate commands
└── python/
    ├── building_the_project.md   # Python greenfield (Django/FastAPI choice, Phases G0–G4)
    ├── code_conventions.md       # Python conventions beyond Ruff
    ├── database_schema.md        # Django ORM / SQLAlchemy+Alembic migration safety (PostgreSQL)
    ├── running_tests.md          # pytest hierarchy, factory_boy, respx/responses mocking
    └── toolchain.md              # Ruff/Bandit/pytest bindings + gate commands

scripts/                          # Deterministic helper layer (stdlib Python, tested)
├── review_scope.py              # Phase-4 review scale: diff size → combined vs fan-out
├── commit_lint.py               # Conventional Commit subject validator
├── feature_state.py             # Feature-doc loop state; --sweep finds docs left behind
├── actual_state.py              # Checked git/CI state in one call, for "act on checked state"
├── release_audit.py             # Release gate: C1 (no model: inherit) + C4 (loop continuation) + C7 (doc-weight budgets)
└── tests/                       # stdlib unittest, incl. subprocess tests of both hooks

.github/workflows/ci.yml          # CI: helper tests + bash -n + JSON validation, every PR

README.md                         # This file
TOKEN_ECONOMY.md                  # Cost-maintenance doc; its §5 table is the doc-weight budget source of truth
```

---

## How it works

**Language detection.** Every skill and the hook key off the project's marker file: `Gemfile` → Ruby/Rails, `pyproject.toml` / `setup.py` / `setup.cfg` → Python. The spine resolves `<lang>` and routes the concrete commands to that pack's `toolchain.md`.

**`agent_docs/core/coding_workflow.md`** is the language-agnostic spine: branching strategy, Conventional Commits, the feature-doc lifecycle, the TDD cycle (write failing test → commit → implement → pass), and the feature-completion review loop. It names tools only by role — "the linter," "the security scanner" — and defers the concrete commands to `<lang>/toolchain.md`. The post-merge steps (promote durable decisions, capture lessons, delete the feature doc) live in **`core/feature_closeout.md`**, read only when a feature's PR has merged.

**`agent_docs/<lang>/`** packs supply the specifics: conventions a linter can't check, the testing strategy, migration safety, the greenfield playbook, and the role→tool bindings.

**`.claude/skills/`** holds thin skills that auto-surface when the task matches and route to the right doc:

| Skill               | Routes to                                                    |
| :------------------ | :----------------------------------------------------------- |
| `tdd-workflow`      | `core/coding_workflow.md` (+ detected `<lang>/toolchain.md`) |
| `greenfield-setup`  | `<lang>/building_the_project.md`                             |
| `schema-migrations` | `<lang>/database_schema.md`                                  |
| `testing`           | `<lang>/running_tests.md`                                    |
| `workflow-init`     | onboarding + tooling audit (see below)                       |

**`.claude/hooks/pre-commit-gate.sh`** is the deterministic enforcement layer. Every `git commit` is intercepted; it dispatches on the marker file and blocks the commit unless the branch is not `main`/`master` and the language's linter (+ formatter, + security scanner when installed) is clean **on the files the commit touches** (staged + unstaged vs `HEAD`). Scoping to changed files keeps the gate usable in existing codebases with pre-existing offenses — legacy debt elsewhere never blocks a commit; full-repo sweeps belong to CI and the Phase 4 review. It deliberately skips the test suite — the TDD cycle commits intentionally failing tests — so the green-suite check stays with the agent.

**`rubocop-fixer` / `ruff-fixer`** are scoped sub-agents invoked after the auto-corrector when residual offenses remain. They fix what the auto-corrector can't, never disable a rule, and flag anything they can't resolve as `UNRESOLVABLE` for human review.

**`diff-reviewer`** carries the Phase 4 review loop when no dedicated review skill (`/code-review`, `/security-review`, `/simplify`) is installed. The dispatch scales with the diff: a small diff (under ~200 changed lines) gets a **single combined invocation** (dimension `all`); a large diff gets one invocation per dimension (style / security / dry-design / performance). Either way the agent reads the full feature diff in its own fresh context — unbiased by the session that wrote the code, and immune to its accumulated length — and returns severity-ordered findings or `CLEAN`. It never edits; the main session applies fixes and logs each round in the feature doc's Review log. Re-review rounds are scoped too: a full re-pass only after a MAJOR finding or a cross-cutting fix; a round of localized MINOR fixes is closed by one combined confirmation pass.

**`/transfer-context`** hands off to a new session when the current one is degraded or hitting context limits — it writes a structured handoff file (git state, decisions, traps, a pointer to the in-flight feature doc) and gives you one line to paste into the new chat.

**`context-guard.sh`** automates the approach to auto-compact, which degrades quality sharply. Three events, one script: on every user prompt it measures real context usage from the transcript and, past `CONTEXT_GUARD_PCT` (default 85 % of `CONTEXT_GUARD_WINDOW`, default 200k — set 1000000 on a 1M-context model), injects an instruction to run `transfer-context` now; just before an auto-compact it warns the user; right after a compaction it re-anchors the agent — re-read the workflow spine and the in-flight doc's Review log before continuing. A hook cannot run a skill itself, so the guard works by injecting the instruction one turn early — the practical equivalent.

**`scripts/` — the deterministic helper layer.** The hooks *enforce*; these helpers *advise*. Small, dependency-free Python for the workflow's mechanical, no-judgment coordination steps, so token spend goes to judgment rather than bookkeeping: `review_scope.py` computes the Phase-4 review scale (parses `git diff --stat`, excludes `docs/`/lockfiles, picks combined vs per-dimension fan-out at ~200 lines) so the dispatch is a fact, not a guess; `commit_lint.py` validates a Conventional Commit subject; `release_audit.py` is the release gate (no agent on `model: inherit`; review-loop docs name continuation; every per-run doc inside its `TOKEN_ECONOMY.md` §5 token budget). They make **no** review or design judgment — that stays with the agents. The kit itself ships with a stdlib `unittest` suite — including subprocess characterization tests that lock the two hooks' behavior — run by CI on every PR.

`coding_workflow.md` invokes them at the point of use: `review_scope.py` when sizing the Phase-4 review, `commit_lint.py` when writing a commit subject, `feature_state.py` when resuming a feature, `actual_state.py` when a claimed git or CI state has to be checked before anything builds on it. `feature_closeout.md` uses `feature_state.py --sweep` to catch feature docs left behind by a skipped close-out. It writes them as `<scripts>/…`, resolved beside the `agent_docs/` it was read from, so the same instruction works whether the kit was installed as a plugin or copied in.

### Onboarding: `workflow-init`

Run `workflow-init` right after installing the plugin in a project. It is **state-driven**, not a questionnaire:

- **Existing repo** (marker present) → it scans the stack and pre-fills a project-identity draft from your models/routes/schema, asks you to **confirm or correct** it, then writes a `## Project Identity` section into the project `CLAUDE.md`. No "may I scan?" prompt — scanning is read-only and always wanted.
- **Empty repo** → it routes into greenfield setup: pick the language (Ruby/Rails or Python), then the framework (Python: Django or FastAPI), and hands off to the matching `building_the_project.md`.

Either way it then audits the language's mandatory tooling, hook prerequisites, CLAUDE.md guidance, and which review/orchestration skills are available — and offers to close each gap. It can also tailor the conventions playbook to the project through a short interview, writing a project-root override that extends (never replaces) the pack defaults.

### Per-feature living docs

Each feature in progress gets a context doc at `docs/features/<feature>.md` in the target project — the task checklist, decisions made (and why), failed approaches, and open questions. Any future session resumes from this doc instead of re-deriving context. The folder is bounded by design: when the feature's PR merges, durable decisions are promoted to the project's `CLAUDE.md` and the doc is deleted — git history preserves it.

At close-out a third kind of knowledge is kept: **project lessons** — generalizable experience that is neither a `CLAUDE.md` rule nor feature state ("service objects here grow past 200 lines within three features; split early"). Confirmed entries accumulate one bullet each in `docs/lessons.md`, the planning gate reads them back before each new feature, and entries that keep recurring get promoted into `CLAUDE.md` and removed — so the file stays a curated shortlist, never a log. The full protocol is in `core/feature_closeout.md`.

---

## How to use

### Option A — install as a plugin (recommended)

The repo is a self-hosting Claude Code plugin marketplace. In any Claude Code session:

```
/plugin marketplace add amiran-levanovich/redgreen
/plugin install redgreen@redgreen
```

Everything ships with the plugin: the skills, the `transfer-context` command, the fixer agents, the `diff-reviewer` agent, and the pre-commit hook (registered via `hooks/hooks.json` with `${CLAUDE_PLUGIN_ROOT}`). The skills read `agent_docs/` from inside the plugin, so target projects need no extra files.

After installing, run `workflow-init` in your project — it detects whether the repo is existing or greenfield and takes it from there.

### Option B — drop-in copy

Copy the kit's working files into the root of your project:

```bash
git clone https://github.com/amiran-levanovich/redgreen.git
cp -r redgreen/.claude your-project/
cp -r redgreen/agent_docs your-project/
cp -r redgreen/scripts your-project/
```

> `scripts/` is the helper layer. Skip it and the workflow still runs — every step that calls a helper carries a by-hand equivalent — but you pay tokens for bookkeeping a script would have done.

> The kit ships no `CLAUDE.md` template (the repo-root `CLAUDE.md` is **maintainer memory for `redgreen` itself**). To give your project the right `CLAUDE.md`, run `workflow-init` (below): it generates a stack-specific standard-commands + generator-policy section inline for your detected language.

Then open the project in Claude Code. On session start it picks up the `agent_docs/` knowledge base, registers the skills (they auto-trigger on matching tasks), and registers the pre-commit hook from `.claude/settings.json`. Run `workflow-init` once to audit tooling and generate your project `CLAUDE.md` guidance.

> **Don't combine Option A and Option B.** If the plugin is installed *and* the project carries a drop-in copy, the hook is registered twice (`hooks/hooks.json` + `.claude/settings.json`) and every `git commit` runs the full linter/security pass twice. Pick one mode per project; for a drop-in project with the plugin also installed, delete the `hooks` block from the project's `.claude/settings.json`.

> **Hook requirement:** the commit gate parses hook input with `jq`, falling back to `python3` — at least one must be on `PATH`. The gate only activates in projects with a recognized marker file (`Gemfile` or `pyproject.toml`/`setup.py`/`setup.cfg`), so it is inert in non-code repos. A repo with zero commits is exempt (greenfield bootstrap), and exporting `SKIP_COMMIT_GATE=1` in the environment Claude Code was launched from disables the gate entirely.

### Customizing per project

The skills look for `agent_docs/` in the **project root first** and only fall back to the plugin's bundled copy. To tailor any playbook to a specific project, copy that one file into the project's `agent_docs/<lang>/` (or `core/`) and edit it there. The project copy wins; the other playbooks keep coming from the plugin.

---

## Workflow summary

1. **New project** → `<lang>/building_the_project.md` (Phases G0–G4, sign-off gate before any feature code; Python picks Django/FastAPI in Phase G1)
2. **Daily feature work** → `core/coding_workflow.md` TDD cycle: write failing test → commit → write code → pass
3. **Pre-commit gate** → hook-enforced per language on the commit's changed files: feature branch + clean linter/format + clean security scan; agent-enforced: N+1 audit + green suite
4. **Commits** → Conventional Commits format (`feat`, `fix`, `test`, `refactor`, …), subject ≤ 60 chars
5. **Feature-completion review** → before the PR: a review → report → fix → re-review **loop** over the full feature diff (style, security, DRY/design, N+1s) that repeats until a logged clean pass — effort scaled to the diff (combined reviewer for small diffs, per-dimension fan-out for large ones; re-rounds scoped to what the fixes could have broken)
6. **Merge** → pull request into `main` only — direct commits to `main` are blocked by the hook

---

## Recommended tools

The kit is self-sufficient, but a handful of external tools materially raise output quality. The single registry — what each adds, why it's advised, install pointers, and the fallback without it — is **[`agent_docs/core/orchestration.md`](./agent_docs/core/orchestration.md)** (the dev sibling of atelier's registry). `workflow-init` runs its availability check and reports what's present vs worth installing. Highlights:

- **[Plannotator](https://github.com/backnotprop/plannotator)** — per-section annotation review of the greenfield Phase G0–G2 artifacts (requirements, UX map, roadmap). Falls back to inline markdown review.
- **[Context7 MCP](https://github.com/upstash/context7)** — version-accurate library/framework docs on demand (gem/package APIs, migration syntax), instead of stale training-data guesses. Install: `npx ctx7 setup --claude`.
- **`/code-review`, `/security-review`, `/simplify`** — the preferred drivers for the Phase 4 review dimensions; the bundled `diff-reviewer` agent covers each when absent.

All recommended, none required — nothing blocks on their absence.

---

## Core mandatory tooling

### Ruby / Rails

| Gem                      | Purpose                        | Enforced by                                                 |
| :----------------------- | :----------------------------- | :---------------------------------------------------------- |
| `bullet ~> 8`            | N+1 query detection            | Agent — suite run with bullet before implementation commits |
| `brakeman ~> 7`          | Static security analysis       | Hook — blocks `git commit` on warnings                      |
| `rubocop ~> 1`           | Code style enforcement         | Hook — blocks `git commit` on offenses                      |
| `rubocop-rails ~> 2`     | Rails-specific cops            | Hook — part of the RuboCop check                            |
| `strong_migrations ~> 2` | Zero-downtime migration safety | Gem itself — raises on unsafe migrations at runtime         |

### Python

| Package                   | Purpose                                     | Enforced by                                                |
| :------------------------ | :------------------------------------------ | :--------------------------------------------------------- |
| `ruff`                    | Lint + format (replaces black/flake8/isort) | Hook — blocks `git commit` on offenses or unformatted code |
| `bandit`                  | Static security analysis                    | Hook — blocks `git commit` on issues                       |
| `pytest` (+ `pytest-cov`) | Test runner + coverage                      | Agent — green suite before implementation commits          |
| `factory_boy` + `faker`   | Test data factories                         | Agent                                                      |
| `respx` / `responses`     | HTTP mocking (total mocking mandate)        | Agent                                                      |

`mypy` is supported as an **opt-in**, not part of the commit gate — `workflow-init` offers to wire it up. There is no ambient N+1 raiser like Bullet in Python; N+1 protection is assertion-based in the tests (see `python/running_tests.md`).
