"""Kill the real watcher process mid-write, restart it, and count the money."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.harness import World
from watcher import crashpoints
from watcher.ledger import Balance, Ledger


def run_watcher(
    world: World, directory: Path, crash_at: str | None = None
) -> subprocess.CompletedProcess[str]:
    users = directory / "users.json"
    users.write_text(json.dumps(world.addresses), "utf-8")
    environment = {k: v for k, v in os.environ.items() if k != crashpoints.ENV_VAR}
    if crash_at:
        environment[crashpoints.ENV_VAR] = crash_at
    command = [sys.executable, "-m", "watcher", "watch", "--once", "--confirmations", "3"]
    command += ["--rpc-url", world.chain.url, "--token", world.token.address]
    command += ["--users", str(users), "--db", str(directory / "ledger.db")]
    return subprocess.run(command, env=environment, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("crash_at", crashpoints.POINTS)
def test_a_crash_loses_nothing_and_doubles_nothing(
    world: World, tmp_path: Path, crash_at: str
) -> None:
    world.transfer("alice", 500)
    world.transfer("bob", 70)
    world.chain.mine(3)

    crashed = run_watcher(world, tmp_path, crash_at)
    assert crashed.returncode == crashpoints.EXIT_CODE, f"did not crash: {crashed.stderr}"
    restarted = run_watcher(world, tmp_path)
    assert restarted.returncode == 0, restarted.stderr

    ledger = Ledger(tmp_path / "ledger.db")
    try:
        assert ledger.balance("alice") == Balance(credited=500, pending=0), "lost or doubled"
        assert ledger.balance("bob") == Balance(credited=70, pending=0), "lost or doubled"
        assert len(ledger.deposits("alice")) == 1
    finally:
        ledger.close()
