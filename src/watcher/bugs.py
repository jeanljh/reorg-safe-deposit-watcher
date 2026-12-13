"""Deliberate mistakes, used to check that the tests notice them.

Pick one with WATCHER_BUG=<name>. Nothing is switched on by default.
"""

from __future__ import annotations

import os
from dataclasses import replace
from typing import NamedTuple

from eth_typing import HexStr

from watcher.chain import Block, RpcChain, Transfer
from watcher.crashpoints import crash_point
from watcher.ledger import Deposit
from watcher.processor import Processor

ENV_VAR = "WATCHER_BUG"


class CreditsTooEarly(Processor):
    def _credit(self) -> None:
        self.confirmations = 1
        super()._credit()


class KeepsReorgedDeposits(Processor):
    def _roll_back(self, number: int) -> None:
        with self.ledger.transaction():
            self.ledger.forget_blocks_above(number)


class KeysByBlockLogIndex(Processor):
    def _to_deposit(self, block: Block, user: str, transfer: Transfer) -> Deposit:
        return replace(super()._to_deposit(block, user, transfer), position=transfer.log_index)


class AcceptsAnyToken(Processor):
    def _user_for(self, transfer: Transfer) -> str | None:
        return super()._user_for(replace(transfer, token=self.token))


class CreditsRequestedAmount(Processor):
    def _to_deposit(self, block: Block, user: str, transfer: Transfer) -> Deposit:
        deposit = super()._to_deposit(block, user, transfer)
        if not isinstance(self.chain, RpcChain):
            return deposit  # the unit tests' fake chain has no calldata
        tx = self.chain.w3.eth.get_transaction(HexStr(transfer.tx_hash))
        # transfer(address,uint256): the amount is the second argument
        return replace(deposit, amount=int.from_bytes(bytes(tx["input"])[36:68], "big"))


class MarksBlockDoneFirst(Processor):
    def _save_block(self, block: Block, deposits: list[Deposit]) -> None:
        with self.ledger.transaction():
            self.ledger.record_block(block.number, block.hash)
        if deposits:
            crash_point("mid_block_commit")
        with self.ledger.transaction():
            for deposit in deposits:
                self.ledger.save_deposit(deposit)
        if deposits:
            crash_point("after_block_commit")


class SkipsBlockOnRpcError(Processor):
    def _deposits_in(self, block: Block) -> list[Deposit]:
        try:
            return super()._deposits_in(block)
        except Exception:
            return []


class Bug(NamedTuple):
    processor: type[Processor]
    summary: str


BUGS: dict[str, Bug] = {
    "credit_before_confirmed": Bug(CreditsTooEarly, "Credits a deposit as soon as it is seen"),
    "keep_reorged_deposits": Bug(KeepsReorgedDeposits, "Keeps deposits a reorg removed"),
    "identify_by_block_log_index": Bug(
        KeysByBlockLogIndex, "Identifies a deposit by its place in the block"
    ),
    "accept_any_token": Bug(AcceptsAnyToken, "Accepts a transfer of any token"),
    "credit_requested_amount": Bug(
        CreditsRequestedAmount, "Credits what was sent, not what arrived"
    ),
    "advance_before_saving": Bug(
        MarksBlockDoneFirst, "Marks a block done before saving its deposits"
    ),
    "skip_block_on_rpc_error": Bug(SkipsBlockOnRpcError, "Treats a failed log query as empty"),
}


def processor_class() -> type[Processor]:
    """The real processor, or the broken one named in WATCHER_BUG."""
    name = os.environ.get(ENV_VAR)
    if not name:
        return Processor
    if name not in BUGS:
        # A typo must not quietly run the correct code.
        raise ValueError(f"unknown bug in {ENV_VAR}: {name}")
    return BUGS[name].processor
