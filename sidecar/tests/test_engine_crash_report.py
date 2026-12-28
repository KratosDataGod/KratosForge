"""A native crash in the engine leaves a traceback in engine-crash.log beside its log, and that is all it
leaves: nothing is sent. Faults the engine survives (Windows reports those too) don't flood it (WR-825)."""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from fabric_desktop import logs, server

SIDECAR = Path(__file__).resolve().parents[1]

# The engine as the app starts it (stderr to sidecar.log), cut down to its start: the stores and the local
# API are left out, and the request loop is replaced by a native crash.
CRASHES = textwrap.dedent("""
    import faulthandler
    from fabric_desktop import server
    class Engine:
        def policy_record(self):
            pass
    server.Service = Engine
    server._start_integration_http = lambda service: None
    server._refresh_integration_launcher = lambda: None
    def crash(*args, **kwargs):
        print("engine: about to crash", flush=True)
        faulthandler._sigsegv()
    server.serve = crash
    server.main()
""")


@pytest.mark.skipif(not hasattr(__import__("faulthandler"), "_sigsegv"), reason="needs faulthandler._sigsegv")
def test_a_native_crash_leaves_a_traceback_beside_the_engines_log(tmp_path):
    log = tmp_path / "sidecar.log"
    env = {**os.environ, "PYTHONPATH": str(SIDECAR), "LOCALAPPDATA": str(tmp_path / "la"), "HOME": str(tmp_path)}
    env.pop("PYTHONFAULTHANDLER", None)  # the engine turns it on itself; the app doesn't set this
    with log.open("w") as stderr:
        done = subprocess.run([sys.executable, "-c", CRASHES], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=stderr, env=env, timeout=120)
    assert done.returncode != 0
    text = log.read_text(errors="replace")
    assert "engine: about to crash" in text
    assert "File " not in text, text  # the engine's own lines stay readable: the trace has its own file
    report = (tmp_path / "la" / "FabricDesktop" / logs.ENGINE_CRASH_LOG).read_text(errors="replace")
    assert "Fatal Python error" in report or "fatal exception" in report, report
    assert "File " in report and "crash" in report, report  # where it happened, by file and function
    assert report.index(" engine started, pid ") < report.index("File "), report  # this run's start comes first


def test_a_log_without_a_real_file_still_starts_the_engine(capsys):
    import io

    class NoFile(io.StringIO):
        def fileno(self):
            raise io.UnsupportedOperation("no file")

    stream = NoFile()
    server._report_native_crashes(stream)
    assert "native crashes won't be reported" in stream.getvalue()


def test_crash_reports_are_never_sent_anywhere():
    """The shell's crash handling and the engine's only write files on this PC."""
    crash_rs = (SIDECAR.parent / "app" / "src-tauri" / "src" / "crash.rs").read_text(encoding="utf-8").split("#[cfg(test)]")[0]
    for network in ("http", "TcpStream", "reqwest", "ureq", "UdpSocket"):
        assert network not in crash_rs, network
    source = Path(server.__file__).read_text(encoding="utf-8")
    start = source.index("def _report_native_crashes")
    body = source[start:source.index("\ndef ", start + 1)]
    for network in ("http", "urlopen", "requests", "socket", "telemetry"):
        assert network not in body, network


def test_the_report_goes_to_the_log_when_its_own_file_cant_be_kept(tmp_path, monkeypatch):
    import faulthandler
    monkeypatch.setattr(logs, "report_native_crashes", lambda folder, name, who: False)
    turned_on = []
    monkeypatch.setattr(faulthandler, "enable", lambda file, all_threads: turned_on.append(file))
    log = tmp_path / "sidecar.log"
    with log.open("w") as stream:
        server._report_native_crashes(stream, tmp_path)
        assert turned_on == [stream]  # as before WR-825: a report in the log beats none


