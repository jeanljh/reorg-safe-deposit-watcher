from __future__ import annotations

from tests.harness import World
from watcher.ledger import Balance, Ledger, Status


def test_a_deposit_is_credited_once_it_is_deep_enough(world: World, ledger: Ledger) -> None:
    processor = world.processor(ledger, confirmations=3)

    tx_hash = world.transfer("alice", 500)
    world.chain.mine(2)  # 3 confirmations
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=500, pending=0)
    [deposit] = ledger.deposits("alice")
    assert (deposit.tx_hash, deposit.status) == (tx_hash, Status.CREDITED)
    assert ledger.balance("bob") == Balance(credited=0, pending=0)


def test_moving_funds_between_deposit_addresses_adds_nothing(world: World, ledger: Ledger) -> None:
    world.transfer("alice", 500)
    world.send(world.transfer_call("bob", 500), sender=world.deposit_accounts["alice"])
    world.chain.mine(3)

    world.processor(ledger).sync()

    assert world.balance_on_chain("bob") == 500, "scenario needs the funds to move"
    assert ledger.balance("alice") == Balance(credited=500, pending=0)
    assert ledger.balance("bob") == Balance(credited=0, pending=0), "counted the same money twice"
