"""``notebookutils`` (and ``mssparkutils``) for notebooks on this PC.

The calls Fabric notebooks use most work the same here:

- ``fs``: ls, head, cp, mv, put, rm, mkdirs, exists, over the attached lakehouse
  (``Files/...``, ``/lakehouse/default/Files/...`` or abfss paths) and this PC (``file:/...``).
- ``notebook``: run another notebook from this PC's notebooks folder, exit with a value.
- ``credentials``: getToken for storage and Fabric, getSecret from Azure Key Vault as you.
- ``runtime.context``: the notebook, lakehouse and workspace, with ``isLocal`` set.
- ``lakehouse``: get, getWithProperties, list and listTables, read as you. Creating, changing or
  deleting a lakehouse is done in Fabric or the app, where it is confirmed first.
- ``nbResPath``: the notebook's resources folder on this PC; its files are in ``builtin/``
  (notebook_resources).
- ``variableLibrary``: VL_Sources from the metadata project, with the values of the environment
  whose workspace the attached lakehouse is in (Dev's when it is in none); any other library is
  read from the attached lakehouse's workspace with its active value set.

What only Fabric has (mounting other storage, session settings, ``warehouse`` items and
``connections``) raises an error that says so and what to do on this PC instead.
"""

from __future__ import annotations

import ast
import base64
import builtins
import contextlib
import datetime as dt
import json
import math
import os
import posixpath
import re
import time
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import unquote, urlsplit

import requests

from . import http_session, jsonfile, lakehouse, notebook_dag
from .onelake import FileStore, error_code
from .retrying import send_with_retry
from . import trees


class NotebookExit(Exception):
    """Raised by notebookutils.notebook.exit; the kernel ends the run quietly with the value."""

    def __init__(self, value: Any):
        super().__init__(str(value))
        self.value = value


@dataclass
class FileInfo:
    name: str
    path: str
    size: int
    isDir: bool  # noqa: N815 - Fabric's name
    modifyTime: int = 0  # noqa: N815 - Fabric's name: last change, in milliseconds since 1970 (UTC)

    @property
    def isFile(self) -> bool:  # noqa: N802
        return not self.isDir

    @property
    def modificationTime(self) -> int:  # noqa: N802 - Databricks' name for modifyTime
        return self.modifyTime

    def __repr__(self) -> str:
        return f"FileInfo(path={self.path}, name={self.name}, size={self.size})"


class Host:
    """What the utilities need from the app: tokens, the notebook store and the kernel."""

    def __init__(self, token: Callable[[str], str] | None = None,
                 run_notebook: Callable[..., Any] | None = None,  # (path, timeout_s, args, *, cell_timeout=None)
                 notebook_name: Callable[[], str] | None = None,
                 variables: Callable[[str], dict[str, Any] | None] | None = None,
                 display: Callable[..., None] | None = None,
                 tasks: list[str] | None = None, task_values: dict[str, dict[str, Any]] | None = None,
                 resources: Callable[[], str] | None = None):
        self.token = token
        self.run_notebook = run_notebook
        self.notebook_name = notebook_name or (lambda: "")
        self.variables = variables
        self.display = display or (lambda *values, **_kw: print(*values))
        # runMultiple's running activity names, innermost last, and the task values each set
        # (dbutils.jobs.taskValues). Shared by every namespace the kernel builds.
        self.tasks = tasks if tasks is not None else []
        self.task_values = task_values if task_values is not None else {}
        self.resources = resources or (lambda: "")


def _store() -> FileStore:
    return FileStore(lakehouse._current().storage_token)


_URI_DRIVE = re.compile(r"^/[A-Za-z]:[\\/]")


def _split(path: str) -> tuple[str, str]:
    """("onelake", "Files/...") for the lakehouse, or ("local", path) for this PC."""
    p = str(path)
    if p.startswith("file:"):
        local = p[len("file:"):] if not p.startswith("file://") else p[len("file://"):]
        # A Windows file URI (file:///C:/data, as Path.as_uri writes it) names the drive after a slash.
        if os.name == "nt" and _URI_DRIVE.match(local):
            local = local[1:]
        return "local", local
    rel = lakehouse.relative_path(p)
    if rel is not None:
        return "onelake", rel
    if p.startswith(("abfss://", "wasbs://", "https://")):
        raise ValueError(f"{path}: on this PC only the attached lakehouse and local files are reachable.")
    return "local", p


def _same_or_inside(src: str, dest: str) -> bool:
    """Whether ``dest`` is ``src`` or a path inside it, so copying there would copy onto itself."""
    (sw, sp), (dw, dp) = _split(src), _split(dest)
    if sw != dw:
        return False
    if sw == "local":
        # realpath follows symlinks and Windows junctions, so a link to the source counts as the source.
        sp, dp = (os.path.normcase(os.path.realpath(p)) for p in (sp, dp))
        return dp == sp or dp.startswith(sp.rstrip(os.sep) + os.sep)
    # OneLake decodes %XX in the path it gets. requests sends a backslash as %5C, and whether OneLake
    # reads that as a separator is unverified, so it is compared as one: that can only refuse more.
    sp, dp = (posixpath.normpath(unquote(p).replace("\\", "/")) for p in (sp, dp))
    return dp == sp or dp.startswith(sp + "/")


TABLES_REFUSED = "{path}: Tables/ holds managed Delta tables; change them through a table write, not notebookutils.fs."


