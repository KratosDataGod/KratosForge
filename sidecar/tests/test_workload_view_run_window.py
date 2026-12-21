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
    monkeypatch.setattr(svc, "meta_runs_by_entity", lambda env, per_entity, recent=0: asked.append((env, per_entity, recent)) or [])
    svc._wl_meta(False, {}, [], "")
    assert asked and {(n, r) for _, n, r in asked} == {(50, 50)}
    asked.clear()
    monkeypatch.setattr(workload_service.evaluate, "runs_needed", lambda specs: 80)
    svc._wl_meta(False, {}, [], "")
    assert asked and {(n, r) for _, n, r in asked} == {(80, 80)}


def test_skipped_runs_between_verdicts_stay_in_the_tables_history(svc):  # noqa: F811
    """Reading per table kept only runs with a verdict and the newest run, so the history lost
    skipped runs that the old 2,000-row read showed."""
    project = svc._project()
    name = sorted(project.entities)[0]
    store = svc._store(project, "dev", create=True)
    store.meta_append("run_log", [row(name, "ok", "a", 5), row(name, "skipped", "b", 4),
                                  row(name, "skipped", "c", 3), row(name, "failed", "d", 2, "boom"),
                                  row(name, "skipped", "e", 1)])
    rec = next(r for r in svc.workloads_list(refresh=True)["rows"] if r.get("name") == name)
    assert [r["id"] for r in svc.workload_detail(rec["id"])["runs"]] == ["e", "d", "c", "b", "a"]


def test_the_incident_checks_still_read_only_the_runs_they_need(svc):  # noqa: F811
    project = svc._project()
    name = sorted(project.entities)[0]
    store = svc._store(project, "dev", create=True)
    store.meta_append("run_log", [row(name, "ok", "a", 5), row(name, "skipped", "b", 4),
                                  row(name, "skipped", "c", 3), row(name, "failed", "d", 2, "boom"),
                                  row(name, "skipped", "e", 1)])
    assert [r["run_id"] for r in svc.meta_runs_by_entity("dev", 20)] == ["e", "d", "a"]
    assert [r["run_id"] for r in svc.meta_runs_by_entity("dev", 2, recent=3)] == ["e", "d", "c", "a"]
