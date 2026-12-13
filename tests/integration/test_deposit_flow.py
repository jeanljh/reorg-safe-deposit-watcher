"""The happy path, on a real local chain."""

from __future__ import annotations

from tests.harness import World
from watcher.ledger import Balance, Ledger, Status


def test_a_deposit_is_credited_once_it_is_deep_enough(world: World, ledger: Ledger) -> None:
    processor = world.processor(ledger, confirmations=3)

    tx_hash = world.transfer("alice", 500)
    world.chain.mine(2)  # the deposit block plus two more makes three confirmations
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=500, pending=0)
    [deposit] = ledger.deposits("alice")
    assert (deposit.tx_hash, deposit.status) == (tx_hash, Status.CREDITED)
    assert ledger.balance("bob") == Balance(credited=0, pending=0)
