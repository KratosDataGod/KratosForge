"""``fabric-desktop nb run``: run a notebook file from start to end, with no screen and no sign-in, for a CI pipeline
(PB-145 follow-up).

The notebook runs in a child process (``python -P -m fabric_desktop.nb_run <job> <result>``), cell by cell, as
Run all does: markdown, empty and frozen cells and the Fabric step are skipped, and the run stops at the first
cell that fails or calls ``notebookutils.notebook.exit``. ``--param name=value`` sets a variable after the cell
tagged ``parameters`` (before the first cell when there is none), as Fabric and papermill do.

The child runs the notebook's code, which in CI is the pull request's code. So it is never trusted with the
result: the parent reads the result file the child writes when it gets to the end, and a child that ends without
one (``os._exit``, a crash, a time limit) is a run that couldn't finish, exit 2, never a pass. The kernel has no
token, so nothing signs in and nothing reaches Fabric or OneLake: a cell that needs them fails. Give the job no
secrets.

Exit codes: 0 every cell ran, 1 a cell failed, 2 the notebook couldn't be run (bad file, bad ``--param``, no
result, out of time).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from collections.abc import Mapping
from typing import Any

RESULT_VERSION = 1
RUN_SECONDS = 3600.0  # the whole notebook; past it the child and everything it started is stopped
MAX_NOTEBOOK_BYTES = 50 * 1024 * 1024
MAX_TEXT = 4000  # characters of an error or traceback in the result
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class RunError(ValueError):
    """The run can't start: a bad notebook file or --param. Exit 2."""


def _clip(text: Any, limit: int = MAX_TEXT) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def parse_params(pairs: list[str]) -> dict[str, Any]:
    """``name=value`` pairs. A value that reads as JSON (a number, true, false, null, a quoted string, a list or an
    object) is that value; anything else is the text as given."""
    import keyword

    out: dict[str, Any] = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        name = name.strip()
        if not sep or not _NAME.fullmatch(name) or keyword.iskeyword(name):
            raise RunError(f"--param {pair[:80]!r}: give it as name=value, with a Python variable name.")
        try:
            out[name] = json.loads(value)
        except ValueError:
            out[name] = value
    return out


def read_notebook(path: str | Path) -> dict[str, Any]:
    """The notebook file as cells (``notebook.from_ipynb``), or RunError when it isn't one."""
    from .notebook import from_ipynb

    p = Path(path)
    try:
        if p.stat().st_size > MAX_NOTEBOOK_BYTES:
            raise RunError(f"{p} is larger than {MAX_NOTEBOOK_BYTES // (1024 * 1024)} MB.")
        doc = json.loads(p.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise RunError(f"Couldn't read {p}: {exc.strerror or exc}.") from None
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise RunError(f"{p} isn't a notebook (.ipynb): it isn't valid JSON.") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("cells"), list):
        raise RunError(f"{p} isn't a notebook (.ipynb): it has no cells.")
    return from_ipynb(doc)


def _params_cell(cells: list[dict[str, Any]]) -> int | None:
    return next((i for i, c in enumerate(cells) if "parameters" in ((c.get("meta") or {}).get("tags") or [])), None)


# ------------------------------------------------------------------ the child: runs the notebook's code


def run_cells(nb: dict[str, Any], params: dict[str, Any], kernel: Any) -> dict[str, Any]:
    """Run the notebook's cells in ``kernel`` and return the result, with each code cell's outputs in ``nb``."""
    from . import notebook_cells

    cells: list[dict[str, Any]] = nb["cells"]
    after = _params_cell(cells)
    torun = [i for i, c in enumerate(cells) if notebook_cells.runs(c, skip_fabric_step=True)]
    pending = bool(params)  # set once: after the parameters cell, or before the first cell that runs after it
    ran = 0
    started = time.monotonic()
    for n, i in enumerate(torun, 1):
        if pending and (after is None or i > after):  # no parameters cell, or it's empty or frozen and so didn't run
            kernel.namespace.update(params)
            pending = False
        kernel.namespace.pop("__fd_exit__", None)
        res = kernel.run(cells[i]["source"])
        cells[i]["outputs"], cells[i]["count"] = res["outputs"], res.get("execution_count")
        ran = n
        if res["status"] != "ok":
            err: dict[str, Any] = next((o for o in res["outputs"] if o.get("type") == "error"), {})
            return {"status": "failed", "cells": len(torun), "ran": ran, "failed_cell": i + 1,
                    "error": _clip(f"{err.get('ename', 'Error')}: {err.get('evalue', res['status'])}"),
                    "traceback": _clip(err.get("traceback", "")), "seconds": round(time.monotonic() - started, 2)}
        if "__fd_exit__" in kernel.namespace:  # notebookutils.notebook.exit: the rest doesn't run, as in Fabric
            return {"status": "passed", "cells": len(torun), "ran": ran,
                    "exit_value": _clip(kernel.namespace["__fd_exit__"]), "seconds": round(time.monotonic() - started, 2)}
        if pending and i == after:
            kernel.namespace.update(params)
            pending = False
    return {"status": "passed", "cells": len(torun), "ran": ran, "seconds": round(time.monotonic() - started, 2)}


