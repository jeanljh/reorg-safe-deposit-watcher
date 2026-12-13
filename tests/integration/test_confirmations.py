"""Nothing is credited before it is deep enough, and nothing is credited twice."""

from __future__ import annotations

from tests.harness import World
from watcher.ledger import Balance, Ledger


def test_a_deposit_stays_pending_below_the_threshold(world: World, ledger: Ledger) -> None:
    processor = world.processor(ledger, confirmations=3)
    world.transfer("alice", 500)
    world.chain.mine(1)  # two confirmations: one short

    processor.sync()
    assert ledger.balance("alice") == Balance(credited=0, pending=500), "credited too early"

    world.chain.mine(1)
    processor.sync()
    assert ledger.balance("alice") == Balance(credited=500, pending=0)


def test_syncing_again_changes_nothing(world: World, ledger: Ledger) -> None:
    processor = world.processor(ledger)
    world.transfer("alice", 500)
    world.chain.mine(5)

    for _ in range(3):
        processor.sync()

    assert ledger.balance("alice") == Balance(credited=500, pending=0)
    assert len(ledger.deposits("alice")) == 1


def test_one_transaction_can_carry_several_deposits(world: World, ledger: Ledger) -> None:
    alice, bob = world.addresses["alice"], world.addresses["bob"]
    world.send(world.token.functions.batchTransfer([alice, alice, bob], [10, 20, 40]))
    world.chain.mine(3)

    world.processor(ledger).sync()

    assert ledger.balance("alice") == Balance(credited=30, pending=0)
    assert ledger.balance("bob") == Balance(credited=40, pending=0)
    assert [d.position for d in ledger.deposits("alice")] == [0, 1]
