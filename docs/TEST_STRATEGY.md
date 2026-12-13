# Test strategy

**The question:** can the watcher show a balance that differs from what really arrived?

## Risks

| Risk | Tested in |
|---|---|
| Credit before enough confirmations | unit, integration |
| Reorg removes a pending deposit | reorg, stateful |
| Reorg removes a credited deposit | reorg, unit |
| Same transaction mined again | reorg |
| Look-alike token | integration, unit |
| Less arrives than was sent | integration |
| Transaction succeeds, nothing moves | integration |
| Zero-value spam | integration, unit |
| Funds moved between deposit addresses | integration, unit |
| Shared or mistyped deposit address | unit |
| Ledger reused with another token | unit |
| Crash mid-write | crash |
| RPC errors and timeouts | faults |
| Node behind the others | faults, unit |
| Large amounts lose precision | api, unit |

## Choices

- **Real chain** for reorgs and logs. A fake only for cases a node won't produce on demand.
- **Scenarios check their own setup**, so they can't pass for the wrong reason.
- **Independent oracle:** the stateful test reads the truth straight from the chain.
- **Assert on money**, not on calls.
- **Named crash points**, not timed kills.
- **No retries.** A flaky test is a bug.

## Generated cases

| `HYPOTHESIS_PROFILE` | Used for | Examples |
|---|---|---|
| `default` | local runs | 15, random |
| `ci` | pushes and PRs | 30, repeatable |
| `thorough` | weekly | 300, random |

The stateful test runs four times as many. Random steps can still miss an ordering, so each known
risk also has a scripted test.

## Not covered

- Load and long backfills
- Several watchers on one database
- A node that lies consistently
- Public network reorg quirks
- Contract security (they only emit test events)
