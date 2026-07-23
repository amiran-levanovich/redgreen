#!/usr/bin/env python3
"""release_audit.py — enforce redgreen's release checks as a tested gate.

Three checks that fit a coding kit, all from real past-incident classes:
  C1  no `.claude/agents/*.md` sets `model: inherit` — a model-tier leak runs
      work on whatever the session's model is (possibly frontier) every round.
  C4  every agent/core doc with review-loop language (`re-review`, `fix round`,
      `relaunch`, `respawn`) names continuation (`SendMessage`/"continue")
      somewhere — the "continue, don't respawn" rule the token-economy work set.
  C7  each budgeted doc is at or under its word budget. The budgets are parsed
      FROM the §5 table in TOKEN_ECONOMY.md, so the doc stays the single source
      of truth and the script can never drift from it.

C4 is a file-level presence check (line-level proximity is too false-positive
prone). An overview that defers detail to another doc opts out with a
file-level `audit-ok: <CHECK>` marker (greppable).

C7 resolves overlapping rows by specificity — fewer wildcards first, then the
longer pattern — so a table can budget a group and still carve out the one file
that legitimately differs (`workflow-init` runs once per project, not per run).

Not ported from dossier: C3 (web-search budget — redgreen has no bounded-research
loop) and C2 (per-item read loops — the trigger words are too common in a doc set
this size to flag without drowning the report; it stays a §4 judgment call).

Usage:
  release_audit.py            human report, exit 1 on any violation
  release_audit.py --json     findings as JSON on stdout
  release_audit.py --root DIR audit a repo at DIR (default: cwd)

Exit codes: 0 clean · 1 violations present · 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

AGENTS_GLOB = ".claude/agents/*.md"
CORE_GLOB = "agent_docs/core/*.md"
TOKEN_ECONOMY = "TOKEN_ECONOMY.md"

_MODEL_INHERIT = re.compile(r"^\s*model:\s*inherit\s*$", re.MULTILINE)
_LOOP_TRIGGER = re.compile(r"re-review|re-verify|fix round|relaunch|respawn", re.IGNORECASE)
_CONTINUATION = re.compile(r"SendMessage|continu", re.IGNORECASE)

_BACKTICKED = re.compile(r"`([^`]+)`")
_SECTION5 = re.compile(r"^##\s*5\b")
_NEXT_SECTION = re.compile(r"^##\s")


@dataclass(frozen=True)
class Violation:
    check: str
    path: str
    message: str


def _audit_ok(text: str, check: str) -> bool:
    return re.search(rf"audit-ok:[^\n]*\b{check}\b", text) is not None


def word_count(text: str) -> int:
    """Whitespace-token count, matching `wc -w`."""
    return len(text.split())


def parse_budgets(token_economy_text: str) -> list[tuple[str, int]]:
    """Parse the §5 doc-weight table into (glob, budget) pairs.

    Only rows inside the "## 5 …" section whose first cell contains a backticked
    path are budgets — that discriminator excludes the §3 tool-call table, whose
    first cells are prose like "diff-reviewer, first pass".
    """
    budgets: list[tuple[str, int]] = []
    in_section = False
    for line in token_economy_text.splitlines():
        if _SECTION5.match(line):
            in_section = True
            continue
        if in_section and _NEXT_SECTION.match(line):
            break
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        m = _BACKTICKED.search(cells[0])
        if not m:
            continue  # header, separator, or a non-path row
        digits = re.sub(r"[^\d]", "", cells[-1])
        if not digits:
            continue
        budgets.append((m.group(1), int(digits)))
    return budgets


def _specificity(glob: str) -> tuple[int, int]:
    """Sort key: fewer wildcards wins, then the longer pattern wins."""
    return (glob.count("*"), -len(glob))


def check_doc_weights(budgets: list[tuple[str, int]], root: Path) -> list[Violation]:
    """C7: each budgeted doc is at or under budget, most specific row winning.

    A file matched by several rows is judged only against the most specific one,
    so the table can budget a group and still carve out a file that legitimately
    differs, without the group row also firing on it.
    """
    root = Path(root)
    applicable: dict[Path, tuple[str, int]] = {}
    for glob, budget in budgets:
        for path in root.glob(glob):
            if not path.is_file():
                continue
            current = applicable.get(path)
            if current is None or _specificity(glob) < _specificity(current[0]):
                applicable[path] = (glob, budget)

    violations = []
    for path in sorted(applicable):
        glob, budget = applicable[path]
        count = word_count(path.read_text(encoding="utf-8"))
        if count > budget:
            rel = path.relative_to(root).as_posix()
            violations.append(Violation(
                "C7", rel,
                f"{count} words > budget {budget} from `{glob}` (over by {count - budget})",
            ))
    return violations


def check_model_inherit(root: Path) -> list[Violation]:
    violations = []
    for path in sorted(Path(root).glob(AGENTS_GLOB)):
        if _MODEL_INHERIT.search(path.read_text(encoding="utf-8")):
            rel = path.relative_to(root).as_posix()
            violations.append(Violation("C1", rel, "agent runs on `model: inherit` (pin the cheapest model that survives review, or add an `audit-ok: C1` marker with the reason)"))
    return violations


def check_loop_continuation(root: Path) -> list[Violation]:
    root = Path(root)
    violations = []
    seen = set()
    for glob in (AGENTS_GLOB, CORE_GLOB):
        for path in sorted(root.glob(glob)):
            if path in seen:
                continue
            seen.add(path)
            text = path.read_text(encoding="utf-8")
            if not _LOOP_TRIGGER.search(text) or _audit_ok(text, "C4"):
                continue
            if not _CONTINUATION.search(text):
                rel = path.relative_to(root).as_posix()
                violations.append(Violation("C4", rel, "has review-loop language but never names continuation (SendMessage/continue) — or add an `audit-ok: C4` marker if it defers"))
    return violations


def run_audit(root: Path) -> list[Violation]:
    root = Path(root)
    te = root / TOKEN_ECONOMY
    budgets = parse_budgets(te.read_text(encoding="utf-8")) if te.is_file() else []
    return (
        check_model_inherit(root)
        + check_loop_continuation(root)
        + check_doc_weights(budgets, root)
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="repo root to audit (default: cwd)")
    ap.add_argument("--json", action="store_true", help="emit findings as JSON on stdout")
    args = ap.parse_args(argv)

    try:
        violations = run_audit(Path(args.root))
    except OSError as e:
        print(f"release_audit: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps([v.__dict__ for v in violations], indent=1))

    if not violations:
        print("release_audit: pass (no violations)", file=sys.stderr)
        return 0

    for v in violations:
        print(f"{v.path}: {v.check}: {v.message}", file=sys.stderr)
    print(f"release_audit: {len(violations)} violation(s)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
