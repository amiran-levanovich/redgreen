#!/usr/bin/env python3
"""review_scope.py — Phase-4 review-scale + diff-scope, computed once.

coding_workflow.md Phase 4 sizes the review to the diff: count changed lines
outside `docs/` and lockfiles, and under ~200 do one combined `diff-reviewer`
pass, else fan out per dimension. That count and threshold are pure mechanism —
and getting them wrong fans four review agents over a small diff (or vice
versa), a direct multi-agent token cost. This helper does it deterministically
and hands the orchestrator a scope to act on; it makes no review judgment.

Usage:
  review_scope.py --range main...HEAD      run `git diff <range> --stat` and score
  review_scope.py --stat-file <file>        score a captured --stat (or stdin: -)
  review_scope.py ... --json                emit the scope as JSON

Exit codes: 0 ok · 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_THRESHOLD = 200

LOCKFILES = {
    "gemfile.lock", "poetry.lock", "package-lock.json", "yarn.lock",
    "pnpm-lock.yaml", "pipfile.lock", "composer.lock", "uv.lock", "cargo.lock",
}
_STAT_LINE = re.compile(r"^\s*(?P<path>.+?)\s+\|\s+(?P<count>\d+|Bin)\b")
_TEST_PATTERNS = (
    re.compile(r"(^|/)spec/"), re.compile(r"_spec\.rb$"),
    re.compile(r"(^|/)tests?/"), re.compile(r"(^|/)test_[^/]+\.py$"),
    re.compile(r"_test\.py$"),
)


def parse_stat(stat_text: str):
    """Yield (path, changed_line_count) per file line; skip summary and binary."""
    rows = []
    for line in stat_text.splitlines():
        m = _STAT_LINE.match(line)
        if not m:
            continue
        count = m.group("count")
        if count == "Bin":
            continue
        rows.append((m.group("path").strip(), int(count)))
    return rows


def is_excluded(path: str) -> bool:
    if path.startswith("docs/"):
        return True
    return path.rsplit("/", 1)[-1].lower() in LOCKFILES


def is_test(path: str) -> bool:
    return any(p.search(path) for p in _TEST_PATTERNS)


def scope(stat_text: str, threshold: int = DEFAULT_THRESHOLD) -> dict:
    files, excluded = [], []
    changed_lines = 0
    tests_touched = False
    for path, count in parse_stat(stat_text):
        if is_excluded(path):
            excluded.append(path)
            continue
        files.append(path)
        changed_lines += count
        if is_test(path):
            tests_touched = True
    return {
        "changed_lines": changed_lines,
        "dispatch": "fanout" if changed_lines > threshold else "combined",
        "threshold": threshold,
        "tests_touched": tests_touched,
        "files": files,
        "excluded": excluded,
    }


def _stat_from_range(rng: str) -> str:
    proc = subprocess.run(
        ["git", "diff", rng, "--stat"],
        capture_output=True, text=True, check=True,
    )
    return proc.stdout


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--range", help="a git diff range, e.g. main...HEAD")
    src.add_argument("--stat-file", help="a captured `git diff --stat` file, or - for stdin")
    ap.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        if args.range:
            stat_text = _stat_from_range(args.range)
        elif args.stat_file == "-":
            stat_text = sys.stdin.read()
        else:
            stat_text = Path(args.stat_file).read_text(encoding="utf-8")
    except (subprocess.CalledProcessError, FileNotFoundError, OSError) as e:
        print(f"review_scope: {e}", file=sys.stderr)
        return 2

    result = scope(stat_text, args.threshold)
    if args.json:
        print(json.dumps(result, indent=1))
    else:
        print(f"REVIEW-SCOPE  changed_lines={result['changed_lines']}  "
              f"dispatch={result['dispatch']}  tests_touched={result['tests_touched']}",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
