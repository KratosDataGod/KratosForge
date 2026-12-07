"""X-ray's Vacuum on a OneLake table: what it says Fabric's VACUUM deletes, and how many bytes.

xray_vacuum_preview runs VACUUM's dry run on the table's abfss:// URI and sizes the files it names from a
recursive listing of the table's folder through OneLake's DFS API (FileStore.list). Here the table lives in
test_onelake_log_retention's stand-in Azure Blob service (its own process), opened with OneLake's
storage_options, and the DFS listing is answered from that service's blobs at FileStore's HTTP session: the
List Paths reply names each path as it is stored, in pages, as OneLake does. Partition values that need
escaping are written three ways: by delta-rs straight to OneLake, by delta-rs on this PC and uploaded, and
in Spark's spelling (Fabric's own writer: a space or é left as is, the folder name percent-encoded once more in
the log). Fabric's table maintenance job is Spark's VACUUM, which also deletes old files no version names;
delta-rs's full VACUUM, run for real against the service, stands in for it.
"""

from __future__ import annotations

import json
import ntpath
import os
import re
import shutil
import time
import urllib.request
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, urlsplit

import pyarrow as pa
import pytest
import requests
from deltalake import DeltaTable, write_deltalake

import fabric_desktop.xray_service as xs
from fabric_desktop import maintenance, onelake
from fabric_desktop.service import Service
from tests.module_time import own_module
from tests.test_delta_path_spellings import VALUES, _partitioned
from tests.test_onelake_log_retention import WS, Service as BlobService, service  # noqa: F401 - a fixture

LH_ID = "lh-silver"
DFS_PAGE = 3  # paths a List Paths reply gives at most (OneLake: 5000)
DAY = 24 * 3600
# Spark's escapePathName: the characters it percent-encodes in a partition folder's name.
_SPARK_ESCAPED = set('"#%\'*/:=?\\\x7f{[]^')


def _spark_folder(value: str) -> str:
    return "".join(f"%{ord(c):02X}" if c in _SPARK_ESCAPED or ord(c) < 32 else c for c in value)


class _DfsStandIn:
    """FileStore's HTTP session, answering OneLake's List Paths (GET /<workspace>?resource=filesystem) from
    the stand-in Blob service: each path named as stored (no decoding), folders included, in pages."""

    def __init__(self, blobs: BlobService, leave_out: set[str] = frozenset()):  # type: ignore[assignment]
        self.blobs, self.leave_out, self.calls = blobs, leave_out, 0

    def _blobs(self, prefix: str) -> list[tuple[str, int]]:
        out, marker = [], ""
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        while True:
            url = (f"{self.blobs.endpoint}/{WS}?restype=container&comp=list&prefix={quote(prefix, safe='')}"
                   f"&marker={quote(marker, safe='')}")
            with opener.open(url, timeout=30) as r:
                xml = r.read().decode()
            out += [(_unxml(n), int(s)) for n, s in
                    re.findall(r"<Blob><Name>([^<]*)</Name>.*?<Content-Length>(\d+)</Content-Length>", xml)]
            marker = _unxml(re.search(r"<NextMarker>([^<]*)</NextMarker>", xml).group(1))  # type: ignore[union-attr]
            if not marker:
                return out

    def get(self, url: str, params: dict[str, str], headers: dict[str, str], timeout: float) -> requests.Response:
        self.calls += 1
        u = urlsplit(url)
        assert u.netloc == onelake.DFS_HOST and u.path == f"/{WS}" and params["resource"] == "filesystem"
        assert params["recursive"] == "true" and headers["Authorization"] == "Bearer tok"
        directory = params["directory"].rstrip("/")
        paths: dict[str, dict[str, str]] = {}
        for name, size in self._blobs(directory + "/"):
            if name[len(LH_ID) + 1:] in self.leave_out:
                continue
            parts = name.split("/")
            for i in range(len(directory.split("/")) + 1, len(parts)):
                paths.setdefault("/".join(parts[:i]), {"name": "/".join(parts[:i]), "isDirectory": "true",
                                                       "contentLength": "0"})
            paths[name] = {"name": name, "contentLength": str(size), "lastModified": "Thu, 26 Nov 2026 10:00:00 GMT"}
        names = sorted(paths)
        first = int(params.get("continuation") or 0)
        resp = requests.Response()
        resp.status_code = 200
        resp._content = json.dumps({"paths": [paths[n] for n in names[first:first + DFS_PAGE]]}).encode()
        if first + DFS_PAGE < len(names):
            resp.headers["x-ms-continuation"] = str(first + DFS_PAGE)
        return resp


