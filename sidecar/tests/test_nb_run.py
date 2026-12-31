"""fabric-desktop nb run (PB-145 follow-up): a notebook file run headless in a child process, for CI. Each test runs
the real child; no Fabric is reached and nothing signs in."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from fabric_desktop import cli, nb_run


def code(source: str, **meta) -> dict:
    return {"cell_type": "code", "metadata": meta, "source": source, "outputs": [], "execution_count": None}


def notebook(path: Path, *cells: dict) -> Path:
    path.write_text(json.dumps({"cells": list(cells), "metadata": {}, "nbformat": 4, "nbformat_minor": 5}),
                    encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lad"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)


def run(argv: list[str], capsys) -> tuple[int, dict]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["nb", "run", *argv, "--json"])
    return int(stop.value.code), json.loads(capsys.readouterr().out)


def test_a_notebook_that_runs_to_the_end_passes_with_its_parameters_after_the_parameters_cell(tmp_path, capsys):
    nb = notebook(tmp_path / "ok.ipynb",
                  {"cell_type": "markdown", "metadata": {}, "source": "# not run"},
                  code("region = 'us'\nn = 1\nflag = False", tags=["parameters"]),
                  code("print(region, n, flag)\nassert (region, n, flag) == ('eu', 3, True)"))
    code_, rep = run([str(nb), "--param", "n=3", "--param", 'region="eu"', "--param", "flag=true",
                      "--keep-outputs", "out.ipynb"], capsys)
    assert code_ == 0 and rep["status"] == "passed" and (rep["ran"], rep["cells"]) == (2, 2)
    assert rep["signed_in"] is False and rep["wrote_to_fabric"] is False and "note" not in rep
    kept = json.loads((tmp_path / "out.ipynb").read_text(encoding="utf-8"))
    assert [c.get("outputs") for c in kept["cells"] if c["cell_type"] == "code"][1] == [
        {"output_type": "stream", "name": "stdout", "text": ["eu 3 True\n"]}]


def test_a_value_that_isnt_json_is_text():
    assert nb_run.parse_params(["a=01", "b=hello world", "c=[1, 2]", "d=", "e=null", "f=a=b"]) == {
        "a": "01", "b": "hello world", "c": [1, 2], "d": "", "e": None, "f": "a=b"}


@pytest.mark.parametrize("bad", ["nameonly", "1x=2", "class=1", "a-b=1", "=1"])
def test_a_bad_param_is_refused_before_anything_runs(bad, tmp_path, capsys):
    nb = notebook(tmp_path / "x.ipynb", code("open('ran', 'w').write('1')"))
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["nb", "run", str(nb), "--param", bad])
    assert stop.value.code == 2 and "name=value" in capsys.readouterr().out and not (tmp_path / "ran").exists()


def test_without_a_parameters_cell_parameters_come_first_and_the_report_says_so(tmp_path, capsys):
    nb = notebook(tmp_path / "p.ipynb", code("assert n == 5"))
    code_, rep = run([str(nb), "--param", "n=5"], capsys)
    assert code_ == 0 and "no cell tagged parameters" in rep["note"]


def test_a_failing_cell_fails_the_run_and_the_rest_doesnt_run(tmp_path, capsys):
    nb = notebook(tmp_path / "f.ipynb", code("x = 1"), code("1/0"), code("open('ran', 'w').write('1')"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 1 and rep["status"] == "failed" and rep["failed_cell"] == 2 and (rep["ran"], rep["cells"]) == (2, 3)
    assert rep["error"] == "ZeroDivisionError: division by zero" and "ZeroDivisionError" in rep["traceback"]
    assert not (tmp_path / "ran").exists()


def test_sys_exit_in_a_cell_is_a_failed_cell_not_the_end_of_the_run(tmp_path, capsys):
    nb = notebook(tmp_path / "s.ipynb", code("raise SystemExit(0)"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 1 and rep["failed_cell"] == 1


def test_a_cell_that_ends_the_process_is_never_a_pass(tmp_path, capsys):
    """os._exit(0) skips the result the child writes at its end, so the run couldn't finish: exit 2."""
    nb = notebook(tmp_path / "e.ipynb", code("import os\nos._exit(0)"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 2 and rep["status"] == "refused" and "ended without a result (exit 0)" in rep["error"]


def test_notebook_exit_ends_the_run_as_in_fabric(tmp_path, capsys):
    nb = notebook(tmp_path / "x.ipynb", code("notebookutils.notebook.exit('done')"), code("1/0"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 0 and rep["exit_value"] == "done" and rep["ran"] == 1


def test_frozen_empty_and_fabric_step_cells_are_skipped(tmp_path, capsys):
    nb = notebook(tmp_path / "k.ipynb", code("   "), code("1/0", run_control={"frozen": True}),
                  code("1/0", fabric_desktop={"run_on": "fabric"}), code("ok = True"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 0 and (rep["ran"], rep["cells"]) == (1, 1)


def test_nothing_signs_in(tmp_path, capsys):
    """The kernel has no token: a cell that asks for one fails, and no sign-in starts."""
    nb = notebook(tmp_path / "t.ipynb", code("notebookutils.credentials.getToken('storage')"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 1 and rep["signed_in"] is False


def test_it_runs_from_the_folder_its_started_in_and_the_notebooks_modules_import(tmp_path, capsys):
    (tmp_path / "data.csv").write_text("a\n1\n", encoding="utf-8")
    sub = tmp_path / "notebooks"
    sub.mkdir()
    (sub / "helpers.py").write_text("VALUE = 7\n", encoding="utf-8")
    (sub / "json.py").write_text("raise RuntimeError('the checkout stood in for json')\n", encoding="utf-8")
    nb = notebook(sub / "n.ipynb", code("import helpers, json\nassert helpers.VALUE == 7 and json.dumps(1) == '1'\n"
                                        "assert open('data.csv').read().startswith('a')"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 0, rep


@pytest.mark.parametrize("content, says", [
    ("{not json", "isn't valid JSON"),
    ('{"metadata": {}}', "has no cells"),
    ("[1, 2]", "has no cells"),
])
def test_a_file_that_isnt_a_notebook_is_refused(content, says, tmp_path, capsys):
    (tmp_path / "bad.ipynb").write_text(content, encoding="utf-8")
    code_, rep = run([str(tmp_path / "bad.ipynb")], capsys)
    assert code_ == 2 and says in rep["error"]


def test_a_missing_file_is_refused(tmp_path, capsys):
    code_, rep = run([str(tmp_path / "nope.ipynb")], capsys)
    assert code_ == 2 and "Couldn't read" in rep["error"]


def test_a_run_past_its_time_is_stopped_with_what_it_started(tmp_path, capsys):
    marker = tmp_path / "grandchild-alive"
    (tmp_path / "late.py").write_text(f"import time, pathlib\ntime.sleep(4)\npathlib.Path({str(marker)!r}).write_text('1')\n",
                                      encoding="utf-8")
    nb = notebook(tmp_path / "slow.ipynb", code(
        "import subprocess, sys\nsubprocess.Popen([sys.executable, 'late.py'])\nimport time\ntime.sleep(60)"))
    started = time.monotonic()
    code_, rep = run([str(nb), "--timeout", "3"], capsys)
    assert code_ == 2 and "ran past 3 seconds" in rep["error"]
    assert time.monotonic() - started < 30  # wall clock: the child is stopped at its time limit, not left waiting
    time.sleep(3)  # wall clock: long enough for a grandchild that wasn't stopped to write its file
    assert not marker.exists()


@pytest.mark.parametrize("value", ["0", "-1", "inf", "nan"])
def test_a_bad_timeout_is_refused(value, tmp_path, capsys):
    nb = notebook(tmp_path / "x.ipynb", code("x = 1"))
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["nb", "run", str(nb), "--timeout", value])
    assert stop.value.code == 2


def test_the_report_file_is_written_and_an_unwritable_one_refuses_the_run(tmp_path, capsys):
    nb = notebook(tmp_path / "x.ipynb", code("x = 1"))
    code_, _ = run([str(nb), "--report", "r.json"], capsys)
    assert code_ == 0 and json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["status"] == "passed"
    (tmp_path / "file").write_text("", encoding="utf-8")
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["nb", "run", str(nb), "--report", str(tmp_path / "file" / "r.json")])
    assert stop.value.code == 2


def test_the_log_lines_say_what_happened(tmp_path, capsys):
    nb = notebook(tmp_path / "f.ipynb", code("x = 1"), code("raise ValueError('bad row')"))
    capsys.readouterr()
    with pytest.raises(SystemExit):
        cli.main(["nb", "run", str(nb)])
    out = capsys.readouterr().out
    assert out.startswith(f"FAILED: {nb}: cell 2 failed (2 of 2 code cells ran): ValueError: bad row")
    assert out.rstrip().endswith("Nothing signed in or wrote to Fabric.")


def test_a_malformed_result_is_refused(tmp_path):
    bad = tmp_path / "r.json"
    for content in ["", "{}", json.dumps({"version": 1, "status": "passed"}),
                    json.dumps({"version": 2, "status": "passed", "cells": 1, "ran": 1}),
                    json.dumps({"version": 1, "status": "maybe", "cells": 1, "ran": 1})]:
        bad.write_text(content, encoding="utf-8")
        assert nb_run._result(bad) is None
    bad.write_text(json.dumps({"version": 1, "status": "failed", "cells": 2, "ran": 1}), encoding="utf-8")
    assert nb_run._result(bad) is None  # a failed result names the cell, its error and traceback
    bad.write_text(json.dumps({"version": 1, "status": "failed", "cells": 2, "ran": True, "failed_cell": 1,
                               "error": "e", "traceback": ""}), encoding="utf-8")
    assert nb_run._result(bad) is None
    bad.write_text(json.dumps({"version": 1, "status": "failed", "cells": 2, "ran": 1, "failed_cell": 1, "error": "e" * 9000,
                               "traceback": "", "extra": 1}), encoding="utf-8")
    got = nb_run._result(bad)
    assert got is not None and "extra" not in got and len(got["error"]) <= nb_run.MAX_TEXT + 20
    bad.write_text(" " * (nb_run.MAX_RESULT_BYTES + 1), encoding="utf-8")
    assert nb_run._result(bad) is None


def test_a_result_a_cell_forges_never_crashes_the_report(tmp_path, capsys):
    """The cell writes a failed result with no cell named, then ends the process before the child writes its own."""
    nb = notebook(tmp_path / "f.ipynb", code(
        "import json, os, sys\nopen(sys.argv[-1], 'w').write(json.dumps({'version': 1, 'status': 'failed', 'cells': 1, "
        "'ran': 1}))\nos._exit(0)"))
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["nb", "run", str(nb)])
    assert stop.value.code == 2 and capsys.readouterr().out.startswith("REFUSED:")


@pytest.mark.parametrize("meta, source", [({"tags": ["parameters"]}, "  "),
                                          ({"tags": ["parameters"], "run_control": {"frozen": True}}, "region = 'us'")])
def test_parameters_reach_the_notebook_when_the_parameters_cell_is_empty_or_frozen(meta, source, tmp_path, capsys):
    nb = notebook(tmp_path / "p.ipynb", code("before = 1"), code(source, **meta), code("assert region == 'eu'"))
    code_, rep = run([str(nb), "--param", "region=eu"], capsys)
    assert code_ == 0 and "note" not in rep, rep



def test_ci_credentials_dont_reach_the_notebook(tmp_path, capsys, monkeypatch):
    for name in ("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_RUNTIME_TOKEN",
                 "System_AccessToken", "AZURE_CLIENT_SECRET", "ARM_OIDC_TOKEN", "IDENTITY_HEADER", "GITHUB_TOKEN",
                 "GH_TOKEN"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("HTTPS_PROXY", "http://user:pw@proxy:8080")  # pragma: allowlist secret (a made-up proxy password)
    monkeypatch.setenv("KEEP_ME", "1")
    # Fixed names, not nb_run's own list, so dropping one from it fails here. Only credentials are checked: a runner
    # also sets harmless ACTIONS_* variables, such as ACTIONS_ORCHESTRATION_ID.
    names = ["ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_RUNTIME_TOKEN",
             "SYSTEM_ACCESSTOKEN", "GITHUB_TOKEN", "GH_TOKEN"]
    nb = notebook(tmp_path / "e.ipynb", code(
        f"import os\nleft = sorted(k for k in os.environ if k.upper() in {names!r} or k.upper().startswith("
        "('AZURE_', 'ARM_', 'IDENTITY_')))\nassert left == [], left\n"
        "assert os.environ['KEEP_ME'] == '1' and os.environ['HTTPS_PROXY'] == 'http://proxy:8080'"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 0, rep


def test_a_process_a_cell_leaves_running_is_ended_with_the_run(tmp_path, capsys):
    marker = tmp_path / "leftover-alive"
    (tmp_path / "late.py").write_text(f"import time, pathlib\ntime.sleep(3)\npathlib.Path({str(marker)!r}).write_text('1')\n",
                                      encoding="utf-8")
    nb = notebook(tmp_path / "bg.ipynb", code("import subprocess, sys\nsubprocess.Popen([sys.executable, 'late.py'])"))
    code_, rep = run([str(nb)], capsys)
    assert code_ == 0, rep
    time.sleep(4)  # wall clock: long enough for a leftover process that wasn't ended to write its file
    assert not marker.exists()
