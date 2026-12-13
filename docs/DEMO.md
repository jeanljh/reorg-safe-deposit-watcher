# Run it by hand

Needs Foundry on your `PATH`. `anvil`, `watch` and `api` keep running, so give each its own
terminal. The addresses are anvil's public test accounts.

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
cast rpc anvil_mine 12 --rpc-url http://127.0.0.1:8545
```

```bash
uv run python -m watcher watch --rpc-url http://127.0.0.1:8545 --token 0x5FbDB2315678afecb367f032d93F642f64180aa3 --users examples/users.json --db watcher.db
```

```bash
uv run python -m watcher api --users examples/users.json --db watcher.db
```

Then open <http://127.0.0.1:8000/balances/alice>.
