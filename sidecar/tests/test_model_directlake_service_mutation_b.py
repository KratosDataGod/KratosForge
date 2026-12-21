"""Mutation batch 570: model_directlake_service.py, re-scored with --kinds all. The Delta history's limit on one
commit file, a commit placed by its own time, the history budget shared by the model's tables, and what the
check hands the prediction: the layer of the app's own model, and no sign-in problem when it is signed in."""

from __future__ import annotations

import json

import pyarrow as pa
from deltalake import write_deltalake

from fabric_desktop import model_directlake_service as mds
from tests.test_model_directlake import svc  # noqa: F401 - the service with a stand-in Fabric and local tables


def test_a_commit_file_may_hold_up_to_16_mb():
    assert mds.LOG_FILE_BYTES == 16 * 1024 * 1024


def test_a_commit_is_placed_by_its_commit_time_not_its_files_times(tmp_path):
    uri = tmp_path / "t"
    write_deltalake(str(uri), pa.table({"k": [1, 2]}))
    log = uri / "_delta_log" / f"{0:020d}.json"
    lines = [json.loads(line) for line in log.read_bytes().decode("utf-8").splitlines() if line.strip()]
    for a in lines:
        if "commitInfo" in a:
            a["commitInfo"]["timestamp"] = 1_700_000_000_000
        if "add" in a:
            a["add"]["modificationTime"] = 1_600_000_000_000
    log.write_bytes(("\n".join(json.dumps(a) for a in lines) + "\n").encode("utf-8"))
    (commit,) = mds.history(str(uri), None)
    assert (commit.version, commit.timestamp, commit.rows) == (0, 1_700_000_000_000, 2)


def test_the_history_budget_is_split_between_the_tables_read(svc, monkeypatch):  # noqa: F811 - the fixture
    asked = []
    real = mds.history

    def counted(uri, options, max_commits=mds.HISTORY_COMMITS):
        asked.append(max_commits)
        return real(uri, options, max_commits)

    monkeypatch.setattr(mds, "history", counted)
    monkeypatch.setattr(mds, "HISTORY_BUDGET", 100)
    svc.meta_model_directlake_check("test", "SM_Gold")
    assert asked == [50, 50]  # two tables read: 100 // 2 each, above the minimum of 20


def test_the_prediction_names_the_layer_and_no_read_problem_when_signed_in(svc, monkeypatch):  # noqa: F811
    seen = {}
    real = mds.predict_every_sku

    def recorded(bim, stats, commits, sku, **kw):
        seen.update(kw)
        return real(bim, stats, commits, sku, **kw)

    monkeypatch.setattr(mds, "predict_every_sku", recorded)
    out = svc.meta_model_directlake_check("test", "SM_Gold")
    assert seen == {"layer": "Gold", "read_problem": ""}
    assert out["prediction"]["read_problem"] == ""


def _rewrite(uri, version, change):
    log = uri / "_delta_log" / f"{version:020d}.json"
    lines = [json.loads(line) for line in log.read_bytes().decode("utf-8").splitlines() if line.strip()]
    lines = [a for a in (change(a) for a in lines) if a is not None]
    log.write_bytes(("\n".join(json.dumps(a) for a in lines) + "\n").encode("utf-8"))


def _three_commits(tmp_path):
    uri = tmp_path / "t"
    for n in (1, 2, 3):
        write_deltalake(str(uri), pa.table({"k": list(range(n))}), mode="append")
    return uri


def _untimed(a):
    if "commitInfo" in a:
        a["commitInfo"].pop("timestamp", None)
    if "add" in a:
        a["add"]["modificationTime"] = 0  # the reader needs the field; 0 says no time
    return a


def test_a_commit_with_no_time_at_all_ends_the_history_there(tmp_path):
    uri = _three_commits(tmp_path)
    _rewrite(uri, 1, _untimed)  # neither the commit nor its file says when
    assert [c.version for c in mds.history(str(uri), None)] == [2]


def test_a_commit_with_no_time_and_no_files_ends_the_history_there(tmp_path):
    uri = _three_commits(tmp_path)
    _rewrite(uri, 1, lambda a: None if "add" in a else _untimed(a))  # no file added, so no file time either
    assert [c.version for c in mds.history(str(uri), None)] == [2]


def test_a_commit_file_of_exactly_the_limit_is_read(tmp_path, monkeypatch):
    uri = _three_commits(tmp_path)
    log = uri / "_delta_log"
    monkeypatch.setattr(mds, "LOG_FILE_BYTES", max((log / f"{v:020d}.json").stat().st_size for v in range(3)))
    assert [c.version for c in mds.history(str(uri), None)] == [0, 1, 2]
