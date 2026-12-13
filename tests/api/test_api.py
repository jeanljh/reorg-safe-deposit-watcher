"""The HTTP contract: chosen examples, then generated requests against the OpenAPI schema."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import schemathesis
from fastapi.testclient import TestClient
from hypothesis import settings

from watcher.api import create_app
from watcher.ledger import Deposit, Ledger

LARGEST = 2**256 - 1
ADDRESSES = {"alice": "0x" + "a1" * 20, "bob": "0x" + "b0" * 20}


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "api.db"
    ledger = Ledger(path)
    with ledger.transaction():
        ledger.record_block(9, "0xb9")
        ledger.save_deposit(Deposit("0xaa", 0, "alice", LARGEST, 5, "0xb5"))
        ledger.credit_up_to(5)
        ledger.save_deposit(Deposit("0xbb", 0, "alice", 7, 9, "0xb9"))
    ledger.close()
    return path


@pytest.fixture
def client(database: Path) -> TestClient:
    return TestClient(create_app(database, ADDRESSES))


def test_health_reports_the_last_processed_block(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "last_block": 9}


def test_health_works_before_anything_is_processed(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "empty.db", ADDRESSES))

    assert client.get("/health").json() == {"status": "ok", "last_block": None}


def test_amounts_are_exact_strings_split_by_status(client: TestClient) -> None:
    assert client.get("/balances/alice").json() == {
        "user_id": "alice",
        "credited": str(LARGEST),
        "pending": "7",
    }


def test_deposits_are_listed_oldest_first(client: TestClient) -> None:
    body = client.get("/deposits/alice").json()

    assert [(d["tx_hash"], d["status"]) for d in body] == [
        ("0xaa", "credited"),
        ("0xbb", "pending"),
    ]


def test_a_known_user_without_deposits_has_a_zero_balance(client: TestClient) -> None:
    assert client.get("/balances/bob").json()["credited"] == "0"
    assert client.get("/deposits/bob").json() == []


@pytest.mark.parametrize("path", ["/balances/mallory", "/deposits/mallory"])
def test_unknown_users_are_not_found(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


@pytest.fixture
def api_schema(database: Path):  # type: ignore[no-untyped-def]
    return schemathesis.openapi.from_asgi("/openapi.json", create_app(database, ADDRESSES))


schema = schemathesis.pytest.from_fixture("api_schema")


@schema.parametrize()
@settings(max_examples=25, deadline=None)
def test_generated_requests_get_responses_that_match_the_schema(
    case: schemathesis.Case[Any],
) -> None:
    case.call_and_validate()


@pytest.mark.parametrize("path", ["/balances/{user_id}", "/deposits/{user_id}"])
def test_real_answers_match_the_schema(api_schema: Any, path: str) -> None:
    # Generated user ids are nearly always unknown, so real answers need their own check.
    case = api_schema[path]["GET"].Case(path_parameters={"user_id": "alice"})

    assert case.call_and_validate().status_code == 200
