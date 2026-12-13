from __future__ import annotations

import pytest

from scripts.bug_catalogue import CAUGHT_BY, ROOT
from watcher.bugs import BUGS, ENV_VAR, processor_class
from watcher.processor import Processor


def test_every_planted_bug_names_the_test_that_catches_it() -> None:
    assert CAUGHT_BY.keys() == BUGS.keys()
    for node_id, assertion in CAUGHT_BY.values():
        path, name = node_id.split("::")
        source = (ROOT / path).read_text("utf-8")
        assert f"def {name.split('[')[0]}(" in source, node_id
        assert f'"{assertion}"' in source, assertion


def test_every_planted_bug_is_documented() -> None:
    catalogue = (ROOT / "docs" / "BUG_CATALOGUE.md").read_text("utf-8")

    assert [bug for bug in BUGS if f"`{bug}`" not in catalogue] == []


def test_no_bug_is_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)

    assert processor_class() is Processor


def test_a_misspelled_bug_name_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "accept_any_tokn")

    with pytest.raises(ValueError, match="unknown bug"):
        processor_class()
