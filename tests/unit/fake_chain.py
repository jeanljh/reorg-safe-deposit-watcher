"""In-memory chain, for cases a real node won't produce on demand."""

from __future__ import annotations

from eth_utils.address import to_checksum_address

from watcher.chain import Block, Transfer

# checksummed, like RpcChain returns them
TOKEN = to_checksum_address("0x" + "11" * 20)
ALICE = to_checksum_address("0x" + "a1" * 20)
BOB = to_checksum_address("0x" + "b0" * 20)
OUTSIDER = to_checksum_address("0x" + "c3" * 20)


def transfer(
    amount: int,
    tx: str = "0x01",
    *,
    sender: str = OUTSIDER,
    to: str = ALICE,
    token: str = TOKEN,
    position: int = 0,
    log_index: int = 0,
) -> Transfer:
    return Transfer(token, sender, to, amount, tx, position, log_index)


class FakeChain:
    def __init__(self) -> None:
        self._fork = 0
        self._blocks: list[tuple[Block, list[Transfer]]] = []
        self.lag = 0  # how far behind the reported head is
        self.missing: set[int] = set()  # blocks the node says it doesn't have
        self.mine()

    def mine(self, *transfers: Transfer, empty: int = 0) -> None:
        """One block with `transfers`, then `empty` blocks."""
        for contents in [list(transfers), *([[]] * empty)]:
            number = len(self._blocks)
            parent = self._blocks[-1][0].hash if self._blocks else "0x0"
            block = Block(number, f"block-{number}-fork-{self._fork}", parent)
            self._blocks.append((block, contents))

    def reorg(self, depth: int) -> None:
        del self._blocks[-depth:]
        self._fork += 1

    def head(self) -> int:
        return len(self._blocks) - 1 - self.lag

    def block(self, number: int) -> Block | None:
        if number >= len(self._blocks) or number in self.missing:
            return None
        return self._blocks[number][0]

    def transfers(self, block: Block) -> list[Transfer]:
        current, contents = self._blocks[block.number]
        assert current.hash == block.hash, "asked for a block that was replaced"
        return contents
