"""The file-backed read-only tools on LARGE local data: thousands of notebooks, a notebook of 20,000
cells, a local data project whose saved catalog holds 3,000 tables, a Delta table of 5,000 commits,
10,000 receipts, 50,000 saved proofs and a metadata project of 2,000 entities.

Every call, made through ``Registry.invoke`` with the MCP server's own size check, must:

- return a result within MAX_RESULT_BYTES, or a clean ``too_large`` whose hint says how to page;
- page consistently: pages that don't overlap or skip, and a total that matches what was paged;
- finish within BUDGET seconds of the process's CPU time;
- not read what it doesn't show (listing notebooks reads no notebook's cells, unless a tool limited to
  some workspaces needs each one's lakehouse to filter it);
- never open a project's DuckDB file (one writer: the app keeps it open).

The data is written straight to disk in the shapes the engine writes and reads (the notebook format
NotebookStore.save writes, project.json, Delta commit files, receipts named by their SHA-256, the
proof log's JSON lines, a metadata project's TOML files), so making it takes seconds, not the engine's
own paths."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import duckdb
import pytest

from fabric_desktop import receipts
from fabric_desktop.integrations import extensions, scope, services
from fabric_desktop.integrations.capabilities import register_core
from fabric_desktop.integrations.core import CallContext, Caller, IntegrationError, validate
from fabric_desktop.integrations.mcp_server import MAX_RESULT_BYTES, _text
from fabric_desktop.integrations.registry import ReadOnlyAuthorizer, Registry
from fabric_desktop.service import Service

# One call's time limit: 5 s on a 4-core developer PC, three times that on Windows CI, whose runners
# are often two or three times slower. The tools' own timeouts are 30-60 s. The slowest call here takes
# about 4 s, so a call that grows with the data (quadratic work, a file read per row) fails here first.
# A shared CI runner is much slower than a developer's machine, and busier: 3x there. Validating 20,000
# cells takes about 3.5 s alone, nearly 5 s on a busy machine, and 7.6 s on the Linux DuckDB-compat
# lane. The budget catches a call that went quadratic (minutes, as before #3641), not a slow runner.
# Counted in CPU time (time.process_time, every thread of this process: the call runs on a worker thread,
# integrations.core.run_call), not wall time: a busy machine made the 20,000-cell validation take more than
# 5 s of wall time alone, once in 5 runs (WR-1001), while quadratic work still costs minutes of CPU.
BUDGET = 5.0 * (3 if os.environ.get("CI") else 1)

NOTEBOOKS = 5_000
CELLS = 20_000
TABLES = 3_000
COMMITS = 5_000
RECEIPTS = 10_000
PROOFS = 50_000
SIDE_BY_SIDE = 10_000
ENTITIES = 2_000
RUNS = 20_000
TOKEN = "ghp_" + "a" * 36  # in every 1,000th cell of the long notebook: secret removal must reach every page
WORKSPACES = ("ws-0", "ws-1", "ws-2", "ws-3")
LIMITED = frozenset({"ws-0"})  # a tool limited to one of the four workspaces

TIMES: dict[str, tuple[float, float, str]] = {}  # each call's most CPU, its wall time and its result's size


# ---- calling, as the MCP server does

class Limited(ReadOnlyAuthorizer):
    """The permission framework's workspace limit (PermissionAuthorizer.check), without its store."""

    def __init__(self, workspaces: frozenset[str] | None):
        self.workspaces = workspaces

    def check(self, capability, arguments, ctx, bind=None, workspaces=None):
        super().check(capability, arguments, ctx, bind, workspaces)
        ctx.workspaces = self.workspaces
        scope.enforce(capability, self.workspaces, workspaces or (lambda: None))


def registry(workspaces: frozenset[str] | None = None) -> Registry:
    r = Registry(Limited(workspaces))
    register_core(r)
    for ext in extensions.BUILT_IN:  # the built-in extensions' tools read notebooks too
        for cap in extensions.check(ext):
            r.register(cap)
    return r


