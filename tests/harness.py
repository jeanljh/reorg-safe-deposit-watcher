"""A private local chain per test, plus the actions a test performs on it."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from eth_account import Account
from eth_typing import HexStr
from eth_utils.crypto import keccak
from web3 import Web3
from web3.contract import Contract
from web3.exceptions import TransactionNotFound
from web3.types import RPCEndpoint

from watcher.chain import RpcChain
from watcher.ledger import Ledger
from watcher.processor import Processor

ROOT = Path(__file__).resolve().parents[1]
USERS = ("alice", "bob")


def find_tool(name: str) -> str:
    """Locate a Foundry binary: `<NAME>_BIN`, then PATH, then Foundry's own folder."""
    found = (
        os.environ.get(f"{name.upper()}_BIN")
        or shutil.which(name)
        or shutil.which(name, path=str(Path.home() / ".foundry" / "bin"))
    )
    if not found:
        raise RuntimeError(f"{name} not found: install Foundry or set {name.upper()}_BIN")
    return found


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class LocalChain:
    """An `anvil` process. Each transaction is mined into its own block at once."""

    def __init__(self) -> None:
        port = free_port()
        self.url = f"http://127.0.0.1:{port}"
        self._process = subprocess.Popen(
            [find_tool("anvil"), "--port", str(port), "--order", "fifo", "--silent"],
            stdout=subprocess.DEVNULL,
        )
        self.w3 = Web3(Web3.HTTPProvider(self.url))
        self._wait_until_ready()

    def _wait_until_ready(self, timeout: float = 15.0) -> None:
        deadline = time.monotonic() + timeout
        while not self.w3.is_connected():
            if self._process.poll() is not None or time.monotonic() > deadline:
                self.close()
                raise RuntimeError("anvil did not start")
            time.sleep(0.02)

    def close(self) -> None:
        self._process.terminate()
        self._process.wait(timeout=10)

    def rpc(self, method: str, *params: Any) -> Any:
        response = self.w3.provider.make_request(RPCEndpoint(method), list(params))
        if "error" in response:
            raise RuntimeError(f"{method} failed: {response['error']}")
        return response.get("result")

    @property
    def head(self) -> int:
        return int(self.w3.eth.block_number)

    def mine(self, blocks: int = 1) -> None:
        self.rpc("anvil_mine", hex(blocks))

    def reorg(self, depth: int, include: Sequence[tuple[str, int]] = ()) -> None:
        """Replace the last `depth` blocks. The chain keeps the same height.

        `include` places signed transactions into the new blocks as
        `(raw_transaction, block_offset)`, where offset 0 is the first replaced block.
        Everything that was in the old blocks is otherwise gone.
        """
        self.rpc("anvil_reorg", depth, [list(item) for item in include])
        # anvil silently drops a transaction that is invalid on the new branch,
        # for example one whose sender was only funded in a replaced block.
        for raw, _ in include:
            try:
                self.w3.eth.get_transaction_receipt(Web3.keccak(hexstr=HexStr(raw)))
            except TransactionNotFound as error:
                raise RuntimeError("a transaction was left out of the new branch") from error


class World:
    """A deployed token, a funded depositor and two users with deposit addresses.

    `bystander` is a second funded account, for transactions that are not deposits.
    """

    def __init__(self, chain: LocalChain) -> None:
        self.chain = chain
        self.w3 = chain.w3
        self.owner = self.w3.eth.accounts[0]
        # Keys are derived at run time from public labels, so the repository holds none.
        self.depositor = Account.from_key(keccak(text="depositor"))
        self.bystander = Account.from_key(keccak(text="bystander"))
        for account in (self.depositor, self.bystander):
            chain.rpc("anvil_setBalance", account.address, hex(10**20))
        self.addresses = {
            user: Account.from_key(keccak(text=f"deposit:{user}")).address for user in USERS
        }
        self.token = self.deploy("TestToken", "Test Dollar", "TUSD")
        self.fund(self.token)

    def deploy(self, name: str, *args: Any) -> Contract:
        artifact = json.loads((ROOT / "out" / f"{name}.sol" / f"{name}.json").read_text("utf-8"))
        factory = self.w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"]["object"])
        tx_hash = factory.constructor(*args).transact({"from": self.owner})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        deployed = self.w3.eth.contract(address=receipt["contractAddress"], abi=artifact["abi"])
        return cast(Contract, deployed)

    def fund(self, token: Contract, amount: int = 10**30) -> None:
        tx_hash = token.functions.mint(self.depositor.address, amount).transact(
            {"from": self.owner}
        )
        self.w3.eth.wait_for_transaction_receipt(tx_hash)

    def sign(self, call: Any, sender: Any = None) -> tuple[str, str]:
        """Sign a contract call without sending it. Returns `(raw, tx_hash)`."""
        sender = sender or self.depositor
        tx = call.build_transaction(
            {
                "from": sender.address,
                "nonce": self.w3.eth.get_transaction_count(sender.address),
                "gas": 500_000,
                "maxFeePerGas": self.w3.to_wei(100, "gwei"),
                "maxPriorityFeePerGas": self.w3.to_wei(1, "gwei"),
                "chainId": self.w3.eth.chain_id,
            }
        )
        signed = sender.sign_transaction(tx)
        return "0x" + signed.raw_transaction.hex(), "0x" + signed.hash.hex()

    def send(self, call: Any) -> str:
        """Sign, send and mine a contract call from the depositor."""
        raw, tx_hash = self.sign(call)
        self.w3.eth.send_raw_transaction(raw)  # type: ignore[arg-type]
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)  # type: ignore[arg-type]
        assert receipt["status"] == 1, "test transaction reverted"
        return tx_hash

    def transfer_call(self, to: str, amount: int, token: Contract | None = None) -> Any:
        """`to` is a user name or an address."""
        token = token or self.token
        return token.functions.transfer(self.addresses.get(to, to), amount)

    def transfer(self, to: str, amount: int, token: Contract | None = None) -> str:
        return self.send(self.transfer_call(to, amount, token))

    def processor(
        self,
        ledger: Ledger,
        *,
        confirmations: int = 3,
        url: str | None = None,
        token: Contract | None = None,
        rpc_timeout: float = 5.0,
    ) -> Processor:
        return Processor(
            RpcChain(url or self.chain.url, rpc_timeout),
            ledger,
            token=(token or self.token).address,
            addresses=self.addresses,
            confirmations=confirmations,
        )

    def balance_on_chain(self, user: str, token: Contract | None = None) -> int:
        token = token or self.token
        return int(token.functions.balanceOf(self.addresses[user]).call())