def _writable(path: str, p: str) -> lakehouse.Attached:
    """The attached lakehouse, once ``p`` (a OneLake path) may be changed: under Files/, allowed by
    the write guard and not during a proof. Raises before any request is sent otherwise."""
    if p == "Tables" or p.startswith("Tables/"):
        raise PermissionError(TABLES_REFUSED.format(path=path))
    if not p.startswith("Files/") or not p[len("Files/"):].strip("/"):
        raise ValueError(f"{path}: change files and folders under Files/, not Files/ itself.")
    lh = lakehouse._current()
    # The same check table writes go through; runs for external tools refuse every write.
    reason = lakehouse.write_refusal(lh.name, "Files", p)
    if reason:
        raise PermissionError(reason)
    if lakehouse._proof() is not None:
        raise PermissionError(f"{path}: a proof keeps its writes in its sandbox, so it can't change lakehouse files.")
    return lh


def _millis(iso: str | None) -> int:
    """An ISO 8601 time as milliseconds since 1970, or 0 when there isn't one."""
    try:
        return int(dt.datetime.fromisoformat(iso).timestamp() * 1000) if iso else 0
    except ValueError:
        return 0


def _make_fs() -> types.SimpleNamespace:
    def _local_info(e: Path) -> FileInfo:
        try:
            st = e.stat()
        except OSError:  # a link whose target is gone is listed, as the folder holds it
            st = e.lstat()
        is_dir = e.is_dir()
        return FileInfo(e.name, "file:" + str(e), 0 if is_dir else st.st_size, is_dir, int(st.st_mtime * 1000))

    def ls(path: str) -> list[FileInfo]:
        """A folder's entries; for a file, as in Fabric and Databricks, a list of just that file."""
        where, p = _split(path)
        if where == "local":
            base = Path(p)
            if base.is_file():
                return [_local_info(base)]
            return [_local_info(e) for e in sorted(base.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))]
        lh = lakehouse._current()
        try:
            listed = _store().list(lh.workspace_id, lh.lakehouse_id, p)
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code not in (400, 404):
                raise
            entry = _entry(path)
            if entry is None or entry["is_dir"]:
                raise
            listed = [entry]
        return [FileInfo(e["name"], e["path"], e["size"], e["is_dir"], _millis(e.get("modified"))) for e in listed]

    def _read(path: str, limit: int | None = None) -> bytes:
        """The file's bytes; with ``limit``, only its first ``limit`` bytes are read."""
        where, p = _split(path)
        if where == "local":  # waits out a virus scanner holding a file just written (jsonfile.read_bytes)
            return jsonfile.read_bytes(p, limit)
        lh = lakehouse._current()
        store = _store()
        data = (store.read_bytes(lh.workspace_id, lh.lakehouse_id, p) if limit is None
                else store.read_bytes(lh.workspace_id, lh.lakehouse_id, p, length=limit))
        if data is None:
            raise FileNotFoundError(path)
        return data

    def _write(path: str, data: bytes) -> None:
        where, p = _split(path)
        if where == "local":
            Path(p).parent.mkdir(parents=True, exist_ok=True)
            Path(p).write_bytes(data)
            return
        lh = _writable(path, p)
        _store().upload(lh.workspace_id, lh.lakehouse_id, p, data)

    def _check_writable(path: str) -> None:
        """Refuse a change to a OneLake path before anything is read or written for it."""
        where, p = _split(path)
        if where == "onelake":
            _writable(path, p)

    def _entry(path: str) -> dict[str, Any] | None:
        """``{"is_dir", "size"}`` for a file or folder, or None when it isn't there."""
        where, p = _split(path)
        if where == "local":
            t = Path(p)
            if not t.exists():
                return None
            return {"is_dir": t.is_dir(), "size": 0 if t.is_dir() else t.stat().st_size}
        lh = lakehouse._current()
        parent, _, name = p.rstrip("/").rpartition("/")
        if not parent and name in ("Files", "Tables"):
            return {"is_dir": True, "size": 0}  # every lakehouse has them; their parent can't be listed
        try:
            listed = _store().list(lh.workspace_id, lh.lakehouse_id, parent or "Files")
        except requests.HTTPError as exc:
            # Only a missing folder means it isn't there. A refusal (401, 403) or a server error
            # raises, as in Fabric: read as "not there", put() without overwrite would replace it.
            if exc.response is not None and exc.response.status_code == 404:
                return None
            raise
        return next((e for e in listed if e["name"] == name), None)

    def _tree(path: str) -> dict[str, int]:
        """Every file under a folder, by path relative to it, with its size."""
        where, p = _split(path)
        if where == "local":
            return {f.relative_to(p).as_posix(): f.stat().st_size for f in Path(p).rglob("*") if f.is_file()}
        lh = lakehouse._current()
        base = p.rstrip("/") + "/"
        return {e["path"][len(base):]: e["size"]
                for e in _store().list(lh.workspace_id, lh.lakehouse_id, p, recursive=True) if not e["is_dir"]}

    def exists(path: str) -> bool:
        return _entry(path) is not None

    def head(path: str, maxBytes: int = 65536) -> str:  # noqa: N803
        if maxBytes <= 0:
            return ""
        # Only the first maxBytes are read, as in Fabric: head of a large file doesn't download it all.
        return _read(path, limit=maxBytes)[:maxBytes].decode("utf-8", errors="replace")

    def put(path: str, content: str, overwrite: bool = False) -> bool:
        _check_writable(path)
        if not overwrite and exists(path):
            raise FileExistsError(f"{path} exists. Pass overwrite=True to replace it.")
        _write(path, content.encode("utf-8"))
        return True

    def cp(src: str, dest: str, recurse: bool = False) -> bool:
        _check_writable(dest)
        if _same_or_inside(src, dest):
            raise ValueError(f"{dest} is {src} or inside it, so it can't be copied there.")
        where, p = _split(src)
        if where == "local" and Path(p).is_dir():
            if not recurse:
                raise IsADirectoryError(f"{src} is a folder. Pass recurse=True to copy it.")
            for f in Path(p).rglob("*"):
                if f.is_file():
                    _write(f"{dest.rstrip('/')}/{f.relative_to(p).as_posix()}", f.read_bytes())
            return True
        if where == "onelake" and recurse and (_entry(src) or {}).get("is_dir"):
            for e in ls(src):
                cp(e.path, f"{dest.rstrip('/')}/{e.name}", recurse=e.isDir)
            return True
        _write(dest, _read(src))
        return True

    def fastcp(src: str, dest: str, recurse: bool = True, extraConfigs: Any = None) -> bool:  # noqa: N803, ARG001
        """Fabric copies with azcopy here; on this PC it is cp, and copies a folder unless told not to, as
        Fabric's fastcp does. extraConfigs are azcopy's options, so they change nothing on this PC."""
        return cp(src, dest, recurse)

    def rm(path: str, recurse: bool = False) -> bool:
        where, p = _split(path)
        if where == "local":
            target = Path(p)
            if target.is_dir():
                if not recurse:
                    raise IsADirectoryError(f"{path} is a folder. Pass recurse=True to remove it.")
                trees.remove(target)
            else:
                target.unlink(missing_ok=True)
            return True
        lh = _writable(path, p)
        # As in Fabric, a folder that isn't empty goes only with recurse=True.
        not_empty = f"{path} is a folder that isn't empty. Pass recurse=True to remove it."
        if not recurse and (_entry(path) or {}).get("is_dir") and \
                _store().list(lh.workspace_id, lh.lakehouse_id, p, max_results=1):
            raise IsADirectoryError(not_empty)
        try:
            _store().delete(lh.workspace_id, lh.lakehouse_id, p, recursive=recurse)
        except requests.HTTPError as exc:
            if not recurse and exc.response is not None and exc.response.status_code == 409:
                raise IsADirectoryError(not_empty) from exc
            raise
        return True

    def mv(src: str, dest: str, create_path: bool = False, overwrite: bool = False) -> bool:  # noqa: ARG001
        _check_writable(src)
        _check_writable(dest)
        # Moving a path onto itself or into itself would remove it once copied.
        if _same_or_inside(src, dest):
            raise ValueError(f"{dest} is {src} or inside it, so it can't be moved there.")
        if not overwrite and exists(dest):
            raise FileExistsError(f"{dest} exists. Pass overwrite=True to replace it.")
        before = _entry(src)
        if before is None:
            raise FileNotFoundError(src)
        files = _tree(src) if before["is_dir"] else {}
        cp(src, dest, recurse=before["is_dir"])
        # The source goes only once its copy is all there: every file, at its size.
        after = _entry(dest)
        if before["is_dir"]:
            copied = _tree(dest) if after is not None and after["is_dir"] else {}
            landed = all(copied.get(name) == size for name, size in files.items())
        else:
            landed = after is not None and not after["is_dir"] and after["size"] == before["size"]
        if not landed:
            raise OSError(f"Moving {src} to {dest} stopped: the copy at {dest} doesn't match {src}, "
                          f"so {src} was kept.")
        rm(src, recurse=True)
        return True

    def mkdirs(path: str) -> bool:
        where, p = _split(path)
        if where == "local":
            Path(p).mkdir(parents=True, exist_ok=True)
            return True
        # As in Fabric the folder is created now, so exists() and ls() find it before any file is
        # written into it. The write guard and a proof are asked first, as for every other change.
        lh = _writable(path, p)
        # OneLake answers 409 for a file at that path as for a folder; a file there is an error, as in Fabric.
        if (_entry(path) or {}).get("is_dir") is False:
            raise FileExistsError(f"{path} is a file, so a folder can't be made there.")
        _store().mkdir(lh.workspace_id, lh.lakehouse_id, p)
        return True

    def append(path: str, content: str, createFileIfNotExists: bool = False) -> bool:  # noqa: N803
        _check_writable(path)
        old = b""
        if exists(path):
            old = _read(path)
        elif not createFileIfNotExists:
            raise FileNotFoundError(path)
        _write(path, old + content.encode("utf-8"))
        return True

    def getMountPath(mountPoint: str = "/default") -> str:  # noqa: N802, N803
        if mountPoint.strip("/") != "default":
            raise ValueError("On this PC only the attached lakehouse is mounted, as /lakehouse/default.")
        return "/lakehouse/default"

    def mount(*_a: Any, **_kw: Any) -> None:
        raise NotImplementedError("Mounting other storage runs in Fabric. On this PC, read the attached lakehouse.")

    def help(*_a: Any) -> None:  # noqa: A001
        print("notebookutils.fs on this PC: ls, head, put, append, cp, fastcp (the same copy as cp), mv, rm, mkdirs, "
              "exists, getMountPath")

    return types.SimpleNamespace(ls=ls, head=head, put=put, append=append, cp=cp, fastcp=fastcp, mv=mv, rm=rm,
                                 mkdirs=mkdirs, exists=exists, getMountPath=getMountPath, mount=mount,
                                 unmount=mount, mounts=lambda: [], help=help)