def sized(result: Any) -> Any:
    """The MCP server's check before it sends a result (mcp_server.call_tool)."""
    text = _text(result)
    if len(text.encode()) > MAX_RESULT_BYTES:
        raise IntegrationError("too_large", f"The result is {len(text.encode()) // 1000} KB.",
                               hint="Ask for a smaller page (limit) or fewer columns.")
    return result


def call(reg: Registry, svc: Any, cap_id: str, **args: Any) -> Any:
    """The tool's result (or its too_large refusal), held to the time budget and the size cap."""
    started, cpu = time.monotonic(), time.process_time()
    try:
        out = reg.invoke(svc, cap_id, args, CallContext(Caller("t", "test"), timeout=60), finish=sized)
    except IntegrationError as err:
        _timed(cap_id, args, time.monotonic() - started, time.process_time() - cpu, "too_large")
        assert err.code == "too_large", f"{cap_id}: {err.code}: {err.message}"
        # Only a tool that pages may answer too_large: its hint (ask for a smaller page) can be followed.
        assert "limit" in reg.get(cap_id).input_schema["properties"], f"{cap_id} is too large and can't be paged"
        assert "limit" in (err.hint or ""), err.hint
        return err
    took, cpu = time.monotonic() - started, time.process_time() - cpu
    size = len(_text(out).encode())
    _timed(cap_id, args, took, cpu, f"{size // 1000} KB")
    assert validate(reg.get(cap_id).output_schema, out) is not None
    assert size <= MAX_RESULT_BYTES
    return out


def _timed(cap_id: str, args: dict[str, Any], took: float, cpu: float, size: str) -> None:
    key = f"{cap_id.removeprefix('fabric_desktop_')}({', '.join(f'{k}={v}' for k, v in args.items() if k != 'name')})"
    if cpu >= TIMES.get(key, (0.0, 0.0, ""))[0]:
        TIMES[key] = (cpu, took, size)
    assert cpu < BUDGET, f"{key} took {cpu:.2f} s of CPU ({took:.2f} s), more than {BUDGET} s"


def ok(result: Any) -> dict[str, Any]:
    assert not isinstance(result, IntegrationError), f"{result.code}: {result.message}"
    return result


def every_page(reg: Registry, svc: Any, cap_id: str, key=lambda r: r["id"], limit: int = 500,
               items: str | tuple[str, ...] = "items", **args: Any) -> list[Any]:
    """Every row, page by page with next_offset: no page overlaps or skips, and the total holds.
    ``items`` is where a page's rows are (a key, or a path of keys)."""
    rows: list[Any] = []
    offset: int | None = 0
    total = None
    while offset is not None:
        page = ok(call(reg, svc, cap_id, offset=offset, limit=limit, **args))
        assert page["offset"] == offset
        assert total is None or page["total"] == total, "the total changed between pages"
        total = page["total"]
        got = page
        for k in (items,) if isinstance(items, str) else items:
            got = got[k]
        assert len(got) == min(limit, total - offset)
        rows += got
        offset = page["next_offset"]
        assert offset is None or offset == len(rows)
    keys = [key(r) for r in rows]
    assert len(keys) == len(set(keys)) == total, "pages overlap or skip"
    return rows


@pytest.fixture(scope="module", autouse=True)
def report():
    yield
    if TIMES:
        width = max(map(len, TIMES))
        print("\nslowest call of each tool at scale:")
        for key, (cpu, took, size) in sorted(TIMES.items(), key=lambda kv: -kv[1][0]):
            print(f"  {key:<{width}}  {cpu:6.2f} s CPU  {took:6.2f} s  {size}")


@pytest.fixture(autouse=True)
def no_database_opened(monkeypatch):
    """No tool call opens a .duckdb file (as test_integrations_damaged_data.no_database_opened)."""
    opened: list[str] = []
    real = duckdb.connect

    def spy(database: str = ":memory:", *args, **kwargs):
        if threading.current_thread().name == "integration-call" and str(database).lower().endswith(".duckdb"):
            opened.append(str(database))
        return real(database, *args, **kwargs)

    monkeypatch.setattr(duckdb, "connect", spy)
    yield
    assert opened == [], f"a tool opened a project's database: {opened}"


