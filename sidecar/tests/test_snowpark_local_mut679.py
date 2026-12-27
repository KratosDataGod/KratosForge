"""Mutation batch 679: the Snowpark (this PC, simulated) session waits three minutes for a cold start."""

from __future__ import annotations

from fabric_desktop.engines import runtimes, snowpark_local as sl
from fabric_desktop.engines.contract import SessionConfig


def test_a_cold_start_gets_three_minutes():
    assert sl.START_SECONDS == 180


def test_the_session_hands_the_start_limit_to_the_worker(monkeypatch):
    seen = {}

    def fake_init(self, config, command, env, start_seconds, cwd=None, cell_seconds=runtimes.CELL_SECONDS):
        seen.update(start=start_seconds, cwd=cwd, cell=cell_seconds)

    monkeypatch.setattr(runtimes.WorkerSession, "__init__", fake_init)
    sl.SnowparkLocalSession(SessionConfig("nb"), ["python"], {}, cwd="here", cell_seconds=5)
    assert seen == {"start": 180, "cwd": "here", "cell": 5}