_AUDIENCES = {
    "storage": ["https://storage.azure.com/user_impersonation"],
    "pbi": ["https://analysis.windows.net/powerbi/api/.default"],
    "keyvault": ["https://vault.azure.net/user_impersonation"],
    "kusto": ["https://kusto.kusto.windows.net/.default"],
}


_VAULT_NAME = re.compile(r"[A-Za-z0-9-]{1,24}")
_SECRET_NAME = re.compile(r"[A-Za-z0-9-]{1,127}")


def vault_url(akv: str) -> str:
    """``https://<name>.vault.azure.net`` for a Key Vault name or URL. Anything else is refused:
    the request carries your Key Vault token, which must not reach another host."""
    akv = str(akv).strip()
    if _VAULT_NAME.fullmatch(akv):
        return f"https://{akv.lower()}.vault.azure.net"
    url = urlsplit(akv)
    host = (url.hostname or "").lower()
    if url.scheme == "https" and host.endswith(".vault.azure.net") and _VAULT_NAME.fullmatch(host[:-len(".vault.azure.net")]) \
            and url.port is None and not url.username and url.path.strip("/") == "" and not url.query and not url.fragment:
        return f"https://{host}"
    raise ValueError(f"{akv!r} isn't a Key Vault: give its name or its https://<name>.vault.azure.net URL. "
                     "Your Key Vault token is only sent there.")