# ---- notebooks: 5,000 of them, and one of 20,000 cells

@pytest.fixture(scope="module")
def notebooks(tmp_path_factory):
    svc = Service(root=tmp_path_factory.mktemp("notebooks") / "app")
    svc.notebooks.save("template", [{"type": "markdown", "source": "# Orders"},
                                    {"type": "code", "source": "df = spark.read.table('orders')\ndf.show()"}],
                       {"workspace_id": "WSID", "lakehouse_id": "lh-1", "name": "LH", "workspace_name": "W"})
    template = svc.notebooks.path("template").read_bytes()
    svc.notebooks.path("template").unlink()
    folder = svc.notebooks.folder
    base = time.time() - NOTEBOOKS - 10
    for i in range(NOTEBOOKS):
        path = folder / f"nb {i:05d}.ipynb"
        path.write_bytes(template.replace(b"WSID", WORKSPACES[i % len(WORKSPACES)].encode()))
        os.utime(path, (base + i, base + i))  # nb 04999 is the newest
    cells = []
    for i in range(CELLS):
        if i % 10 == 0:
            cells.append({"cell_type": "markdown", "id": f"m{i:08x}", "metadata": {}, "source": [f"## Step {i}"]})
        else:
            # Each cell reads the one before it, so the dependency graph is one long chain.
            cells.append({"cell_type": "code", "id": f"c{i:08x}", "metadata": {}, "execution_count": None, "outputs": [],
                          "source": [f"v{i} = v{i - 1} + 1  # {TOKEN}" if i % 1000 == 1 else f"v{i} = v{i - 1} + 1"]})
    nb = json.loads(template.replace(b"WSID", b"ws-0"))
    nb["cells"] = cells
    huge = folder / "huge.ipynb"
    huge.write_text(json.dumps(nb), encoding="utf-8")
    os.utime(huge, (base - 5, base - 5))
    return svc


def test_listing_5000_notebooks_pages_and_reads_no_notebook(notebooks, monkeypatch):
    loads: list[str] = []
    real = type(notebooks.notebooks).load

    def counted(self, name):
        loads.append(name)
        return real(self, name)

    monkeypatch.setattr(type(notebooks.notebooks), "load", counted)
    reg = registry()
    rows = every_page(reg, notebooks, "fabric_desktop_list_notebooks", key=lambda r: r["name"])
    assert len(rows) == NOTEBOOKS + 1
    assert rows[0]["name"] == f"nb {NOTEBOOKS - 1:05d}" and rows[-1]["name"] == "huge"  # newest first
    assert [r["modified"] for r in rows] == sorted((r["modified"] for r in rows), reverse=True)
    ok(call(reg, notebooks, "fabric_desktop_list_projects"))
    listed = every_page(reg, notebooks, "fabric_desktop_get_project", key=lambda r: r["name"], items="notebooks",
                        id="notebooks")
    assert listed == rows
    assert loads == [], f"listing read {len(loads)} notebooks"


def test_a_tool_limited_to_one_workspace_lists_its_notebooks_in_time(notebooks):
    reg = registry(LIMITED)
    rows = every_page(reg, notebooks, "fabric_desktop_list_notebooks", key=lambda r: r["name"])
    assert len(rows) == NOTEBOOKS // len(WORKSPACES) + 1  # every fourth, and the huge one (ws-0)
    projects = ok(call(reg, notebooks, "fabric_desktop_list_projects"))["projects"]
    assert projects[0]["items"] == len(rows)
    assert every_page(reg, notebooks, "fabric_desktop_get_project", key=lambda r: r["name"], items="notebooks",
                      id="notebooks") == rows


