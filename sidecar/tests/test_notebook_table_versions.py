"""notebook_table_versions: the latest Delta version of each table cells read, so the notebook
screen marks a cell stale when one of its tables gets a new version (PB-085, deps.js)."""

import json
import queue
import threading
import time
from pathlib import Path

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from fabric_desktop import audit, lakehouse, onelake, prove_service, server
from fabric_desktop.service import Service

LH = {"workspace_id": "ws1", "lakehouse_id": "lh1", "name": "SalesLakehouse"}


def _attached(ws="ws1", lh="lh1", schemas=True):
    return lakehouse.Attached(ws, lh, "SalesLakehouse", lambda: "tok", Path("."), schemas_enabled=lambda: schemas)


def _service(tmp_path, monkeypatch, attached=None):
    tables = tmp_path / "Tables"
    write_deltalake(str(tables / "dbo" / "sales"), pa.table({"id": [1, 2]}))
    write_deltalake(str(tables / "dbo" / "regions"), pa.table({"id": [1]}))
    monkeypatch.setattr(onelake, "lakehouse_root", lambda ws, lh: str(tmp_path))
    monkeypatch.setattr(lakehouse, "storage_options", lambda token, *_a, **_k: {})
    monkeypatch.setattr(lakehouse, "_attached", attached if attached is not None else _attached())
    service = Service(client_id="x", root=tmp_path / "app")
    service._attach = lambda *a, **k: pytest.fail("a background check must not attach a lakehouse")
    return service, tables


def test_versions_follow_new_commits(tmp_path, monkeypatch):
    service, tables = _service(tmp_path, monkeypatch)
    first = service.notebook_table_versions(LH, ["dbo.sales", "regions"])
    assert first == {"versions": {"dbo.sales": 0, "regions": 0}, "problems": {}}
    write_deltalake(str(tables / "dbo" / "sales"), pa.table({"id": [3]}), mode="append")
    after = service.notebook_table_versions(LH, ["dbo.sales", "regions"])
    assert after["versions"] == {"dbo.sales": 1, "regions": 0}


def test_reading_a_version_is_not_a_replay_read_and_does_not_wait_on_writes(tmp_path, monkeypatch):
    service, _ = _service(tmp_path, monkeypatch)
    monkeypatch.setattr(lakehouse, "_record", lambda *a: pytest.fail("recorded for a replay"))
    monkeypatch.setattr(lakehouse, "_see_own_writes", lambda: pytest.fail("waited on a cell's writes"))
    assert service.notebook_table_versions(LH, ["dbo.sales"])["versions"] == {"dbo.sales": 0}


def test_a_missing_or_bad_name_is_a_problem_beside_the_others_never_a_guess(tmp_path, monkeypatch):
    service, _ = _service(tmp_path, monkeypatch)
    out = service.notebook_table_versions(LH, ["dbo.sales", "dbo.gone", "dbo.sales", " ", "a/../b", "cat.dbo.sales"])
    assert out["versions"] == {"dbo.sales": 0}
    assert list(out["problems"]) == ["dbo.gone", "a/../b", "cat.dbo.sales"]
    assert all(out["problems"].values())


def test_nothing_asked_no_lakehouse_a_running_replay_or_another_attached_lakehouse_read_nothing(tmp_path, monkeypatch):
    service, _ = _service(tmp_path, monkeypatch)
    monkeypatch.setattr(lakehouse, "table_version", lambda *a: pytest.fail("read a table"))
    assert service.notebook_table_versions(LH, []) == {"versions": {}, "problems": {}}
    none = service.notebook_table_versions(None, ["dbo.sales"])
    assert none["versions"] == {} and "No lakehouse" in none["problems"]["dbo.sales"]
    other = service.notebook_table_versions(LH | {"lakehouse_id": "lh2"}, ["dbo.sales"])
    assert other["versions"] == {} and "isn't the one attached now" in other["problems"]["dbo.sales"]
    monkeypatch.setattr(lakehouse, "_attached", None)
    assert "isn't the one attached now" in service.notebook_table_versions(LH, ["dbo.sales"])["problems"]["dbo.sales"]
    monkeypatch.setattr(lakehouse, "_attached", _attached())
    monkeypatch.setattr(lakehouse, "proof", object())
    replay = service.notebook_table_versions(LH, ["dbo.sales"])
    assert replay["versions"] == {} and "replay" in replay["problems"]["dbo.sales"]


def test_the_lakehouse_read_is_the_one_attached_when_asked_even_if_another_is_attached_meanwhile(tmp_path, monkeypatch):
    service, _ = _service(tmp_path, monkeypatch)
    seen = []

    def version(name, lh):
        seen.append(lh.lakehouse_id)
        lakehouse._attached = _attached(lh="lh2")  # another notebook attaches its lakehouse mid-check
        return 7
    monkeypatch.setattr(lakehouse, "table_version", version)
    out = service.notebook_table_versions(LH, ["dbo.sales", "dbo.regions"])
    assert out["versions"] == {"dbo.sales": 7, "dbo.regions": 7} and set(seen) == {"lh1"}


