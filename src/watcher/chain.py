"""Read-only view of the chain over JSON-RPC."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Protocol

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
    sender: str
    recipient: str
    amount: int
    tx_hash: str
    position: int  # which of the token's transfers in its transaction, survives a re-mine
    log_index: int  # index within the block, can change on a re-mine


class Chain(Protocol):
    def head(self) -> int: ...

    def block(self, number: int) -> Block | None: ...

    def transfers(self, block: Block) -> list[Transfer]: ...


def _hex(value: bytes) -> str:
    return "0x" + bytes(value).hex()


class RpcChain:
    def __init__(self, url: str, timeout: float = 5.0) -> None:
        provider = Web3.HTTPProvider(
            url,
            request_kwargs={"timeout": timeout},
            exception_retry_configuration=None,  # a failed call should fail the whole poll
        )
        self.w3 = Web3(provider)

    def head(self) -> int:
        return int(self.w3.eth.block_number)

    def block(self, number: int) -> Block | None:
        try:
            raw = self.w3.eth.get_block(number)
        except BlockNotFound:
            return None
        return Block(int(raw["number"]), _hex(raw["hash"]), _hex(raw["parentHash"]))

    def transfers(self, block: Block) -> list[Transfer]:
        # Query by hash so a replacement block can't answer.
        query: FilterParams = {"blockHash": block.hash}  # type: ignore[typeddict-item]
        logs = sorted(self.w3.eth.get_logs(query), key=lambda log: log["logIndex"])

        seen: Counter[tuple[str, str]] = Counter()
        transfers: list[Transfer] = []
        for log in logs:
            topics = [_hex(topic) for topic in log["topics"]]
            # NFT transfers share the signature but have four topics.
            if len(topics) != 3 or topics[0] != TRANSFER_TOPIC or len(log["data"]) != 32:
                continue
            tx_hash = _hex(log["transactionHash"])
            token = to_checksum_address(log["address"])
            # Count this token's transfers only, so other logs can't shift the position.
            position = seen[tx_hash, token]
            seen[tx_hash, token] += 1
            transfers.append(
                Transfer(
                    token=token,
                    sender=to_checksum_address("0x" + topics[1][-40:]),
                    recipient=to_checksum_address("0x" + topics[2][-40:]),
                    amount=int.from_bytes(bytes(log["data"]), "big"),
                    tx_hash=tx_hash,
                    position=position,
                    log_index=int(log["logIndex"]),
                )
            )
        return transfers