def keyvault_error(resp: Any, vault: str, what: str, secret: str = "") -> requests.HTTPError:
    """A Key Vault refusal other than 401/403 as one line: the vault, what wasn't done, the status
    and Key Vault's error code. Never the URL, the response body or a secret's value. Still a
    requests.HTTPError, with the response."""
    code = ""
    try:
        body = resp.json()
    except (ValueError, RecursionError):
        body = None
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        code = error_code(body["error"].get("code"))
    status = resp.status_code
    if status == 404 and secret:
        text = (f"Key Vault {vault} has no secret named {secret!r}, or it is disabled or deleted. "
                "Check the name (it's case-insensitive, letters, digits and dashes).")
    elif status == 429:
        text = f"Key Vault {vault} is throttling requests, so it couldn't {what}. Try again in a minute."
    else:
        text = f"Key Vault {vault} couldn't {what} ({status}{': ' + code if code else ''})."
    return requests.HTTPError(text, response=resp)


def on_vault(url: str, vault: str) -> bool:
    """Whether ``url`` is on the Key Vault ``vault`` (from vault_url), as Key Vault's own next-page
    links write it: https, that host, on the default port (which they spell :443)."""
    u = urlsplit(str(url))
    try:
        port = u.port
    except ValueError:
        return False
    return (u.scheme == "https" and (u.hostname or "").lower() == urlsplit(vault).hostname
            and port in (None, 443) and not u.username and u.path.startswith("/secrets"))


def _make_credentials(host: Host) -> types.SimpleNamespace:
    def getToken(audience: str) -> str:  # noqa: N802
        if host.token is None:
            raise RuntimeError("Sign in first: tokens come from your Fabric sign-in.")
        key = audience.lower()
        if key not in _AUDIENCES and not key.startswith("https://"):
            raise ValueError(f"Unknown audience {audience!r}. Use storage, pbi, keyvault, kusto or a resource URL.")
        return host.token(key)

    def getSecret(akvName: str, secret: str, linkedService: str | None = None) -> str:  # noqa: N802, N803, ARG001
        vault = vault_url(akvName)
        if not _SECRET_NAME.fullmatch(str(secret)):
            raise ValueError(f"{secret!r} isn't a Key Vault secret name (letters, digits and dashes, up to 127).")
        headers = {"Authorization": f"Bearer {getToken('keyvault')}"}
        resp = send_with_retry(lambda: http_session.session().get(f"{vault.rstrip('/')}/secrets/{secret}",
                                                    params={"api-version": "7.4"}, headers=headers, timeout=30),
                               "GET")
        if resp.status_code in (401, 403):
            raise PermissionError(f"Key Vault {vault} refused access to {secret!r} for your account. "
                                  f"You need the Key Vault Secrets User role on it.")
        if resp.status_code >= 400:
            raise keyvault_error(resp, vault, f"read {secret!r}", secret)
        try:
            body = resp.json()
        except (ValueError, RecursionError):
            body = None
        value = body.get("value") if isinstance(body, dict) else None
        if not isinstance(value, str):
            raise ValueError(f"Key Vault {vault} sent no value for {secret!r}, because its reply isn't a secret as "
                             "Key Vault writes one. Try again, or check the secret in the Azure portal.")
        return value

    def isValidToken(token: str) -> bool:  # noqa: N802
        """Whether ``token`` is a token that hasn't expired. Only its expiry is read; the signature
        is checked by the service it is sent to."""
        try:
            payload = str(token).split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            exp = claims["exp"]
            # A token's exp is a number of seconds (RFC 7519): text, true, NaN or an infinite one isn't an expiry.
            if isinstance(exp, bool) or not isinstance(exp, (int, float)):
                return False
            return math.isfinite(float(exp)) and float(exp) > time.time()
        except (IndexError, KeyError, TypeError, ValueError, OverflowError, RecursionError):
            return False

    return types.SimpleNamespace(getToken=getToken, getSecret=getSecret, isValidToken=isValidToken,
                                 help=lambda *_a: print("notebookutils.credentials on this PC: getToken, getSecret, "
                                                        "isValidToken"))


# runMultiple's DAG rules live in notebook_dag, which the Academy's PySpark exercises share.
_activities = notebook_dag.activities


