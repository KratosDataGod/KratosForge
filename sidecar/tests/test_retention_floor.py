"""Audit trails and run receipts keep the 30-day floor (app_settings.RETENTION_MIN_DAYS) at the point of
deleting, not only where the policy is read: a limit of 1 to 29 days that reaches a cleanup deletes
nothing and records nothing, and the minimum itself still cleans up. Clocks are fakes, never slept on."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

import pytest

from fabric_desktop import app_settings, audit_chain, retention
from fabric_desktop.audit import AuditLog

DAY = retention.DAY
NOW = datetime(2026, 11, 9, 12, tzinfo=timezone.utc).timestamp()
FLOOR = app_settings.RETENTION_MIN_DAYS


def _trail(folder):
    AuditLog(folder)
    for year, month in [(2025, 1), (2025, 2), (2026, 11)]:
        at = datetime(year, month, 15, 12, tzinfo=timezone.utc).isoformat(timespec="milliseconds")
        audit_chain.append(folder, {"schema": "audit@1", "at": at, "action": "run_sql", "outcome": "ok",
                                    "seconds": 0, "target": {}})


def _receipts(folder, age_days):
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name in ("a", "b"):
        p = folder / f"{name}.json"
        p.write_text("{}", encoding="utf-8")
        os.utime(p, (NOW - age_days * DAY, NOW - age_days * DAY))
        out.append(p)
    return out


def test_the_floor_is_thirty_days():
    assert FLOOR == 30


@pytest.mark.parametrize("days", [1, 7, FLOOR - 1])
def test_an_audit_limit_under_the_floor_deletes_and_records_nothing(tmp_path, caplog, days):
    folder = tmp_path / "audit"
    _trail(folder)
    before = [p.name for p in audit_chain.files(folder)]
    recorded = []
    with caplog.at_level(logging.WARNING, logger=retention.__name__):
        assert retention.prune_audit(folder, days, lambda *a: recorded.append(a), "app", now=NOW) == {"files": [], "lines": 0}
    assert [p.name for p in audit_chain.files(folder)] == before and recorded == []
    assert any("under the 30-day minimum" in r.getMessage() for r in caplog.records)


def test_an_audit_limit_at_the_floor_still_cleans_up(tmp_path):
    folder = tmp_path / "audit"
    _trail(folder)
    recorded = []
    gone = retention.prune_audit(folder, FLOOR, lambda *a: recorded.append(a), "app", now=NOW)
    assert gone["files"] == ["audit-2025-01.jsonl", "audit-2025-02.jsonl"]
    assert [r[0] for r in recorded] == ["audit_pruned"]


@pytest.mark.parametrize("days", [1, 7, FLOOR - 1])
def test_a_receipt_limit_under_the_floor_deletes_and_records_nothing(tmp_path, caplog, days):
    kept = _receipts(tmp_path / "receipts", age_days=400)
    recorded = []
    with caplog.at_level(logging.WARNING, logger=retention.__name__):
        assert retention.prune_receipts(tmp_path / "receipts", days, lambda *a: recorded.append(a), now=NOW) == {"removed": 0}
    assert all(p.exists() for p in kept) and recorded == []
    assert any("under the 30-day minimum" in r.getMessage() for r in caplog.records)


def test_a_receipt_limit_at_the_floor_still_cleans_up(tmp_path):
    old = _receipts(tmp_path / "receipts", age_days=FLOOR + 1)
    recorded = []
    assert retention.prune_receipts(tmp_path / "receipts", FLOOR, lambda *a: recorded.append(a), now=NOW) == {"removed": 2}
    assert not any(p.exists() for p in old) and recorded[0][1] == {"days": FLOOR, "receipts": 2}


@pytest.mark.parametrize("days", [0, -5])
def test_zero_or_less_still_keeps_everything_without_a_warning(tmp_path, caplog, days):
    folder = tmp_path / "audit"
    _trail(folder)
    with caplog.at_level(logging.WARNING, logger=retention.__name__):
        assert retention.prune_audit(folder, days, lambda *a: None, "app", now=NOW) == {"files": [], "lines": 0}
        assert retention.prune_receipts(tmp_path / "receipts", days, lambda *a: None, now=NOW) == {"removed": 0}
    assert not caplog.records