def test_a_limited_tool_reads_each_notebook_once_and_again_when_it_changes(notebooks, monkeypatch):
    # Was: every page of a limited tool's list read all 5,000 notebooks again (1.4 s a page, 15 s for the list).
    reg = registry(LIMITED)
    ok(call(reg, notebooks, "fabric_desktop_list_notebooks", limit=500))
    loads: list[str] = []
    real = type(notebooks.notebooks).load
    monkeypatch.setattr(type(notebooks.notebooks), "load", lambda self, name: loads.append(name) or real(self, name))
    every_page(reg, notebooks, "fabric_desktop_list_notebooks", key=lambda r: r["name"])
    assert loads == []
    nb = notebooks.notebooks
    try:
        nb.save("moved", [{"type": "code", "source": "x = 1"}], {"workspace_id": "ws-0", "lakehouse_id": "lh-1", "name": "LH"})
        assert ok(call(reg, notebooks, "fabric_desktop_list_notebooks", limit=1))["items"][0]["name"] == "moved"
        nb.save("moved", [{"type": "code", "source": "x = 1"}], {"workspace_id": "ws-1", "lakehouse_id": "lh-1", "name": "LH"})
        names = [r["name"] for r in ok(call(reg, notebooks, "fabric_desktop_list_notebooks", limit=500))["items"]]
        assert "moved" not in names and loads == ["moved", "moved"]
    finally:
        nb.path("moved").unlink(missing_ok=True)


def test_a_notebook_of_20000_cells_pages_its_cells(notebooks):
    # Was: too_large (1.8 MB without the code, more with it), with a hint to ask for a smaller page of a
    # tool that had no pages, so no tool could read the notebook at all.
    reg = registry()
    first = ok(call(reg, notebooks, "fabric_desktop_get_notebook", name="huge"))
    assert first["total"] == CELLS and len(first["cells"]) == 500 and first["next_offset"] == 500
    assert first["lakehouse"]["workspace_id"] == "ws-0"
    cells = every_page(reg, notebooks, "fabric_desktop_get_notebook", key=lambda c: c["number"], name="huge",
                       items="cells", limit=500)
    assert [c["number"] for c in cells] == list(range(1, CELLS + 1))
    leaked = TOKEN in json.dumps(cells)  # not in the assert: pytest's diff of megabytes takes minutes
    assert cells[1]["source"].startswith("v1 = v0 + 1") and "[removed]" in cells[1]["source"] and not leaked
    bare = ok(call(reg, notebooks, "fabric_desktop_get_notebook", name="huge", include_source=False, offset=19_990))
    assert [c["number"] for c in bare["cells"]] == list(range(19_991, CELLS + 1)) and "source" not in bare["cells"][0]
    assert bare["next_offset"] is None


def test_a_notebook_of_20000_cells_pages_its_dependencies_and_validates_in_time(notebooks):
    # Was: get_notebook_dependencies 6.4 MB (too_large) after 7.7 s; validate_notebook 6.4 MB after 19 s.
    reg = registry()
    code = CELLS - CELLS // 10
    deps = every_page(reg, notebooks, "fabric_desktop_get_notebook_dependencies", key=lambda c: c["n"], name="huge",
                      items=("dependencies", "cells"))
    assert len(deps) == code
    chained = {c["n"]: [e["n"] for e in c["upstream"]] for c in deps}
    assert chained[3] == [2] and chained[12] == []  # cell 11 is markdown: v10 is never defined
    validation = ok(call(reg, notebooks, "fabric_desktop_validate_notebook", name="huge"))
    assert validation["this_pc"]["ok"] and len(validation["dependencies"]["cells"]) == 500
    assert validation["dependencies"]["total"] == code and validation["dependencies"]["next_offset"] == 500
    leaked = TOKEN in json.dumps(validation)
    assert not leaked
    # Every code cell after a markdown one uses a name no cell defines: thousands of findings, paged.
    assert validation["total"] == sum(validation["counts"].values()) > 1000
    assert len(validation["findings"]) == 500 and validation["next_offset"] == 500
    tail = ok(call(reg, notebooks, "fabric_desktop_validate_notebook", name="huge", offset=validation["total"] - 2))
    assert len(tail["findings"]) == 2 and tail["next_offset"] is None
    assert not {json.dumps(f) for f in tail["findings"]} & {json.dumps(f) for f in validation["findings"]}


