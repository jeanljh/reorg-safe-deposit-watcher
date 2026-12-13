"""The node misbehaves. Whatever happens meanwhile, the books must end up right."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

import pytest

from faults.rpc_proxy import FaultProxy
from tests.harness import World
from watcher.__main__ import main
from watcher.ledger import Balance, Ledger, Status
from watcher.processor import Processor

BROKEN_ANSWERS = ["http_429", "http_500", "rpc_error", "disconnect", "timeout", "garbage"]
CALLS = ["eth_blockNumber", "eth_getBlockByNumber", "eth_getLogs"]


@pytest.fixture
def proxy(world: World) -> Iterator[FaultProxy]:
    faulty = FaultProxy(world.chain.url, delay=2.0)
    yield faulty
    faulty.close()


def proxied_processor(world: World, ledger: Ledger, proxy: FaultProxy) -> Processor:
    """A processor that has already synced, so the next calls concern new blocks only."""
    # The timeout leaves a slow CI machine room to answer the calls that are not faulted.
    processor = world.processor(ledger, url=proxy.url, rpc_timeout=1.0)
    processor.sync()
    return processor


def poll(processor: Processor) -> None:
    """One poll the way the watch loop does it: a failure is survived, not raised."""
    with suppress(Exception):
        processor.sync()


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("kind", BROKEN_ANSWERS)
def test_one_bad_answer_loses_nothing_and_doubles_nothing(
    world: World, ledger: Ledger, proxy: FaultProxy, kind: str, call: str
) -> None:
    processor = proxied_processor(world, ledger, proxy)
    world.transfer("alice", 500)
    world.chain.mine(3)

    proxy.inject(kind, call)
    poll(processor)
    processor.sync()

    assert proxy.triggered == [(kind, call)], "scenario needs the fault to fire"
    assert ledger.balance("alice") == Balance(credited=500, pending=0), "a deposit was lost"
    assert len(ledger.deposits("alice")) == 1


def test_a_failed_log_query_does_not_skip_the_block(
    world: World, ledger: Ledger, proxy: FaultProxy
) -> None:
    processor = proxied_processor(world, ledger, proxy)
    world.transfer("alice", 500)
    world.chain.mine(3)

    proxy.inject("rpc_error", "eth_getLogs")
    poll(processor)
    processor.sync()

    assert proxy.triggered, "scenario needs the fault to fire"
    assert ledger.balance("alice") == Balance(credited=500, pending=0), "a block was skipped"


def test_a_long_outage_is_caught_up_afterwards(
    world: World, ledger: Ledger, proxy: FaultProxy
) -> None:
    processor = proxied_processor(world, ledger, proxy)
    proxy.inject("http_500", times=None)
    for amount in (100, 200, 300):
        world.transfer("alice", amount)
        poll(processor)
    assert ledger.deposits("alice") == []

    proxy.clear()
    world.chain.mine(3)
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=600, pending=0)


def test_a_node_that_falls_behind_does_not_undo_anything(
    world: World, ledger: Ledger, proxy: FaultProxy
) -> None:
    world.transfer("alice", 500)
    world.chain.mine(3)
    processor = proxied_processor(world, ledger, proxy)
    tip = ledger.tip()

    proxy.inject("stale_head", "eth_blockNumber", times=None)
    processor.sync()

    assert proxy.triggered, "scenario needs the fault to fire"
    assert ledger.tip() == tip
    assert [d.status for d in ledger.deposits("alice")] == [Status.CREDITED]


def test_a_node_denying_a_block_it_announced_changes_nothing(
    world: World, ledger: Ledger, proxy: FaultProxy
) -> None:
    world.transfer("alice", 500)
    processor = proxied_processor(world, ledger, proxy)
    before = (ledger.tip(), ledger.deposits("alice"))

    proxy.inject("null_block", "eth_getBlockByNumber")
    poll(processor)

    assert proxy.triggered, "scenario needs the fault to fire"
    assert (ledger.tip(), ledger.deposits("alice")) == before


def test_the_command_line_reports_a_failed_poll_and_recovers(
    world: World, proxy: FaultProxy, tmp_path: Path
) -> None:
    users = tmp_path / "users.json"
    users.write_text(json.dumps(world.addresses), "utf-8")
    command = ["watch", "--once", "--rpc-url", proxy.url, "--token", world.token.address]
    command += ["--users", str(users), "--db", str(tmp_path / "ledger.db")]

    proxy.inject("http_500")

    assert main(command) == 1
    assert main(command) == 0
