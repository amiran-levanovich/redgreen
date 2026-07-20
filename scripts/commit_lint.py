#!/usr/bin/env python3
"""commit_lint.py — validate a commit subject against redgreen's rules.

The Conventional Commit rules in coding_workflow.md Phase 1 are pure mechanism:
type from a fixed set, `<type>(<scope>)!: <description>` shape, subject <= 60
chars, description lowercase with no trailing period. The workflow currently has
the model self-check this on every commit; this helper makes it a deterministic,
$0 check — usable ad hoc or as a `commit-msg` gate beside the pre-commit hook.

Imperative mood is not machine-checkable, so it stays a human/LLM concern; the
"lowercase first word" rule is the deterministic proxy this enforces.

Usage:
  commit_lint.py <path>            validate the first line of a commit-msg file
  commit_lint.py --message "..."    validate a subject string directly

Exit codes: 0 valid · 1 invalid · 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

TYPES = ("feat", "fix", "test", "refactor", "chore", "docs", "perf")
MAX_SUBJECT = 60

_SUBJECT = re.compile(
    r"^(?P<type>[a-z]+)"
    r"(?:\((?P<scope>[a-z0-9\-]+)\))?"
    r"(?P<breaking>!)?"
    r": (?P<description>.+)$"
)


def parse_subject(subject: str):
    """Split a subject into components, or None if it isn't the basic shape."""
    m = _SUBJECT.match(subject)
    if not m:
        return None
    return {
        "type": m.group("type"),
        "scope": m.group("scope"),
        "breaking": m.group("breaking") == "!",
        "description": m.group("description"),
    }


def lint(subject: str) -> list[str]:
    errors = []
    if len(subject) > MAX_SUBJECT:
        errors.append(f"subject is {len(subject)} chars; keep it <= {MAX_SUBJECT}")

    parsed = parse_subject(subject)
    if parsed is None:
        errors.append("not a Conventional Commit subject: `<type>(<scope>): <description>`")
        return errors

    if parsed["type"] not in TYPES:
        errors.append(f"unknown type {parsed['type']!r}; use one of {', '.join(TYPES)}")

    desc = parsed["description"]
    if not desc.strip():
        errors.append("description is empty")
    else:
        if desc[0].isupper():
            errors.append("description should be lowercase (imperative mood)")
        if desc.endswith("."):
            errors.append("description should not end with a period")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("path", nargs="?", help="path to a commit-message file")
    src.add_argument("--message", help="a subject string to validate directly")
    args = ap.parse_args(argv)

    if args.message is not None:
        subject = args.message.splitlines()[0] if args.message else ""
    else:
        p = Path(args.path)
        if not p.is_file():
            print(f"commit_lint: not found: {p}", file=sys.stderr)
            return 2
        lines = p.read_text(encoding="utf-8").splitlines()
        subject = lines[0] if lines else ""

    errors = lint(subject)
    if errors:
        print(f"commit_lint: invalid subject: {subject!r}", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