def _unxml(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")


@pytest.fixture
def onelake_svc(service, tmp_path, monkeypatch):  # noqa: F811
    """X-ray's service with its OneLake table at the stand-in: TableRef's abfss:// URI and OneLake's own
    storage_options sent to the Blob service, FileStore's listing answered by _DfsStandIn. No metadata
    project, so Vacuum keeps Fabric's default 7 days."""
    svc = Service(root=tmp_path / "app")
    monkeypatch.setattr(xs, "storage_options", service.options)
    monkeypatch.setattr(Service, "auth", property(lambda self: SimpleNamespace(storage_token=lambda: "tok")), raising=False)
    monkeypatch.setattr(svc, "_wl_token", lambda _s: "token", raising=False)
    monkeypatch.setattr(svc, "_risk_capacity", lambda *a: None, raising=False)
    dfs = _DfsStandIn(service)
    monkeypatch.setattr(xs, "FileStore", lambda token: onelake.FileStore(token, session=dfs, sleep=lambda _s: None))
    return SimpleNamespace(svc=svc, blobs=service, dfs=dfs, tmp=tmp_path)


def _prefix(table: str) -> str:
    return f"{LH_ID}/Tables/dbo/{table}"


def _uri(table: str) -> str:
    return onelake.TableRef(WS, LH_ID, "dbo", table).uri


def _sizes(blobs: BlobService, table: str) -> dict[str, int]:
    """Every blob of the table outside its log, relative to the table, with its size: the service's own view."""
    mark = _prefix(table) + "/"
    return {n[len(mark):]: s for n, s in _DfsStandIn(blobs)._blobs(mark) if "/_delta_log/" not in "/" + n[len(mark):]}


def _native(blobs: BlobService, tmp: Path, table: str, value: str) -> None:
    """Three overwrites of one partition, written by delta-rs straight to OneLake; version 1's file removed 20
    days ago and every file 30 days old, as _partitioned makes them on this PC."""
    for i in range(3):
        write_deltalake(_uri(table), pa.table({"id": [i], "region": [value]}), mode="overwrite",
                        partition_by=["region"], storage_options=blobs.options())
    local = tmp / f"pull-{table}"
    (local / "_delta_log").mkdir(parents=True)
    for v, days in ((1, 20), (2, 2)):  # the removes' dates, as _age_removes sets them, on the log OneLake holds
        commit = f"{v:020d}.json"
        raw = _get(blobs, f"{_prefix(table)}/_delta_log/{commit}").decode()
        ms = int((time.time() - days * DAY) * 1000)
        (local / "_delta_log" / commit).write_text(re.sub(r'"deletionTimestamp":\d+', f'"deletionTimestamp":{ms}', raw),
                                                  encoding="utf-8")
    blobs.upload(local, _prefix(table))
    for name in _sizes(blobs, table):
        blobs.admin("date", name=f"{_prefix(table)}/{name}", mtime=str(time.time() - 30 * DAY))


def _get(blobs: BlobService, name: str) -> bytes:
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            f"{blobs.endpoint}/{WS}/{quote(name)}", timeout=30) as r:
        return r.read()


def _uploaded(blobs: BlobService, tmp: Path, table: str, value: str, spark: bool = False) -> Path:
    """_partitioned's table made on this PC and uploaded, in delta-rs's spelling or (``spark``) Spark's."""
    local = tmp / f"local-{table}"
    _partitioned(str(local), value)
    if spark:
        folder = next(p for p in local.iterdir() if p.name.startswith("region="))
        named = "region=" + _spark_folder(value)
        folder.rename(local / named)
        for commit in (local / "_delta_log").glob("*.json"):
            stat = commit.stat()
            text = commit.read_text(encoding="utf-8")
            commit.write_text(text.replace(folder.name.replace("%", "%25"), quote(named, safe="=")), encoding="utf-8")
            os.utime(commit, (stat.st_atime, stat.st_mtime))
    blobs.upload(local, _prefix(table))
    return local


