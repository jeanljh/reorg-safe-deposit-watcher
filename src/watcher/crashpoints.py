"""Kill the process at a named point, for recovery tests. Set WATCHER_CRASH_AT=<point>."""

from __future__ import annotations

import os

ENV_VAR = "WATCHER_CRASH_AT"
EXIT_CODE = 70
POINTS = ("mid_block_commit", "after_block_commit", "before_credit")


def crash_point(name: str) -> None:
    assert name in POINTS, f"unknown crash point {name!r}"
    if os.environ.get(ENV_VAR) == name:
        os._exit(EXIT_CODE)  # no cleanup, like kill -9