def test_the_outline_of_a_notebook_of_20000_cells_pages(notebooks):
    # Was: too_large (an outline of 20,000 cells is 1.4 MB), and the tool had no pages to ask for.
    reg = registry()
    cells = every_page(reg, notebooks, "notebook_outline_get", key=lambda c: c["number"], name="huge", items="cells")
    assert [c["number"] for c in cells] == list(range(1, CELLS + 1))
    assert cells[0]["headings"] == [{"level": 2, "text": "Step 0"}] and cells[1]["functions"] == []


def test_notebook_resources_at_scale(notebooks):
    reg = registry()
    for uri in ("fabric-desktop://notebooks?limit=500", "fabric-desktop://notebooks?offset=4900&limit=500",
                "fabric-desktop://projects", "fabric-desktop://projects/notebooks",
                "fabric-desktop://notebooks/huge", "fabric-desktop://notebooks/huge/dependencies",
                "fabric-desktop://notebooks/huge/validation"):
        cap, args = reg.resolve(uri)
        call(reg, notebooks, cap.id, **args)


# ---- a local data project: 3,000 tables in its saved catalog, and a Delta table of 5,000 commits

@pytest.fixture(scope="module")
def local(tmp_path_factory):
    base = tmp_path_factory.mktemp("local")
    svc = Service(root=base / "app")
    pid = svc.local_create_project("Big")["id"]
    svc.local_write_delta(pid, "main.history", "SELECT 1 AS id, 'a' AS name")  # version 0, written by the engine
    svc.local_data.close_all()
    proj = svc.local_data.store.load(pid)
    log = Path(proj.catalog["main.history"]["folder"]) / "_delta_log"
    stamp = int(time.time() * 1000) - COMMITS * 1000
    for v in range(1, COMMITS):  # empty appends: a commit with only its commitInfo is a valid Delta version
        info = {"commitInfo": {"timestamp": stamp + v * 1000, "operation": "WRITE",
                               "operationParameters": {"mode": "Append"},
                               "operationMetrics": {"num_added_rows": v, "num_added_files": 0, "num_removed_files": 0}}}
        (log / f"{v:020d}.json").write_text(json.dumps(info) + "\n", encoding="utf-8")
    columns = [{"name": f"column_{j}", "type": "BIGINT" if j % 2 else "VARCHAR"} for j in range(8)]
    for i in range(TABLES):
        schema, table = f"s{i % 7}", f"table_{i:04d}"
        proj.catalog[f"{schema}.{table}"] = {"schema": schema, "table": table, "kind": "file", "format": "parquet",
                                             "source": "src-1", "folder": str(base / "data" / table), "files": 3,
                                             "bytes": 12_345, "status": "ok", "columns": columns}
    svc.local_data.store.save(proj)
    svc.pid = pid
    return svc


def test_3000_local_tables_page_consistently(local):
    reg = registry()
    rows = every_page(reg, local, "fabric_desktop_get_local_tables", key=lambda r: (r["schema"], r["table"]), project=local.pid)
    assert len(rows) == TABLES + 1
    keys = [(r["schema"].lower(), r["table"].lower()) for r in rows]
    assert keys == sorted(keys)
    ok(call(reg, local, "fabric_desktop_list_local_projects"))
    cap, args = reg.resolve(f"fabric-desktop://local-data/{local.pid}/tables?limit=500")
    ok(call(reg, local, cap.id, **args))


def test_a_delta_table_of_5000_commits(local):
    reg = registry()
    out = ok(call(reg, local, "fabric_desktop_get_local_table_history", project=local.pid, table="main.history", limit=1000))
    assert out["version"] == COMMITS - 1
    assert [v["version"] for v in out["versions"]] == list(range(COMMITS - 1, COMMITS - 1001, -1))
    small = ok(call(reg, local, "fabric_desktop_get_local_table_history", project=local.pid, table="main.history", limit=5))
    assert [v["version"] for v in small["versions"]] == [COMMITS - 1 - i for i in range(5)]


# ---- proofs, side-by-side runs and receipts

