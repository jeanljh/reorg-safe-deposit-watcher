"""SQLite ledger: the watcher's only durable state."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Status(StrEnum):
    PENDING = "pending"
    CREDITED = "credited"
    ORPHANED = "orphaned"
    """Removed by a reorg before it was credited."""
    FLAGGED = "flagged"
    """Credited, then removed by a reorg. A person decides what happens next."""


@dataclass(frozen=True)
class Deposit:
    tx_hash: str
    position: int
    user_id: str
    amount: int
    block_number: int
    block_hash: str
    status: Status = Status.PENDING


@dataclass(frozen=True)
class Balance:
    credited: int
    pending: int


SCHEMA = """
CREATE TABLE IF NOT EXISTS blocks (
    number INTEGER PRIMARY KEY,
    hash   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deposits (
    tx_hash      TEXT    NOT NULL,
    position     INTEGER NOT NULL,
    user_id      TEXT    NOT NULL,
    amount       TEXT    NOT NULL,  -- a uint256 does not fit an SQLite integer
    block_number INTEGER NOT NULL,
    block_hash   TEXT    NOT NULL,
    status       TEXT    NOT NULL
                 CHECK (status IN ('pending', 'credited', 'orphaned', 'flagged')),
    PRIMARY KEY (tx_hash, position)
);
"""


class Ledger:
    def __init__(self, path: Path | str) -> None:
        # Autocommit mode: transactions are opened explicitly in `transaction()`.
        self._db = sqlite3.connect(path, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")  # the API reads while the watcher writes
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    # --- blocks -----------------------------------------------------------

    def tip(self) -> tuple[int, str] | None:
        row = self._db.execute(
            "SELECT number, hash FROM blocks ORDER BY number DESC LIMIT 1"
        ).fetchone()
        return (row[0], row[1]) if row else None

    def block_hash(self, number: int) -> str | None:
        row = self._db.execute("SELECT hash FROM blocks WHERE number = ?", (number,)).fetchone()
        return row[0] if row else None

    def record_block(self, number: int, block_hash: str) -> None:
        self._db.execute("INSERT INTO blocks (number, hash) VALUES (?, ?)", (number, block_hash))

    def forget_blocks_above(self, number: int) -> None:
        self._db.execute("DELETE FROM blocks WHERE number > ?", (number,))

    def rollback_above(self, number: int) -> None:
        """Forget every block above `number` and demote the deposits that were in them."""
        self.forget_blocks_above(number)
        for before, after in (
            (Status.PENDING, Status.ORPHANED),
            (Status.CREDITED, Status.FLAGGED),
        ):
            self._db.execute(
                "UPDATE deposits SET status = ? WHERE status = ? AND block_number > ?",
                (after, before, number),
            )

    # --- deposits ---------------------------------------------------------

    def save_deposit(self, deposit: Deposit) -> None:
        """Record a deposit seen on the chain. Safe to call again for the same one."""
        row = self._db.execute(
            "SELECT status, user_id, amount FROM deposits WHERE tx_hash = ? AND position = ?",
            (deposit.tx_hash, deposit.position),
        ).fetchone()

        if row is None:
            self._db.execute(
                "INSERT INTO deposits VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    deposit.tx_hash,
                    deposit.position,
                    deposit.user_id,
                    str(deposit.amount),
                    deposit.block_number,
                    deposit.block_hash,
                    Status.PENDING,
                ),
            )
            return

        status, user_id, amount = Status(row[0]), row[1], int(row[2])
        if status is Status.CREDITED:
            return
        if status is Status.FLAGGED:
            if (user_id, amount) != (deposit.user_id, deposit.amount):
                return  # it came back different: keep it flagged
            status = Status.CREDITED
        else:
            status = Status.PENDING
        self._db.execute(
            "UPDATE deposits SET user_id = ?, amount = ?, block_number = ?, block_hash = ?,"
            " status = ? WHERE tx_hash = ? AND position = ?",
            (
                deposit.user_id,
                str(deposit.amount),
                deposit.block_number,
                deposit.block_hash,
                status,
                deposit.tx_hash,
                deposit.position,
            ),
        )

    def credit_up_to(self, block_number: int) -> None:
        self._db.execute(
            "UPDATE deposits SET status = ? WHERE status = ? AND block_number <= ?",
            (Status.CREDITED, Status.PENDING, block_number),
        )

    def balance(self, user_id: str) -> Balance:
        credited = pending = 0
        for deposit in self.deposits(user_id):
            # A flagged deposit stays in the balance: reversing money is a human decision.
            if deposit.status in (Status.CREDITED, Status.FLAGGED):
                credited += deposit.amount
            elif deposit.status is Status.PENDING:
                pending += deposit.amount
        return Balance(credited, pending)

    def deposits(self, user_id: str) -> list[Deposit]:
        rows = self._db.execute(
            "SELECT tx_hash, position, user_id, amount, block_number, block_hash, status"
            " FROM deposits WHERE user_id = ? ORDER BY block_number, tx_hash, position",
            (user_id,),
        ).fetchall()
        return [Deposit(r[0], r[1], r[2], int(r[3]), r[4], r[5], Status(r[6])) for r in rows]
