"""Mutation batch 608: optimize/setup.py's core schema version, which the shared tables' rows name.

A lakehouse with schema_version rows is at their highest version; one with none is at no version
(None, not 0). A stand-in lake that only answers ``rows``: nothing reaches Fabric or OneLake."""

from __future__ import annotations

from types import SimpleNamespace

import polars as pl
import pytest

from fabric_desktop.optimize import setup


def _lake(versions):
    df = pl.DataFrame({"version": versions}, schema={"version": pl.Int64})
    return SimpleNamespace(rows=lambda name: df)


@pytest.mark.parametrize("versions, at", [([1, 2], 2), ([2, 1, 2], 2), ([1], 1), ([], None)])
def test_the_core_version_is_the_highest_applied_or_none(versions, at):
    got = setup.core_version(_lake(versions))
    assert got == at and type(got) is type(at)  # None, never 0