def _record(i: int, kind: str) -> dict[str, Any]:
    side = "pc" if kind == "proof" else "local"
    return {"id": f"{kind[:2]}-{i:06d}", "name": f"nb {i % 50:05d}", "state": "done",
            "started_at": f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}T{i % 24:02d}:00:{i % 60:02d}.{i:06d}Z",
            "lakehouse": {"workspace_id": WORKSPACES[i % len(WORKSPACES)], "lakehouse_id": "lh-1"},
            side: {"state": "done", "seconds": 1.5, "cells": {"1": {"outputs": ["a row of data"]}}},
            "fabric": {"state": "done", "job_id": f"job-{i}"},
            "tables": [{"table": "dbo.orders", "result": "match", "examples": [{"id": 1}]}],
            "verdict": "match"}


@pytest.fixture(scope="module")
def records(tmp_path_factory):
    svc = Service(root=tmp_path_factory.mktemp("records") / "app")
    svc.root.mkdir(parents=True, exist_ok=True)
    (svc.root / "proofs.jsonl").write_text("".join(json.dumps(_record(i, "proof")) + "\n" for i in range(PROOFS)),
                                           encoding="utf-8")
    (svc.root / "side_by_side.jsonl").write_text(
        "".join(json.dumps(_record(i, "side_by_side")) + "\n" for i in range(SIDE_BY_SIDE)), encoding="utf-8")
    folder = svc.root / "receipts"
    folder.mkdir()
    for i in range(RECEIPTS):
        body = receipts.new_receipt("proof", notebook={"name": f"nb {i % 50:05d}"},
                                    inputs={"lakehouse": {"workspace_id": WORKSPACES[i % len(WORKSPACES)], "lakehouse_id": "lh-1"}},
                                    verification={"verdict": "match", "tables": [{"table": "dbo.orders", "examples": [{"id": 1}]}]})
        body["created_at"] = f"2026-01-01T00:00:00.{i:06d}+00:00"
        data = receipts.canonical(body)
        (folder / f"{hashlib.sha256(data).hexdigest()}.json").write_bytes(data)
    return svc


@pytest.mark.parametrize("kind, count", [("proofs", PROOFS), ("side_by_side", SIDE_BY_SIDE)])
def test_proof_and_side_by_side_logs_page_in_time(records, kind, count, monkeypatch):
    # Was: every record was copied and redacted (services._metadata_only) before the page was taken:
    # 50,000 copies for a page of 500, 3.7 s a page of proofs.
    copied: list[str] = []
    real = services._metadata_only
    monkeypatch.setattr(services, "_metadata_only", lambda r: copied.append(r.get("id")) or real(r))
    reg = registry()
    first = ok(call(reg, records, f"fabric_desktop_list_{kind}", limit=500))
    assert first["total"] == count and len(first["items"]) == 500
    assert len(copied) == 500, f"{len(copied)} records copied for a page of 500"
    assert "a row of data" not in json.dumps(first)
    last = ok(call(reg, records, f"fabric_desktop_list_{kind}", offset=count - 10, limit=500))
    assert len(last["items"]) == 10 and last["next_offset"] is None
    assert {r["id"] for r in first["items"]}.isdisjoint(r["id"] for r in last["items"])
    named = ok(call(reg, records, f"fabric_desktop_list_{kind}", name="nb 00007", limit=500))
    assert named["total"] == count // 50
    got = ok(call(reg, records, f"fabric_desktop_get_{'proof' if kind == 'proofs' else kind}", id=first["items"][0]["id"]))
    assert "a row of data" not in json.dumps(got)
    cap, args = reg.resolve(f"fabric-desktop://{kind.replace('_', '-')}?limit=500")
    ok(call(reg, records, cap.id, **args))


def test_every_page_of_10000_side_by_side_runs_and_adjacent_pages_of_50000_proofs(records):
    # Was: each page of proofs copied and redacted all 50,000 saved proofs before taking its 500 (3.7 s a
    # page, so 100 pages took six minutes); now only the page's 500 are (1 s a page: reading the log).
    reg = registry()
    rows = every_page(reg, records, "fabric_desktop_list_side_by_side")
    assert len(rows) == SIDE_BY_SIDE
    assert [r["started_at"] for r in rows] == sorted((r["started_at"] for r in rows), reverse=True)
    pages = [ok(call(reg, records, "fabric_desktop_list_proofs", offset=offset, limit=500))
             for offset in (24_500, 25_000, 25_500)]
    ids = [r["id"] for p in pages for r in p["items"]]
    assert len(ids) == len(set(ids)) == 1500 and [p["next_offset"] for p in pages] == [25_000, 25_500, 26_000]
    started = [r["started_at"] for p in pages for r in p["items"]]
    assert started == sorted(started, reverse=True)