def main(argv: list[str]) -> int:
    """The child: ``<job.json> <result.json>``. Writes the result last, only when the notebook got to an end."""
    job_file, out = Path(argv[0]), Path(argv[1])
    job = json.loads(job_file.read_text(encoding="utf-8"))
    from . import jsonfile
    from .notebook import Kernel
    from .notebook_formats import to_ipynb_text

    nb = read_notebook(job["notebook"])
    folder = str(Path(job["notebook"]).resolve().parent)
    if folder not in sys.path:
        sys.path.append(folder)  # the notebook's own modules import, after (never instead of) the engine's
    kernel = Kernel(token=None)  # no token: nothing signs in, and a cell that needs Fabric or OneLake fails
    result = run_cells(nb, job["params"], kernel)
    if job.get("keep_outputs"):
        result["outputs_file"] = job["keep_outputs"]
        jsonfile.write_text(Path(job["keep_outputs"]), to_ipynb_text(nb["cells"], outputs=True, lakehouse=nb.get("lakehouse")),
                            newline="\n")
    jsonfile.write_text(out, json.dumps({"version": RESULT_VERSION, **result}, default=str), newline="\n")
    return 0


# ------------------------------------------------------------------ the parent: never runs the notebook's code


MAX_RESULT_BYTES = 1_000_000


def _result(path: Path) -> dict[str, Any] | None:
    """The child's result, rebuilt from the keys this parent knows, or None when it's missing or not the right shape.
    A cell can write this file itself, so nothing in it is used as it stands: sizes are capped and text is clipped."""
    try:
        if path.stat().st_size > MAX_RESULT_BYTES:
            return None
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(got, dict) or got.get("version") != RESULT_VERSION or got.get("status") not in ("passed", "failed"):
        return None
    count = (int,)
    if not all(type(got.get(k)) in count and got[k] >= 0 for k in ("cells", "ran")):
        return None
    clean: dict[str, Any] = {"version": RESULT_VERSION, "status": got["status"], "cells": got["cells"], "ran": got["ran"]}
    if got["status"] == "failed":
        if type(got.get("failed_cell")) not in count or not all(isinstance(got.get(k), str) for k in ("error", "traceback")):
            return None
        clean |= {"failed_cell": got["failed_cell"], "error": _clip(got["error"]), "traceback": _clip(got["traceback"])}
    for key in ("exit_value", "outputs_file"):
        if key in got:
            clean[key] = _clip(str(got[key]))
    return clean


# CI credentials a pipeline's own steps use, kept from the notebook's process: the run signs in to nothing, so a
# cell never needs them. Matched without regard to case, as Windows does.
CREDENTIAL_ENV = ("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_RUNTIME_TOKEN",
                  "ACTIONS_RUNTIME_URL", "ACTIONS_CACHE_URL", "ACTIONS_RESULTS_URL", "SYSTEM_ACCESSTOKEN",
                  "GITHUB_TOKEN", "GH_TOKEN", "MSI_ENDPOINT", "MSI_SECRET")
CREDENTIAL_ENV_PREFIXES = ("AZURE_", "ARM_", "IDENTITY_")


def child_environment(parent: Mapping[str, str]) -> dict[str, str]:
    """``parent`` without the CI credential variables, and with any user name and password taken out of a proxy
    address."""
    drop = {name.upper() for name in CREDENTIAL_ENV}
    env = {k: v for k, v in parent.items() if k.upper() not in drop and not k.upper().startswith(CREDENTIAL_ENV_PREFIXES)}
    from .kernel_proc import _PROXY_ENV, _without_credentials
    for name in [k for k in env if k.upper() in _PROXY_ENV]:
        env[name] = _without_credentials(env[name])
    return env


