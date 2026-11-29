"""Mutation-testing kills for optimize/shared.py (docs/quality/mutation-testing.md, batch 593): the schema
version a write uses, found from the lakehouse."""

from __future__ import annotations

from pathlib import Path

import pytest

from fabric_desktop.optimize import schema, setup
from fabric_desktop.optimize.installation import Installation
from fabric_desktop.optimize.lakehouse import LocalLakehouse
from fabric_desktop.optimize.shared import Shared


@pytest.fixture
def lake(tmp_path: Path) -> LocalLakehouse:
    return LocalLakehouse(tmp_path / "lakehouse")


def _me(tmp_path: Path) -> Installation:
    return Installation(tmp_path / "pc1" / "optimize")


def test_an_older_lakehouse_is_written_at_its_own_version(tmp_path, lake, monkeypatch):
    me = _me(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(schema, "MIGRATIONS", schema.MIGRATIONS[:1])
        setup.initialize(lake, me, approve=True)
    writer = Shared(lake, me)
    writer._check_writable()
    assert writer.version == 1


def test_a_lakehouse_at_this_apps_version_is_written_at_it(tmp_path, lake):
    me = _me(tmp_path)
    setup.initialize(lake, me, approve=True)
    writer = Shared(lake, me)
    writer._check_writable()
    assert writer.version == schema.latest()


def test_a_lakehouse_that_names_no_version_is_written_with_this_apps_columns(tmp_path, lake, monkeypatch):
    me = _me(tmp_path)
    setup.initialize(lake, me, approve=True)
    monkeypatch.setattr(setup, "applied_versions", lambda *a, **kw: [])
    writer = Shared(lake, me)
    writer._check_writable()
    assert writer.version is None
