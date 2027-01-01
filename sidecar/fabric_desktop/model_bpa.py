"""Best Practice Analyzer for a semantic model, run in Fabric with semantic-link-labs.

semantic-link-labs (MIT) needs Microsoft's semantic-link (sempy), which only runs inside Fabric, so the
check runs in ``nb_fabric_desktop_bpa``: a Fabric Python notebook in the model's workspace whose default
lakehouse is the environment's LH_Meta. It installs the pinned semantic-link-labs into its own session,
calls ``run_model_bpa`` read-only with ``extended=True`` (VertiPaq statistics, which some rules need),
and saves the rows to ``Files/_fabric_desktop/results/<request>.json``. The model is read through its
XMLA endpoint; nothing in it changes.

Pure: the notebook, its parameters, and the findings read back from the result file. The service
(``model_bpa_service``) publishes the notebook, starts the job and reads the file.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .fabric_compute import MOUNT, RESULTS_DIR
from .onelake import DFS_HOST

NOTEBOOK = "nb_fabric_desktop_bpa"
PACKAGE = "semantic-link-labs"
VERSION = "0.17.1"
SEVERITIES = ("Error", "Warning", "Info")
# Any workspace contributor can write the results file, so no more than this is read of it.
RESULTS_MAX_BYTES = 8 * 1024 * 1024


class ResultsTooLarge(ValueError):
    pass


def read_results(files: Any, workspace_id: str, lakehouse_id: str, request_id: str) -> bytes | None:
    """A check's results file, or None when there is none. Only its first RESULTS_MAX_BYTES + 1 bytes
    are asked for, and a larger file is refused (ResultsTooLarge) instead of read."""
    data = files.read_bytes(workspace_id, lakehouse_id, f"{RESULTS_DIR}/{request_id}.json", length=RESULTS_MAX_BYTES + 1)
    if data is not None and len(data) > RESULTS_MAX_BYTES:
        raise ResultsTooLarge(f"The results file for {request_id} is larger than {RESULTS_MAX_BYTES // (1024 * 1024)} MB, "
                              "so it wasn't read")
    return data
# semantic-link-labs returns the severity as an icon.
_ICONS = {"❌": "Error", "⚠️": "Warning", "⚠": "Warning", "ℹ️": "Info", "ℹ": "Info"}

# One cell, so whatever goes wrong is saved for the app: Fabric's REST API doesn't return a Python
# notebook's cell output, and a failed cell cancels the cells after it. The cell installs the package,
# runs the check, and saves either the findings or the error (with pip's output) before failing the run.
_CHECK = '''import datetime as _dt, json, pathlib, subprocess, sys, traceback

started = _dt.datetime.now(_dt.timezone.utc)
name = f"%(results)s/{request_id}.json"
pip = ""
skipped = {}  # rule name -> the error that stopped it

import re as _re
# The app's own patterns (redact.secrets), written in when the notebook is made.
_SECRET = [(_re.compile(p, f), r) for p, f, r in %(secret_patterns)s]

def _scrub(text):
    for pattern, repl in _SECRET:
        text = pattern.sub(repl, text)
    return text

def _save(record):
    text = json.dumps({"request_id": request_id, "kind": "model_bpa", "dataset": dataset, "workspace": workspace,
                       "package": "%(package)s", "started_at": started.isoformat(timespec="seconds"),
                       "finished_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")} | record)
    try:
        path = pathlib.Path("%(mount)s") / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError:  # no default lakehouse mounted: write to it by its OneLake path
        import notebookutils
        notebookutils.fs.put(f"abfss://{workspace}@%(dfs_host)s/{lakehouse}/{name}", text, True)

try:
    out = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "%(package)s==%(version)s"],
                         capture_output=True, text=True)
    pip = (out.stdout + out.stderr)[-4000:]
    if out.returncode:
        raise RuntimeError(f"pip install %(package)s==%(version)s exited with {out.returncode}")
    from importlib.metadata import version as _version
    import sempy_labs as labs
    # One rule that fails (a fresh Direct Lake model makes "Avoid using views" fail inside the package)
    # mustn't stop the rest: each rule is run guarded, and a rule that fails is saved as not evaluated.
    try:
        import sempy_labs._model_bpa as _bpa
        _rules = _bpa.model_bpa_rules
    except (ImportError, AttributeError):
        _bpa = None
    if _bpa is not None:
        def _guard(rule, expr):
            def run(obj, tom):
                try:
                    return expr(obj, tom)
                except Exception as exc:
                    skipped.setdefault(str(rule), f"{type(exc).__name__}: {exc}")
                    return False
            return run

        def _guarded_rules(*args, **kwargs):
            rules = _rules(*args, **kwargs)
            rules["Expression"] = [_guard(n, e) for n, e in zip(rules["Rule Name"], rules["Expression"])]
            return rules
        _bpa.model_bpa_rules = _guarded_rules
    df = labs.run_model_bpa(dataset=dataset, workspace=workspace, extended=True, return_dataframe=True)
    rows = [] if df is None else json.loads(df.to_json(orient="records", force_ascii=False))
    installed = _version("%(package)s")
except BaseException as exc:
    _save({"error": {"type": type(exc).__name__, "message": _scrub(str(exc))[:2000],
                     "traceback": _scrub(traceback.format_exc())[-8000:], "pip": _scrub(pip)}})
    raise
not_evaluated = [{"rule": _scrub(r)[:200], "error": _scrub(m)[:500]} for r, m in list(skipped.items())[:100]]
_save({"version": installed, "tables": df is not None, "rows": rows, "not_evaluated": not_evaluated})
print(f"{len(rows)} findings, {len(not_evaluated)} rules not evaluated")
'''


def _secret_patterns() -> str:
    """redact.secrets' patterns as a Python literal for the check cell. The notebook runs in Fabric,
    where the app's modules aren't installed, so it gets a copy of the same patterns rather than a
    shorter list of its own. Its saved error is redacted again when the app reads it (error())."""
    from . import redact

    return repr([(pattern.pattern, int(pattern.flags), repl) for pattern, repl in redact._SECRETS])


def bpa_ipynb(workspace_id: str, meta_lakehouse_id: str, meta_lakehouse: str = "LH_Meta") -> dict[str, Any]:
    from .fabric_run import PYTHON_NOTEBOOK_METADATA

    def code(src: str, tags: list[str] | None = None) -> dict[str, Any]:
        return {"cell_type": "code", "metadata": {"tags": tags} if tags else {}, "execution_count": None,
                "outputs": [], "source": src.splitlines(keepends=True)}

    params = ('dataset = ""     # the semantic model\'s id\n'
              'workspace = ""   # its workspace\'s id\n'
              'lakehouse = ""   # the lakehouse the findings are saved in\n'
              'request_id = ""  # set by KratosForge\n')
    return {"nbformat": 4, "nbformat_minor": 5,
            "metadata": PYTHON_NOTEBOOK_METADATA | {"dependencies": {"lakehouse": {
                "default_lakehouse": meta_lakehouse_id, "default_lakehouse_name": meta_lakehouse,
                "default_lakehouse_workspace_id": workspace_id}}},
            "cells": [{"cell_type": "markdown", "metadata": {}, "source": [
                "# KratosForge best practices check\n",
                ("Runs Best Practice Analyzer from semantic-link-labs on one semantic model, read only, and saves "
                "the findings for KratosForge. Start checks from **Data mesh > Deploy > Semantic model** in the app; "
                "changes here are replaced on the next check.\n")]},
                      code(params, ["parameters"]),
                      code(_CHECK % {"mount": MOUNT, "results": RESULTS_DIR, "package": PACKAGE, "version": VERSION,
                                    "secret_patterns": _secret_patterns(), "dfs_host": DFS_HOST})]}


def notebook_hash(ipynb: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(ipynb, sort_keys=True).encode(), usedforsecurity=False).hexdigest()[:12]


def run_parameters(dataset_id: str, workspace_id: str, request_id: str, lakehouse_id: str = "") -> dict[str, Any]:
    return {"parameters": {
        "dataset": {"value": dataset_id, "type": "string"},
        "workspace": {"value": workspace_id, "type": "string"},
        "lakehouse": {"value": lakehouse_id, "type": "string"},
        "request_id": {"value": request_id, "type": "string"},
        # A notebook run as a job ignores %pip unless the run turns inline installation on. The check
        # installs with pip itself, so this only matters to an older copy of the notebook.
        "_inlineInstallationEnabled": {"value": True, "type": "bool"},
    }}


def severity(value: Any) -> str:
    text = str(value or "").strip()
    return _ICONS.get(text) or next((s for s in SEVERITIES if s.lower() == text.lower()), "Info")


# Any workspace contributor can write the results file, so its lengths aren't trusted.
_ERROR_LIMITS = {"type": 200, "message": 2000, "traceback": 8000, "pip": 4000}


def error(record: dict[str, Any]) -> dict[str, str] | None:
    """The error a check saved instead of findings, or None: redacted and capped again here."""
    from . import redact

    err = record.get("error")
    if not isinstance(err, dict):
        return None
    return {k: redact.secrets(str(err.get(k) or ""))[-n:] for k, n in _ERROR_LIMITS.items()}


def not_evaluated(record: dict[str, Any]) -> list[dict[str, str]]:
    """The rules the check couldn't evaluate, with why: redacted and capped again here, as the file is
    anyone's to write."""
    from . import redact

    items = record.get("not_evaluated")
    if not isinstance(items, list):
        return []
    return [{"rule": redact.secrets(str(i.get("rule") or ""))[:200], "error": redact.secrets(str(i.get("error") or ""))[:500]}
            for i in items[:100] if isinstance(i, dict) and i.get("rule")]


def findings(record: dict[str, Any]) -> dict[str, Any]:
    """The result file as the app shows it: findings, worst first, a count per severity, and the rules
    that couldn't be evaluated."""
    rows = [{"severity": severity(r.get("Severity")), "rule": str(r.get("Rule Name") or ""),
             "category": str(r.get("Category") or ""), "object_type": str(r.get("Object Type") or ""),
             "object": str(r.get("Object Name") or ""), "description": str(r.get("Description") or ""),
             "url": str(r.get("URL") or "")} for r in record.get("rows") or []]
    rows.sort(key=lambda f: (SEVERITIES.index(f["severity"]), f["category"], f["rule"], f["object"]))
    return {"request_id": record.get("request_id", ""), "checked_at": record.get("finished_at", ""),
            "package": record.get("package", PACKAGE), "version": record.get("version", ""),
            "no_tables": record.get("tables") is False, "not_evaluated": not_evaluated(record),
            "counts": {s: sum(1 for f in rows if f["severity"] == s) for s in SEVERITIES}, "findings": rows}
