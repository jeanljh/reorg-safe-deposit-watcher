# Test strategy

## Goal

The watcher turns chain events into money. Testing aims at one question: can it be made to show a
balance that differs from what really arrived? Every test traces back to one of four rules: never
credit what did not arrive, never lose a deposit, never count one twice, never reverse a credit
silently.

## Risks and where they are tested

| Risk | Impact | Tested in |
|---|---|---|
| Credit before the block is final enough | Platform pays out money that can vanish | `unit`, `integration` |
| Reorg removes a pending deposit | Phantom balance | `reorg`, `stateful` |
| Reorg removes a credited deposit | Loss, or a silent reversal the user sees | `reorg`, `unit` |
| Same transaction mined again | Double credit | `reorg` |
| Worthless look-alike token | Direct theft | `integration`, `unit` |
| Token delivers less than was sent | Over-credit | `integration` |
| Transaction succeeds but moves nothing | Credit for nothing | `integration` |
| Zero-value transfer spam | Polluted history | `integration`, `unit` |
| Process dies mid-write | Lost or doubled deposit | `crash` |
| RPC errors, timeouts, rate limits | Skipped blocks, lost deposits | `faults` |
| Node behind the others | False reorg, reversed credits | `faults`, `unit` |
| API loses precision on large amounts | Wrong balance shown | `api`, `unit` |

## Choices, and why

- **A real chain for chain behaviour.** Reorgs, receipts and log ordering are exactly what a mock
  gets wrong, so these run on anvil. The in-memory fake is used only for situations a real node
  will not produce on demand, such as a chain that changes halfway through a sync.
- **Scenarios prove their own setup.** A reorg test first asserts that the thing it needs happened,
  for example that the log really moved within its block. Otherwise a test can pass for no reason.
  The harness also fails if the node drops a transaction from a replacement block, which anvil does
  without an error.
- **An independent oracle.** The stateful test computes the right answer by querying the chain
  directly. It shares no code with the processor.
- **Assert on money, not on calls.** Fault tests allow the watcher to fail however it likes while
  the node is broken, then require the balance to be right.
- **The tests are tested.** Each planted bug must make its named test fail on an assertion. An
  import error or broken fixture does not count, and each test must pass without the bug.
- **No sleeps to wait for something to happen.** Crashes happen at named points in the code rather
  than by timed kills. The only polling waits are for local processes to accept connections.
- **A fresh chain and database per test**, so order does not matter.
- **No automatic retries of failing tests.** A test that fails sometimes is treated as a bug.

## Generated cases

| Profile | Used | Behaviour |
|---|---|---|
| `default` | Local runs | 15 examples, random |
| `ci` | Pushes and pull requests | 30 examples, same sequence every run, so a red build is reproducible |
| `thorough` | Weekly schedule | 300 examples, random, to find what the others miss |

The stateful test runs four times these counts. It reuses one chain, rewound before each sequence,
because starting a node for every sequence cost more than running it.

A failing sequence is shrunk by Hypothesis to the shortest one that still fails.

Random steps do not reliably build every dangerous order of events. So the stateful test is a net
for combinations nobody thought to write down, and each known risk also has a scripted test.

## Exit criteria

- All tests pass, and lint and strict type checks are clean.
- Every planted bug is caught.

## Not covered

- Load and performance, and backfill over long histories.
- Several watchers writing to one database.
- A node that lies consistently (needs a second provider to detect).
- Reorg behaviour specific to particular public networks.
- Security audit of the contracts, which exist only to produce test events.
