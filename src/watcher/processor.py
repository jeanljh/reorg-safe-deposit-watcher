"""Turns blocks into deposits, and deposits into balances."""

from __future__ import annotations

from collections.abc import Mapping

from eth_utils.address import to_checksum_address

from watcher.bugs import planted
from watcher.chain import Block, Chain, Transfer
from watcher.crashpoints import crash_point
from watcher.ledger import Deposit, Ledger


class ChainUnavailable(Exception):
    """The node gave an inconsistent answer. Nothing was changed; try again later."""


class Processor:
    def __init__(
        self,
        chain: Chain,
        ledger: Ledger,
        *,
        token: str,
        addresses: Mapping[str, str],
        confirmations: int,
        start_block: int = 0,
    ) -> None:
        """`addresses` maps each user id to that user's deposit address."""
        if confirmations < 1:
            raise ValueError("confirmations must be at least 1")
        self.chain = chain
        self.ledger = ledger
        self.token = to_checksum_address(token)
        self.users: dict[str, str] = {
            to_checksum_address(address): user for user, address in addresses.items()
        }
        self.confirmations = confirmations
        self.start_block = start_block

    def sync(self) -> None:
        """Catch up with the node, then credit whatever is now deep enough."""
        head = self.chain.head()
        self._roll_back_replaced_blocks(head)
        self._ingest(head)
        self._credit()

    def _roll_back_replaced_blocks(self, head: int) -> None:
        """Find the newest stored block the node still agrees with, and forget the rest."""
        tip = self.ledger.tip()
        if tip is None:
            return
        # A node behind the watcher is compared at its own head. If that block matches,
        # the node is lagging, not reorged, and nothing is thrown away.
        newest = min(tip[0], head)
        number = newest
        while (stored := self.ledger.block_hash(number)) is not None:
            block = self.chain.block(number)
            if block is None:
                raise ChainUnavailable(f"node reports head {head} but has no block {number}")
            if block.hash == stored:
                break
            number -= 1
        if number < newest:
            with self.ledger.transaction():
                if planted("keep_reorged_deposits"):
                    self.ledger.forget_blocks_above(number)
                else:
                    self.ledger.rollback_above(number)

    def _ingest(self, head: int) -> None:
        tip = self.ledger.tip()
        number = self.start_block if tip is None else tip[0] + 1
        while number <= head:
            block = self.chain.block(number)
            if block is None:
                return
            parent = self.ledger.block_hash(number - 1)
            if parent is not None and block.parent_hash != parent:
                return  # the chain moved under us: the next sync rolls back first
            self._save_block(block, self._deposits_in(block))
            number += 1

    def _save_block(self, block: Block, deposits: list[Deposit]) -> None:
        advance_early = planted("advance_before_saving")
        if advance_early:
            with self.ledger.transaction():
                self.ledger.record_block(block.number, block.hash)

        # One transaction: a block counts as processed only if its deposits are saved.
        with self.ledger.transaction():
            if not advance_early:
                self.ledger.record_block(block.number, block.hash)
            if deposits:
                crash_point("mid_block_commit")
            for deposit in deposits:
                self.ledger.save_deposit(deposit)
        if deposits:
            crash_point("after_block_commit")

    def _deposits_in(self, block: Block) -> list[Deposit]:
        deposits = []
        for transfer in self._transfers(block):
            user = self.users.get(transfer.recipient)
            # Zero-value transfers are free to send and used for address poisoning.
            if user is None or transfer.amount == 0:
                continue
            if transfer.token != self.token and not planted("accept_any_token"):
                continue

            position, amount = transfer.position, transfer.amount
            if planted("identify_by_block_log_index"):
                position = transfer.log_index
            if planted("credit_requested_amount"):
                amount = self.chain.requested_amount(transfer.tx_hash)
            deposits.append(
                Deposit(
                    tx_hash=transfer.tx_hash,
                    position=position,
                    user_id=user,
                    amount=amount,
                    block_number=block.number,
                    block_hash=block.hash,
                )
            )
        return deposits

    def _transfers(self, block: Block) -> list[Transfer]:
        try:
            return self.chain.transfers(block)
        except Exception:
            if planted("skip_block_on_rpc_error"):
                return []
            raise

    def _credit(self) -> None:
        tip = self.ledger.tip()
        if tip is not None:
            crash_point("before_credit")
            # Depth is measured on the watcher's own verified chain, not the node's claimed head.
            depth = 1 if planted("credit_before_confirmed") else self.confirmations
            self.ledger.credit_up_to(tip[0] - depth + 1)
