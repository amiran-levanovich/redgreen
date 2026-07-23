# Token Economy — identifying, fixing, and preventing runtime cost issues

Maintenance doc for the `redgreen` repo. The kit's recurring failure mode is not wrong output — it is **correct output that costs too much**: a review loop that re-reads whole files every round, a fixer that sweeps a repo when it was handed three offenses. This doc is the plan for finding those issues, fixing them, and not reintroducing them.

**Why this matters here specifically:** redgreen's docs are loaded on *every* run in *every* project that installs it. A sentence added to `coding_workflow.md` is a tax paid by every user on every feature, forever. That asymmetry — write once, pay per-run — is what makes doc weight worth a budget rather than a preference.

The cost that binds is context, not money. A single Ruby feature loads the router, `coding_workflow.md`, three pack docs and `diff-reviewer` — **~10,500 tokens by the §5 estimator** — before the model has seen a line of your code. That is room and attention it no longer has for the work itself.

---

## 1. The failure taxonomy

Class numbers are shared with the sibling `dossier` repo on purpose, so the two vocabularies interoperate. Not every class applies here. Both repos budget C7 in estimated tokens and share the same `estimate_tokens` implementation, so the class means the same thing in each — but the numbers are repo-specific and are not interchangeable.

| # | Class | Mechanism | Smell |
|---|-------|-----------|-------|
| C1 | **Model-tier leak** | An agent runs on `inherit`, so mechanical work lands on whatever the session's model is | `model: inherit` in agent frontmatter; cost scales with the *session's* tier, not the task |
| C2 | **Per-item read loops** | A discipline like "check every X" implemented as one read per item, or a tool sweeping a whole repo when it was handed a scoped list | The same path in many tool calls; runtime scales with list length, not file count |
| C3 | **Web content bloat** | — | **Not applicable.** redgreen has no bounded-research step. Reconsider if one is ever added. |
| C4 | **Respawn instead of continue** | Review rounds launch a fresh agent that re-reads everything cold instead of continuing one that already holds it | Each review round costs about as much as the first |
| C5 | **Over-broad context passing** | Whole files or directories passed where an enclosing scope or a named list would do | Agent inputs longer than the task needs; "just in case" files |
| C6 | **Loop multipliers** | The Phase-4 review→fix→re-review loop multiplies every other class: a C5 reviewer over 3 rounds is 3× the damage | More than 2 review rounds as the norm rather than the exception |
| C7 | **Doc weight creep** | Skill, agent, and pack docs are read on every run — every added token is a per-run tax on every install | Token counts drifting up release over release |

## 2. Measurement — how to identify issues

Token counts per sub-agent aren't directly exposed, so use proxies.

1. **Tool-call count per agent.** The primary proxy. Past ~20 calls for any redgreen agent, something is wrong — usually C2 or C5.
2. **Review rounds per feature.** Target 1–2. Three or more means either the TDD loop is under-enforcing or the reviewer is flagging noise.
3. **Repeat reads of one path.** A path appearing in several calls within one agent is C2 until proven otherwise.
4. **Doc weight sweep** (repo-side, at release): `python3 scripts/release_audit.py`, which enforces §5 below.

**When a user reports a slow or expensive run:** get the numbers first, map to a class, and only then edit docs. The v4.1.0 pass was a general audit rather than a response to one report, but the classes it fixed are the ones these proxies surface.

## 3. Budgets

| Metric | Target | Hard ceiling |
|---|---|---|
| `diff-reviewer`, first pass | ≤ 15 tool calls | 20 |
| Review continuation round | ≤ 5 tool calls | 8 |
| Review rounds per feature | 1–2 | 3 |
| Fixer agent invocation | scoped to named offenses | never repo-wide |

A ceiling nobody has hit in months is stale; a ceiling hit every run is a design defect being tolerated.

## 4. Design rules

Apply to **every** PR touching an agent, skill, or `agent_docs/` file. Each rule kills one class at the design stage.

- [ ] **Explicit model per agent** — frontmatter pins the cheapest model that does the job; `model: inherit` is banned. (C1)
- [ ] **Batch reads, never per-item lookups** — any "check every X" instruction says: read each input once, then judge in-context. Scoped tools get their scope passed in, never a repo-wide sweep. (C2)
- [ ] **Continue, don't respawn** — every loop instruction names SendMessage continuation as the default and a fresh launch as the exception. (C4)
- [ ] **Enclosing scope, not whole files** — readers take the class, method, or hunk they need plus its callers, not the file that contains it. (C5)
- [ ] **Writers pre-empt the loop** — the TDD phases encode what the reviewer would flag, so round 1 is usually clean. (C6)
- [ ] **Token budget respected** — the edit keeps the doc inside its §5 budget; if new substance needs room, cut old substance or move it to a doc that isn't read every run. (C7)

## 5. Doc weight budgets

These files are read on every run, or on every run in a given language. Keep them at or under budget; `scripts/release_audit.py` enforces this table and parses it *from this file*, so the doc is the single source of truth and the script can never drift from it.

Where two rows match one file, the more specific row wins — fewer wildcards first, then the longer pattern, and an exact tie resolves to whichever row appears first below. A row whose budget cell is anything but a bare number fails the audit loudly rather than being skipped, and so does a missing copy of this file: C7's input is a parsed table, so every way the table can go wrong is a way the check would otherwise disappear at exit 0.

