# Reorg-Safe Deposit Watcher

A token deposit watcher like the one an exchange runs, and the test suite that tries to make it
credit the wrong amount.

The service is deliberately small. The point of the repository is the testing: real chain reorgs,
process crashes, a misbehaving RPC node, hostile tokens, and planted bugs that prove the tests
would notice.

## The money rules under test

1. **Never credit what did not arrive.** Look-alike tokens, fee-taking tokens, "successful"
   transactions that moved nothing.
2. **Never lose a deposit.** Crashes mid-write, RPC errors, a node that falls behind.
3. **Never count a deposit twice.** Re-mined transactions, repeated polls, restarts.
4. **Never reverse a credit silently.** A deep reorg flags the deposit for a person.

## How it works

```mermaid
flowchart LR
    N[(RPC node)] -->|blocks and logs| P[Processor]
    P -->|one transaction per block| L[(SQLite ledger)]
    L --> A[HTTP API]
```

| Status | Meaning | In the balance? |
|---|---|---|
| `pending` | Seen, not yet N confirmations deep | Shown as pending |
| `credited` | N or more confirmations | Yes |
| `orphaned` | A reorg removed it before it was credited | No |
| `flagged` | A reorg removed it after it was credited | Yes, until a person decides |

If a flagged deposit is mined again with the same user and amount, the flag clears by itself.

## Test layers

| Folder | Tests | What it covers | Chain |
|---|---|---|---|
| `tests/unit` | 22 | Threshold edges, lagging node, chain changing mid-sync, ledger atomicity | In-memory fake |
| `tests/integration` | 8 | Deposit flow, confirmations, hostile tokens | anvil |
| `tests/reorg` | 5 | Blocks replaced under the watcher | anvil |
| `tests/crash` | 3 | The real process killed at three points, then restarted | anvil |
| `tests/faults` | 23 | Rate limits, errors, timeouts, dropped and garbled responses, stale node | anvil behind a proxy |
| `tests/api` | 10 | Examples plus requests generated from the OpenAPI schema | none |
| `tests/stateful` | 1 | Random deposits, mining, reorgs and restarts, reconciled against the chain | anvil |

The reasoning behind these layers is in [docs/TEST_STRATEGY.md](docs/TEST_STRATEGY.md).

## Run it

You need [uv](https://docs.astral.sh/uv/) and [Foundry](https://getfoundry.sh/) 1.10.1 or newer
(`anvil` and `forge`, on `PATH` or in `~/.foundry/bin`).

```bash
uv sync
uv run pytest
```

Prove the tests can fail, by switching on each planted bug in turn:

```bash
uv run python scripts/bug_catalogue.py
```

Look harder with many more generated cases (slow):

```bash
HYPOTHESIS_PROFILE=thorough uv run pytest tests/stateful
```

In PowerShell, set `$env:HYPOTHESIS_PROFILE = "thorough"` first.

## Planted bugs

Seven realistic mistakes are built in and off by default. Each has a named test that must fail when
it is switched on, and the CI workflow checks all of them. Four of the seven are caught by one test
layer only. See [docs/BUG_CATALOGUE.md](docs/BUG_CATALOGUE.md).

## Try it by hand

Run these in order, with Foundry on your `PATH`. `anvil`, `watch` and `api` keep running, so give
each its own terminal. The addresses are anvil's public development accounts; never send real funds
to them.

```bash
anvil
```

```bash
forge create contracts/TestToken.sol:TestToken --rpc-url http://127.0.0.1:8545 --unlocked --from 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266 --broadcast --constructor-args "Test Dollar" TUSD
```

```bash
cast send 0x5FbDB2315678afecb367f032d93F642f64180aa3 "mint(address,uint256)" 0x70997970C51812dc3A010C7d01b50e0d17dc79C8 500 --rpc-url http://127.0.0.1:8545 --unlocked --from 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266
```

```bash
cast rpc anvil_mine 3 --rpc-url http://127.0.0.1:8545
```

```bash
uv run python -m watcher watch --rpc-url http://127.0.0.1:8545 --token 0x5FbDB2315678afecb367f032d93F642f64180aa3 --users examples/users.json --db watcher.db --confirmations 3
```

```bash
uv run python -m watcher api --users examples/users.json --db watcher.db
```

Then open <http://127.0.0.1:8000/balances/alice> or <http://127.0.0.1:8000/docs>.

## Known limits

- **One node is trusted.** A node that silently returns an incomplete list of logs cannot be
  detected from that node alone. Production would cross-check a second provider.
- **Catch-up is one block at a time**, with no batching. Fine for tests, slow over mainnet history.
- **One token and one watcher per database.**
- **Local chain only.** anvil's reorgs do not reproduce every behaviour of a public network.
- **Test contracts are not audited** and allow anyone to mint. Do not use any of this with real funds.
