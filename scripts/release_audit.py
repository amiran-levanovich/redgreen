#!/usr/bin/env python3
"""release_audit.py — enforce redgreen's release checks as a tested gate.

Two checks that fit a coding kit, both from real past-incident classes:
  C1  no `.claude/agents/*.md` sets `model: inherit` — a model-tier leak runs
      work on whatever the session's model is (possibly frontier) every round.
  C4  every agent/core doc with review-loop language (`re-review`, `fix round`,
      `relaunch`, `respawn`) names continuation (`SendMessage`/"continue")
      somewhere — the "continue, don't respawn" rule the token-economy work set.

C4 is a file-level presence check (line-level proximity is too false-positive
prone). An overview that defers detail to another doc opts out with a
file-level `audit-ok: <CHECK>` marker (greppable).

Not ported from dossier: C3 (web-search budget — redgreen has no bounded-research
loop) and C7 (doc-weight budgets — redgreen has no TOKEN_ECONOMY.md yet).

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

_MODEL_INHERIT = re.compile(r"^\s*model:\s*inherit\s*$", re.MULTILINE)
_LOOP_TRIGGER = re.compile(r"re-review|re-verify|fix round|relaunch|respawn", re.IGNORECASE)
_CONTINUATION = re.compile(r"SendMessage|continu", re.IGNORECASE)


@dataclass(frozen=True)
class Violation:
    check: str
    path: str
    message: str


def _audit_ok(text: str, check: str) -> bool:
    return re.search(rf"audit-ok:[^\n]*\b{check}\b", text) is not None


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
    return check_model_inherit(root) + check_loop_continuation(root)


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
