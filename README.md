# Reorg-Safe Deposit Watcher

[![CI](https://github.com/jeanljh/reorg-safe-deposit-watcher/actions/workflows/ci.yml/badge.svg)](https://github.com/jeanljh/reorg-safe-deposit-watcher/actions/workflows/ci.yml)

A small exchange-style deposit watcher, and the tests that try to make it credit the wrong amount.

**Tested against:** chain reorgs, process crashes, a flaky RPC node and hostile tokens.

## What must never happen

- Crediting money that didn't arrive
- Losing a deposit
- Counting a deposit twice
- Silently reversing a credit

## How it works

```mermaid
flowchart LR
    N[(RPC node)] --> P[Processor] --> L[(SQLite)] --> A[HTTP API]
```

A deposit is `pending` until it has N confirmations, then `credited`. A reorg makes it `orphaned`,
or `flagged` for review if it was already credited.

## Tests

| Folder | Tests | Covers |
|---|---|---|
| `unit` | 36 | thresholds, lagging node, ledger atomicity, bad settings |
| `integration` | 9 | confirmations, hostile tokens, internal moves |
| `reorg` | 5 | blocks replaced on a real chain |
| `crash` | 3 | process killed mid-write |
| `faults` | 23 | timeouts, errors, rate limits, bad data |
| `api` | 10 | examples and schema-generated requests |
| `stateful` | 1 | random sequences checked against the chain |

## Quick start

Needs [uv](https://docs.astral.sh/uv/) and [Foundry](https://getfoundry.sh/) 1.10.1+.

```bash
uv sync
uv run pytest
uv run python scripts/bug_catalogue.py
```

The last command switches on seven planted bugs, one at a time, and checks each gets caught.

## More

- [Test strategy](docs/TEST_STRATEGY.md)
- [Bug catalogue](docs/BUG_CATALOGUE.md)
- [Run manually](docs/DEMO.md)

## Limits

- Trusts a single RPC node
- Catches up one block at a time
- One token and one watcher per database
- Local chain and test contracts only. Not for real funds.