| File | Budget (tokens) |
|---|---|
| `.claude/skills/*/SKILL.md` (each — thin routers) | 640 |
| `.claude/skills/workflow-init/SKILL.md` (one-time setup, not per-run) | 2,380 |
| `.claude/agents/*.md` (each) | 1,520 |
| `agent_docs/core/coding_workflow.md` (the spine) | 4,670 |
| `agent_docs/core/*.md` (each — the rest) | 1,390 |
| `agent_docs/*/building_the_project.md` (each pack) | 3,170 |
| `agent_docs/ruby/*.md` (each — the rest) | 1,930 |
| `agent_docs/python/*.md` (each — the rest) | 2,540 |

Budgets are set from measured counts with modest headroom, so they bite on drift rather than on the next honest sentence. `workflow-init` gets its own row because it runs once per project rather than per feature, so the per-run argument that keeps the other routers thin does not apply to it.

**The unit is tokens, and the count is an estimate.** Tokens are what a run actually pays, and words price the wrong thing. Markdown-free English prose runs about 1.3 tokens per word; a table row of backticked paths runs nearer 4. Across the docs in this table the figure is **1.7 to 2.5**, since they mix both. A word budget therefore under-prices exactly the dense markup these files are full of — tables, paths, code fences — and over-prices plain explanation, which is backwards.

No tokenizer ships in the standard library and `scripts/` takes no dependencies, so `release_audit.estimate_tokens` approximates a BPE pre-tokenizer: letter runs, digit groups of up to three, each symbol on its own, runs over six letters split further, and whitespace runs priced (a lone space is free, since BPE folds it into the next token, but longer runs are not — leaving them free would let any doc be padded past its budget at zero cost).

It is a drift detector, not a billing meter. Deterministic, monotonic, and right about which text is expensive is the whole specification; exactness is neither achievable without a dependency nor needed.

**What the conversion did and did not preserve.** Each row's budget was re-derived from the *fullest* file under it, so that file's fill is unchanged — `coding_workflow.md` was at 99.9% of its word budget and is at 99.9% of its token budget. Every other file under a wildcard row necessarily moved, because one budget cannot track several files at once: repricing is the point, and a doc that was cheap in words but dense in markup got closer to its ceiling while a prose-heavy one got further away. The largest shifts were `python/toolchain.md` (+14 points) and `feature_closeout.md` (−13). No individual budget was raised as a convenience.

## 6. Release audit — before every version bump

1. `python3 scripts/release_audit.py` → exit 0. What it enforces:
   - **C1** no `model: inherit` in `.claude/agents/*.md`.
   - **C4** every agent/core doc with review-loop language names continuation as the default.
   - **C7** each budgeted doc is at or under its §5 token budget, with the budgets parsed from the table above.

   A doc opts out of a check with a file-level `<!-- audit-ok: C4 C7 — why -->` marker: for C4 that means the detail lives in another doc, for C7 that the doc is deliberately over budget. It only counts inside an HTML comment, so prose merely mentioning the marker silences nothing.
2. `python3 -m unittest discover -s scripts/tests` → the helper and hook suites pass.
3. `bash -n` on both hooks, and JSON validation on both manifests. CI runs all of the above on every PR.

C2, C5 and C6 stay judgment calls — no script can see whether an instruction *implies* a per-item loop. They are caught by the §4 checklist at review time.


## 7. Fixed-issue log (regression markers)

Recognize regressions by knowing what already burned us.

- **v4.1.0** — Phase-4 re-review rounds respawned `diff-reviewer` instead of continuing it, so every round re-read the diff and playbooks cold (C4) → SendMessage continuation became the default, with the post-fan-out confirmation pass the one deliberate fresh launch. In the same pass: `diff-reviewer` read whole large files rather than the enclosing class and callers (C5); `rubocop-fixer`/`ruff-fixer` swept repo-wide instead of the offenses named in the prompt (C2); `workflow-init`'s identity scan read every file of a large app rather than sampling central models and schema tables (C2).
- **v4.2.0** — `diff-reviewer` ran on `model: inherit` (C1), so diff review silently used whatever tier the session had → pinned to `opus`, deliberately, because diff review is the one place in this kit where the judgment is worth the tier. Found by `release_audit` C1 on its first run.
- **v4.3.0** — the helper layer shipped in v4.2.0 with no call site, so it cost maintenance and returned nothing until `coding_workflow.md` invoked it. Not a cost class as such, but the same producer/consumer gap worth naming: a helper nothing calls is pure overhead.

## 8. What deliberately stays on the model

The helper layer replaces steps that are mechanism. Two candidates were assessed and rejected, recorded here so they are not re-proposed:

- **Lint-residual counting.** Needs a per-language toolchain binding to know the command, and the pre-commit gate already blocks on dirty lint. The helper would reduce to "run the command you were handed and count lines", which costs the model almost nothing.
- **TDD red/green fact.** The exit code is already in front of the model the moment it runs the suite. Wrapping it adds a layer without removing a derivation, and the part that matters — whether a test failed *for the right reason* — is judgment either way.

The rule that decided both: a helper earns its place by removing a derivation the model would otherwise redo, not by relaying a fact it already has.
