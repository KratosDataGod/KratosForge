"""Mutation-testing kills for side_by_side_service.py (docs/quality/mutation-testing.md, batch 599): which
Fabric notebook kind a run publishes, which saved lines count as side-by-side runs, the Fabric run's
elapsed seconds and the rounding of this PC's split."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from fabric_desktop import side_by_side_service as sbss
from fabric_desktop.side_by_side_service import SideBySideMixin, _engine

LOCAL = {"type": "code", "source": "from fabric_desktop import lakehouse\nlakehouse.sql('select 1')"}
SPARK = {"type": "code", "source": "spark.sql('select 1')"}
PLAIN = {"type": "code", "source": "print(1)"}


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


@pytest.mark.parametrize("cells, kind", [
    ([LOCAL], "python"),
    ([LOCAL, SPARK], "spark"),
    ([SPARK], "spark"),
    ([PLAIN], "spark"),
    ([], "spark"),
])
def test_only_a_notebook_using_the_local_module_and_not_spark_is_published_as_python(cells, kind):
    assert _engine(cells) == kind


class Host(SideBySideMixin):
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)


def test_a_saved_line_that_is_json_but_not_a_run_is_skipped(tmp_path):
    host = Host(tmp_path / "app")
    host.side_by_side_file.write_bytes(
        b'{"id": "r1", "notebook": "NB"}\n'
        b'{"notebook": "no id"}\n'
        b'{"id": 7}\n'
        b'["id", "r2"]\n'
        b'"r3"\n'
        b'{"id": "r4"}\n')
    assert [r["id"] for r in host._sbs_saved()] == ["r1", "r4"]


# ---- the Fabric side's elapsed time, and this PC's split

class _Clock:
    """Starts at 100 s and moves 10 s on each sleep."""

    def __init__(self):
        self.now = 100.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += 10


class _NoTiming:
    def __init__(self, token):
        pass

    def read_bytes(self, *a):
        raise FileNotFoundError("timing file")


class _FabricHost(Host):
    def __init__(self, root: Path):
        super().__init__(root)
        self.fabric = SimpleNamespace(job_instance=lambda *a: {"status": "Completed"})
        self.fabric_jobs = SimpleNamespace(run_item_job=lambda *a: "job1")
        self.auth = SimpleNamespace(storage_token=lambda: "t")

    def _publish(self, *a, **kw):
        return {"workspace_id": "w", "id": "nb", "url": "u", "workspace_name": "WS"}

    def _log_fabric_run(self, entry):
        pass

    def _cost_settings(self):
        return {"python_cu": 1, "spark_cu": 2, "price_per_cu_hour": 1, "currency": "USD"}


def test_the_fabric_run_shows_the_seconds_since_it_started(tmp_path, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(sbss, "time", SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep))
    monkeypatch.setattr(sbss, "FileStore", _NoTiming)
    host = _FabricHost(tmp_path / "app")
    r = {"id": "r1", "name": "NB", "fabric": {"status": "pending", "engine": "spark", "vcores": 4}}
    host._sbs_fabric(r, [], {"workspace_id": "w", "lakehouse_id": "l", "name": "LH"}, None, {})
    assert r["fabric"]["elapsed"] == 10
    assert r["fabric"]["status"] == "ok"


def test_processing_and_waiting_are_each_rounded_to_the_hundredth():
    split = sbss._split(1.23456, [{"wait_seconds": 0.11111}])
    assert split["processing_seconds"] == 1.12
    assert split["upload_wait_seconds"] == 0.11
