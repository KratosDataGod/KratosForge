"""App tools for Fabric Apps built in KratosForge (WR-777): Node.js and the Rayfin CLI, kept by KratosForge.

Chris approved (2026-12-04): build Fabric Apps entirely inside KratosForge, with Node.js built in, so nobody
installs Node.js, Git or the CLI themselves or opens a terminal. One click on "Get the app tools" puts them in
``<data>/app-tools`` (per Windows user; left out of backups, removed by uninstall).

Security QC's conditions (2026-12-04):

- **Pinned, checked before unpacking.** Node.js is one version, from nodejs.org, and its zip's SHA-256 is
  pinned here (from that release's SHASUMS256.txt). The download is size-capped and written to a temporary
  file; nothing is unpacked unless the hash matches.
- **Safe unpacking.** Every name in the zip must sit under the release's own top folder: no absolute name,
  drive, ``..``, backslash trick or link. It unpacks into a fresh temporary folder that is renamed into place,
  so a half-unpacked Node.js is never used.
- **Never updated by itself.** A new KratosForge build changes the pin; nothing here looks for a newer one.
- **The CLI from a pinned lockfile.** The Rayfin CLI is installed with the bundled npm from the package.json and
  package-lock.json kept next to this file: ``npm ci --ignore-scripts``, with the same refusals as a project
  install (rayfin_cli.install_refusal), so no package's script runs.
"""

from __future__ import annotations

import hashlib
import platform
import shutil
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from .. import jsonfile, trees
from . import rayfin_cli

NODE_VERSION = "v24.22.3"  # LTS, 2026-11-10; the Rayfin CLI 2.1.0 supports Node.js 20, 22 and 24
NODE_SHA256 = {
    "x64": "e612af99f626ab415ea225af6bce5c971feb448cb5cae250bb1c3fa50c5f7d9f",  # pragma: allowlist secret - a published checksum
    "arm64": "b3cc74a295b39d4f273271e96f58c06dd2b35757ca12abec64c7d0598b434f14",  # pragma: allowlist secret - a published checksum
}
NODE_URL = "https://nodejs.org/dist/{version}/node-{version}-win-{arch}.zip"
MAX_ZIP = 80 * 1024 * 1024  # the zips are about 35 MB
MAX_UNPACKED = 400 * 1024 * 1024
MAX_ENTRIES = 20_000
CHUNK = 1024 * 1024
DOWNLOAD_TIMEOUT = (15, 120)
CLI_VERSION = "2.1.0"
PINNED = Path(__file__).with_name("app_tools")  # package.json and package-lock.json for the CLI


class ToolsError(RuntimeError):
    """The app tools couldn't be got or checked. Nothing half-made is left to be used."""


def arch(machine: str | None = None) -> str:
    """The Node.js build for this PC: arm64 on Arm, x64 otherwise."""
    m = (machine if machine is not None else platform.machine()).lower()
    return "arm64" if m in ("arm64", "aarch64") else "x64"


def node_folder(root: Path, cpu: str | None = None) -> Path:
    return Path(root) / f"node-{NODE_VERSION}-win-{cpu or arch()}"


def node_exe(root: Path, cpu: str | None = None) -> Path | None:
    """The bundled node.exe, or None until the app tools are got."""
    exe = node_folder(root, cpu) / "node.exe"
    return exe if exe.is_file() else None


def cli_folder(root: Path) -> Path:
    return Path(root) / "rayfin"


def cli_entry(root: Path) -> Path | None:
    """The app tools' Rayfin CLI program, resolved inside their node_modules (rayfin_cli.RayfinCli.entry), or None."""
    folder = cli_folder(root)
    if not (folder / rayfin_cli.CLI_PACKAGE / "package.json").is_file():
        return None
    return rayfin_cli.RayfinCli(folder, rayfin_cli.TrustStore(folder / ".no-trust.json")).entry()


def status(root: Path) -> dict[str, Any]:
    root = Path(root)
    cli = cli_folder(root) / rayfin_cli.CLI_PACKAGE / "package.json"
    return {"node": NODE_VERSION if node_exe(root) else None, "rayfin": CLI_VERSION if cli.is_file() else None,
            "ready": bool(node_exe(root)) and cli.is_file()}


# ---------------------------------------------------------------- Node.js