WRITERS = {"delta-rs to OneLake": lambda b, tmp, t, v: _native(b, tmp, t, v),
           "delta-rs, uploaded": lambda b, tmp, t, v: _uploaded(b, tmp, t, v),
           "Spark": lambda b, tmp, t, v: _uploaded(b, tmp, t, v, spark=True)}


# ---- the sizes: every file VACUUM names is found in the listing by the name it gives

@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("value", VALUES)
def test_xray_sizes_each_file_vacuum_names_by_its_name_in_onelake(onelake_svc, value, writer, windows, monkeypatch):
    """However the partition value is spelled on OneLake, the dry run and the DFS listing name the file alike:
    the bytes are exactly that file's, never 0 for a name the listing spells another way. On Windows (case
    ignored on this PC's disk) a OneLake name is still compared as it is."""
    if windows:
        monkeypatch.setattr(own_module(monkeypatch, maintenance, "os.path"), "normcase", ntpath.normcase)
    table = "t" + uuid.uuid4().hex[:8]
    WRITERS[writer](onelake_svc.blobs, onelake_svc.tmp, table, value)
    rows = DeltaTable(_uri(table), storage_options=onelake_svc.blobs.options()).to_pyarrow_table().to_pylist()
    assert rows == [{"id": 2, "region": value}]  # the spelling is one the table reads back
    sizes = _sizes(onelake_svc.blobs, table)
    out = onelake_svc.svc.xray_vacuum_preview(WS, LH_ID, table, "dbo", "LH_Silver")
    doomed = _full_dry_run(onelake_svc.blobs, table)
    assert len(doomed) == 1 and doomed[0] in sizes  # version 0's file, removed 20 days ago
    assert out["files"] == 1 and out["bytes"] == sizes[doomed[0]] > 0 and out["keep_days"] == 7
    assert onelake_svc.dfs.calls > 1  # the listing came in pages
    assert set(sizes) == set(_sizes(onelake_svc.blobs, table))  # a dry run: nothing deleted


# ---- the files: what Fabric's VACUUM (Spark's, full) deletes, not only what a commit removed

def _full_dry_run(blobs: BlobService, table: str) -> list[str]:
    """What Spark's VACUUM keeping 7 days would delete: delta-rs's full VACUUM, dry run."""
    return DeltaTable(_uri(table), storage_options=blobs.options()).vacuum(
        retention_hours=maintenance.retention_hours(7), dry_run=True, enforce_retention_duration=False, full=True)


def _strays(local: Path, blobs: BlobService, table: str) -> dict[str, str]:
    """Files no version names, beside a table already on OneLake: old ones Spark's VACUUM deletes (a stopped
    job's data file, a note someone dropped in), and ones it keeps (touched inside the history kept, hidden)."""
    folder = next(p for p in local.iterdir() if p.name.startswith("region="))
    old = time.time() - 30 * DAY
    extra = local / "extra"
    made = {}
    for rel, when in ((f"{folder.name}/part-00000-{uuid.uuid4()}-c000.snappy.parquet", old),
                      ("notes.txt", old),
                      (f"{folder.name}/part-00000-{uuid.uuid4()}-c000.snappy.parquet", time.time() - DAY),
                      ("_scratch/part-00000-old.parquet", old), (".hidden", old)):
        path = extra / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(os.urandom(100 + len(made) * 37))
        os.utime(path, (when, when))
        made[rel] = "deleted" if when == old and not rel.startswith(("_", ".")) else "kept"
    blobs.upload(extra, _prefix(table))
    return made


