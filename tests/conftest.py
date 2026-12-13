from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.harness import ROOT, LocalChain, World, find_tool
from watcher.ledger import Ledger


@pytest.fixture(scope="session")
def compiled_contracts() -> None:
    subprocess.run([find_tool("forge"), "build"], cwd=ROOT, check=True)


@pytest.fixture
def chain(compiled_contracts: None) -> Iterator[LocalChain]:
    local = LocalChain()
    yield local
    local.close()


@pytest.fixture
def world(chain: LocalChain) -> World:
    return World(chain)


@pytest.fixture
def ledger(tmp_path: Path) -> Iterator[Ledger]:
    database = Ledger(tmp_path / "ledger.db")
    yield database
    database.close()
