# Bug catalogue

Each bug below is a mistake a real implementation could make. All are off by default. Switch one on
with `WATCHER_BUGS=<name>`.

| Bug | The mistake | What it costs | Caught by |
|---|---|---|---|
| `credit_before_confirmed` | Credits a deposit as soon as it is seen | Money paid out can disappear | `integration`: stays pending below the threshold |
| `keep_reorged_deposits` | Keeps deposits from blocks a reorg removed | Balance for money that never arrived | `reorg`: pending deposit removed by a reorg |
| `identify_by_block_log_index` | Identifies a deposit by its place in the block | Double credit after a deep reorg | `reorg`: re-mined deposit moves within its block |
| `accept_any_token` | Accepts a transfer of any token | Anyone can mint themselves a balance | `integration`: look-alike token |
| `credit_requested_amount` | Credits the call argument, not the transfer event | Over-credit on fee-taking tokens | `integration`: fee-taking token |
| `advance_before_saving` | Marks a block processed before saving its deposits | Deposit lost if the process dies | `crash`: crash during the block commit |
| `skip_block_on_rpc_error` | Treats a failed log query as an empty block | Deposit lost on one bad response | `faults`: failed log query |

## Which layers notice

Measured by running the whole suite once with each bug switched on. Numbers are failing tests.

| Bug | unit | integration | reorg | crash | faults | stateful |
|---|---|---|---|---|---|---|
| `credit_before_confirmed` | 4 | 1 | 1 | | | yes |
| `keep_reorged_deposits` | 1 | | 2 | | | yes |
| `identify_by_block_log_index` | | | 1 | | | |
| `accept_any_token` | 1 | 1 | | | | yes |
| `credit_requested_amount` | | 2 | | | | |
| `advance_before_saving` | | | | 1 | | |
| `skip_block_on_rpc_error` | | | | | 7 | |

Four bugs are caught by one layer only, so dropping the `integration`, `reorg`, `crash` or `faults`
tests would each let a money bug through. The `api` tests catch none, as expected: every bug is on
the write side.

`stateful` is random. It found its three bugs in four out of four runs each, and it is not built to
find the other four: it has no crashes, RPC faults, deep reorgs or fee-taking tokens.

## Check them

All of them:

```bash
uv run python scripts/bug_catalogue.py
```

One of them:

```bash
uv run python scripts/bug_catalogue.py --bug accept_any_token
```

The exact test for each bug is listed in `scripts/bug_catalogue.py`.
