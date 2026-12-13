"""Processor rules, against an in-memory chain."""

from __future__ import annotations

import pytest

from tests.unit.fake_chain import ALICE, TOKEN, FakeChain, transfer
from watcher.chain import Transfer
from watcher.ledger import Balance, Ledger, Status
from watcher.processor import ChainUnavailable, Processor


def make_processor(chain: FakeChain, ledger: Ledger, confirmations: int = 3) -> Processor:
    return Processor(
        chain, ledger, token=TOKEN, addresses={"alice": ALICE}, confirmations=confirmations
    )


@pytest.mark.parametrize("confirmations", [2, 3, 12])
def test_credit_happens_at_the_threshold_and_not_one_block_earlier(
    ledger: Ledger, confirmations: int
) -> None:
    chain = FakeChain()
    processor = make_processor(chain, ledger, confirmations)

    chain.mine(transfer(100), empty=confirmations - 2)  # one confirmation short
    processor.sync()
    assert ledger.balance("alice") == Balance(credited=0, pending=100), "credited too early"

    chain.mine()
    processor.sync()
    assert ledger.balance("alice") == Balance(credited=100, pending=0)


def test_one_confirmation_credits_as_soon_as_the_block_is_seen(ledger: Ledger) -> None:
    chain = FakeChain()
    chain.mine(transfer(100))

    make_processor(chain, ledger, confirmations=1).sync()

    assert ledger.balance("alice") == Balance(credited=100, pending=0)


@pytest.mark.parametrize(
    "ignored",
    [
        pytest.param(transfer(0, "0x02"), id="zero-value"),
        pytest.param(transfer(100, "0x02", to="0x" + "ee" * 20), id="not-our-address"),
        pytest.param(transfer(100, "0x02", token="0x" + "22" * 20), id="another-token"),
    ],
)
def test_transfers_that_are_not_deposits_are_ignored(ledger: Ledger, ignored: Transfer) -> None:
    chain = FakeChain()
    # A real deposit in the same block proves the block was actually read.
    chain.mine(transfer(5, "0x01"), ignored, empty=5)

    make_processor(chain, ledger).sync()

    assert [d.tx_hash for d in ledger.deposits("alice")] == ["0x01"]


def test_a_lagging_node_is_not_mistaken_for_a_reorg(ledger: Ledger) -> None:
    chain = FakeChain()
    chain.mine(transfer(100), empty=4)
    processor = make_processor(chain, ledger)
    processor.sync()

    chain.lag = 4  # e.g. a load balancer switched to a node that is behind
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=100, pending=0)
    assert [d.status for d in ledger.deposits("alice")] == [Status.CREDITED]


def test_a_reorg_deeper_than_everything_stored_rebuilds_from_the_start(ledger: Ledger) -> None:
    chain = FakeChain()
    chain.mine(transfer(100, "0xaa"))
    processor = make_processor(chain, ledger)
    processor.sync()

    chain.reorg(depth=2)  # takes the first block too
    chain.mine()
    chain.mine(transfer(70, "0xbb"), empty=3)
    processor.sync()

    assert ledger.balance("alice") == Balance(credited=70, pending=0)
    assert {d.tx_hash: d.status for d in ledger.deposits("alice")} == {
        "0xaa": Status.ORPHANED,
        "0xbb": Status.CREDITED,
    }


def test_a_chain_that_changes_mid_sync_is_not_stitched_together(ledger: Ledger) -> None:
    chain = FakeChain()
    chain.mine(empty=2)
    processor = make_processor(chain, ledger)
    processor.sync()
    chain.mine(transfer(100, "0xaa"), empty=2)

    # The reorg lands after the processor has already checked its stored blocks.
    original_block = chain.block

    def reorg_on_first_new_block(number: int):  # type: ignore[no-untyped-def]
        if number == 4:
            chain.block = original_block  # type: ignore[method-assign]
            chain.reorg(depth=5)
            chain.mine(empty=6)
        return original_block(number)

    chain.block = reorg_on_first_new_block  # type: ignore[method-assign]
    processor.sync()
    assert ledger.tip() == (3, "block-3-fork-0"), "a block from another branch was appended"

    processor.sync()
    assert ledger.tip() == (chain.head(), f"block-{chain.head()}-fork-1")
    assert ledger.balance("alice") == Balance(credited=0, pending=0)


def test_a_node_with_a_hole_in_its_history_changes_nothing(ledger: Ledger) -> None:
    chain = FakeChain()
    chain.mine(transfer(100), empty=3)
    processor = make_processor(chain, ledger)
    processor.sync()
    before = (ledger.tip(), ledger.deposits("alice"))

    chain.missing = {chain.head()}
    with pytest.raises(ChainUnavailable):
        processor.sync()

    assert (ledger.tip(), ledger.deposits("alice")) == before


def test_confirmations_below_one_are_rejected(ledger: Ledger) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        make_processor(FakeChain(), ledger, confirmations=0)
