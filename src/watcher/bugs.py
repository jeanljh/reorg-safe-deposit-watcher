"""Planted bugs: realistic mistakes that can be switched on to prove the tests catch them.

Set `WATCHER_BUGS` to a comma-separated list of names. Nothing is on by default.
`scripts/bug_catalogue.py` switches each one on in turn and checks that a named test fails.
"""

from __future__ import annotations

import os

ENV_VAR = "WATCHER_BUGS"

BUGS: dict[str, str] = {
    "credit_before_confirmed": "Credits a deposit as soon as it is seen",
    "keep_reorged_deposits": "Keeps deposits from blocks that a reorg removed",
    "identify_by_block_log_index": "Identifies a deposit by its place in the block",
    "accept_any_token": "Accepts a transfer of any token",
    "credit_requested_amount": "Credits what the sender asked to send, not what arrived",
    "advance_before_saving": "Marks a block processed before saving its deposits",
    "skip_block_on_rpc_error": "Treats a failed log query as an empty block",
}


def planted(name: str) -> bool:
    assert name in BUGS, f"unregistered bug {name!r}"
    enabled = {part.strip() for part in os.environ.get(ENV_VAR, "").split(",") if part.strip()}
    if unknown := enabled - BUGS.keys():
        # A typo must not quietly run the correct code and look like a passing check.
        raise ValueError(f"unknown bug in {ENV_VAR}: {', '.join(sorted(unknown))}")
    return name in enabled
