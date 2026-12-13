"""Random deposits, look-alike tokens, mining, reorgs and restarts. The ledger must always match.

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
from typing import Any

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    invariant,
    precondition,
    rule,
    run_state_machine_as_test,
)

from tests.harness import USERS, LocalChain, World
from watcher.chain import TRANSFER_TOPIC
from watcher.ledger import Ledger

CONFIRMATIONS = 3

users = st.sampled_from(USERS)
amounts = st.integers(min_value=1, max_value=10**24)


class Stage:
    """One chain for the whole test, rewound to the same point before each sequence.

    Starting a node and deploying tokens for every sequence would take far longer
    than running the sequence, especially while a failure is being shrunk.
    """

    def __init__(self, chain: LocalChain) -> None:
        self.world = World(chain)
        self.look_alike = self.world.deploy("TestToken", "Test Dollar", "TUSD")
        self.world.fund(self.look_alike)
        self.floor = chain.head  # never reorg away the tokens themselves
        self._snapshot = chain.rpc("evm_snapshot")

    def rewind(self) -> None:
        chain = self.world.chain
        assert chain.rpc("evm_revert", self._snapshot), "could not rewind the chain"
        assert chain.head == self.floor, "rewinding left blocks behind"
        self._snapshot = chain.rpc("evm_snapshot")  # a snapshot can be used only once


@dataclass(frozen=True)
class Sent:
    raw: str
    block: int


class DepositMachine(RuleBasedStateMachine):
    def __init__(self, stage: Stage) -> None:
        super().__init__()
        stage.rewind()
        self.stage = stage
        self.world = stage.world
        self.chain = stage.world.chain
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "ledger.db"
        self.sent: list[Sent] = []
        self._start_watcher()

    def _start_watcher(self) -> None:
        self.ledger = Ledger(self.database)
        self.processor = self.world.processor(self.ledger, confirmations=CONFIRMATIONS)

    def teardown(self) -> None:
        self.ledger.close()
        self.directory.cleanup()

    # --- what can happen ----------------------------------------------------

    @rule(user=users, amount=amounts)
    def deposit(self, user: str, amount: int) -> None:
        self._send(self.world.transfer_call(user, amount))

    @rule(user=users, amount=amounts)
    def send_look_alike_token(self, user: str, amount: int) -> None:
        self._send(self.world.transfer_call(user, amount, self.stage.look_alike))

    def _send(self, call: Any) -> None:
        raw, _ = self.world.sign(call)
        self.world.w3.eth.send_raw_transaction(raw)  # type: ignore[arg-type]
        self.sent.append(Sent(raw, self.chain.head))

    @rule(blocks=st.integers(min_value=1, max_value=4))
    def mine(self, blocks: int) -> None:
        self.chain.mine(blocks)

    @precondition(lambda self: self.chain.head > self.stage.floor)
    @rule(data=st.data(), sync_first=st.booleans(), sync_after=st.booleans())
    def reorg(self, data: st.DataObject, sync_first: bool, sync_after: bool) -> None:
        # Syncing on both sides lines up "the watcher saw it, it vanished, the watcher
        # looked again" far more often than independent random steps would.
        if sync_first:
            self.sync_and_reconcile()
        deepest = min(CONFIRMATIONS - 1, self.chain.head - self.stage.floor)
        depth = data.draw(st.integers(1, deepest), label="depth")
        first_replaced = self.chain.head - depth + 1
        survivors = [s for s in self.sent if s.block < first_replaced]
        replaced = [s for s in self.sent if s.block >= first_replaced]

        # Some replaced deposits are mined again (in nonce order), the rest vanish.
        kept = replaced[: data.draw(st.integers(0, len(replaced)), label="kept")]
        offset = data.draw(st.integers(0, depth - 1), label="offset")
        self.chain.reorg(depth, include=[(s.raw, offset) for s in kept])
        self.sent = survivors + [replace(s, block=first_replaced + offset) for s in kept]
        if sync_after:
            self.sync_and_reconcile()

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


def test_the_ledger_always_matches_the_chain(chain: LocalChain) -> None:
    stage = Stage(chain)
    run_state_machine_as_test(
        lambda: DepositMachine(stage),  # type: ignore[arg-type]  # a factory is accepted
        settings=settings(
            # Sequences are cheap on a rewound chain, so try several times the profile's count.
            max_examples=settings().max_examples * 4,
            stateful_step_count=30,
            deadline=None,
            suppress_health_check=[HealthCheck.too_slow],
        ),
    )
