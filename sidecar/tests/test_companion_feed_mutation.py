"""Mutation tests for the companion's run feed (companion/feed.py, MC-001): the limits at their
real values, what each source asks the engine for, and the small conversions a row is made of."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from fabric_desktop.companion import feed

from test_companion_feed import NOW, FakeService, make  # noqa: E402 - the feed tests' fake engine


@pytest.fixture
def svc(tmp_path: Path) -> FakeService:
    return FakeService(tmp_path)


class Asked(FakeService):
    """The fake engine, noting what each source asked it for."""

    def __init__(self, root: Path):
        super().__init__(root)
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def pipeline_runs(self, limit: int = 50) -> dict[str, Any]:
        self.asked.append(("pipeline_runs", {"limit": limit}))
        return super().pipeline_runs(limit)

    def prove_list(self, name: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        self.asked.append(("prove_list", {"limit": limit}))
        return super().prove_list(name, limit)

    def side_by_side_list(self, name: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        self.asked.append(("side_by_side_list", {"limit": limit}))
        return super().side_by_side_list(name, limit)

    def fabric_runs(self, limit: int = 50, refresh: bool = True, job_ids: list[str] | None = None) -> list[dict[str, Any]]:
        self.asked.append(("fabric_runs", {"limit": limit, "refresh": refresh}))
        return super().fabric_runs(limit, refresh, job_ids)


def test_the_limits_have_their_documented_values() -> None:
    assert (feed.MAX_NAME, feed.MAX_MESSAGE, feed.MAX_TOMBSTONES) == (120, 300, 500)


def test_names_are_cut_at_120_and_messages_at_300(svc: FakeService) -> None:
    svc.pipelines = [{"run_id": "p", "pipeline": "x" * 500, "state": "failed", "stop_reason": "y" * 900}]
    row = make(svc).list()["runs"][0]
    assert len(row["name"]) == 120 and len(row["message"]) == 300


@pytest.mark.parametrize(("runs", "reset"), [(500, False), (501, True)])
def test_five_hundred_removals_are_remembered(svc: FakeService, runs: int, reset: bool) -> None:
    f = make(svc)
    svc.sql.runs = [{"id": f"e{i}", "state": "completed", "started": NOW} for i in range(runs)]
    start = f.list()
    svc.sql.runs = []
    f.list()
    out = f.changes(start["version"], start["epoch"])
    assert out["reset"] is reset
    if not reset:
        assert len(out["removed"]) == runs


def test_each_source_asks_for_its_own_number_of_runs(tmp_path: Path) -> None:
    svc = Asked(tmp_path)
    feed.RunFeed(svc, clock=lambda: NOW).list()
    assert sorted(svc.asked) == [("fabric_runs", {"limit": 50, "refresh": False}), ("pipeline_runs", {"limit": 50}),
                                 ("prove_list", {"limit": 20}), ("side_by_side_list", {"limit": 20})]


def test_a_list_gives_fifty_runs_unless_asked(svc: FakeService) -> None:
    svc.sql.runs = [{"id": f"e{i:03}", "state": "completed", "started": NOW - i} for i in range(250)]
    f = make(svc)
    assert len(f.list()["runs"]) == 50
    assert len(f.list(limit=0)["runs"]) == 1
    assert len(f.list(limit=1000)["runs"]) == 200
    assert len(f.list(limit=60)["runs"]) == 60


def test_the_epoch_is_sixteen_hex_characters(svc: FakeService) -> None:
    epoch = make(svc).epoch
    assert len(epoch) == 16 and int(epoch, 16) >= 0


def test_a_time_that_isnt_text_or_a_number_is_none() -> None:
    assert feed._when(["2027-01-15T08:00:00Z"]) is None
    assert feed._when({"t": 1}) is None
    assert feed._when(5) == 5.0 and feed._when(2.5) == 2.5


def test_a_time_with_its_own_offset_keeps_it() -> None:
    assert feed._when("2027-01-15T08:00:00+02:00") == feed._when("2027-01-15T06:00:00Z")
    assert feed._when("2027-01-15T08:00:00-05:00") == feed._when("2027-01-15T13:00:00Z")


def test_seconds_are_rounded_to_a_tenth() -> None:
    assert feed._seconds(10.0, 12.34, 0.0) == 2.3
    assert feed._seconds(10.0, None, 15.06) == 5.1
    assert feed._seconds(10.0, 5.0, 0.0) == 0.0
    assert feed.run("sql", "a", "n", "succeeded", seconds=2.345)["seconds"] == 2.3
    assert feed.run("sql", "a", "n", "succeeded", seconds=7)["seconds"] == 7.0


def test_progress_of_nothing_done_yet_is_progress() -> None:
    assert feed._progress(0, 3, "cells") == {"done": 0, "total": 3, "unit": "cells"}
    assert feed._progress(0, 0, "cells") == {"done": 0, "total": 0, "unit": "cells"}


def test_a_row_cant_cancel_unless_told() -> None:
    row = feed.run("sql", "a", "n", "running")
    assert row["can_cancel"] is False and row["message"] == "" and row["engine"] == "this_pc"
    assert row["seconds"] is None and row["started"] is None and row["progress"] is None


def test_a_fabric_job_needs_both_its_workspace_and_its_item_to_cancel(svc: FakeService) -> None:
    svc.fabric = [{"job_id": "j1", "status": "InProgress", "workspace_id": "w"},
                  {"job_id": "j2", "status": "InProgress", "item_id": "i"},
                  {"job_id": "j3", "status": "InProgress", "workspace_id": "w", "item_id": "i"}]
    rows = {r["id"]: r["can_cancel"] for r in make(svc).list()["runs"]}
    assert rows == {"fabric:j1": False, "fabric:j2": False, "fabric:j3": True}


@pytest.mark.parametrize(("run", "progress"), [
    ({"statements": 1, "statement": 1, "state": "running"}, None),
    ({"statements": 3, "state": "completed"}, {"done": 0, "total": 3, "unit": "statements"}),
    ({"statements": 3, "statement": 0, "state": "running"}, {"done": 0, "total": 3, "unit": "statements"}),
    ({"statements": 3, "statement": 1, "state": "running"}, {"done": 0, "total": 3, "unit": "statements"}),
    ({"statements": 3, "statement": 2, "state": "completed"}, {"done": 2, "total": 3, "unit": "statements"}),
])
def test_sql_progress_needs_two_statements_and_counts_from_none(svc: FakeService, run: dict[str, Any],
                                                                progress: dict[str, Any] | None) -> None:
    svc.sql.runs = [{"id": "e1", "created": NOW, **run}]
    assert make(svc).list()["runs"][0]["progress"] == progress


def test_four_notebooks_name_three_and_one_more(svc: FakeService) -> None:
    svc.add_batch({"id": "c" * 12, "state": "running", "items": [{"name": f"n{i}", "status": "waiting"} for i in range(4)]})
    assert make(svc).list()["runs"][0]["name"] == "Notebooks: n0, n1, n2 and 1 more"


def test_a_running_pipeline_can_be_cancelled(svc: FakeService) -> None:
    svc.pipelines = [{"run_id": "p1", "pipeline": "daily", "state": "running"},
                     {"run_id": "p2", "pipeline": "daily", "state": "pending"}]
    rows = {r["id"]: r["can_cancel"] for r in make(svc).list()["runs"]}
    assert rows == {"pipeline:p1": True, "pipeline:p2": True}


def test_proofs_comparisons_and_fabric_jobs_carry_their_message(svc: FakeService) -> None:
    svc.proofs = [{"id": "pr1", "name": "daily", "state": "failed", "message": "cell 3 differs"}]
    svc.comparisons = [{"id": "s1", "name": "nb", "state": "failed", "message": "rows differ"}]
    svc.fabric = [{"job_id": "j1", "status": "Failed", "message": "capacity paused"}]
    rows = {r["id"]: r["message"] for r in make(svc).list()["runs"]}
    assert rows == {"proof:pr1": "cell 3 differs", "side_by_side:s1": "rows differ", "fabric:j1": "capacity paused"}


def test_a_comparison_running_in_fabric_says_so_and_can_be_cancelled(svc: FakeService) -> None:
    svc.comparisons = [{"id": "s1", "name": "nb", "state": "fabric"}, {"id": "s2", "name": "nb", "state": "local"}]
    rows = {r["id"]: (r["engine"], r["can_cancel"]) for r in make(svc).list()["runs"]}
    assert rows == {"side_by_side:s1": ("fabric", True), "side_by_side:s2": ("this_pc", True)}


def test_a_running_rows_other_changes_still_count(svc: FakeService) -> None:
    f = make(svc)
    svc.sql.runs = [{"id": "e1", "state": "running", "started": NOW, "seconds": 1.0},
                    {"id": "e2", "state": "completed", "started": NOW, "seconds": 4.0}]
    first = f.list()
    svc.sql.runs = [{"id": "e1", "state": "running", "started": NOW, "seconds": 2.0, "error": "slow"},
                    {"id": "e2", "state": "completed", "started": NOW, "seconds": 5.0}]
    moved = f.changes(first["version"], first["epoch"])
    assert sorted(r["id"] for r in moved["runs"]) == ["sql:e1", "sql:e2"]


def test_progress_may_reach_its_total() -> None:
    assert feed._progress(3, 3, "cells") == {"done": 3, "total": 3, "unit": "cells"}


def test_proofs_and_comparisons_are_named_after_their_notebook(svc: FakeService) -> None:
    svc.proofs = [{"id": "pr1", "name": "daily", "state": "done"}, {"id": "pr2", "state": "done"}]
    svc.comparisons = [{"id": "s1", "name": "nb", "state": "done"}, {"id": "s2", "state": "done"}]
    rows = {r["id"]: r["name"] for r in make(svc).list()["runs"]}
    assert rows == {"proof:pr1": "Prove: daily", "proof:pr2": "Prove: ", "side_by_side:s1": "Side by side: nb",
                    "side_by_side:s2": "Side by side: "}


def test_a_failing_sources_status_is_cut_at_eighty_characters(svc: FakeService) -> None:
    error = type("E" * 100, (Exception,), {})

    def broken(service: Any, now: float) -> list[dict[str, Any]]:
        raise error("x")

    status = feed.RunFeed(svc, sources={"pipeline": broken}, clock=lambda: NOW).list()["sources"]
    assert status == {"pipeline": ("unavailable: " + "E" * 100)[:80]}


def test_a_row_whose_keys_come_in_another_order_hasnt_changed(svc: FakeService) -> None:
    flip = {"on": False}

    def source(service: Any, now: float) -> list[dict[str, Any]]:
        row = feed.run("pipeline", "p1", "daily", "succeeded", now=now)
        return [dict(reversed(list(row.items()))) if flip["on"] else row]

    f = feed.RunFeed(svc, sources={"pipeline": source}, clock=lambda: NOW)
    first = f.list()
    flip["on"] = True
    assert f.changes(first["version"], first["epoch"])["runs"] == []
    assert f.list()["version"] == first["version"]


def test_a_removal_already_seen_isnt_given_again(svc: FakeService) -> None:
    f = make(svc)
    svc.sql.runs = [{"id": "e1", "state": "completed", "started": NOW}]
    f.list()
    svc.sql.runs = []
    gone = f.list()
    assert f.changes(gone["version"] - 1, gone["epoch"])["removed"] == ["sql:e1"]
    assert f.changes(gone["version"], gone["epoch"])["removed"] == []