def test_the_engine_keeps_its_crash_file_under_a_megabyte_while_it_runs(tmp_path, monkeypatch):
    import faulthandler
    monkeypatch.setattr(faulthandler, "is_enabled", lambda: False)
    monkeypatch.setattr(faulthandler, "enable", lambda file, all_threads: None)
    monkeypatch.setattr(logs, "_crash_file", None)
    watched = []
    monkeypatch.setattr(logs, "watch_crash_log", watched.append)
    with (tmp_path / "sidecar.log").open("w") as stream:
        server._report_native_crashes(stream, tmp_path / "data")
    assert watched == [tmp_path / "data" / logs.ENGINE_CRASH_LOG]
    [line] = watched[0].read_text(encoding="utf-8").splitlines()
    assert line.endswith(f" engine started, pid {os.getpid()}")
    logs._crash_file.close()
    monkeypatch.setattr(logs, "_crash_file", None)


SURVIVED = "Windows fatal exception: access violation\n\nThread 0x1 (most recent call first):\n  File \"store.py\", line 109 in _read\n\n"


def test_trimming_keeps_the_newest_reports_from_a_line_start(tmp_path):
    path = tmp_path / logs.ENGINE_CRASH_LOG
    path.write_text("2026-12-08T09:00:00Z engine started, pid 7\n" + SURVIVED * 100, encoding="utf-8")
    size = path.stat().st_size
    assert not logs.trim_crash_log(path, cap=size, keep=200)  # at the cap: left alone
    with path.open("a", encoding="utf-8") as engine:  # the handle faulthandler writes through, open throughout
        assert logs.trim_crash_log(path, cap=size - 1, keep=200)
        engine.write("Fatal Python error: Segmentation fault\n")
    text = path.read_text(encoding="utf-8")
    assert text.startswith(logs.CRASH_LOG_TRIMMED + "\n") and len(text) < 200 + len(logs.CRASH_LOG_TRIMMED) + 50, text
    assert text.endswith("Fatal Python error: Segmentation fault\n")  # a write after the cut lands at the end
    assert all(line == logs.CRASH_LOG_TRIMMED or SURVIVED.find(line) >= 0 or line.startswith("Fatal")
               for line in text.splitlines()), text  # whole lines only
    assert not logs.trim_crash_log(path, cap=size, keep=200)


def test_a_report_written_while_the_tail_is_read_is_kept(tmp_path, monkeypatch):
    """faulthandler can write while trim_crash_log reads the tail; that report is read too, not cut (WR-920)."""
    path = tmp_path / logs.ENGINE_CRASH_LOG
    path.write_text(SURVIVED * 100, encoding="utf-8")
    real_open = type(path).open

    class Racing:
        def __init__(self, f):
            self.f, self.reads = f, 0

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.f.close()

        def __getattr__(self, name):
            return getattr(self.f, name)

        def read(self):
            data = self.f.read()
            self.reads += 1
            if self.reads == 1:  # faulthandler's handle appends just after the first read returns
                with real_open(path, "a", encoding="utf-8") as engine:
                    engine.write("Fatal Python error: Segmentation fault\n")
            return data

    monkeypatch.setattr(type(path), "open", lambda self, mode="r", *a, **k:
                        Racing(real_open(self, mode, *a, **k)) if mode == "r+b" else real_open(self, mode, *a, **k))
    assert logs.trim_crash_log(path, cap=100, keep=200)
    assert path.read_text(encoding="utf-8").endswith("Fatal Python error: Segmentation fault\n")


def test_trimming_a_file_with_no_line_end_left_keeps_only_the_note(tmp_path):
    path = tmp_path / logs.ENGINE_CRASH_LOG
    path.write_bytes(b"x" * 1000)
    assert logs.trim_crash_log(path, cap=10, keep=100)
    assert path.read_text(encoding="utf-8") == logs.CRASH_LOG_TRIMMED + "\n"


def test_the_watcher_trims_on_its_own_and_runs_on_past_a_missing_file(tmp_path):
    import time
    path = tmp_path / logs.ENGINE_CRASH_LOG
    thread = logs.watch_crash_log(path, every=0.01)  # the file isn't there yet: OSError, ignored
    assert thread.daemon
    path.write_text(SURVIVED * (logs.CRASH_LOG_BYTES // len(SURVIVED) + 10), encoding="utf-8")
    deadline = time.monotonic() + 30
    while path.stat().st_size > logs.CRASH_LOG_BYTES and time.monotonic() < deadline:
        time.sleep(0.02)
    assert path.stat().st_size <= logs.CRASH_LOG_KEEP + len(logs.CRASH_LOG_TRIMMED) + 1
    assert thread.is_alive()
