"""An in-memory `Chain`, for the cases a real node will not produce on demand."""

from __future__ import annotations

from eth_utils.address import to_checksum_address

from watcher.chain import Block, Transfer

# `RpcChain` returns checksummed addresses, so the fake has to as well.
TOKEN = to_checksum_address("0x" + "11" * 20)
ALICE = to_checksum_address("0x" + "a1" * 20)


def transfer(
    amount: int,
    tx: str = "0x01",
    *,
    to: str = ALICE,
    token: str = TOKEN,
    position: int = 0,
    log_index: int = 0,
) -> Transfer:
    return Transfer(token, to, amount, tx, position, log_index)


class FakeChain:
    def __init__(self) -> None:
        self._fork = 0
        self._blocks: list[tuple[Block, list[Transfer]]] = []
        self.lag = 0
        """How many blocks behind the node reports its head to be."""
        self.missing: set[int] = set()
        """Block numbers the node claims not to have."""
        self.mine()

    def mine(self, *transfers: Transfer, empty: int = 0) -> None:
        """Mine one block holding `transfers`, then `empty` blocks with nothing in them."""
        for contents in [list(transfers), *([[]] * empty)]:
            number = len(self._blocks)
            parent = self._blocks[-1][0].hash if self._blocks else "0x0"
            block = Block(number, f"block-{number}-fork-{self._fork}", parent)
            self._blocks.append((block, contents))

    def reorg(self, depth: int) -> None:
        """Drop the last `depth` blocks. Whatever is mined next is a different branch."""
        del self._blocks[-depth:]
        self._fork += 1

    def head(self) -> int:
        return len(self._blocks) - 1 - self.lag

    def block(self, number: int) -> Block | None:
        if number >= len(self._blocks) or number in self.missing:
            return None
        return self._blocks[number][0]

    def requested_amount(self, tx_hash: str) -> int:
        # The fake models no fees, so every transfer asked for exactly what arrived.
        sent = (t for _, contents in self._blocks for t in contents if t.tx_hash == tx_hash)
        return next(sent).amount

    def transfers(self, block: Block) -> list[Transfer]:
        current, contents = self._blocks[block.number]
        assert current.hash == block.hash, "asked for a block that was replaced"
        return contents
