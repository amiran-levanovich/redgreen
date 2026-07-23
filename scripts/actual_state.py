#!/usr/bin/env python3
"""actual_state.py — one snapshot of the real git/CI state.

`coding_workflow.md` Phase 1: "Act on checked state, not claims." A claimed
state — "merged", "CI is green", "already pushed" — gets verified against the
real system before anything builds on it, whether the claim came from the user,
an agent's report, or your own memory of earlier in the session.

Doing that is three or four commands plus interpreting their output. Running and
reading them is mechanical; deciding what to do about the answer is not.

Every field degrades to a stated unknown rather than an error, because this
helper is the one that talks to the outside: no PR on the branch, no `gh`
installed, and checks still running are all ordinary answers.

Usage:
  actual_state.py           human report on stderr
  actual_state.py --json    the same snapshot as JSON on stdout

Exit code 0 always — this reports, it never judges. A caller that wants a gate
reads the snapshot and decides.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

PR_FIELDS = "state,mergeable,statusCheckRollup"


def subprocess_runner(cmd: list[str]) -> tuple[int, str]:
    """Run a command, returning (returncode, stdout). Never raises on failure."""
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    return out.returncode, out.stdout


def _try(runner, cmd: list[str]) -> tuple[int, str]:
    """A missing binary is an answer, not a crash."""
    try:
        return runner(cmd)
    except (OSError, subprocess.SubprocessError):
        return (127, "")


def _rollup_state(checks: list[dict]) -> str:
    if not checks:
        return "none"
    conclusions = [(c.get("conclusion") or "").upper() for c in checks]
    if any(c == "" for c in conclusions):
        return "pending"
    if any(c in ("FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED") for c in conclusions):
        return "failing"
    return "passing"


def collect(runner=subprocess_runner, base: str = "main", fetch: bool = True) -> dict:
    """Snapshot branch, divergence, working tree, PR and CI in one call.

    Fetches first by default. Against an unfetched local `main`, `behind` can
    read 0 for a branch that is well behind — which would confirm exactly the
    "the branch is up to date" claim this helper exists to check. When the fetch
    cannot run, the numbers are still reported but `fetched` says they are local
    only, so the caller knows how much to trust them.
    """
    state = {
        "branch": None, "on_main": False, "clean_tree": True,
        "ahead": 0, "behind": 0, "base": base, "fetched": False,
        "pr_state": None, "merged": False, "mergeable": None, "ci": "unknown",
    }

    if fetch:
        code, _ = _try(runner, ["git", "fetch", "--quiet"])
        state["fetched"] = code == 0

    code, out = _try(runner, ["git", "rev-parse", "--abbrev-ref", "HEAD"])
    if code == 0:
        state["branch"] = out.strip()
        state["on_main"] = state["branch"] == base

    code, out = _try(runner, ["git", "rev-list", "--left-right", "--count",
                              f"{base}...HEAD"])
    if code == 0 and "\t" in out:
        behind, ahead = out.strip().split("\t", 1)
        state["behind"], state["ahead"] = int(behind), int(ahead)

    code, out = _try(runner, ["git", "status", "--porcelain"])
    if code == 0:
        state["clean_tree"] = out.strip() == ""

    code, out = _try(runner, ["gh", "pr", "view", "--json", PR_FIELDS])
    if code == 0 and out.strip():
        try:
            pr = json.loads(out)
        except json.JSONDecodeError:
            return state
        state["pr_state"] = pr.get("state")
        state["merged"] = pr.get("state") == "MERGED"
        state["mergeable"] = pr.get("mergeable")
        state["ci"] = _rollup_state(pr.get("statusCheckRollup") or [])
    return state


def _report(s: dict) -> str:
    pr = s["pr_state"] or "none"
    return (
        f"ACTUAL-STATE  branch={s['branch']}  on_{s['base']}={s['on_main']}  "
        f"clean_tree={s['clean_tree']}\n"
        f"  ahead={s['ahead']}  behind={s['behind']}  fetched={s['fetched']}  "
        f"pr={pr}  merged={s['merged']}  ci={s['ci']}"
    )


def main(argv=None, runner=subprocess_runner) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="main", help="base branch (default: main)")
    ap.add_argument("--no-fetch", action="store_true",
                    help="skip the fetch; ahead/behind then reflect local refs only")
    ap.add_argument("--json", action="store_true", help="emit JSON on stdout")
    args = ap.parse_args(argv)

    state = collect(runner=runner, base=args.base, fetch=not args.no_fetch)
    if args.json:
        print(json.dumps(state, indent=1))
    print(_report(state), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
