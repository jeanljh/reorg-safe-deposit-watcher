"""Switch on each planted bug and check that its test fails.

uv run python scripts/bug_catalogue.py [--bug NAME]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from collections.abc import Sequence
from pathlib import Path

from watcher.bugs import BUGS, ENV_VAR

ROOT = Path(__file__).resolve().parents[1]

# bug -> (test that catches it, the assertion it has to fail on)
CAUGHT_BY: dict[str, tuple[str, str]] = {
    "credit_before_confirmed": (
        "tests/integration/test_confirmations.py::test_a_deposit_stays_pending_below_the_threshold",
        "credited too early",
    ),
    "keep_reorged_deposits": (
        "tests/reorg/test_reorgs.py::test_a_pending_deposit_removed_by_a_reorg_is_never_credited",
        "kept a vanished deposit",
    ),
    "identify_by_block_log_index": (
        "tests/reorg/test_reorgs.py"
        "::test_a_re_mined_deposit_is_not_counted_twice_when_it_moves_within_its_block",
        "counted twice",
    ),
    "accept_any_token": (
        "tests/integration/test_hostile_tokens.py::test_a_look_alike_token_is_worth_nothing",
        "credited a fake token",
    ),
    "credit_requested_amount": (
        "tests/integration/test_hostile_tokens.py"
        "::test_a_fee_taking_token_credits_what_arrived_not_what_was_sent",
        "over-credited",
    ),
    "advance_before_saving": (
        "tests/crash/test_crash_recovery.py"
        "::test_a_crash_loses_nothing_and_doubles_nothing[mid_block_commit]",
        "lost or doubled",
    ),
    "skip_block_on_rpc_error": (
        "tests/faults/test_rpc_faults.py::test_a_failed_log_query_does_not_skip_the_block",
        "a block was skipped",
    ),
}


def run_test(node_id: str, bug: str | None) -> tuple[int, list[str], int]:
    """Returns (tests, failure messages, errors)."""
    environment = {k: v for k, v in os.environ.items() if k != ENV_VAR}
    if bug:
        environment[ENV_VAR] = bug
    with tempfile.TemporaryDirectory() as directory:
        report = Path(directory) / "report.xml"
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", node_id, "-q", f"--junitxml={report}"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
        )
        if not report.exists():
            raise RuntimeError(f"pytest did not run {node_id}:\n{completed.stdout}")
        suite = ElementTree.parse(report).getroot().find("testsuite")
    assert suite is not None
    failures = [failure.get("message", "") for failure in suite.iter("failure")]
    return int(suite.get("tests", 0)), failures, int(suite.get("errors", 0))


def verdict(bug: str) -> str:
    node_id, assertion = CAUGHT_BY[bug]
    tests, failures, errors = run_test(node_id, bug=None)
    if tests != 1 or failures or errors:
        return "control failed: the test does not pass without the bug"
    tests, failures, errors = run_test(node_id, bug=bug)
    if errors or not failures:
        return "errored instead of failing" if errors else "SURVIVED"
    # a crash inside the planted bug would also fail the test, so check what failed
    return "caught" if assertion in failures[0] else f"failed for another reason: {failures[0]}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bug", choices=sorted(BUGS), help="check one bug only")
    parser.add_argument("--list", action="store_true", help="print bug names as JSON")
    args = parser.parse_args(argv)

    if args.list:
        print(json.dumps(sorted(BUGS)))
        return 0

    results = {bug: verdict(bug) for bug in ([args.bug] if args.bug else BUGS)}
    for bug, result in results.items():
        print(f"{result:<10} {bug}: {BUGS[bug].summary}")
    return 0 if all(result == "caught" for result in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
