from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from watcher.ledger import Balance, Deposit, Ledger, Status

DEPOSIT = Deposit("0xaa", 0, "alice", 100, block_number=5, block_hash="0xb5")


def test_amounts_keep_full_uint256_precision(ledger: Ledger) -> None:
    largest = 2**256 - 1
    ledger.save_deposit(replace(DEPOSIT, amount=largest))

    assert ledger.balance("alice").pending == largest


def test_saving_the_same_deposit_twice_keeps_one(ledger: Ledger) -> None:
    ledger.save_deposit(DEPOSIT)
    ledger.save_deposit(DEPOSIT)

    assert len(ledger.deposits("alice")) == 1


@pytest.mark.parametrize(
    ("came_back_as", "status"),
    [
        pytest.param(DEPOSIT, Status.CREDITED, id="identical"),
        pytest.param(replace(DEPOSIT, amount=1), Status.FLAGGED, id="different-amount"),
    ],
)
def test_a_flagged_deposit_is_cleared_only_if_it_returns_unchanged(
    ledger: Ledger, came_back_as: Deposit, status: Status
) -> None:
    ledger.save_deposit(DEPOSIT)
    ledger.credit_up_to(5)
    ledger.rollback_above(4)

    ledger.save_deposit(came_back_as)

    [deposit] = ledger.deposits("alice")
    assert deposit.status is status
    assert ledger.balance("alice") == Balance(credited=100, pending=0)


def test_a_failed_transaction_saves_nothing(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "atomic.db")
    with pytest.raises(RuntimeError), ledger.transaction():
        ledger.record_block(1, "0xb1")
        ledger.save_deposit(DEPOSIT)
        raise RuntimeError("boom")

    assert ledger.tip() is None
    assert ledger.deposits("alice") == []
    ledger.close()


def test_a_failed_commit_does_not_wedge_the_ledger(ledger: Ledger) -> None:
    # a deferred foreign key is only checked at COMMIT, which then fails
    ledger._db.executescript(
        "PRAGMA foreign_keys = ON;"
        "CREATE TABLE parent (id INTEGER PRIMARY KEY);"
        "CREATE TABLE child (id INTEGER REFERENCES parent DEFERRABLE INITIALLY DEFERRED);"
    )
    with pytest.raises(sqlite3.IntegrityError), ledger.transaction():
        ledger._db.execute("INSERT INTO child VALUES (1)")

    with ledger.transaction():
        ledger.record_block(1, "0xb1")
    assert ledger.tip() == (1, "0xb1")


def test_state_survives_reopening_the_database(tmp_path: Path) -> None:
    first = Ledger(tmp_path / "durable.db")
    with first.transaction():
        first.record_block(5, "0xb5")
        first.save_deposit(DEPOSIT)
    first.close()

    second = Ledger(tmp_path / "durable.db")
    assert second.tip() == (5, "0xb5")
    assert second.deposits("alice") == [DEPOSIT]
    second.close()
