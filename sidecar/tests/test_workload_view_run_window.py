"""The Workloads view sees each table's own runs, however many runs other tables logged since.

It read only the newest 2,000 run-log rows, so in a busy project a quiet table's latest run, its
health and its freshness came from whatever was left of it in that window: often nothing ("never
run", "never loaded"). Now it reads per table, like the incident checks (WR-1007)."""

from test_incident_run_window import busy_rows, row, svc  # noqa: F401 - the fixture


def test_a_quiet_tables_latest_run_shows_after_2000_newer_runs_of_other_tables(svc):  # noqa: F811
    project = svc._project()
    name = sorted(project.entities)[0]
    store = svc._store(project, "dev", create=True)
    store.meta_append("run_log", [row(name, "ok", "x1", 72), row(name, "failed", "x2", 48, "boom")]
                      + busy_rows())
    rec = next(r for r in svc.workloads_list(refresh=True)["rows"] if r.get("name") == name)
    detail = svc.workload_detail(rec["id"])
    dev = next(d for d in detail["deployments"] if d["env"] == "dev")
    assert dev["latest_run"] and dev["latest_run"]["id"] == "x2"
    assert [r["id"] for r in detail["runs"]][:2] == ["x2", "x1"]


def test_the_view_reads_each_tables_50_runs_or_a_longer_objective_window(svc, monkeypatch):  # noqa: F811
    from fabric_desktop import workload_service

    asked = []
    monkeypatch.setattr(svc, "meta_runs_by_entity", lambda env, per_entity: asked.append((env, per_entity)) or [])
    svc._wl_meta(False, {}, [], "")
    assert asked and {n for _, n in asked} == {50}
    asked.clear()
    monkeypatch.setattr(workload_service.evaluate, "runs_needed", lambda specs: 80)
    svc._wl_meta(False, {}, [], "")
    assert asked and {n for _, n in asked} == {80}