def run(notebook: str | Path, params: dict[str, Any], keep_outputs: str = "", seconds: float = RUN_SECONDS) -> dict[str, Any]:
    """Run ``notebook`` in a child process and return its report: status ``passed``, ``failed`` or ``refused``."""
    from . import jsonfile, kernel_proc, shell

    path = Path(notebook).resolve()
    report: dict[str, Any] = {"notebook": str(notebook), "signed_in": False, "wrote_to_fabric": False}
    started = time.monotonic()
    try:
        nb = read_notebook(path)  # here only to refuse a bad file early, with its reason: nothing in it runs
    except RunError as exc:
        return report | {"status": "refused", "exit_code": 2, "error": str(exc), "seconds": 0.0}
    if params and _params_cell(nb["cells"]) is None:
        report["note"] = "The notebook has no cell tagged parameters, so the parameters were set before its first cell."
    keep = str(Path(keep_outputs).resolve()) if keep_outputs else ""
    with tempfile.TemporaryDirectory(prefix="kf-nb-", ignore_cleanup_errors=True) as tmp:
        job, out, err = Path(tmp) / "job.json", Path(tmp) / "result.json", Path(tmp) / "stderr.txt"
        jsonfile.write_text(job, json.dumps({"notebook": str(path), "params": params, "keep_outputs": keep}), newline="\n")
        here = str(Path(__file__).resolve().parent.parent)
        env = child_environment(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(p for p in (here, env.get("PYTHONPATH", "")) if p)
        group: dict[str, Any] = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]  # Windows-only
                                  | getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt"
                                 else {"start_new_session": True})
        with err.open("wb") as err_file:
            # -P: the folder it starts in isn't put first on the path, so a module in the checkout can't stand in
            # for one the engine imports. Output goes to a file: a process a cell leaves running would hold a pipe.
            proc = subprocess.Popen([sys.executable, "-P", "-m", "fabric_desktop.nb_run", str(job), str(out)],  # noqa: S603 - our own module, no shell
                                    stdin=subprocess.DEVNULL, stdout=err_file, stderr=subprocess.STDOUT, env=env, **group)
            # The child and every process its cells start: a process group, or a Job Object on Windows.
            tree = kernel_proc._Tree(proc)
            try:
                proc.wait(timeout=max(seconds, 0.1))
            except subprocess.TimeoutExpired:
                tree.kill()  # the child and every process its cells started
                shell.end(proc)  # waits for it; ends it too if the tree couldn't be ended
                return report | {"status": "refused", "exit_code": 2, "seconds": round(time.monotonic() - started, 2),
                                 "error": f"The notebook ran past {seconds:g} seconds and was stopped. Find the slow "
                                          "cell, or give --timeout more seconds."}
            tree.reap()  # a process a cell left running doesn't outlive the run
        got = _result(out) if proc.returncode == 0 else None
        if got is None:
            tail = err.read_bytes()[-MAX_TEXT:].decode("utf-8", "replace").strip().splitlines()[-1:] or ["no error was printed"]
            return report | {"status": "refused", "exit_code": 2, "seconds": round(time.monotonic() - started, 2),
                             "error": _clip(f"The notebook's run ended without a result (exit {proc.returncode}): {tail[0]}")}
    got.pop("version", None)
    return report | got | {"exit_code": 0 if got["status"] == "passed" else 1,
                           "seconds": round(time.monotonic() - started, 2)}


def text(rep: dict[str, Any]) -> list[str]:
    """The report as lines for a CI log."""
    name = rep["notebook"]
    if rep["status"] == "refused":
        lines = [f"REFUSED: {name}: {rep['error']}"]
    elif rep["status"] == "failed":
        lines = [(f"FAILED: {name}: cell {rep['failed_cell']} failed ({rep['ran']} of {rep['cells']} code cells ran): "
                  f"{rep['error']}")]
        lines += [f"  {ln}" for ln in str(rep.get("traceback") or "").splitlines()[-30:]]
    else:
        ended = f", then it exited with {rep['exit_value']!r}" if "exit_value" in rep else ""
        lines = [f"PASSED: {name}: {rep['ran']} of {rep['cells']} code cells ran{ended}"]
    if rep.get("note"):
        lines.append(f"  note: {rep['note']}")
    if rep.get("outputs_file"):
        lines.append(f"  outputs: {rep['outputs_file']}")
    lines.append(f"Result: {rep['status']} (exit {rep['exit_code']}) in {rep['seconds']:g} s. Nothing signed in or "
                 "wrote to Fabric.")
    return lines


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