def test_a_slow_table_is_a_problem_and_the_answer_does_not_wait_for_it(tmp_path, monkeypatch):
    service, _ = _service(tmp_path, monkeypatch)
    release = threading.Event()

    def version(name, lh):
        if name == "dbo.slow":
            release.wait(5)
        return 1
    monkeypatch.setattr(lakehouse, "table_version", version)
    monkeypatch.setattr(prove_service, "VERSION_SECONDS", 0.2)
    out = service.notebook_table_versions(LH, ["dbo.sales", "dbo.slow"])
    assert out["versions"] == {"dbo.sales": 1}
    assert "wasn't read within" in out["problems"]["dbo.slow"]
    # While that read still runs, another check reads nothing, so checks can't pile up threads.
    busy = service.notebook_table_versions(LH, ["dbo.sales"])
    assert busy["versions"] == {} and "still reading" in busy["problems"]["dbo.sales"]
    release.set()
    deadline = time.monotonic() + 5
    while "still reading" in str(service.notebook_table_versions(LH, ["dbo.sales"])["problems"]):
        assert time.monotonic() < deadline, "the next check never started"
        time.sleep(0.02)
    assert service.notebook_table_versions(LH, ["dbo.sales"])["versions"] == {"dbo.sales": 1}


def test_too_many_tables_are_refused_before_any_is_opened(tmp_path, monkeypatch):
    service, _ = _service(tmp_path, monkeypatch)
    opened = []
    monkeypatch.setattr(lakehouse, "table_version", lambda name, lh: opened.append(name) or 0)
    names = [f"dbo.t{i}" for i in range(prove_service.MAX_VERSION_TABLES + 1)]
    with pytest.raises(ValueError, match="at most"):
        service.notebook_table_versions(LH, names)
    assert opened == []
    service.notebook_table_versions(LH, names[:prove_service.MAX_VERSION_TABLES])  # exactly the limit is checked
    assert len(opened) == prove_service.MAX_VERSION_TABLES


def test_version_checks_are_read_only_and_quick():
    assert "notebook_table_versions" in audit.READ_ONLY
    assert "notebook_table_versions" in server.QUICK and "notebook_table_versions" in server.VERSIONS
    assert prove_service.VERSION_SECONDS < 60  # the shell ends a quick call after 60 s (watchdog.rs QUICK_SECONDS)


class _Lines:
    """The engine's stdin and stdout for server.serve, one request or reply per line."""

    def __init__(self):
        self.sent, self.replies = queue.Queue(), queue.Queue()

    def __iter__(self):
        while (line := self.sent.get()) is not None:
            yield line

    def write(self, text):
        for line in text.splitlines():
            self.replies.put(json.loads(line))

    def flush(self):
        pass


def test_a_slow_version_check_never_holds_stop_or_cell_polling():
    # A focus check against a slow OneLake runs on its own lane: Stop and poll_cell answer at once.
    release = threading.Event()

    class Engine:
        def notebook_table_versions(self, lakehouse_ref, tables):
            release.wait(10)
            return {"versions": {}, "problems": {}}

        def poll_cell(self, version=-1, wait=0.0):
            return {"status": "running"}

        def interrupt_cell(self):
            return {"interrupted": True}

    pipe = _Lines()
    engine = threading.Thread(target=server.serve, args=(Engine(), pipe, pipe), daemon=True)
    engine.start()
    try:
        pipe.sent.put(json.dumps({"id": 1, "method": "notebook_table_versions", "params": {"lakehouse_ref": LH, "tables": ["t"]}}))
        time.sleep(0.2)
        pipe.sent.put(json.dumps({"id": 2, "method": "poll_cell", "params": {}}))
        pipe.sent.put(json.dumps({"id": 3, "method": "interrupt_cell", "params": {}}))
        got = {pipe.replies.get(timeout=2)["id"], pipe.replies.get(timeout=2)["id"]}
        assert got == {2, 3}
    finally:
        release.set()
        pipe.sent.put(None)
        engine.join(15)


def test_a_read_that_never_started_is_a_problem_not_a_failed_call(tmp_path, monkeypatch):
    # 9 tables, 8 readers: the 9th is still waiting when time is up, so it's cancelled and said so.
    service, _ = _service(tmp_path, monkeypatch)
    release = threading.Event()
    monkeypatch.setattr(lakehouse, "table_version", lambda name, lh: release.wait(5) and 1)
    monkeypatch.setattr(prove_service, "VERSION_SECONDS", 0.2)
    names = [f"dbo.t{i}" for i in range(9)]
    try:
        out = service.notebook_table_versions(LH, names)
    finally:
        release.set()
    assert out["versions"] == {}
    assert out["problems"]["dbo.t8"] == "It wasn't read, because the others took too long."
    assert all("wasn't read within" in out["problems"][n] for n in names[:8])


def test_table_version_reads_the_lakehouse_it_is_given_not_the_one_attached(tmp_path, monkeypatch):
    for lh in ("lh1", "lh2"):
        write_deltalake(str(tmp_path / lh / "Tables" / "dbo" / "sales"), pa.table({"id": [1]}))
    write_deltalake(str(tmp_path / "lh1" / "Tables" / "dbo" / "sales"), pa.table({"id": [2]}), mode="append")
    tokens = []
    monkeypatch.setattr(onelake, "lakehouse_root", lambda ws, lh: str(tmp_path / lh))
    monkeypatch.setattr(lakehouse, "storage_options", lambda token, *_a, **_k: tokens.append(token) or {})
    given = lakehouse.Attached("ws1", "lh1", "One", lambda: "tok-1", Path("."))
    monkeypatch.setattr(lakehouse, "_attached", lakehouse.Attached("ws1", "lh2", "Two", lambda: "tok-2", Path(".")))
    assert lakehouse.table_version("sales", given) == 1  # lh1 has two commits; lh2 one
    assert lakehouse.table_version("One.dbo.sales", given) == 1  # the given lakehouse's name in front
    assert tokens == ["tok-1", "tok-1"]
