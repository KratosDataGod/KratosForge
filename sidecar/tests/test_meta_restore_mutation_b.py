"""meta/restore.py: the edge case the batch 592 mutation run showed no test pinned
(docs/quality/mutation/batch-592.md). A stand-in table, no Delta files."""

from __future__ import annotations

from fabric_desktop.meta import restore

DAY = 86_400_000  # ms


class _Table:
    def __init__(self, commits):
        self.commits = commits

    def history(self, limit):
        return list(reversed(self.commits))[:limit]

    def version(self):
        return max(c["version"] for c in self.commits)


def test_a_version_superseded_at_exactly_the_horizon_counts_as_gone(monkeypatch):
    commits = [{"version": 0, "timestamp": 0, "operation": "WRITE"},
               {"version": 1, "timestamp": 3 * DAY, "operation": "WRITE"},   # removes v0's files at day 3
               {"version": 2, "timestamp": 5 * DAY, "operation": "WRITE"},
               {"version": 3, "timestamp": 10 * DAY, "operation": "VACUUM START",
                "operationParameters": {"specifiedRetentionMillis": str(7 * DAY)}}]  # files removed by day 3 are gone
    monkeypatch.setattr(restore, "DeltaTable", lambda uri, storage_options=None: _Table(commits))
    rows = {r["version"]: r for r in restore.versions("t", None, 30)}
    assert rows[0]["restorable"] is False
    assert rows[0]["why_not"] == "VACUUM has removed its files (history is kept 30 days)"
    assert rows[1]["restorable"] is True and rows[2]["restorable"] is True
