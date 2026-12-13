"""Read-only view of the chain over JSON-RPC."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from eth_typing import HexStr
from eth_utils.address import to_checksum_address
from eth_utils.crypto import keccak
from web3 import Web3
from web3.exceptions import BlockNotFound
from web3.types import FilterParams

TRANSFER_TOPIC = "0x" + keccak(text="Transfer(address,address,uint256)").hex()


@dataclass(frozen=True)
class Block:
    number: int
    hash: str
    parent_hash: str


@dataclass(frozen=True)
class Transfer:
    token: str
    recipient: str
    amount: int
    tx_hash: str
    position: int
    """Index among the logs of its own transaction. Survives a re-mine."""
    log_index: int
    """Index among all logs of the block. Changes when the block around it changes."""


class Chain(Protocol):
    """What the processor needs from a node. Tests substitute an in-memory fake."""

    def head(self) -> int: ...

    def block(self, number: int) -> Block | None: ...

    def transfers(self, block: Block) -> list[Transfer]: ...

    def requested_amount(self, tx_hash: str) -> int:
        """What a `transfer` call asked to send. Only a planted bug relies on it."""
        ...


def _hex(value: bytes) -> str:
    return "0x" + bytes(value).hex()


class RpcChain:
    """`Chain` backed by a real node.

    web3's built-in retries are off, so every RPC failure reaches the watcher,
    which retries on its next poll without having saved anything partial.
    """

    def __init__(self, url: str, timeout: float = 5.0) -> None:
        provider = Web3.HTTPProvider(
            url,
            request_kwargs={"timeout": timeout},
            exception_retry_configuration=None,
        )
        self.w3 = Web3(provider)

    def head(self) -> int:
        return int(self.w3.eth.block_number)

    def requested_amount(self, tx_hash: str) -> int:
        # `transfer(address,uint256)`: 4-byte selector, then the address, then the amount.
        data = bytes(self.w3.eth.get_transaction(HexStr(tx_hash))["input"])
        return int.from_bytes(data[36:68], "big")

    def block(self, number: int) -> Block | None:
        try:
            raw = self.w3.eth.get_block(number)
        except BlockNotFound:
            return None
        return Block(int(raw["number"]), _hex(raw["hash"]), _hex(raw["parentHash"]))

    def transfers(self, block: Block) -> list[Transfer]:
        # Ask by hash, not number, so the answer cannot come from a replacement block.
        query: FilterParams = {"blockHash": block.hash}  # type: ignore[typeddict-item]
        logs = sorted(self.w3.eth.get_logs(query), key=lambda log: log["logIndex"])

        seen: Counter[str] = Counter()
        transfers: list[Transfer] = []
        for log in logs:
            tx_hash = _hex(log["transactionHash"])
            position = seen[tx_hash]
            seen[tx_hash] += 1

            topics = [_hex(topic) for topic in log["topics"]]
            # An NFT transfer has the same signature but a fourth topic and no data.
            if len(topics) != 3 or topics[0] != TRANSFER_TOPIC or len(log["data"]) != 32:
                continue
            transfers.append(
                Transfer(
                    token=to_checksum_address(log["address"]),
                    recipient=to_checksum_address("0x" + topics[2][-40:]),
                    amount=int.from_bytes(bytes(log["data"]), "big"),
                    tx_hash=tx_hash,
                    position=position,
                    log_index=int(log["logIndex"]),
                )
            )
        return transfers
