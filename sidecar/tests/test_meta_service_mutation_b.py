"""Mutation tests for MetaMixin.meta_runs_by_entity in meta_service.py (#4064), from
docs/quality/mutation/batch-876.md: a run-log row with no status is no verdict, no good load and no
decision, so it neither fills a table's window of verdicts nor hides its newest good load; and with no
window given, the reader keeps the default success window's runs."""

from __future__ import annotations

from fabric_desktop.workloads import evaluate

from test_incident_run_window import row, svc  # noqa: F401 - the fixture


def _mine(svc, *args):  # noqa: F811
    return [r["run_id"] for r in svc.meta_runs_by_entity("dev", *args) if r["entity"] == "gold.daily"]


def test_rows_with_no_status_neither_fill_the_window_nor_hide_the_good_load(svc):  # noqa: F811
    project = svc._project()
    store = svc._store(project, "dev", create=True)
    # Logged oldest first: a good load, three failures, then two rows with no status, the newest last.
    store.meta_append("run_log", [row("gold.daily", "ok", "g0", 6), row("gold.daily", "failed", "f3", 5),
                                  row("gold.daily", "failed", "f2", 4), row("gold.daily", "failed", "f1", 3),
                                  row("gold.daily", None, "n2", 2), row("gold.daily", None, "n1", 1)])
    # The newest row, the newest two verdicts, and the newest good load.
    assert _mine(svc, 2) == ["n1", "f1", "f2", "g0"]


def test_with_no_window_given_it_keeps_the_default_windows_verdicts(svc):  # noqa: F811
    project = svc._project()
    store = svc._store(project, "dev", create=True)
    per = evaluate.runs_needed({})
    store.meta_append("run_log", [row("gold.daily", "failed", f"f{i}", 100 - i) for i in range(per + 3)])
    assert _mine(svc) == [f"f{i}" for i in range(per + 2, 2, -1)]
