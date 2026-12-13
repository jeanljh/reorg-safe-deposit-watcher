"""Random deposits, mining, reorgs and restarts. The ledger must always match the chain.

Hypothesis invents the sequences and, when one fails, shrinks it to the shortest
sequence that still fails. The oracle is the chain itself, queried directly, so it
shares no code with the watcher.

Reorgs here are shallower than the confirmation depth, which is the range the
watcher promises to handle without help. Deeper ones are covered in `tests/reorg`.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from tests.harness import USERS, LocalChain, World
from watcher.chain import TRANSFER_TOPIC
from watcher.ledger import Ledger

CONFIRMATIONS = 3


@dataclass(frozen=True)
class Sent:
    raw: str
    block: int


class DepositMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.chain = LocalChain()
        self.world = World(self.chain)
        self.floor = self.chain.head  # never reorg away the token itself
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "ledger.db"
        self.sent: list[Sent] = []
        self._start_watcher()

    def _start_watcher(self) -> None:
        self.ledger = Ledger(self.database)
        self.processor = self.world.processor(self.ledger, confirmations=CONFIRMATIONS)

    def teardown(self) -> None:
        self.ledger.close()
        self.chain.close()
        self.directory.cleanup()

    # --- what can happen ----------------------------------------------------

    @rule(user=st.sampled_from(USERS), amount=st.integers(min_value=1, max_value=10**24))
    def deposit(self, user: str, amount: int) -> None:
        raw, _ = self.world.sign(self.world.transfer_call(user, amount))
        self.world.w3.eth.send_raw_transaction(raw)  # type: ignore[arg-type]
        self.sent.append(Sent(raw, self.chain.head))

    @rule(blocks=st.integers(min_value=1, max_value=4))
    def mine(self, blocks: int) -> None:
        self.chain.mine(blocks)

    @precondition(lambda self: self.chain.head > self.floor)
    @rule(data=st.data())
    def reorg(self, data: st.DataObject) -> None:
        deepest = min(CONFIRMATIONS - 1, self.chain.head - self.floor)
        depth = data.draw(st.integers(1, deepest), label="depth")
        first_replaced = self.chain.head - depth + 1
        survivors = [s for s in self.sent if s.block < first_replaced]
        replaced = [s for s in self.sent if s.block >= first_replaced]

        # Some replaced deposits are mined again (in nonce order), the rest vanish.
        kept = replaced[: data.draw(st.integers(0, len(replaced)), label="kept")]
        offset = data.draw(st.integers(0, depth - 1), label="offset")
        self.chain.reorg(depth, include=[(s.raw, offset) for s in kept])
        self.sent = survivors + [replace(s, block=first_replaced + offset) for s in kept]

    @rule()
    def restart_watcher(self) -> None:
        self.ledger.close()
        self._start_watcher()

    @rule()
    def sync_and_reconcile(self) -> None:
        self.processor.sync()

        deep_enough = self.chain.head - CONFIRMATIONS + 1
        for user in USERS:
            balance = self.ledger.balance(user)
            assert balance.credited == self.on_chain(user, deep_enough), f"{user}: credited"
            assert balance.credited + balance.pending == self.on_chain(user, self.chain.head), (
                f"{user}: credited plus pending"
            )

    # --- what must always hold, even between syncs ---------------------------

    @invariant()
    def never_credits_more_than_the_chain_holds(self) -> None:
        for user in USERS:
            assert self.ledger.balance(user).credited <= self.on_chain(user, self.chain.head)

    def on_chain(self, user: str, up_to_block: int) -> int:
        logs = self.world.w3.eth.get_logs(
            {
                "fromBlock": 0,
                "toBlock": up_to_block,
                "address": self.world.token.address,
                "topics": [
                    TRANSFER_TOPIC,
                    None,
                    "0x" + self.world.addresses[user][2:].lower().rjust(64, "0"),
                ],
            }
        )
        return sum(int.from_bytes(bytes(log["data"]), "big") for log in logs)


DepositMachine.TestCase.settings = settings(
    stateful_step_count=25,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)

TestReconciliation = DepositMachine.TestCase
