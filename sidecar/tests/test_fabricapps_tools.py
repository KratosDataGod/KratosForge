"""App Studio's app tools (WR-777): Node.js from nodejs.org, pinned and checked before it is unpacked, and the
Rayfin CLI from a pinned lockfile with scripts off. Nothing is unpacked from a download that doesn't match its
checksum, nothing outside the release's own folder is written, and nothing half-made is left to be used."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from fabric_desktop import audit, backup, server
from fabric_desktop.fabricapps import rayfin_cli, tools
from fabric_desktop.fabricapps_service import METHODS, FabricAppsMixin

TOP = f"node-{tools.NODE_VERSION}-win-x64"


def _zip(entries: dict[str, bytes], links: tuple[str, ...] = ()) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name)
            if name in links:
                info.external_attr = (0o120777 << 16)
            zf.writestr(info, data)
    return buf.getvalue()


GOOD = _zip({f"{TOP}/node.exe": b"MZ node", f"{TOP}/node_modules/npm/bin/npm-cli.js": b"// npm"})


class Resp:
    def __init__(self, body: bytes, status: int = 200):
        self.body, self.status_code, self.closed = body, status, False

    def iter_content(self, n):
        for i in range(0, len(self.body), 7):
            yield self.body[i:i + 7]

    def close(self):
        self.closed = True


class Session:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp


@pytest.fixture
def pinned(monkeypatch):
    def pin(body: bytes):
        monkeypatch.setitem(tools.NODE_SHA256, "x64", hashlib.sha256(body).hexdigest())
    return pin


def leftovers(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.name.startswith("."))


def test_node_is_got_from_nodejs_org_checked_then_unpacked(tmp_path, pinned):
    pinned(GOOD)
    s = Session(Resp(GOOD))
    exe = tools.download_node(tmp_path, s, "x64")
    assert exe == tmp_path / TOP / "node.exe" and exe.read_bytes() == b"MZ node"
    url, kw = s.calls[0]
    assert url == f"https://nodejs.org/dist/{tools.NODE_VERSION}/{TOP}.zip"
    assert kw["allow_redirects"] is False and kw["stream"] is True and s.resp.closed
    assert leftovers(tmp_path) == [] and tools.status(tmp_path)["node"] == tools.NODE_VERSION
    assert tools.download_node(tmp_path, Session(RuntimeError("not asked again")), "x64") == exe


def test_a_download_that_doesnt_match_its_checksum_is_never_unpacked(tmp_path, pinned):
    pinned(b"something else")
    with pytest.raises(tools.ToolsError, match="checksum"):
        tools.download_node(tmp_path, Session(Resp(GOOD)), "x64")
    assert list(tmp_path.iterdir()) == [] and tools.node_exe(tmp_path, "x64") is None


@pytest.mark.parametrize("resp,match", [(Resp(b"", 302), "302"), (Resp(b"", 404), "404"),
                                        (ConnectionError("x"), "nodejs.org"), (Resp(b"x" * 10), "larger")])
def test_a_failed_or_oversized_download_leaves_nothing(tmp_path, monkeypatch, resp, match):
    monkeypatch.setattr(tools, "MAX_ZIP", 5)
    with pytest.raises(tools.ToolsError, match=match):
        tools.download_node(tmp_path, Session(resp), "x64")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name", ["/etc/passwd", f"{TOP}/../evil.exe", "C:/evil.exe", f"{TOP}\\..\\evil.exe",
                                  "other/node.exe", "../x", f"{TOP}/a:b"])
def test_unpacking_refuses_names_outside_the_release_folder(tmp_path, pinned, name):
    body = _zip({f"{TOP}/node.exe": b"MZ", name: b"evil"})
    pinned(body)
    with pytest.raises(tools.ToolsError, match="won't unpack"):
        tools.download_node(tmp_path, Session(Resp(body)), "x64")
    assert list(tmp_path.iterdir()) == []
    assert not (tmp_path.parent / "evil.exe").exists()


def test_unpacking_refuses_links_and_zip_bombs(tmp_path, pinned, monkeypatch):
    body = _zip({f"{TOP}/node.exe": b"MZ", f"{TOP}/link": b"/etc"}, links=(f"{TOP}/link",))
    pinned(body)
    with pytest.raises(tools.ToolsError, match="is a link"):
        tools.download_node(tmp_path, Session(Resp(body)), "x64")
    monkeypatch.setattr(tools, "MAX_UNPACKED", 3)
    pinned(GOOD)
    with pytest.raises(tools.ToolsError, match="larger"):
        tools.download_node(tmp_path, Session(Resp(GOOD)), "x64")
    pinned(b"not a zip")
    with pytest.raises(tools.ToolsError, match="isn't a zip"):
        tools.download_node(tmp_path, Session(Resp(b"not a zip")), "x64")
    assert list(tmp_path.iterdir()) == []


def test_the_build_for_this_pc():
    assert tools.arch("AMD64") == "x64" and tools.arch("ARM64") == "arm64" and tools.arch("aarch64") == "arm64"
    assert set(tools.NODE_SHA256) == {"x64", "arm64"} and all(len(h) == 64 for h in tools.NODE_SHA256.values())
    assert tools.NODE_VERSION.startswith(("v20.", "v22.", "v24.")), "a Node.js the Rayfin CLI supports"


def test_the_cli_comes_from_the_pinned_lockfile_with_scripts_off(tmp_path):
    pkg = json.loads((tools.PINNED / "package.json").read_text())
    lock = json.loads((tools.PINNED / "package-lock.json").read_text())
    assert pkg["dependencies"] == {"@microsoft/rayfin-cli": tools.CLI_VERSION}
    assert lock["packages"]["node_modules/@microsoft/rayfin-cli"]["version"] == tools.CLI_VERSION
    assert not rayfin_cli._lock_has_git(lock)
    assert all(v.get("resolved", "https://registry.npmjs.org/").startswith("https://registry.npmjs.org/")
               for k, v in lock["packages"].items() if k)
    node = tmp_path / "node" / "node.exe"
    (tmp_path / "node" / "node_modules" / "npm" / "bin").mkdir(parents=True)
    (tmp_path / "node" / "node_modules" / "npm" / "bin" / "npm-cli.js").write_text("")
    node.write_text("")
    ran = []

    def run(argv, cwd, env, seconds):
        ran.append((argv, cwd, env))
        cli = cwd / rayfin_cli.CLI_PACKAGE
        cli.mkdir(parents=True)
        (cli / "package.json").write_text("{}")
        return 0, b"added 400 packages", b""
    root = tmp_path / "app-tools"
    (root / "rayfin").mkdir(parents=True)
    (root / "rayfin" / ".npmrc").write_text("script-shell=evil.exe\n")
    assert tools.install_cli(root, str(node), run=run, environ={"NODE_OPTIONS": "--require evil", "PATH": "/bin"})["ok"]
    argv, cwd, env = ran[0]
    assert argv[2:6] == ["ci", "--ignore-scripts", "--no-audit", "--no-fund"] and argv[6].startswith("--git=")
    assert not Path(argv[6].removeprefix("--git=")).exists(), "git is never found"
    assert cwd == root / "rayfin" and not (cwd / ".npmrc").exists() and "NODE_OPTIONS" not in env
    assert (cwd / "package-lock.json").read_bytes() == (tools.PINNED / "package-lock.json").read_bytes()
    assert tools.status(root)["rayfin"] == tools.CLI_VERSION


def test_the_cli_install_is_refused_when_its_files_would_let_npm_run_a_program(tmp_path, monkeypatch):
    monkeypatch.setattr(rayfin_cli, "install_refusal", lambda folder: "refused: a git source")
    ran = []
    with pytest.raises(tools.ToolsError, match="refused: a git source"):
        tools.install_cli(tmp_path / "t", str(tmp_path / "node.exe"), run=lambda *a: ran.append(a) or (0, b"", b""))
    assert ran == []


def test_a_failed_cli_install_says_so(tmp_path):
    (tmp_path / "n" / "node_modules" / "npm" / "bin").mkdir(parents=True)
    (tmp_path / "n" / "node_modules" / "npm" / "bin" / "npm-cli.js").write_text("")
    (tmp_path / "n" / "node.exe").write_text("")
    with pytest.raises(tools.ToolsError, match="Couldn't install"):
        tools.install_cli(tmp_path / "t", str(tmp_path / "n" / "node.exe"), run=lambda *a: (1, b"", b"E404"))
    with pytest.raises(tools.ToolsError, match="isn't there"):
        tools.install_cli(tmp_path / "t", str(tmp_path / "n" / "node.exe"), run=lambda *a: (0, b"", b""))


# ---------------------------------------------------------------- the engine methods


class _Svc(FabricAppsMixin):
    def __init__(self, root):
        self.root = root


def test_methods_are_served_and_kept_out_of_backups(tmp_path):
    assert METHODS <= server.METHODS
    assert not audit.audited("fabricapps_app_tools") and audit.audited("fabricapps_get_app_tools")
    assert "app-tools" in backup.SKIP_DIRS
    uninstall = (Path(__file__).resolve().parents[2] / "deploy" / "windows" / "uninstall-kratosforge.ps1").read_text(encoding="utf-8")
    assert '"app-tools"' in uninstall
    got = _Svc(tmp_path).fabricapps_app_tools()
    assert got == {"node": None, "rayfin": None, "ready": False, "node_version": tools.NODE_VERSION, "cli_version": tools.CLI_VERSION}


def test_the_bundled_node_runs_project_clis_before_one_on_path(tmp_path, pinned, monkeypatch):
    pinned(GOOD)
    monkeypatch.setattr(tools, "arch", lambda machine=None: "x64")
    svc = _Svc(tmp_path)
    tools.download_node(tmp_path / "app-tools", Session(Resp(GOOD)), "x64")
    project = tmp_path / "proj"
    project.mkdir()
    cli = svc._fabricapps_cli(str(project))
    assert cli._node() == str(tmp_path / "app-tools" / TOP / "node.exe")


def test_get_app_tools_is_reached_only_from_a_click_in_the_app():
    ui = Path(__file__).resolve().parents[2] / "app" / "ui"
    callers = sorted(p.name for p in ui.glob("*.js") if '"fabricapps_get_app_tools"' in p.read_text(encoding="utf-8"))
    assert callers == ["appstudio-fabric.js"]
