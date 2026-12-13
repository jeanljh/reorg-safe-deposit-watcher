from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.unit.fake_chain import ALICE, TOKEN
from watcher.__main__ import main


def watch_command(directory: Path, users: dict[str, str], *extra: str) -> list[str]:
    file = directory / "users.json"
    file.write_text(json.dumps(users), "utf-8")
    command = ["watch", "--once", "--rpc-url", "http://127.0.0.1:9", "--token", TOKEN]
    return [*command, "--users", str(file), "--db", str(directory / "ledger.db"), *extra]


@pytest.mark.parametrize(
    "extra",
    [["--confirmations", "0"], ["--start-block", "-1"], ["--poll-interval", "-1"]],
    ids=["confirmations", "start-block", "poll-interval"],
)
def test_bad_settings_stop_the_watcher_before_it_starts(tmp_path: Path, extra: list[str]) -> None:
    assert main(watch_command(tmp_path, {"alice": ALICE}, *extra)) == 2


def test_a_shared_deposit_address_stops_the_watcher(tmp_path: Path) -> None:
    assert main(watch_command(tmp_path, {"alice": ALICE, "bob": ALICE})) == 2


def test_the_api_will_not_invent_an_empty_ledger(tmp_path: Path) -> None:
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"alice": ALICE}), "utf-8")
    missing = tmp_path / "typo.db"

    assert main(["api", "--users", str(users), "--db", str(missing)]) == 1
    assert not missing.exists()