def _make_notebook(host: Host) -> types.SimpleNamespace:
    def run(path: str, timeout_seconds: float = 90, arguments: dict[str, Any] | None = None,
            workspace: str = "", *, cell_timeout: float | None = None, **_kw: Any) -> str | None:
        """Fabric's notebook.run: the exit value comes back as a string, as in Fabric; the run
        stops with a TimeoutError after ``timeout_seconds`` (0: no limit), and each cell after
        ``cell_timeout`` (runMultiple's timeoutPerCellInSeconds)."""
        if host.run_notebook is None:
            raise RuntimeError("Running other notebooks isn't available here.")
        if workspace:
            raise NotImplementedError("On this PC notebook.run runs notebooks on this PC; leave out workspace, "
                                      "or run the notebook in Fabric.")
        value = (host.run_notebook(path, timeout_seconds, arguments or {}, cell_timeout=cell_timeout)
                 if cell_timeout else host.run_notebook(path, timeout_seconds, arguments or {}))
        return None if value is None else str(value)

    def exit(value: Any = "") -> None:  # noqa: A001
        raise NotebookExit(value)

    def runMultiple(dag: Any, timeout_seconds: int | None = None, **_kw: Any) -> dict[str, Any]:  # noqa: N802
        """Fabric's runMultiple, one notebook at a time: each activity gets its ``args``, runs after
        its ``dependencies``, and is retried ``retry`` times. An activity whose dependency failed is
        skipped. Every result is kept; if any activity failed, a RuntimeError lists them after all
        have run, with the results on its ``results`` attribute."""
        if not host.tasks:
            host.task_values.clear()  # a new job run starts with no task values

        @contextlib.contextmanager
        def task(name: str) -> Iterator[None]:
            host.tasks.append(name)
            host.task_values.setdefault(name, {})  # dbutils.jobs.taskValues.get finds a task that ran
            try:
                yield
            finally:
                host.tasks.pop()

        return notebook_dag.run_multiple(
            dag, lambda path, left, args, cell_timeout: run(path, left, args, cell_timeout=cell_timeout),
            timeout_seconds, task)

    def validateDAG(dag: Any) -> bool:  # noqa: N802
        """Fabric's validateDAG: True when runMultiple can run the DAG; otherwise the error says why."""
        _activities(dag)
        return True

    def find(name: str, workspaceId: str) -> dict[str, Any]:  # noqa: N803
        ws = _workspace(workspaceId)
        found = next((n for n in _client(host).list_notebooks(ws) if n.get("displayName") == name), None)
        if found is None:
            raise LookupError(f"No notebook named {name} in workspace {ws}.")
        return found

    def get(name: str, workspaceId: str = "") -> Item:  # noqa: N803
        """A Fabric notebook item, read as you (not a notebook on this PC)."""
        return Item(find(name, workspaceId))

    def list(workspaceId: str = "", maxResults: int = 1000) -> builtins.list[Item]:  # noqa: A001, N803
        return [Item(n) for n in _limit(_client(host).list_notebooks(_workspace(workspaceId)), maxResults)]

    def getDefinition(name: str, workspaceId: str = "", format: str = "ipynb") -> str:  # noqa: N802, N803, A002
        """The notebook's content as Fabric stores it (ipynb JSON by default), as text."""
        from .fabric_api import definition_parts  # a part that isn't whole base64 is FabricError
        item = find(name, workspaceId)
        parts = definition_parts(_client(host).get_item_definition(item["workspaceId"], item["id"], format))
        path = next((p for p in parts if p.startswith("notebook-content")), None)
        if path is None:
            raise LookupError(f"Fabric returned no content for the notebook {name}.")
        return parts[path].decode("utf-8")

    def item_change(*_a: Any, **_kw: Any) -> None:
        raise NotImplementedError("Creating, changing or deleting Fabric notebook items from a notebook runs in "
                                  "Fabric. On this PC, use Publish to OneLake, which shows what it replaces first.")

    return types.SimpleNamespace(run=run, exit=exit, runMultiple=runMultiple, validateDAG=validateDAG, get=get, list=list,
                                 getDefinition=getDefinition, create=item_change, update=item_change,
                                 updateDefinition=item_change, delete=item_change,
                                 help=lambda *_a: print("notebookutils.notebook on this PC: run, exit, runMultiple, "
                                                        "validateDAG, get, list, getDefinition (Fabric items, read only)"))


