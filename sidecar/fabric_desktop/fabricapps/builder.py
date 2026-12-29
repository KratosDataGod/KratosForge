"""New Fabric Apps made and kept by KratosForge (WR-777): pick a starting point, name it, and KratosForge makes
the project in its own folder with its own Rayfin CLI, installs its packages, and opens it. No folder to pick,
no terminal.

Security QC's conditions (2026-12-04):

- **Named by slug only.** Every call names an app by a slug (``^[a-z0-9][a-z0-9-]{0,47}$``), resolved under
  ``<data>/appstudio/fabric-apps``; a link there is refused.
- **Built-in templates only.** ``rayfin init --template <name>`` with one of the CLI's own template names
  (never a URL), run by the pinned CLI (tools.py).
- **Nothing resolved at create time.** Each template's package.json and package-lock.json are pinned in this
  repo (``templates/<name>``). After ``rayfin init`` the new package.json must have exactly the pinned
  dependencies; the pinned lockfile is copied in and ``npm ci --ignore-scripts`` installs exactly that.
- **Trusted because KratosForge made it.** The folders KratosForge created are recorded when they are made
  (``made.json``), and only those are trusted without a click; never a folder that merely sits at that path.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from ..jsonfile import write_bytes
from . import rayfin_cli, tools

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
MAX_NAME = 60
INIT_SECONDS = 300
PINNED = Path(__file__).with_name("templates")
# The CLI's built-in templates KratosForge offers, as the person sees them (the mockup's starting points).
TEMPLATES: dict[str, dict[str, str]] = {
    "todoapp": {"label": "Tracker", "text": "Log items with sign-in and a table of your own, then see them listed."},
    "gettingstartedauth": {"label": "Starter with sign-in", "text": "One page with Fabric sign-in and a getting-started guide."},
    "dataapp": {"label": "Report companion", "text": "An analytics app over your data in Fabric."},
}
_DEP_KEYS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "overrides", "workspaces")
_LOCK = threading.Lock()


class BuilderError(RuntimeError):
    """A new app couldn't be made. Anything half-made is removed."""


def slug_for(name: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48].strip("-")
    return out or "app"


def apps_root(data: Path) -> Path:
    return Path(data) / "appstudio" / "fabric-apps"


def _made_file(data: Path) -> Path:
    return apps_root(data) / "made.json"


def made(data: Path) -> dict[str, dict[str, str]]:
    """The apps KratosForge made: slug -> {name, template}."""
    try:
        doc = json.loads(_made_file(data).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    apps = doc.get("apps") if isinstance(doc, dict) else None
    return {k: v for k, v in (apps or {}).items() if isinstance(k, str) and SLUG.fullmatch(k) and isinstance(v, dict)}


def folder(data: Path, slug: Any) -> Path:
    """The app's folder, for a slug KratosForge made. Refused for anything else, or a link."""
    if not isinstance(slug, str) or not SLUG.fullmatch(slug) or slug not in made(data):
        raise BuilderError("That app isn't one KratosForge made. Use Open a Fabric App made elsewhere instead.")
    root = apps_root(data).resolve()
    path = apps_root(data) / slug
    if path.is_symlink() or not path.is_dir() or path.resolve().parent != root:
        raise BuilderError("That app's folder isn't where KratosForge keeps it. Use Open a Fabric App made elsewhere instead.")
    return path


def listing(data: Path) -> list[dict[str, Any]]:
    out = []
    for slug, info in sorted(made(data).items()):
        try:
            path = folder(data, slug)
        except BuilderError:
            continue
        out.append({"slug": slug, "name": str(info.get("name", slug))[:MAX_NAME], "template": info.get("template", ""),
                    "folder": str(path), "installed": (path / rayfin_cli.CLI_PACKAGE / "package.json").is_file()})
    return out


def _deps(package: dict[str, Any]) -> dict[str, Any]:
    return {k: package.get(k) for k in _DEP_KEYS if k in package}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes()[:5_000_000].decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError, UnicodeDecodeError):
        raise BuilderError(f"KratosForge couldn't read the new app's {path.name}. Try making the app again.") from None