def test_10000_receipts_page_in_time(records):
    reg = registry()
    first = ok(call(reg, records, "fabric_desktop_list_receipts", limit=500))
    assert first["total"] == RECEIPTS and all(r["valid"] for r in first["items"])
    created = [r["created_at"] for r in first["items"]]
    assert created == sorted(created, reverse=True) and created[0].endswith(f"{RECEIPTS - 1:06d}+00:00")
    tail = ok(call(reg, records, "fabric_desktop_list_receipts", offset=RECEIPTS - 3, limit=500))
    assert len(tail["items"]) == 3 and tail["next_offset"] is None
    named = ok(call(reg, records, "fabric_desktop_list_receipts", name="nb 00003", limit=500))
    assert named["total"] == RECEIPTS // 50
    got = ok(call(reg, records, "fabric_desktop_get_receipt", id=first["items"][0]["id"]))
    assert "examples" in json.dumps(got) and '"id": 1' not in json.dumps(got)
    cap, args = reg.resolve("fabric-desktop://receipts?limit=500")
    ok(call(reg, records, cap.id, **args))


def test_a_limited_tool_lists_records_in_time(records):
    reg = registry(LIMITED)
    proofs = ok(call(reg, records, "fabric_desktop_list_proofs", limit=500))
    assert proofs["total"] == PROOFS // len(WORKSPACES)
    receipts_page = ok(call(reg, records, "fabric_desktop_list_receipts", limit=500))
    assert receipts_page["total"] == RECEIPTS // len(WORKSPACES)
    sbs = ok(call(reg, records, "fabric_desktop_list_side_by_side", limit=500))
    assert sbs["total"] == SIDE_BY_SIDE // len(WORKSPACES)


# ---- a metadata project of 2,000 entities, with a run log of 20,000 runs

