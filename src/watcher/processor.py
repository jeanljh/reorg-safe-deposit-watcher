"""Turns blocks into deposits, and deposits into balances."""

from __future__ import annotations

from collections.abc import Mapping

from eth_utils.address import to_checksum_address

from watcher.chain import Block, Chain, Transfer
from watcher.crashpoints import crash_point
from watcher.ledger import Deposit, Ledger


class ChainUnavailable(Exception):
    """The node contradicted itself. Nothing was changed, so try again later."""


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
        """`addresses` maps user id to deposit address."""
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
        head = self.chain.head()
        self._handle_reorg(head)
        self._ingest(head)
        self._credit()

    def _handle_reorg(self, head: int) -> None:
        tip = self.ledger.tip()
        if tip is None:
            return
        # Compare at the node's head, so a lagging node doesn't look like a reorg.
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
            self._roll_back(number)

    def _roll_back(self, number: int) -> None:
        with self.ledger.transaction():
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
                return  # chain moved under us, the next sync rolls back
            self._save_block(block, self._deposits_in(block))
            number += 1

    def _deposits_in(self, block: Block) -> list[Deposit]:
        return [
            self._to_deposit(block, user, transfer)
            for transfer in self.chain.transfers(block)
            if (user := self._user_for(transfer)) is not None
        ]

    def _user_for(self, transfer: Transfer) -> str | None:
        # Zero-value transfers are free to send and used for address poisoning.
        if transfer.token != self.token or transfer.amount == 0:
            return None
        return self.users.get(transfer.recipient)

    def _to_deposit(self, block: Block, user: str, transfer: Transfer) -> Deposit:
        return Deposit(
            tx_hash=transfer.tx_hash,
            position=transfer.position,
            user_id=user,
            amount=transfer.amount,
            block_number=block.number,
            block_hash=block.hash,
        )

    def _save_block(self, block: Block, deposits: list[Deposit]) -> None:
        # The block and its deposits are committed together or not at all.
        with self.ledger.transaction():
            self.ledger.record_block(block.number, block.hash)
            if deposits:
                crash_point("mid_block_commit")
            for deposit in deposits:
                self.ledger.save_deposit(deposit)
        if deposits:
            crash_point("after_block_commit")

    def _credit(self) -> None:
        tip = self.ledger.tip()
        if tip is not None:
            crash_point("before_credit")
            # Count depth from blocks we have verified, not from the node's head.
            self.ledger.credit_up_to(tip[0] - self.confirmations + 1)
