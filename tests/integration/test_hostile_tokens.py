"""Tokens and transfers that try to get money credited that never arrived."""

from __future__ import annotations

from tests.harness import World
from watcher.ledger import Balance, Ledger


def test_a_look_alike_token_is_worth_nothing(world: World, ledger: Ledger) -> None:
    fake = world.deploy("TestToken", "Test Dollar", "TUSD")  # same name and symbol
    world.fund(fake)
    world.transfer("alice", 1_000_000, token=fake)
    world.transfer("alice", 5)  # the real token
    world.chain.mine(3)

    world.processor(ledger).sync()

    assert ledger.balance("alice") == Balance(credited=5, pending=0), "credited a fake token"


def test_a_fee_taking_token_credits_what_arrived_not_what_was_sent(
    world: World, ledger: Ledger
) -> None:
    token = world.deploy("FeeOnTransferToken")
    world.fund(token)
    world.transfer("alice", 1000, token=token)
    world.chain.mine(3)

    world.processor(ledger, token=token).sync()

    assert world.balance_on_chain("alice", token) == 990, "scenario needs the fee to apply"
    assert ledger.balance("alice") == Balance(credited=990, pending=0), "over-credited"


def test_a_successful_transaction_that_moved_nothing_credits_nothing(
    world: World, ledger: Ledger
) -> None:
    token = world.deploy("ReturnsFalseToken")  # the depositor holds none of it
    tx_hash = world.transfer("alice", 1000, token=token)  # asserts the receipt says success
    world.chain.mine(3)

    world.processor(ledger, token=token).sync()

    assert not world.w3.eth.get_transaction_receipt(tx_hash)["logs"]  # type: ignore[arg-type]
    assert ledger.deposits("alice") == []


def test_zero_value_transfers_leave_no_trace(world: World, ledger: Ledger) -> None:
    world.transfer("alice", 0)  # free to send: used to plant look-alike history
    world.chain.mine(3)

    world.processor(ledger).sync()

    assert ledger.deposits("alice") == []
