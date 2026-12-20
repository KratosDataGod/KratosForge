"""Monitor > Runs keeps Fabric runs that haven't ended (NotStarted has no start time) when the list is capped."""

from __future__ import annotations

from fabric_desktop import fabric_pipeline_runs_service as m


def _scan(monkeypatch, queued):
    class FakeClient:
        def __init__(self, tok):
            pass

        def list_items(self, ws):
            return [
                {"id": f"p{i}", "type": "DataPipeline", "displayName": f"pipe{i}"}
                for i in range(20)
            ]

        def list_job_instances(self, ws, item):
            jobs = [
                {
                    "id": f"{item}-{k}",
                    "status": "Completed",
                    "startTimeUtc": f"2026-12-{18 - k // 10:02d}T0{k % 10}:00:00Z",
                    "endTimeUtc": f"2026-12-{18 - k // 10:02d}T0{k % 10}:05:00Z",
                }
                for k in range(20)
            ]
            return queued.get(item, []) + jobs

    monkeypatch.setattr(m, "FabricClient", FakeClient)

    class S(m.FabricPipelineRunsMixin):
        def _schedule_workspaces(self, all_ws, token):
            return [{"id": "w1", "name": "Prod"}]

    s = S()
    scope = {"all_workspaces": False, "workspace_ids": []}
    s._fabric_pipeline_runs = {"pending": True, "scope": scope}
    s._scan_fabric_pipeline_runs("tok", scope)
    return s._fabric_pipeline_runs["runs"]


def test_a_not_started_run_is_listed_past_the_cap(monkeypatch):
    runs = _scan(
        monkeypatch,
        {"p7": [{"id": "p7-queued", "status": "NotStarted", "startTimeUtc": None}]},
    )
    assert any(r["job_id"] == "p7-queued" and r["state"] == "pending" for r in runs)
    assert len(runs) == m.MAX_RUNS


def test_going_runs_are_kept_and_the_newest_finished_runs_fill_the_rest(monkeypatch):
    queued = {
        "p3": [{"id": "p3-queued", "status": "NotStarted"}],
        "p9": [
            {
                "id": "p9-going",
                "status": "InProgress",
                "startTimeUtc": "2026-12-01T00:00:00Z",
            }
        ],
    }
    runs = _scan(monkeypatch, queued)
    ids = [r["job_id"] for r in runs]
    assert "p3-queued" in ids and "p9-going" in ids and len(runs) == m.MAX_RUNS
    finished = [r for r in runs if r["state"] not in ("pending", "running")]
    assert len(finished) == m.MAX_RUNS - 2
    starts = [r["started"] for r in finished]
    assert starts == sorted(starts, reverse=True)
    # the cap drops the oldest finished runs: every 2026-12-18 run (10 per pipeline) is kept
    assert sum(1 for s in starts if s.startswith("2026-12-18")) == 200


def test_more_going_runs_than_the_cap_are_all_kept_and_no_finished_run(monkeypatch):
    monkeypatch.setattr(m, "MAX_RUNS", 2)
    queued = {f"p{i}": [{"id": f"p{i}-queued", "status": "NotStarted"}] for i in range(3)}
    runs = _scan(monkeypatch, queued)
    assert sorted(r["job_id"] for r in runs) == ["p0-queued", "p1-queued", "p2-queued"]
