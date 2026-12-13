from __future__ import annotations

from typing import Any

import pytest
from eth_utils.address import to_checksum_address

from tests.unit.fake_chain import ALICE, BOB, TOKEN, FakeChain, transfer
from watcher.bugs import processor_class
from watcher.chain import Transfer
from watcher.ledger import Balance, Ledger, Status
from watcher.processor import ChainUnavailable, Processor


def make_processor(chain: FakeChain, ledger: Ledger, confirmations: int = 3) -> Processor:
    return processor_class()(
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
    # the real deposit proves the block was read
    chain.mine(transfer(5, "0x01"), ignored, empty=5)

    make_processor(chain, ledger).sync()

    assert [d.tx_hash for d in ledger.deposits("alice")] == ["0x01"]


def test_a_lagging_node_is_not_mistaken_for_a_reorg(ledger: Ledger) -> None:
    chain = FakeChain()
    chain.mine(transfer(100), empty=4)
    processor = make_processor(chain, ledger)
    processor.sync()

    chain.lag = 4  # e.g. a load balancer switched to a slower node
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

    # reorg hits after the stored blocks were checked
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


@pytest.mark.parametrize("sender", [ALICE, BOB], ids=["to-itself", "from-another"])
def test_moves_between_deposit_addresses_are_not_deposits(ledger: Ledger, sender: str) -> None:
    chain = FakeChain()
    chain.mine(transfer(100, "0x01"), transfer(100, "0x02", sender=sender), empty=5)
    addresses = {"alice": ALICE, "bob": BOB}
    processor = processor_class()(chain, ledger, token=TOKEN, addresses=addresses, confirmations=3)

    processor.sync()

    assert [d.tx_hash for d in ledger.deposits("alice")] == ["0x01"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        pytest.param({"confirmations": 0}, "at least 1", id="no-confirmations"),
        pytest.param({"start_block": -1}, "negative", id="negative-start"),
        pytest.param(
            {"addresses": {"alice": ALICE, "bob": ALICE.lower()}},
            "share",
            id="shared-address",
        ),
        pytest.param(
            {"addresses": {"alice": ALICE.replace("A1", "a1", 1)}}, "typo", id="bad-checksum"
        ),
        pytest.param({"token": "0x1234"}, "Unknown format", id="short-token"),
    ],
)
def test_bad_settings_are_rejected(ledger: Ledger, change: dict[str, Any], message: str) -> None:
    settings: dict[str, Any] = {"token": TOKEN, "addresses": {"alice": ALICE}, "confirmations": 3}

    with pytest.raises(ValueError, match=message):
        processor_class()(FakeChain(), ledger, **(settings | change))


def test_a_ledger_belongs_to_one_token(ledger: Ledger) -> None:
    make_processor(FakeChain(), ledger)
    other = to_checksum_address("0x" + "22" * 20)

    with pytest.raises(ValueError, match="holds deposits of token"):
        processor_class()(
            FakeChain(), ledger, token=other, addresses={"alice": ALICE}, confirmations=3
        )
