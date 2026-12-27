"""Mutation batch 882: app_settings.py's sql_platform_remember lines (WR-1091). A policy file that can't be
read takes "Don't ask again" away on the SQL page's platform warehouses, as it does for every other
restriction. See docs/quality/mutation/batch-882.md."""

from __future__ import annotations

from typing import Any

import pytest

from fabric_desktop import app_settings
from tests.test_platform_sql import DBX_CONN, Svc


@pytest.fixture
def policy_file(monkeypatch: Any, tmp_path: Any) -> Any:
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    path = tmp_path / "pd" / "FabricDesktop" / "policy.json"
    path.parent.mkdir(parents=True)
    return path


def test_an_unreadable_policy_file_takes_dont_ask_again_away(policy_file: Any, tmp_path: Any) -> None:
    assert app_settings.value("sql_platform_remember") is True
    policy_file.write_bytes(b"{ not json")
    assert app_settings.load()["sql_platform_remember"] == {"value": False, "source": "policy"}
    svc = Svc(tmp_path, DBX_CONN)
    svc._platform_warehouse = lambda conn, platform: {"id": "wh1"}  # type: ignore[method-assign]
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True, remembered=True)
    assert out["needs_confirm"] and out["remember"] is False
    assert svc.sql_runs.recent() == []