def download_node(root: Path, session: Any, cpu: str | None = None, progress: Callable[[int], None] | None = None) -> Path:
    """Node.js, downloaded, checked and unpacked under ``root``; its node.exe. Already there: returned as is."""
    root = Path(root)
    cpu = cpu or arch()
    have = node_exe(root, cpu)
    if have:
        return have
    root.mkdir(parents=True, exist_ok=True)
    url = NODE_URL.format(version=NODE_VERSION, arch=cpu)
    part = root / f".node-{uuid.uuid4().hex}.zip.part"
    digest = hashlib.sha256()
    try:
        try:
            resp = session.get(url, stream=True, timeout=DOWNLOAD_TIMEOUT, allow_redirects=False)
        except Exception as exc:  # noqa: BLE001 - names the host, nothing secret
            raise ToolsError(f"Couldn't reach nodejs.org ({type(exc).__name__}). Check the connection or proxy, then try again.") from None
        try:
            if resp.status_code != 200:
                raise ToolsError(f"nodejs.org answered {resp.status_code} for Node.js {NODE_VERSION}. Try again later.")
            size = 0
            with part.open("wb") as fh:
                for chunk in resp.iter_content(CHUNK):
                    size += len(chunk)
                    if size > MAX_ZIP:
                        raise ToolsError("The Node.js download was larger than expected, so it was stopped. Try again.")
                    digest.update(chunk)
                    fh.write(chunk)
                    if progress:
                        progress(size)
        finally:
            resp.close()
        if digest.hexdigest() != NODE_SHA256[cpu]:
            raise ToolsError("The Node.js download didn't match its published checksum, so it wasn't used. Try again.")
        unpack(part, root, f"node-{NODE_VERSION}-win-{cpu}")
    finally:
        part.unlink(missing_ok=True)
    exe = node_exe(root, cpu)
    if exe is None:
        raise ToolsError("The Node.js download didn't hold node.exe. Try again.")
    return exe


def _entry_problem(info: zipfile.ZipInfo, top: str) -> str:
    name = info.filename
    if "\\" in name or ":" in name or "\x00" in name:
        return f"{name!r} isn't a plain name"
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != top:
        return f"{name!r} is outside {top}/"
    if stat.S_ISLNK(info.external_attr >> 16):
        return f"{name!r} is a link"
    return ""


def unpack(archive: Path, root: Path, top: str) -> Path:
    """Unpack ``archive``'s ``top/`` folder to ``root/top`` through a temporary folder renamed into place.
    Refused, with nothing left behind, when any entry is outside ``top/``, absolute, a link, or too large."""
    root = Path(root)
    staging = root / f".unpack-{uuid.uuid4().hex}"
    try:
        with zipfile.ZipFile(archive) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNPACKED:
                raise ToolsError("The Node.js download unpacks larger than expected, so it wasn't used. Try again.")
            for info in infos:
                why = _entry_problem(info, top)
                if why:
                    raise ToolsError(f"The Node.js download has an entry App Studio won't unpack ({why}). Try again.")
            staging.mkdir(parents=True)
            base = staging.resolve()
            for info in infos:
                dest = (staging / info.filename).resolve()
                if not dest.is_relative_to(base):
                    raise ToolsError("The Node.js download has an entry outside its folder. Try again.")
                if info.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, dest.open("wb") as out:
                    shutil.copyfileobj(src, out, CHUNK)
        target = root / top
        if target.exists():
            trees.remove(target)  # a folder left by a cut-off earlier try: node.exe was missing from it
        jsonfile.replace(staging / top, target)
        return target
    except zipfile.BadZipFile:
        raise ToolsError("The Node.js download isn't a zip file. Try again.") from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)


# ---------------------------------------------------------------- the Rayfin CLI


def install_cli(root: Path, node: str, run: rayfin_cli.Runner | None = None, environ: dict[str, str] | None = None) -> dict[str, Any]:
    """The Rayfin CLI under ``root/rayfin`` from the pinned package.json and lockfile, with the bundled npm:
    ``npm ci --ignore-scripts``. Git is never looked up: the lockfile has no git source (checked), and npm is
    pointed at a git that isn't there."""
    folder = cli_folder(root)
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(PINNED / name, folder / name)
    (folder / ".npmrc").unlink(missing_ok=True)
    why = rayfin_cli.install_refusal(folder)
    if why:
        raise ToolsError(why)
    argv = [node, str(rayfin_cli.npm_cli(node)), "ci", "--ignore-scripts", "--no-audit", "--no-fund",
            f"--git={Path(root) / 'no-git' / 'git.exe'}"]
    runner = run or (lambda a, cwd, env, seconds: rayfin_cli.run_process(a, cwd, env, seconds, "app-tools"))
    code, out, err = runner(argv, folder, rayfin_cli.environment(environ), rayfin_cli.INSTALL_SECONDS)
    tail = rayfin_cli._tail(out, err)
    if code != 0:
        raise ToolsError("Couldn't install the Rayfin CLI. Try again. npm said: " + tail[-1500:])
    if not (folder / rayfin_cli.CLI_PACKAGE / "package.json").is_file():
        raise ToolsError("npm finished but the Rayfin CLI isn't there.")
    return {"ok": True}
