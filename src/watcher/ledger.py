"""SQLite ledger, the watcher's only durable state."""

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
    ORPHANED = "orphaned"  # reorged out before it was credited
    FLAGGED = "flagged"  # reorged out after crediting, needs a human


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
    amount       TEXT    NOT NULL,  -- uint256 doesn't fit in INTEGER
    block_number INTEGER NOT NULL,
    block_hash   TEXT    NOT NULL,
    status       TEXT    NOT NULL
                 CHECK (status IN ('pending', 'credited', 'orphaned', 'flagged')),
    PRIMARY KEY (tx_hash, position)
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Ledger:
    def __init__(self, path: Path | str) -> None:
        # isolation_level=None: we open transactions ourselves
        self._db = sqlite3.connect(path, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")  # lets the API read while we write
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.execute("COMMIT")
        finally:
            if self._db.in_transaction:  # the body or the commit failed
                self._db.execute("ROLLBACK")

    def bind_token(self, token: str) -> None:
        # One ledger, one token. Otherwise balances would add up two currencies.
        self._db.execute("INSERT OR IGNORE INTO meta VALUES ('token', ?)", (token,))
        (bound,) = self._db.execute("SELECT value FROM meta WHERE key = 'token'").fetchone()
        if bound != token:
            raise ValueError(f"this ledger holds deposits of token {bound}, not {token}")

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
        self.forget_blocks_above(number)
        for before, after in (
            (Status.PENDING, Status.ORPHANED),
            (Status.CREDITED, Status.FLAGGED),
        ):
            self._db.execute(
                "UPDATE deposits SET status = ? WHERE status = ? AND block_number > ?",
                (after, before, number),
            )

    def save_deposit(self, deposit: Deposit) -> None:
        """Safe to call again for the same deposit."""
        row = self._db.execute(
            "SELECT status, user_id, amount FROM deposits WHERE tx_hash = ? AND position = ?",
            (deposit.tx_hash, deposit.position),
        ).fetchone()
        status = Status.PENDING
        if row is not None:
            if row[0] == Status.CREDITED:
                return
            if row[0] == Status.FLAGGED:
                if (row[1], int(row[2])) != (deposit.user_id, deposit.amount):
                    return  # came back different, leave it flagged
                status = Status.CREDITED
        self._db.execute(
            "INSERT OR REPLACE INTO deposits VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                deposit.tx_hash,
                deposit.position,
                deposit.user_id,
                str(deposit.amount),
                deposit.block_number,
                deposit.block_hash,
                status,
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
            # Flagged money stays in the balance until someone reviews it.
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
