"""docs/backup.md's commands, run the way a person runs them: `python -m fabric_desktop.cli backup` and
`restore` as their own processes, against a data folder found through LOCALAPPDATA, as on a PC. The other
backup tests call the functions in-process; this one checks the commands themselves, so the Windows CI job
runs the page's steps on Windows. On Windows it also runs the page's PowerShell line that finds the
engine's Python, read from the page so the two can't drift apart."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

SIDECAR = Path(__file__).resolve().parents[1]
DOC = SIDECAR.parent / "docs" / "backup.md"


def _cli(la: Path, *argv: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, LOCALAPPDATA=str(la), PYTHONPATH=str(SIDECAR), PYTHONIOENCODING="utf-8")
    env.pop("FABRIC_DESKTOP_HOME", None)
    return subprocess.run([sys.executable, "-m", "fabric_desktop.cli", *argv], env=env, cwd=la,
                          capture_output=True, text=True, encoding="utf-8", timeout=120, check=False)


def _store(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS t (v TEXT)")
        db.execute("DELETE FROM t")
        db.execute("INSERT INTO t VALUES (?)", (value,))
    db.close()


def _read(path: Path) -> str:
    db = sqlite3.connect(path)
    try:
        return db.execute("SELECT v FROM t").fetchone()[0]
    finally:
        db.close()


@pytest.fixture
def pc(tmp_path):
    """A PC's data folder with a notebook, Settings, a WAL-mode store and Academy progress."""
    la = tmp_path / "Local"
    root = la / "FabricDesktop"
    (root / "notebooks").mkdir(parents=True)
    (root / "notebooks" / "sales.ipynb").write_text('{"cells": []}', encoding="utf-8")
    (root / "app-settings.json").write_text(json.dumps({"channel": "preview"}), encoding="utf-8")
    (root / "academy" / "exams").mkdir(parents=True)
    (root / "academy" / "exams" / "dp-600.json").write_text('{"score": 41}', encoding="utf-8")
    _store(root / "workloads.db", "before")
    return la, root


def test_backup_then_restore_round_trip_as_separate_commands(pc, tmp_path):
    la, root = pc
    out = tmp_path / "Backups"
    made = _cli(la, "backup", "--out", str(out))
    assert made.returncode == 0, made.stdout + made.stderr
    zips = list(out.glob("fabric-desktop-backup-*.zip"))
    assert len(zips) == 1 and f"to {zips[0]}" in made.stdout
    assert not list(out.glob("*.part"))
    names = set(zipfile.ZipFile(zips[0]).namelist())
    assert {"app/notebooks/sales.ipynb", "app/app-settings.json", "app/academy/exams/dp-600.json",
            "app/workloads.db"} <= names

    (root / "app-settings.json").write_text(json.dumps({"channel": "stable"}), encoding="utf-8")
    (root / "academy" / "exams" / "dp-600.json").write_text('{"score": 0}', encoding="utf-8")
    _store(root / "workloads.db", "after")

    preview = _cli(la, "restore", str(zips[0]))
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert json.loads((root / "app-settings.json").read_text(encoding="utf-8")) == {"channel": "stable"}
    assert _read(root / "workloads.db") == "after"
    assert not (root / "restore-safety").exists()

    done = _cli(la, "restore", str(zips[0]), "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads((root / "app-settings.json").read_text(encoding="utf-8")) == {"channel": "preview"}
    assert (root / "academy" / "exams" / "dp-600.json").read_text(encoding="utf-8") == '{"score": 41}'
    assert _read(root / "workloads.db") == "before"
    kept = [p for p in (root / "restore-safety").rglob("app-settings.json")]
    assert len(kept) == 1 and json.loads(kept[0].read_text(encoding="utf-8")) == {"channel": "stable"}
    audit_lines = [json.loads(line) for f in sorted((root / "audit").glob("audit-*.jsonl"))
                   for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    restores = [e for e in audit_lines if e.get("action") == "backup_restore"]
    assert [e.get("outcome") for e in restores] == ["started", "ok"], restores


def test_restore_refuses_and_changes_nothing_while_a_database_is_open(pc, tmp_path):
    la, root = pc
    out = tmp_path / "Backups"
    assert _cli(la, "backup", "--out", str(out)).returncode == 0
    zip_path = next(out.glob("*.zip"))
    (root / "app-settings.json").write_text(json.dumps({"channel": "stable"}), encoding="utf-8")
    _store(root / "workloads.db", "after")

    held = sqlite3.connect(root / "workloads.db")  # the app, still running, with the store open
    try:
        held.execute("SELECT v FROM t").fetchall()
        refused = _cli(la, "restore", str(zip_path), "--yes")
    finally:
        held.close()
    assert refused.returncode != 0
    assert "Nothing was changed" in refused.stdout + refused.stderr
    assert "workloads.db" in refused.stdout + refused.stderr
    assert json.loads((root / "app-settings.json").read_text(encoding="utf-8")) == {"channel": "stable"}
    assert _read(root / "workloads.db") == "after"

    again = _cli(la, "restore", str(zip_path), "--yes")  # closed: the same command now works
    assert again.returncode == 0, again.stdout + again.stderr
    assert _read(root / "workloads.db") == "before"


def test_a_backup_cut_short_is_refused(pc, tmp_path):
    la, _root = pc
    out = tmp_path / "Backups"
    assert _cli(la, "backup", "--out", str(out)).returncode == 0
    zip_path = next(out.glob("*.zip"))
    data = zip_path.read_bytes()
    cut = tmp_path / "cut.zip"
    cut.write_bytes(data[: len(data) // 2])
    def files() -> dict:
        # The audit trail gains its started/refused lines, and data-format.json is the data folder's
        # version mark that every data command writes; neither is restored data.
        return {p: p.read_bytes() for p in _root.rglob("*")
                if p.is_file() and "audit" not in p.parts and p.name != "data-format.json"}

    before = files()
    for argv in ((), ("--yes",)):
        result = _cli(la, "restore", str(cut), *argv)
        assert result.returncode != 0
        assert "This backup can't be restored" in result.stdout + result.stderr, result.stdout + result.stderr
    assert files() == before
    assert not (_root / "restore-safety").exists()


def _find_python_line() -> str:
    """The page's one PowerShell line that finds the engine's Python."""
    lines = [line for line in DOC.read_text(encoding="utf-8").splitlines() if line.startswith("$py = ")]
    assert len(lines) == 1, lines
    return lines[0]


def test_the_page_finds_the_python_the_same_way_as_this_test():
    line = _find_python_line()
    assert re.search(r'\\FabricDesktop\\engine\\\*\\python\.exe', line), line
    assert "LastWriteTime" in line and "-Last 1" in line


@pytest.mark.skipif(sys.platform != "win32", reason="runs the page's PowerShell line on Windows")
def test_the_pages_powershell_line_picks_the_newest_engine(tmp_path):
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        pytest.skip("no PowerShell on this runner")
    engine = tmp_path / "Local" / "FabricDesktop" / "engine"
    for i, name in enumerate(["1.4.0-old", "1.5.0-new", "1.4.5-mid"]):
        exe = engine / name / "python.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        os.utime(exe, (1_800_000_000 + i * 10, 1_800_000_000 + (100 if name == "1.5.0-new" else i * 10)))
    script = _find_python_line() + "\n$py.FullName\n"
    env = dict(os.environ, LOCALAPPDATA=str(tmp_path / "Local"))
    done = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                          capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == str(engine / "1.5.0-new" / "python.exe")
