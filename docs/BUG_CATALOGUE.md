# Bug catalogue

Realistic mistakes, off by default. Switch one on with `WATCHER_BUG=<name>`. The code is in
`src/watcher/bugs.py`.

| Bug | Mistake | Caught by |
|---|---|---|
| `credit_before_confirmed` | Credits a deposit as soon as it is seen | integration |
| `keep_reorged_deposits` | Keeps deposits a reorg removed | reorg |
| `identify_by_block_log_index` | Identifies a deposit by its place in the block | reorg |
| `accept_any_token` | Accepts any token | integration |
| `credit_requested_amount` | Credits what was sent, not what arrived | integration |
| `advance_before_saving` | Marks a block done before saving it | crash |
| `skip_block_on_rpc_error` | Treats a failed log query as empty | faults |

A bug counts as caught only if its test fails on the expected assertion, not on a crash.

```bash
uv run python scripts/bug_catalogue.py
uv run python scripts/bug_catalogue.py --bug accept_any_token
```