def pin_lockfile(project: Path, template: str) -> None:
    """Copy the template's pinned lockfile in, after checking that ``rayfin init`` wrote exactly the pinned
    dependencies; only the lockfile's own name is changed, to the project's."""
    pinned_pkg = _read_json(PINNED / template / "package.json")
    package = _read_json(project / "package.json")
    if not isinstance(package, dict) or _deps(package) != _deps(pinned_pkg):
        raise BuilderError("The Rayfin CLI made a package.json that isn't the one KratosForge pinned, so nothing was installed. Try another starting point, or update KratosForge.")
    lock = _read_json(PINNED / template / "package-lock.json")
    name = package.get("name")
    if isinstance(name, str):
        lock["name"] = name
        if isinstance(lock.get("packages", {}).get(""), dict):
            lock["packages"][""]["name"] = name
    write_bytes(project / "package-lock.json", (json.dumps(lock, indent=2) + "\n").encode("utf-8"))
    (project / "npm-shrinkwrap.json").unlink(missing_ok=True)


def create(data: Path, tools_root: Path, name: Any, template: Any, run: rayfin_cli.Runner | None = None,
           environ: dict[str, str] | None = None) -> dict[str, Any]:
    """Make a new app from a built-in template with KratosForge's own CLI, pin its lockfile and record it."""
    if template not in TEMPLATES:
        raise BuilderError("Pick one of the starting points.")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_NAME or re.search(r"[\x00-\x1f\"]", name):
        raise BuilderError(f"Give the app a name ({MAX_NAME} characters at most).")
    name = name.strip()
    node = tools.node_exe(tools_root)
    entry = tools.cli_entry(tools_root)
    if node is None or entry is None:
        raise BuilderError("Get the app tools first.")
    root = apps_root(data)
    root.mkdir(parents=True, exist_ok=True)
    slug = slug_for(name)
    with _LOCK:
        taken = set(made(data)) | {p.name for p in root.iterdir()}
        base, n = slug, 2
        while slug in taken:
            slug = f"{base[:44]}-{n}"
            n += 1
        argv = [str(node), str(entry), "init", slug, "--template", template, "--project-name", name, "--skip-install", "--yes"]
        runner = run or (lambda a, cwd, env, seconds: rayfin_cli.run_process(a, cwd, env, seconds, f"init:{slug}"))
        target = root / slug
        try:
            code, out, err = runner(argv, root, rayfin_cli.environment(environ), INIT_SECONDS)
            if code != 0:
                raise BuilderError("The Rayfin CLI couldn't make the app. Try again. It said: " + rayfin_cli._error_text(out, err)[:600])
            if target.is_symlink() or not target.is_dir() or target.resolve().parent != root.resolve():
                raise BuilderError("The Rayfin CLI didn't make the app where KratosForge keeps it. Try again.")
            pin_lockfile(target, template)
            apps = made(data)
            apps[slug] = {"name": name, "template": template}
            write_bytes(_made_file(data), json.dumps({"apps": apps}, indent=1).encode("utf-8"))
        except BaseException:
            if target.is_dir() and not target.is_symlink() and slug not in made(data):
                shutil.rmtree(target, ignore_errors=True)
            raise
    return {"slug": slug, "name": name, "template": template, "folder": str(target)}


def trusted_by_making(data: Path, path: str | os.PathLike[str]) -> bool:
    """Whether ``path`` is a folder KratosForge made (made.json), by its real path."""
    try:
        real = Path(path).resolve()
    except OSError:
        return False
    for slug in made(data):
        try:
            if folder(data, slug).resolve() == real:
                return True
        except BuilderError:
            continue
    return False


class MadeOrTrusted(rayfin_cli.TrustStore):
    """The person's trusted folders, and the apps KratosForge made (recorded in made.json when made)."""

    def __init__(self, path: Path, data: Path):
        super().__init__(path)
        self._data = Path(data)

    def trusted(self, folder: str | Path) -> bool:
        return super().trusted(folder) or trusted_by_making(self._data, folder)