def _make_runtime(host: Host) -> types.SimpleNamespace:
    class _Context(dict):
        def __getitem__(self, key: str) -> Any:
            self.refresh()
            return super().__getitem__(key)

        def __repr__(self) -> str:
            self.refresh()
            return super().__repr__()

        def get(self, key: str, default: Any = None) -> Any:
            self.refresh()
            return super().get(key, default)

        # Every read refreshes, so `in`, len, loops and keys/items/values see the values too.
        def __contains__(self, key: object) -> bool:
            self.refresh()
            return super().__contains__(key)

        def __iter__(self) -> Any:
            self.refresh()
            return super().__iter__()

        def __len__(self) -> int:
            self.refresh()
            return super().__len__()

        def keys(self) -> Any:
            self.refresh()
            return super().keys()

        def items(self) -> Any:
            self.refresh()
            return super().items()

        def values(self) -> Any:
            self.refresh()
            return super().values()

        def copy(self) -> dict[str, Any]:
            self.refresh()
            return dict(super().items())

        def __eq__(self, other: object) -> bool:
            self.refresh()
            return super().__eq__(other)

        def __ne__(self, other: object) -> bool:
            self.refresh()
            return super().__ne__(other)

        __hash__ = None  # a dict, so unhashable

        def pop(self, key: str, *default: Any) -> Any:
            self.refresh()
            return super().pop(key, *default)

        def setdefault(self, key: str, default: Any = None) -> Any:
            self.refresh()
            return super().setdefault(key, default)

        def refresh(self) -> None:
            lh = lakehouse._attached
            self.update({
                "currentNotebookName": host.notebook_name(),
                "defaultLakehouseId": lh.lakehouse_id if lh else None,
                "defaultLakehouseName": lh.name if lh else None,
                "defaultLakehouseWorkspaceId": lh.workspace_id if lh else None,
                "currentWorkspaceId": lh.workspace_id if lh else None,
                "currentWorkspaceName": lh.workspace_name if lh else None,
                "currentNotebookId": None,  # a notebook on this PC isn't a Fabric item
                "currentRunId": None,
                "isForPipeline": False,
                "isForInteractive": True,
                "isReferenceRun": False,
                "productType": "KratosForge",
                "isLocal": True,
                "runtimeVersion": "Fabric Desktop (this PC)",
                "userName": os.environ.get("USERNAME") or os.environ.get("USER") or "",
            })

    context = _Context()
    context.refresh()  # json.dumps reads the dict directly, without calling any of the above
    return types.SimpleNamespace(context=context)


class Item(dict):
    """A Fabric item as notebookutils returns it: ``item.displayName`` or ``item["displayName"]``."""

    def __getattr__(self, key: str) -> Any:
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key) from None


_ITEM_CHANGES = ("Creating, changing or deleting a lakehouse from a notebook runs in Fabric. On this PC, "
                 "do it in Workspaces or Platform setup, where the change is confirmed first.")


def _client(host: Host) -> Any:
    """A Fabric API client that reads as you, with your sign-in."""
    if host.token is None:
        raise RuntimeError("Sign in first: item details come from Fabric as you.")
    from .fabric_api import FabricClient
    return FabricClient(lambda: host.token("pbi"))  # type: ignore[misc]


def _workspace(workspaceId: str) -> str:  # noqa: N803
    """The workspace given, else the attached lakehouse's, as Fabric defaults to the notebook's own."""
    if workspaceId:
        return workspaceId
    lh = lakehouse._attached
    if lh is None:
        raise ValueError("Pass workspaceId, or attach a lakehouse: its workspace is the default, as in Fabric.")
    return lh.workspace_id


def _limit(items: list[Any], max_results: int) -> list[Any]:
    """The first ``max_results`` items; a negative number means all of them, as in Fabric."""
    return items if max_results is None or max_results < 0 else items[:max_results]


def _make_lakehouse(host: Host) -> types.SimpleNamespace:
    def client() -> Any:
        return _client(host)

    workspace = _workspace

    def find(name: str, workspaceId: str) -> dict[str, Any]:  # noqa: N803
        ws = workspace(workspaceId)
        found = client().find_lakehouse(ws, name)
        if found is None:
            raise LookupError(f"No lakehouse named {name} in workspace {ws}.")
        return found

    def get(name: str = "", workspaceId: str = "") -> Item:  # noqa: N803
        if not name:
            lh = lakehouse._attached
            if lh is None:
                raise ValueError("Pass a lakehouse name, or attach one: the attached lakehouse is the default.")
            name, workspaceId = lh.name, workspaceId or lh.workspace_id
        found = find(name, workspaceId)
        return Item({k: v for k, v in found.items() if k != "properties"})

    def getWithProperties(name: str = "", workspaceId: str = "") -> Item:  # noqa: N802, N803
        item = get(name, workspaceId)
        return Item(client().get_lakehouse(item["workspaceId"], item["id"]))

    def list(workspaceId: str = "", maxResults: int = 1000) -> builtins.list[Item]:  # noqa: A001, N803
        return [Item(x) for x in _limit(client().list_lakehouses(workspace(workspaceId)), maxResults)]

    def listTables(lakehouse: str = "", workspaceId: str = "", maxResults: int = 1000) -> builtins.list[Item]:  # noqa: N802, N803
        item = get(lakehouse, workspaceId)
        return [Item(t) for t in _limit(client().list_tables(item["workspaceId"], item["id"]), maxResults)]

    def refuse(*_a: Any, **_kw: Any) -> None:
        raise NotImplementedError(_ITEM_CHANGES)

    def loadTable(loadOption: dict[str, Any], table: str, lakehouse: str = "",  # noqa: N802, N803
                  workspaceId: str = "") -> bool:  # noqa: N803
        return _load_table(loadOption, table, lakehouse, workspaceId)

    return types.SimpleNamespace(get=get, getWithProperties=getWithProperties, list=list, listTables=listTables,
                                 create=refuse, update=refuse, delete=refuse, loadTable=loadTable,
                                 help=lambda *_a: print("notebookutils.lakehouse on this PC: get, getWithProperties, "
                                                        "list, listTables, loadTable into the attached lakehouse "
                                                        "(create, update, delete run in Fabric)"))


_LOAD_FORMATS = {"csv": "csv", "parquet": "parquet"}


