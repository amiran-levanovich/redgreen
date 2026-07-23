#!/usr/bin/env python3
"""feature_state.py — read loop state out of a feature doc.

`coding_workflow.md` puts the feature's loop state in `docs/features/<feature>.md`
rather than in the conversation, which is what lets a resumed session pick up
mid-loop. The cost is that every resume re-derives the same mechanical facts by
reading the doc and reasoning about it: does it exist, which task is next, which
review round are we in, what is still open, was the last round clean.

Those are parsing questions. The judgment — what to do about an open finding,
whether a task is really done — stays with the model.

Usage:
  feature_state.py docs/features/x.md          human report on stderr
  feature_state.py docs/features/x.md --json   the same state as JSON on stdout
  feature_state.py --sweep                     feature docs whose branch already merged

Exit codes: 0 always for a read · 1 when --sweep finds a stale doc · 2 usage error.
A missing doc is reported, never an error: the caller falls back to reading it.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

FEATURES_DIR = "docs/features"

_TASK = re.compile(r"^\s*[-*]\s*\[( |x|X)\]\s*(.+?)\s*$")
_ROUND = re.compile(r"^\s*[-*]\s*round\s+(\d+)\s*:?\s*(.*?)\s*$", re.IGNORECASE)
_NESTED = re.compile(r"^\s+[-*]\s*(.+?)\s*$")
_BRANCH = re.compile(r"^\s*\*\*Branch:\*\*\s*(.+?)\s*$", re.IGNORECASE)
_PACING = re.compile(r"^\s*\*\*Review pacing:\*\*\s*(.+?)\s*$", re.IGNORECASE)
_FENCE = re.compile(r"^\s*(```|~~~)")

# Exact, not a prefix. "clean except the logging nit" is a finding, and reading
# it as clean would end the loop with an open finding — the one thing Phase 4
# forbids. Only a bare "clean", optionally noting the confirmation pass, counts.
_CLEAN = re.compile(r"^clean(\s*\(confirmation\))?\.?$", re.IGNORECASE)


def read_state(path: Path) -> dict:
    """Parse one feature doc. A missing file is a state, not a failure."""
    path = Path(path)
    state = {
        "exists": False, "path": str(path), "branch": None, "pacing": None,
        "next_task": None, "tasks_done": 0, "tasks_total": 0,
        "round": 0, "last_clean": False, "open_findings": [],
    }
    if not path.is_file():
        return state

    state["exists"] = True
    rounds: dict[int, list[str]] = {}
    current_round: int | None = None
    fenced = False

    for line in path.read_text(encoding="utf-8").splitlines():
        # The feature-doc template is itself a fenced block full of `- [ ]`
        # lines, so a doc that quotes it would otherwise be parsed as content.
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue

        if (m := _BRANCH.match(line)):
            state["branch"] = state["branch"] or m.group(1)
            continue
        if (m := _PACING.match(line)):
            state["pacing"] = state["pacing"] or m.group(1)
            continue
        if (m := _ROUND.match(line)):
            current_round = int(m.group(1))
            rounds.setdefault(current_round, [])
            if m.group(2):
                rounds[current_round].append(m.group(2))
            continue
        if current_round is not None and (m := _NESTED.match(line)):
            # Phase 4 step 3: "round number, then a severity-ordered list".
            rounds[current_round].append(m.group(1))
            continue
        if (m := _TASK.match(line)):
            current_round = None
            state["tasks_total"] += 1
            if m.group(1).lower() == "x":
                state["tasks_done"] += 1
            elif state["next_task"] is None:
                state["next_task"] = m.group(2)

    if rounds:
        last = max(rounds)
        state["round"] = last
        entries = rounds[last]
        # An opened round that recorded nothing is in progress, not clean.
        state["last_clean"] = bool(entries) and all(_CLEAN.match(e) for e in entries)
        if not state["last_clean"]:
            state["open_findings"] = [e for e in entries if not _CLEAN.match(e)]
    return state


def subprocess_runner(cmd: list[str]) -> tuple[int, str]:
    """Run a command, returning (returncode, stdout). Never raises on failure."""
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
    return out.returncode, out.stdout


def _try(runner, cmd: list[str]) -> tuple[int, str]:
    try:
        return runner(cmd)
    except (OSError, subprocess.SubprocessError):
        return (127, "")


def merged_branches(root: Path, runner=subprocess_runner) -> set[str]:
    """Branches already merged, from git and from the merged-PR list.

    Both halves matter. GitHub auto-deletes a branch on merge, so
    `git branch --merged` goes blind exactly when a left-behind feature doc
    most needs catching; the merged-PR list still remembers the branch name.
    Either source being unavailable degrades to the other.
    """
    names: set[str] = set()

    code, out = _try(runner, ["git", "-C", str(root), "branch", "--all", "--merged",
                              "main", "--format=%(refname:short)"])
    if code == 0:
        names |= {b.strip().removeprefix("origin/") for b in out.splitlines() if b.strip()}

    code, out = _try(runner, ["gh", "pr", "list", "--state", "merged", "--limit", "100",
                              "--json", "headRefName"])
    if code == 0 and out.strip():
        try:
            names |= {pr["headRefName"] for pr in json.loads(out) if pr.get("headRefName")}
        except (json.JSONDecodeError, TypeError):
            pass
    return names


def sweep(root: Path, merged: set[str]) -> list[Path]:
    """Feature docs whose branch already merged — close-out never ran."""
    root = Path(root)
    stale = []
    for doc in sorted((root / FEATURES_DIR).glob("*.md")) if (root / FEATURES_DIR).is_dir() else []:
        branch = read_state(doc)["branch"]
        if branch and branch in merged:
            stale.append(doc)
    return stale


def _report(state: dict) -> str:
    if not state["exists"]:
        return f"FEATURE-STATE  no feature doc at {state['path']}"
    task = state["next_task"] or "none (all tasks checked)"
    return (
        f"FEATURE-STATE  tasks={state['tasks_done']}/{state['tasks_total']}  "
        f"round={state['round']}  last_clean={state['last_clean']}  "
        f"open_findings={len(state['open_findings'])}\n"
        f"  next_task: {task}"
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("path", nargs="?", help="path to a feature doc")
    ap.add_argument("--sweep", action="store_true",
                    help=f"list {FEATURES_DIR}/ docs whose branch already merged")
    ap.add_argument("--root", default=".", help="repo root for --sweep (default: cwd)")
    ap.add_argument("--json", action="store_true", help="emit JSON on stdout")
    args = ap.parse_args(argv)

    if args.sweep:
        root = Path(args.root)
        stale = sweep(root, merged_branches(root))
        rel = [p.relative_to(root).as_posix() for p in stale]
        if args.json:
            print(json.dumps({"stale": rel}, indent=1))
        if not stale:
            print("feature_state: docs/features/ is clean (no merged features left behind)",
                  file=sys.stderr)
            return 0
        for p in rel:
            print(f"{p}: feature already merged — close-out never ran", file=sys.stderr)
        return 1

    if not args.path:
        ap.error("give a feature-doc path, or --sweep")

    state = read_state(Path(args.path))
    if args.json:
        print(json.dumps(state, indent=1))
    print(_report(state), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
