from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from hypothesis import settings

from tests.harness import ROOT, LocalChain, World, find_tool
from watcher.ledger import Ledger

# How hard the property-based tests look. Choose with HYPOTHESIS_PROFILE.
settings.register_profile("default", max_examples=15)
settings.register_profile("ci", max_examples=30, derandomize=True, print_blob=True)
settings.register_profile("thorough", max_examples=300, print_blob=True)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))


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
