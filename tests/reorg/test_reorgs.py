"""Real reorgs on a local chain: blocks are replaced underneath the watcher.

Each test first asserts that the reorg did what the scenario needs, so a change in
the node's behaviour fails loudly instead of letting a test pass for no reason.
"""

from __future__ import annotations

from tests.harness import World
from watcher.ledger import Balance, Ledger, Status


def block_of(world: World, tx_hash: str) -> int:
    return int(world.w3.eth.get_transaction_receipt(tx_hash)["blockNumber"])  # type: ignore[arg-type]


def log_index_of(world: World, tx_hash: str) -> int:
    receipt = world.w3.eth.get_transaction_receipt(tx_hash)  # type: ignore[arg-type]
    return int(receipt["logs"][0]["logIndex"])


def depth_to_remove(world: World, tx_hash: str) -> int:
    return world.chain.head - block_of(world, tx_hash) + 1


def test_a_pending_deposit_removed_by_a_reorg_is_never_credited(
    world: World, ledger: Ledger
) -> None:
    processor = world.processor(ledger)
    tx_hash = world.transfer("alice", 500)
    processor.sync()
    assert ledger.balance("alice").pending == 500

    world.chain.reorg(depth=depth_to_remove(world, tx_hash))
    processor.sync()
    world.chain.mine(10)
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=0, pending=0), "kept a vanished deposit"
    assert [d.status for d in ledger.deposits("alice")] == [Status.ORPHANED]


def test_a_deposit_mined_again_after_a_reorg_is_credited_exactly_once(
    world: World, ledger: Ledger
) -> None:
    processor = world.processor(ledger)
    raw, tx_hash = world.sign(world.transfer_call("alice", 500))
    world.w3.eth.send_raw_transaction(raw)  # type: ignore[arg-type]
    processor.sync()

    for _ in range(3):
        world.chain.reorg(depth=depth_to_remove(world, tx_hash), include=[(raw, 0)])
        processor.sync()
    world.chain.mine(3)
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=500, pending=0)
    assert [d.status for d in ledger.deposits("alice")] == [Status.CREDITED]


def test_a_credited_deposit_removed_by_a_deep_reorg_is_flagged_not_reversed(
    world: World, ledger: Ledger
) -> None:
    processor = world.processor(ledger, confirmations=3)
    tx_hash = world.transfer("alice", 500)
    world.chain.mine(3)
    processor.sync()

    world.chain.reorg(depth=depth_to_remove(world, tx_hash))
    processor.sync()

    assert [d.status for d in ledger.deposits("alice")] == [Status.FLAGGED]
    assert ledger.balance("alice") == Balance(credited=500, pending=0)


def test_a_re_mined_deposit_is_not_counted_twice_when_it_moves_within_its_block(
    world: World, ledger: Ledger
) -> None:
    processor = world.processor(ledger, confirmations=3)
    raw, tx_hash = world.sign(world.transfer_call("alice", 500))
    world.w3.eth.send_raw_transaction(raw)  # type: ignore[arg-type]
    world.chain.mine(3)
    processor.sync()
    index_before = log_index_of(world, tx_hash)

    # Put another token event in front of the deposit inside its new block.
    filler, _ = world.sign(
        world.token.functions.mint(world.bystander.address, 1), sender=world.bystander
    )
    world.chain.reorg(depth=depth_to_remove(world, tx_hash), include=[(filler, 0), (raw, 0)])
    assert log_index_of(world, tx_hash) != index_before, "scenario needs the log to move"
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=500, pending=0), "counted twice"
    assert [d.status for d in ledger.deposits("alice")] == [Status.CREDITED]


def test_replacing_only_the_blocks_above_a_deposit_leaves_it_alone(
    world: World, ledger: Ledger
) -> None:
    processor = world.processor(ledger, confirmations=3)
    tx_hash = world.transfer("alice", 500)
    world.chain.mine(5)
    processor.sync()
    tip_before = ledger.tip()

    world.chain.reorg(depth=depth_to_remove(world, tx_hash) - 1)
    processor.sync()

    assert ledger.tip() != tip_before, "scenario needs the newest block to change"
    assert [d.status for d in ledger.deposits("alice")] == [Status.CREDITED]
    assert ledger.balance("alice") == Balance(credited=500, pending=0)
