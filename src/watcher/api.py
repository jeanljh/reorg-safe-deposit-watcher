"""Read-only HTTP API over the ledger.

Amounts are strings: a uint256 does not survive a JSON number in most clients.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from watcher.ledger import Ledger, Status


class Health(BaseModel):
    status: str
    last_block: int | None


class BalanceOut(BaseModel):
    user_id: str
    credited: str
    pending: str


class DepositOut(BaseModel):
    tx_hash: str
    position: int
    amount: str
    block_number: int
    status: Status


class Error(BaseModel):
    detail: str


UNKNOWN_USER: dict[int | str, dict[str, Any]] = {
    404: {"model": Error, "description": "No such user"}
}


def create_app(database: Path, addresses: Mapping[str, str]) -> FastAPI:
    app = FastAPI(title="Deposit watcher", version="0.1.0")

    @contextmanager
    def ledger() -> Iterator[Ledger]:
        # One connection per request: SQLite connections stay on their own thread.
        opened = Ledger(database)
        try:
            yield opened
        finally:
            opened.close()

    def require_known(user_id: str) -> None:
        if user_id not in addresses:
            raise HTTPException(status_code=404, detail="unknown user")

    @app.get("/health")
    def health() -> Health:
        with ledger() as book:
            tip = book.tip()
        return Health(status="ok", last_block=tip[0] if tip else None)

    @app.get("/balances/{user_id}", responses=UNKNOWN_USER)
    def balance(user_id: str) -> BalanceOut:
        require_known(user_id)
        with ledger() as book:
            found = book.balance(user_id)
        return BalanceOut(user_id=user_id, credited=str(found.credited), pending=str(found.pending))

    @app.get("/deposits/{user_id}", responses=UNKNOWN_USER)
    def deposits(user_id: str) -> list[DepositOut]:
        require_known(user_id)
        with ledger() as book:
            found = book.deposits(user_id)
        return [
            DepositOut(
                tx_hash=d.tx_hash,
                position=d.position,
                amount=str(d.amount),
                block_number=d.block_number,
                status=d.status,
            )
            for d in found
        ]

    return app