@pytest.mark.parametrize("value", ["North America", "café"])
def test_xray_counts_the_old_files_no_version_names_that_fabrics_vacuum_deletes(onelake_svc, value):
    """Fabric's table maintenance runs Spark's VACUUM, which deletes every old file outside the log that no
    version names. The preview counts and sizes them too, and names exactly what a full VACUUM then deletes."""
    table = "t" + uuid.uuid4().hex[:8]
    local = _uploaded(onelake_svc.blobs, onelake_svc.tmp, table, value)
    strays = _strays(local, onelake_svc.blobs, table)
    sizes = _sizes(onelake_svc.blobs, table)
    removed = maintenance.vacuum_preview(_uri(table), 7, onelake_svc.blobs.options())  # what a commit removed
    out = onelake_svc.svc.xray_vacuum_preview(WS, LH_ID, table, "dbo", "LH_Silver")
    goes = set(removed) | {rel for rel, fate in strays.items() if fate == "deleted"}
    assert len(removed) == 1 and out["files"] == len(goes) == 3
    assert out["bytes"] == sum(sizes[f] for f in goes)
    DeltaTable(_uri(table), storage_options=onelake_svc.blobs.options()).vacuum(
        retention_hours=maintenance.retention_hours(out["keep_days"]), dry_run=False,
        enforce_retention_duration=False, full=True)
    mark = _prefix(table) + "/"
    assert {n[len(mark):] for n in onelake_svc.blobs.admin()["deleted"] if n.startswith(mark)} == goes
    assert DeltaTable(_uri(table), storage_options=onelake_svc.blobs.options()).to_pyarrow_table().to_pylist() \
        == [{"id": 2, "region": value}]


def test_xray_says_nothing_to_vacuum_only_when_fabrics_vacuum_would_delete_nothing(onelake_svc):
    """No commit removed a file long enough ago, but an old file no version names is there: Fabric's VACUUM
    deletes it, so the preview counts it (the Vacuum button stays on)."""
    table = "t" + uuid.uuid4().hex[:8]
    local = onelake_svc.tmp / table
    write_deltalake(str(local), pa.table({"id": [1], "region": ["eu"]}), partition_by=["region"])
    onelake_svc.blobs.upload(local, _prefix(table))
    stray = local / "region=eu" / f"part-00000-{uuid.uuid4()}-c000.snappy.parquet"
    extra = onelake_svc.tmp / "extra"
    (extra / "region=eu").mkdir(parents=True)
    shutil.copy(next((local / "region=eu").glob("*.parquet")), extra / "region=eu" / stray.name)
    os.utime(extra / "region=eu" / stray.name, (time.time() - 30 * DAY,) * 2)
    onelake_svc.blobs.upload(extra, _prefix(table))
    out = onelake_svc.svc.xray_vacuum_preview(WS, LH_ID, table, "dbo", "LH_Silver")
    assert out["files"] == 1 and out["bytes"] == _sizes(onelake_svc.blobs, table)[f"region=eu/{stray.name}"]


# ---- fail-safe: a file the listing doesn't name leaves the size unknown, never too small

def test_a_file_the_listing_does_not_name_leaves_the_size_unknown_not_smaller(onelake_svc, monkeypatch):
    table = "t" + uuid.uuid4().hex[:8]
    _uploaded(onelake_svc.blobs, onelake_svc.tmp, table, "North America")
    doomed = _full_dry_run(onelake_svc.blobs, table)
    assert len(doomed) == 1
    dfs = _DfsStandIn(onelake_svc.blobs, leave_out={f"Tables/dbo/{table}/{doomed[0]}"})
    monkeypatch.setattr(xs, "FileStore", lambda token: onelake.FileStore(token, session=dfs, sleep=lambda _s: None))
    out = onelake_svc.svc.xray_vacuum_preview(WS, LH_ID, table, "dbo", "LH_Silver")
    assert out["files"] == 1 and out["bytes"] is None


# ---- the scan's numbers for the same tables: from the log's add actions, whatever the spelling

@pytest.mark.parametrize("writer", WRITERS)
def test_xray_health_counts_and_sizes_escaped_partitions_on_onelake_as_stored(onelake_svc, writer):
    """The scan's files, bytes, small-file advice and versions since VACUUM for a OneLake table come from its
    log: the files the current version reads, each the size it has on OneLake."""
    table = "t" + uuid.uuid4().hex[:8]
    for i, value in enumerate(VALUES):
        WRITERS[writer](onelake_svc.blobs, onelake_svc.tmp, table + str(i), value)
    for i in range(len(VALUES)):
        name = table + str(i)
        options = onelake_svc.blobs.options()
        h = maintenance.health(_uri(name), options)
        read = DeltaTable(_uri(name), storage_options=options).file_uris()
        sizes = _sizes(onelake_svc.blobs, name)
        assert len(read) == 1
        current, = (rel for rel in sizes if rel.rsplit("/", 1)[-1] == read[0].rsplit("/", 1)[-1])
        assert (h["files"], h["bytes"], h["versions_since_vacuum"]) == (1, sizes[current], 3)
        assert not any("small files" in a for a in h["advice"])