def _load_table(option: Any, table: str, target: str, workspace_id: str) -> bool:
    """notebookutils.lakehouse.loadTable on this PC: a CSV or Parquet file (or folder) in the attached
    lakehouse's Files/ written to one of its tables, as Fabric's Load to Tables does: Overwrite
    replaces the table and its schema, Append adds rows. Another lakehouse's load runs in Fabric."""
    from . import spark_local
    lh = lakehouse._attached
    if lh is None:
        raise ValueError("Attach a lakehouse first: loadTable loads its Files into its Tables.")
    if (target and target.lower() != lh.name.lower()) or (workspace_id and workspace_id != lh.workspace_id):
        raise NotImplementedError(f"Loading into a lakehouse other than the attached one ({lh.name}) runs in Fabric. "
                                  "Attach that lakehouse, or run the cell in Fabric.")
    if not isinstance(option, dict):
        raise TypeError("loadOption is a dict, such as {'relativePath': 'Files/sales.csv', 'pathType': 'File', "
                        "'mode': 'Overwrite', 'formatOptions': {'format': 'Csv', 'header': True}}.")
    if not isinstance(table, str) or not table.strip():
        raise ValueError("Give loadTable the table's name.")
    rel = str(option.get("relativePath") or "").strip().lstrip("/")
    if not rel.startswith("Files/") or ".." in rel.replace("\\", "/").split("/"):
        raise ValueError(f"relativePath is a path under Files/ in the attached lakehouse, not {rel!r}.")
    kind = str(option.get("pathType") or "File").lower()
    mode = str(option.get("mode") or "Overwrite").lower()
    fmt_options = option.get("formatOptions") or {}
    fmt = _LOAD_FORMATS.get(str(fmt_options.get("format") or "Csv").lower())
    if kind not in ("file", "folder"):
        raise ValueError("pathType is File or Folder.")
    if mode not in ("overwrite", "append"):
        raise ValueError("mode is Overwrite or Append.")
    if fmt is None:
        raise ValueError("formatOptions format is Csv or Parquet.")
    if kind == "file":
        files = [rel]
    else:
        from .onelake import FileStore
        found = FileStore(lh.storage_token).list(lh.workspace_id, lh.lakehouse_id, rel.rstrip("/"),
                                                 recursive=bool(option.get("recursive")))
        files = sorted(e["path"] for e in found
                       if not e["is_dir"] and not e["name"].startswith(("_", ".")))
        # Only files of the chosen format: a stray readme.txt read as CSV would add a column (and, on
        # Overwrite, replace the table's columns), so it is refused by name before anything is read.
        other = [f for f in files if not f.lower().endswith("." + fmt)]
        if other:
            shown = ", ".join(f.rsplit("/", 1)[-1] for f in other[:5]) + (" and more" if len(other) > 5 else "")
            raise ValueError(f"{rel} has files that aren't .{fmt} ({shown}). Nothing was loaded. Move them out, or "
                             "load the files one by one with pathType File.")
        if not files:
            raise FileNotFoundError(f"{rel} has no files to load.")
    spark = spark_local.session()

    def read(path: str) -> Any:
        reader = spark.read
        if fmt == "parquet":
            return reader.parquet(path)
        return reader.csv(path, header=bool(fmt_options.get("header", True)),
                          sep=str(fmt_options.get("delimiter") or ","), inferSchema=True)
    frames = [read(p) for p in files]
    df = frames[0]
    for more in frames[1:]:
        df = df.unionByName(more, allowMissingColumns=True)
    writer = df.write.mode(mode)
    if mode == "overwrite":
        writer = writer.option("overwriteSchema", "true")  # as Load to Tables: the file's columns replace the table's
    writer.saveAsTable(table.strip())
    return True


def _udf_functions(parts: dict[str, str]) -> list[dict[str, Any]]:
    """The functions a User data functions item publishes: each ``@udf.function()`` in its Python
    files, with its parameters, return type and docstring, read from the code (nothing runs)."""
    found = []
    for path, text in sorted(parts.items()):
        if not path.lower().endswith(".py"):
            continue
        try:
            tree = ast.parse(text.removeprefix("\ufeff"))
        except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
            print(f"Skipped {path}: Python can't read it ({exc}), so its functions aren't listed.")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            marks = [d.func if isinstance(d, ast.Call) else d for d in node.decorator_list]
            if not any(isinstance(m, ast.Attribute) and m.attr == "function" for m in marks):
                continue
            found.append({"name": node.name, "description": ast.get_docstring(node) or "",
                          "parameters": [{"name": a.arg, "type": ast.unparse(a.annotation) if a.annotation else ""}
                                         for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)],
                          "returnType": ast.unparse(node.returns) if node.returns else ""})
    return found


class UdfFunctions:
    """``notebookutils.udf.getFunctions(...)``: the item's details and its functions. On this PC a
    function is listed with its signature; calling it runs it in Fabric, so it is refused here."""

    def __init__(self, item: dict[str, Any], functions: list[dict[str, Any]]):
        object.__setattr__(self, "itemDetails", Item(item))
        object.__setattr__(self, "functionDetails", [Item(f) for f in functions])

    def __getattr__(self, name: str) -> Any:
        details = object.__getattribute__(self, "functionDetails")
        if not any(f["name"] == name for f in details):
            raise AttributeError(f"{object.__getattribute__(self, 'itemDetails').get('displayName')} has no function {name}")
        item = object.__getattribute__(self, "itemDetails")

        def call(*_a: Any, **_kw: Any) -> Any:
            raise NotImplementedError(
                f"{name} is a User data function: calling it runs it in Fabric, on its workspace's capacity. "
                f"On this PC its signature is in functionDetails; run the notebook in Fabric to call it, "
                f"or open {item.get('displayName')} in Fabric to test it.")
        call.__name__ = name
        return call

    def __dir__(self) -> list[str]:
        return ["itemDetails", "functionDetails", *(f["name"] for f in object.__getattribute__(self, "functionDetails"))]

    def __repr__(self) -> str:
        names = ", ".join(f["name"] for f in object.__getattribute__(self, "functionDetails")) or "none"
        return f"UdfFunctions({object.__getattribute__(self, 'itemDetails').get('displayName')}: {names})"


