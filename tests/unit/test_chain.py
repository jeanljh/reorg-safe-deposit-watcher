from __future__ import annotations

from typing import Any

import pytest
from eth_utils.address import to_checksum_address
from hexbytes import HexBytes

from watcher.chain import TRANSFER_TOPIC, Block, RpcChain

TOKEN = to_checksum_address("0x" + "11" * 20)
OTHER = to_checksum_address("0x" + "22" * 20)


def log(index: int, address: str, topics: list[HexBytes]) -> dict[str, Any]:
    return {
        "address": address,
        "topics": topics,
        "data": HexBytes((5).to_bytes(32)),
        "transactionHash": HexBytes(b"\xaa" * 32),
        "logIndex": index,
    }


def test_other_logs_in_a_transaction_do_not_shift_a_deposits_position(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    word = HexBytes(b"\x00" * 12 + b"\x33" * 20)
    transfer = [HexBytes(TRANSFER_TOPIC), word, word]
    logs = [
        log(0, OTHER, [HexBytes(b"\x01" * 32)]),  # some other event
        log(1, OTHER, transfer),  # another token
        log(2, TOKEN, transfer),
        log(3, TOKEN, []),  # anonymous event
        log(4, TOKEN, transfer),
    ]
    chain = RpcChain("http://127.0.0.1:9")
    monkeypatch.setattr(chain.w3.eth, "get_logs", lambda query: logs)

    found = chain.transfers(Block(1, "0x01", "0x00"))

    assert [(t.token, t.position) for t in found] == [(OTHER, 0), (TOKEN, 0), (TOKEN, 1)]
