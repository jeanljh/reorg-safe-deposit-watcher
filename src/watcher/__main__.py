"""Usage: python -m watcher {watch,api} [options]"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from watcher.api import create_app
from watcher.bugs import ENV_VAR, processor_class
from watcher.chain import RpcChain
from watcher.ledger import Ledger

log = logging.getLogger("watcher")


def load_addresses(path: Path) -> dict[str, str]:
    # {"user id": "0x deposit address"}
    addresses: dict[str, str] = json.loads(path.read_text("utf-8"))
    return addresses


def watch(args: argparse.Namespace) -> int:
    if args.poll_interval < 0:
        log.error("--poll-interval can't be negative")
        return 2
    ledger = Ledger(args.db)
    try:
        processor = processor_class()(
            RpcChain(args.rpc_url),
            ledger,
            token=args.token,
            addresses=load_addresses(args.users),
            confirmations=args.confirmations,
            start_block=args.start_block,
        )
    except ValueError as error:  # bad settings: one line is enough
        log.error("%s", error)
        ledger.close()
        return 2
    if bug := os.environ.get(ENV_VAR):
        log.warning("running with a planted bug: %s", bug)
    try:
        while True:
            try:
                processor.sync()
            except Exception:
                # nothing half-saved, so the next poll just retries
                log.warning("sync failed", exc_info=True)
                if args.once:
                    return 1
            else:
                if args.once:
                    return 0
            time.sleep(args.poll_interval)
    except KeyboardInterrupt:
        return 0
    finally:
        ledger.close()


def serve(args: argparse.Namespace) -> int:
    # A mistyped path would otherwise create an empty ledger and report zero balances.
    if not args.db.is_file():
        log.error("no ledger at %s, start `watch` first", args.db)
        return 1
    uvicorn.run(create_app(args.db, load_addresses(args.users)), host=args.host, port=args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="watcher", description=__doc__)
    commands = parser.add_subparsers(required=True)

    watch_cmd = commands.add_parser("watch", help="follow the chain and record deposits")
    watch_cmd.add_argument("--rpc-url", required=True)
    watch_cmd.add_argument("--token", required=True, help="address of the accepted token")
    watch_cmd.add_argument("--users", required=True, type=Path, help="JSON: user id to address")
    watch_cmd.add_argument("--db", required=True, type=Path)
    watch_cmd.add_argument("--confirmations", type=int, default=12)
    watch_cmd.add_argument("--start-block", type=int, default=0)
    watch_cmd.add_argument("--poll-interval", type=float, default=2.0)
    watch_cmd.add_argument("--once", action="store_true", help="sync once and exit")
    watch_cmd.set_defaults(run=watch)

    api_cmd = commands.add_parser("api", help="serve balances over HTTP")
    api_cmd.add_argument("--users", required=True, type=Path, help="JSON: user id to address")
    api_cmd.add_argument("--db", required=True, type=Path)
    api_cmd.add_argument("--host", default="127.0.0.1")
    api_cmd.add_argument("--port", type=int, default=8000)
    api_cmd.set_defaults(run=serve)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