def _make_udf(host: Host) -> types.SimpleNamespace:
    def getFunctions(udf: str, workspaceId: str = "") -> UdfFunctions:  # noqa: N802, N803
        ws = _workspace(workspaceId)
        client = _client(host)
        item = next((i for i in client.list_items(ws)
                     if i.get("type") == "UserDataFunction" and i.get("displayName") == udf), None)
        if item is None:
            raise LookupError(f"No User data functions item named {udf} in workspace {ws}.")
        from .fabric_api import definition_parts  # a part that isn't whole base64 is FabricError
        got = definition_parts(client.get_item_definition(ws, item["id"]))
        if not got:
            raise LookupError(f"The functions in {udf} couldn't be listed, because Fabric returned no files for it. "
                              "Open the item in Fabric to check it still loads.")
        return UdfFunctions(item, _udf_functions({p: data.decode("utf-8-sig", "replace") for p, data in got.items()}))

    return types.SimpleNamespace(
        getFunctions=getFunctions,
        help=lambda *_a: print("notebookutils.udf on this PC: getFunctions lists a User data functions item's "
                               "functions (calling one runs in Fabric)"))


class VariableLibrary:
    """A variable library's values, read as attributes: ``lib.CRM_server_host``."""

    def __init__(self, name: str, values: dict[str, Any]):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_values", dict(values))

    def __getattr__(self, key: str) -> Any:
        values = object.__getattribute__(self, "_values")
        if key in values:
            return values[key]
        raise AttributeError(f"{object.__getattribute__(self, '_name')} has no variable {key}")

    def __dir__(self) -> list[str]:
        return sorted(object.__getattribute__(self, "_values"))

    def __repr__(self) -> str:
        return f"VariableLibrary({object.__getattribute__(self, '_name')}, {len(object.__getattribute__(self, '_values'))} variables)"


_REFERENCE = re.compile(r"^\$\(/\*\*/([^/]+)/([^)]+)\)$")


# Set by the app on a library read from Fabric: the workspace it came from (never a variable name,
# which starts with a letter).
FROM_KEY = "__fd_from__"


def _make_variable_library(host: Host) -> types.SimpleNamespace:
    told: set[str] = set()

    def getLibrary(variableLibraryName: str) -> VariableLibrary:  # noqa: N802, N803
        values = host.variables(variableLibraryName) if host.variables else None
        source = values.pop(FROM_KEY, None) if values else None
        if source and variableLibraryName not in told:
            told.add(variableLibraryName)
            print(f"Read {variableLibraryName} from workspace {source}, the attached lakehouse's. In Fabric a notebook "
                  f"reads its own workspace's library, so attach a lakehouse in that workspace to read the same values.")
        if values is None:
            raise LookupError(f"Attach a lakehouse to read the variable library {variableLibraryName} from its workspace. "
                              "VL_Sources also comes from the metadata project (Data mesh > Design > Source systems).")
        return VariableLibrary(variableLibraryName, values)

    def get(variableReference: str) -> Any:  # noqa: N803
        m = _REFERENCE.fullmatch(str(variableReference).strip())
        if not m:
            raise ValueError('Use a reference like "$(/**/VL_Sources/CRM_server_host)"')
        return getattr(getLibrary(m.group(1)), m.group(2))

    return types.SimpleNamespace(getLibrary=getLibrary, get=get)


# Areas of Fabric's notebookutils that only a Fabric session has, and what to do on this PC instead.
FABRIC_ONLY = {
    "warehouse": "notebookutils.warehouse creates, changes and lists warehouse items in Fabric, so it runs in Fabric "
                 "only. On this PC, open the warehouse from Workspaces to query it on the Warehouse page, and create "
                 "or change warehouses in Fabric.",
    "connections": "notebookutils.connections reads the credentials of Fabric connections, which only a Fabric session "
                   "can use. On this PC, read secrets with notebookutils.credentials.getSecret from Azure Key Vault, "
                   "or run the notebook in Fabric.",
}


def build(host: Host) -> types.ModuleType:
    mod = types.ModuleType("notebookutils", __doc__)
    def help(*_a: Any) -> None:  # noqa: A001
        print("notebookutils on this PC: fs, notebook, credentials, runtime, lakehouse, udf, variableLibrary, nbResPath")

    vars(mod).update(
        fs=_make_fs(), credentials=_make_credentials(host), notebook=_make_notebook(host),
        runtime=_make_runtime(host), lakehouse=_make_lakehouse(host), udf=_make_udf(host),
        variableLibrary=_make_variable_library(host),
        mssparkutils=mod,  # ``from notebookutils import mssparkutils`` still works
        help=help)

    def attribute(name: str) -> Any:
        # nbResPath follows the notebook that is running, so it is looked up on each use.
        if name == "nbResPath":
            folder = host.resources()
            if not folder:
                raise AttributeError("nbResPath is the notebook's resources folder; it is set while a saved notebook runs.")
            return folder
        if name in FABRIC_ONLY:
            raise AttributeError(FABRIC_ONLY[name])
        raise AttributeError(f"notebookutils on this PC has no {name}")
    mod.__getattr__ = attribute  # type: ignore[method-assign]
    return mod