@pytest.fixture(scope="module")
def meta(tmp_path_factory):
    import polars as pl
    from deltalake import write_deltalake

    base = tmp_path_factory.mktemp("meta")
    svc = Service(root=base / "app")
    crm = base / "crm"
    svc.meta_init(str(crm), "3")
    assert {r["status"] for r in svc.meta_run()} == {"ok"}
    entities = crm / "metadata" / "entities"
    columns = "\n".join(f'col_{j} = "string"' for j in range(10))
    for k in range((ENTITIES - 6) // 3 + 1):
        for layer, source in (("bronze", f'files = "landing/e{k}/*.csv"'), ("silver", f'entity = "bronze.e{k}"'),
                              ("gold", f'entity = "silver.e{k}"')):
            if len(list(entities.glob("*.toml"))) >= ENTITIES:
                break
            derive = '\n[[derive]]\ncolumn = "col_9"\nexpr = "upper(col_0)"\n' if layer != "bronze" else ""
            (entities / f"{layer}.e{k}.toml").write_text(
                f'name = "{layer}.e{k}"\nowner = "me"\n\n[source]\n{source}\n\n[load]\nmode = "full"\n\n'
                f'[contract]\nkeys = ["col_0"]\n\n[contract.columns]\n{columns}\n{derive}', encoding="utf-8")
    assert len(list(entities.glob("*.toml"))) == ENTITIES
    log = crm / ".local" / "dev" / "LH_Meta" / "Tables" / "meta" / "run_log"
    real = pl.read_delta(str(log))
    row = real.row(0, named=True)
    more = pl.DataFrame([row | {"run_id": f"r-{i:08d}", "entity": f"silver.e{i % 600}",
                                "started_at": f"2026-01-01T00:00:00.{i:06d}+00:00"} for i in range(RUNS)],
                        schema=real.schema)
    write_deltalake(str(log), more.to_arrow(), mode="append")
    svc.crm = crm
    return svc


def test_a_metadata_project_of_2000_entities(meta):
    reg = registry()
    projects = ok(call(reg, meta, "fabric_desktop_list_projects"))["projects"]
    assert projects[1]["entities"] == ENTITIES
    # Was: too_large, with a hint to ask for a smaller page of a tool that had no pages.
    first = ok(call(reg, meta, "fabric_desktop_get_project", id="metadata"))
    assert first["total"] == ENTITIES and len(first["entities"]) == 500 and len(first["run_order"]) == ENTITIES
    entities = every_page(reg, meta, "fabric_desktop_get_project", key=lambda e: e["name"], items="entities", id="metadata")
    assert len(entities) == ENTITIES and all(e["columns"] for e in entities)
    ok(call(reg, meta, "fabric_desktop_validate_project"))
    columns = ok(call(reg, meta, "fabric_desktop_get_lineage", entity="gold.e5"))
    assert "col_9" in columns["columns"]
    traced = ok(call(reg, meta, "fabric_desktop_get_lineage", entity="bronze.e5", column="col_0"))
    assert traced["downstream"]
    for uri in ("fabric-desktop://projects/metadata", "fabric-desktop://projects/metadata/validation",
                "fabric-desktop://projects/metadata/lineage/silver.e7"):
        cap, args = reg.resolve(uri)
        call(reg, meta, cap.id, **args)


def test_20000_project_runs_page_consistently(meta):
    reg = registry()
    first = ok(call(reg, meta, "fabric_desktop_list_project_runs", limit=500))
    assert first["total"] == RUNS + 6
    tail = ok(call(reg, meta, "fabric_desktop_list_project_runs", offset=RUNS, limit=500))
    assert len(tail["items"]) == 6 and tail["next_offset"] is None
    assert {r["run_id"] for r in first["items"]}.isdisjoint(r["run_id"] for r in tail["items"])
    run = ok(call(reg, meta, "fabric_desktop_get_project_run", run_id=first["items"][0]["run_id"]))
    assert run["steps"]


def test_only_the_last_two_notebooks_and_graphs_read_are_kept(tmp_path):
    """A tool paging many notebooks keeps two of each (megabytes each), the latest read, not all of them."""
    from fabric_desktop.integrations import services as services_mod

    reads = []

    class Notebooks:
        def path(self, name):
            return tmp_path / f"{name}.json"

        def load(self, name):
            reads.append(name)
            return {"name": name}

    svc = SimpleNamespace(notebooks=Notebooks())
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.json").write_text("{}")
    for kind in ("notebook", "dependencies"):
        reads.clear()
        for name in ("a", "b", "c", "c", "b"):
            services_mod._from_file(svc, name, kind, svc.notebooks.load)
        assert reads == ["a", "b", "c"], (kind, reads)  # c and b were kept
        kept = svc._integration_from_file[kind]
        assert sorted(kept) == [str(tmp_path / "b.json"), str(tmp_path / "c.json")], (kind, sorted(kept))


def test_calls_on_several_threads_share_what_is_kept_without_an_error(tmp_path):
    """The HTTP transports run calls on several threads: trimming what is kept never fails one."""
    from fabric_desktop.integrations import services as services_mod

    class Notebooks:
        def path(self, name):
            return tmp_path / f"{name}.json"

        def load(self, name):
            return {"name": name}

    svc = SimpleNamespace(notebooks=Notebooks())
    names = [f"n{i}" for i in range(40)]
    for name in names:
        (tmp_path / f"{name}.json").write_text("{}")
    errors, go = [], threading.Barrier(8)

    def page(offset):
        go.wait()
        try:
            for _ in range(50):
                for name in names[offset::8]:
                    assert services_mod._from_file(svc, name, "notebook", svc.notebooks.load) == {"name": name}
        except Exception as exc:  # noqa: BLE001 - collected for the assert below
            errors.append(repr(exc))

    threads = [threading.Thread(target=page, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors[:3]
    assert len(svc._integration_from_file["notebook"]) <= services_mod._KEPT["notebook"]
