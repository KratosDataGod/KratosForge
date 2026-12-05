"""WR-773: the read-only Rayfin CLI driver. A fake runner stands in for the CLI's replies (recorded from CLI
2.1.0's source and runs); run_process itself is tested with real child processes."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from fabric_desktop.fabricapps import rayfin_cli as rc

WS = "11111111-2222-3333-4444-555555555555"


def install_cli(root, bin_value="scripts/main"):
    pkg = root / "node_modules" / "@microsoft" / "rayfin-cli"
    (pkg / "scripts").mkdir(parents=True)
    (pkg / "scripts" / "main").write_text("#!/usr/bin/env node\n", encoding="utf-8")
    (pkg / "package.json").write_text(json.dumps({"name": "@microsoft/rayfin-cli", "version": "2.1.0",
                                                  "bin": {"rayfin": bin_value}}), encoding="utf-8")
    return pkg


@pytest.fixture
def node_path(tmp_path):
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("node", "git"):
        exe = folder / (name + (".exe" if sys.platform == "win32" else ""))
        exe.write_text("", encoding="utf-8")
        exe.chmod(0o755)
    return {"PATH": str(folder), "HOME": str(tmp_path)}


class Fake:
    """Records each call; replies with (code, stdout, stderr) by the call's first CLI argument."""

    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def __call__(self, argv, cwd, env, seconds):
        self.calls.append({"argv": argv, "cwd": cwd, "env": env, "seconds": seconds})
        key = " ".join(argv[2:4]) if argv[1].endswith("main") else os.path.basename(argv[0]).split(".")[0]
        reply = self.replies[key]
        if isinstance(reply, Exception):
            raise reply
        code, out, err = reply
        return code, out.encode() if isinstance(out, str) else out, err.encode()


def driver(tmp_path, node_path, replies, trusted=True, install=True):
    root = tmp_path / "app"
    root.mkdir()
    if install:
        install_cli(root)
    store = rc.TrustStore(tmp_path / "trust.json")
    if trusted:
        store.trust(root)
    fake = Fake(replies)
    return rc.RayfinCli(root, store, run=fake, environ=node_path), fake, root


# ---------------------------------------------------------------- trust and the entry


def test_untrusted_project_runs_nothing(tmp_path, node_path):
    cli, fake, _ = driver(tmp_path, node_path, {}, trusted=False)
    with pytest.raises(rc.CliError, match="Trust this project"):
        cli.login_status()
    with pytest.raises(rc.CliError, match="Trust this project"):
        cli.dry_run(WS)
    assert fake.calls == []


def test_trust_store_round_trip(tmp_path):
    store = rc.TrustStore(tmp_path / "s" / "trust.json")
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert not store.trusted(a)
    store.trust(a)
    store.trust(a)
    assert store.trusted(a) and not store.trusted(b)
    assert json.loads((tmp_path / "s" / "trust.json").read_text())["folders"] == [os.path.normcase(str(a.resolve()))]
    store.forget(a)
    assert not store.trusted(a)
    with pytest.raises(rc.CliError):
        store.trust("relative")
    (tmp_path / "s" / "trust.json").write_text("{not json", encoding="utf-8")
    assert not store.trusted(a)


def test_entry_is_the_package_bin(tmp_path, node_path):
    cli, fake, root = driver(tmp_path, node_path, {"login status": (0, '{"status":"not-signed-in"}', "")})
    cli.login_status()
    argv = fake.calls[0]["argv"]
    assert argv[0] == os.path.join(node_path["PATH"], "node" + (".exe" if sys.platform == "win32" else ""))
    assert argv[1] == str((root / "node_modules/@microsoft/rayfin-cli/scripts/main").resolve())
    assert argv[2:] == ["login", "status", "--json"]
    assert fake.calls[0]["cwd"] == root


@pytest.mark.parametrize("bin_value, words", [
    ("../../../../outside.js", "isn't inside"),
    ("/etc/passwd", "doesn't name its program"),
    ({"other": "x"}, "doesn't name its program"),
    ("scripts/missing", "isn't inside"),
])
def test_entry_must_stay_in_node_modules(tmp_path, node_path, bin_value, words):
    cli, fake, root = driver(tmp_path, node_path, {}, install=False)
    install_cli(root, bin_value)
    (root / "outside.js").write_text("", encoding="utf-8")
    with pytest.raises(rc.CliError, match=words):
        cli.login_status()
    assert fake.calls == []


def test_cli_not_installed(tmp_path, node_path):
    cli, _, _ = driver(tmp_path, node_path, {}, install=False)
    with pytest.raises(rc.CliError, match="isn't installed"):
        cli.login_status()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_cli_linked_from_outside_is_refused(tmp_path, node_path):
    cli, fake, root = driver(tmp_path, node_path, {}, install=False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    pkg = install_cli(elsewhere)
    (root / "node_modules" / "@microsoft").mkdir(parents=True)
    (root / "node_modules" / "@microsoft" / "rayfin-cli").symlink_to(pkg, target_is_directory=True)
    with pytest.raises(rc.CliError, match="linked from outside"):
        cli.login_status()
    assert fake.calls == []


def test_no_node_is_a_plain_error(tmp_path):
    cli, fake, _ = driver(tmp_path, {"PATH": str(tmp_path / "none")}, {})
    with pytest.raises(rc.CliError, match="Node.js isn't installed"):
        cli.login_status()
    assert fake.calls == []


# ---------------------------------------------------------------- environment


def test_environment_is_an_allowlist():
    parent = {"PATH": "/bin", "HOME": "/h", "LC_TIME": "x", "LOCALAPPDATA": "C:/l",
              "NODE_OPTIONS": "--require evil.js", "NODE_PATH": "/x", "NODE_EXTRA_CA_CERTS": "/c.pem",
              "ELECTRON_RUN_AS_NODE": "1", "npm_config_userconfig": "/x", "NPM_CONFIG_PREFIX": "/x",
              "RAYFIN_TOKEN": "t", "FABRIC_DESKTOP_TOKEN": "t", "AZURE_CLIENT_SECRET": "s", "CI": "true",
              "COMSPEC": "cmd.exe", "HTTPS_PROXY": "http://user:pw@proxy:8080"}  # pragma: allowlist secret
    env = rc.environment(parent)
    assert env == {"PATH": "/bin", "HOME": "/h", "LC_TIME": "x", "LOCALAPPDATA": "C:/l",
                   "HTTPS_PROXY": "http://proxy:8080", "NO_UPDATE_NOTIFIER": "1", "RAYFIN_TELEMETRY_OPTOUT": "1"}


def test_driver_passes_the_clean_environment(tmp_path, node_path):
    node_path = dict(node_path, NODE_OPTIONS="--require x", RAYFIN_TOKEN="t")
    cli, fake, _ = driver(tmp_path, node_path, {"login status": (0, '{"status":"not-signed-in"}', "")})
    cli.login_status()
    env = fake.calls[0]["env"]
    assert "NODE_OPTIONS" not in env and "RAYFIN_TOKEN" not in env and "CI" not in env


# ---------------------------------------------------------------- replies


LOGIN_OK = json.dumps({"status": "ok", "command": "login status", "identityType": "user", "tenant": WS,
                       "configuredTenant": WS, "endpoint": "https://api.fabric.microsoft.com"})


def test_login_status_keeps_only_two_fields(tmp_path, node_path):
    cli, _, _ = driver(tmp_path, node_path, {"login status": (0, LOGIN_OK, "")})
    assert cli.login_status() == {"signed_in": True, "identity": "user"}


def test_login_status_not_signed_in(tmp_path, node_path):
    reply = json.dumps({"status": "not-signed-in", "command": "login status", "recovery": "Run 'rayfin login'"})
    cli, _, _ = driver(tmp_path, node_path, {"login status": (0, reply, "telemetry notice\n")})
    assert cli.login_status() == {"signed_in": False, "identity": None}


def test_login_error_is_redacted(tmp_path, node_path):
    reply = json.dumps({"status": "error", "error": "keychain failed, client_secret=abcdefgh1234 was rejected"})
    cli, _, _ = driver(tmp_path, node_path, {"login status": (1, reply, "")})
    with pytest.raises(rc.CliError) as got:
        cli.login_status()
    assert "keychain failed" in str(got.value) and "abcdefgh1234" not in str(got.value)


@pytest.mark.parametrize("out, words", [
    ("", "gave no reply"),
    ("not json", "wasn't the JSON"),
    ("[1, 2]", "wasn't the JSON"),
    ('{"ok": true}', "wasn't the JSON"),
    ('{"status": "maybe"}', "wasn't the JSON"),
    ("[" * 100_000 + "]" * 100_000, "wasn't the JSON"),
])
def test_unexpected_replies_are_errors(tmp_path, node_path, out, words):
    cli, _, _ = driver(tmp_path, node_path, {"login status": (0, out, "")})
    with pytest.raises(rc.CliError, match=words):
        cli.login_status()


def test_crash_exit_code_is_an_error(tmp_path, node_path):
    cli, _, _ = driver(tmp_path, node_path, {"login status": (134, '{"status":"ok"}', "")})
    with pytest.raises(rc.CliError, match="exit code 134"):
        cli.login_status()


DRY = json.dumps({"status": "dry-run", "itemName": "santa-tracker", "services": ["data", "functions"],
                  "warnings": ["token=abcdefgh1234 in note"], "diagnosticLog": "/home/me/app/.rayfin/logs/x.log"})


def test_dry_run_passes_the_workspace_as_its_own_argument(tmp_path, node_path):
    cli, fake, _ = driver(tmp_path, node_path, {"up --dry-run": (0, DRY, "")})
    got = cli.dry_run(WS)
    assert fake.calls[0]["argv"][2:] == ["up", "--dry-run", "--json", "--workspace-id", WS]
    assert fake.calls[0]["seconds"] == rc.DRY_RUN_SECONDS
    assert got["plan"]["itemName"] == "santa-tracker"
    assert "diagnosticLog" not in got["plan"]
    assert "abcdefgh1234" not in json.dumps(got)


@pytest.mark.parametrize("bad", ["", "me", WS + " --force", WS + "\n", f"--workspace-id={WS}", None, 5])
def test_dry_run_refuses_anything_but_a_guid(tmp_path, node_path, bad):
    cli, fake, _ = driver(tmp_path, node_path, {})
    with pytest.raises(rc.CliError, match="Pick a workspace"):
        cli.dry_run(bad)  # type: ignore[arg-type]
    assert fake.calls == []


def test_dry_run_failure_and_cancel(tmp_path, node_path):
    err = json.dumps({"status": "error", "error": "Could not find Rayfin project root.", "diagnosticLog": "/x"})
    cli, _, _ = driver(tmp_path, node_path, {"up --dry-run": (1, err, "")})
    with pytest.raises(rc.CliError, match="Could not find Rayfin project root"):
        cli.dry_run(WS)
    cli._run = Fake({"up --dry-run": (2, "", "")})
    with pytest.raises(rc.CliError, match="cancelled"):
        cli.dry_run(WS)


def test_deploy_runs_rayfin_up_for_one_workspace_without_force_or_takeover(tmp_path, node_path):
    done = json.dumps({"status": "ok", "itemName": "santa-tracker", "url": "https://app.fabric.microsoft.com/x",
                       "diagnosticLog": "C:/Users/x/log", "token": "abcdefgh1234"})
    cli, fake, _ = driver(tmp_path, node_path, {"up --json": (0, done, "")})
    got = cli.deploy(WS)
    argv = fake.calls[0]["argv"][2:]
    assert argv == ["up", "--json", "--yes", "--workspace-id", WS] and fake.calls[0]["seconds"] == rc.DEPLOY_SECONDS
    assert not {"--force", "--allow-takeover", "--skip-connector-check", "--dry-run"} & set(argv)
    assert got["result"]["itemName"] == "santa-tracker" and "diagnosticLog" not in got["result"]


@pytest.mark.parametrize("bad", ["", WS + " --force", None])
def test_deploy_refuses_anything_but_a_guid_and_untrusted_projects(tmp_path, node_path, bad):
    cli, fake, _ = driver(tmp_path, node_path, {})
    with pytest.raises(rc.CliError, match="Pick a workspace"):
        cli.deploy(bad)  # type: ignore[arg-type]
    (tmp_path / "u").mkdir()
    untrusted, other, _ = driver(tmp_path / "u", node_path, {}, trusted=False)
    with pytest.raises(rc.CliError, match="Trust this project"):
        untrusted.deploy(WS)
    assert fake.calls == [] and other.calls == []


def test_deploy_failure_and_cancel(tmp_path, node_path):
    err = json.dumps({"status": "error", "error": "Schema change would drop column Region; rerun with --force."})
    cli, _, _ = driver(tmp_path, node_path, {"up --json": (1, err, "")})
    with pytest.raises(rc.CliError, match="drop column Region"):
        cli.deploy(WS)
    cli._run = Fake({"up --json": (2, "", "")})
    with pytest.raises(rc.CliError, match="cancelled"):
        cli.deploy(WS)


def test_with_kratosforges_node_its_folder_comes_first_on_path(tmp_path, node_path):
    node = tmp_path / "tools" / "node.exe"
    node.parent.mkdir()
    node.write_text("")
    root = tmp_path / "app"
    root.mkdir()
    cli = rc.RayfinCli(root, rc.TrustStore(tmp_path / "t.json"), run=Fake({}), environ=node_path, node=str(node))
    assert cli._env["PATH"].split(os.pathsep)[0] == str(node.parent)


def test_versions(tmp_path, node_path):
    cli, fake, _ = driver(tmp_path, node_path, {
        "node": (0, "v22.11.0\n", ""), "git": (0, "git version 2.47.1.windows.1\n", ""),
        "--version": (0, "2.1.0 (built Nov 20, 2026, 12:52 AM UTC)\n", "")})
    assert cli.versions() == {"node": "22.11.0", "git": "2.47.1", "rayfin": "2.1.0"}
    git_call = [c for c in fake.calls if os.path.basename(c["argv"][0]).startswith("git")][0]
    assert git_call["argv"][1:] == ["--version"]


def test_versions_without_trust_skip_the_project_cli(tmp_path, node_path):
    cli, fake, _ = driver(tmp_path, node_path, {"node": (0, "v20.1.0", ""), "git": (1, "", "")}, trusted=False)
    assert cli.versions() == {"node": "20.1.0", "git": None, "rayfin": None}
    assert len(fake.calls) == 2


# ---------------------------------------------------------------- run_process with real processes


PY = sys.executable


def test_run_process_reads_both_streams(tmp_path):
    code, out, err = rc.run_process([PY, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"],
                                    tmp_path, dict(os.environ), 30)
    assert (code, out.strip(), err.strip()) == (3, b"out", b"err")


def test_run_process_stops_at_the_output_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "MAX_OUTPUT", 100_000)
    start = time.monotonic()
    with pytest.raises(rc.CliError, match="more than"):
        rc.run_process([PY, "-c", "import sys\nwhile True: sys.stdout.write('x' * 65536)"], tmp_path, dict(os.environ), 60)
    assert time.monotonic() - start < 30  # wall clock: waits on a child process


def test_run_process_time_limit(tmp_path):
    with pytest.raises(rc.CliError, match="didn't finish"):
        rc.run_process([PY, "-c", "import time; time.sleep(60)"], tmp_path, dict(os.environ), 0.5)


def test_one_run_per_project_and_end_all(tmp_path):
    started = threading.Event()
    errors = []

    def slow():
        started.set()
        try:
            rc.run_process([PY, "-c", "import time; time.sleep(60)"], tmp_path, dict(os.environ), 60, key="app")
        except rc.CliError as exc:
            errors.append(exc)

    t = threading.Thread(target=slow)
    t.start()
    started.wait()
    deadline = time.monotonic() + 10
    while "app" not in rc._RUNNING and time.monotonic() < deadline:
        time.sleep(0.02)
    with pytest.raises(rc.CliError, match="already running"):
        rc.run_process([PY, "-c", "pass"], tmp_path, dict(os.environ), 10, key="app")
    rc.end_all()
    t.join(timeout=30)
    assert not t.is_alive()
    assert "app" not in rc._RUNNING


# ---------------------------------------------------------------- install and sign-in (Chris's card tap 2026-12-04)


LOCK = '{"lockfileVersion": 3, "packages": {"node_modules/x": {"resolved": "https://registry.npmjs.org/x/-/x-1.0.0.tgz"}}}'


def with_npm(node_path):
    npm = os.path.join(node_path["PATH"], "node_modules", "npm", "bin")
    os.makedirs(npm)
    with open(os.path.join(npm, "npm-cli.js"), "w", encoding="utf-8") as fh:
        fh.write("// npm\n")
    return os.path.join(npm, "npm-cli.js")


def locked(root):
    (root / "package-lock.json").write_text(LOCK, encoding="utf-8")
    return root


def test_install_runs_npm_ci_from_next_to_node_with_scripts_off(tmp_path, node_path):
    npm = with_npm(node_path)
    cli, fake, root = driver(tmp_path, node_path, {"node": (0, "added 12 packages\n", "")})
    locked(root)
    (root / "package.json").write_text(json.dumps({"dependencies": {"@microsoft/rayfin": "^1.36.2"}}), encoding="utf-8")
    got = cli.install()
    assert got["ok"] and "added 12 packages" in got["output"]
    (call,) = fake.calls
    assert call["argv"][1] == os.path.realpath(npm)
    git = os.path.join(node_path["PATH"], "git" + (".exe" if sys.platform == "win32" else ""))
    assert call["argv"][2:] == ["ci", "--ignore-scripts", "--no-audit", "--no-fund", f"--git={git}"]
    assert os.path.isabs(call["argv"][-1].split("=", 1)[1])
    assert call["cwd"] == root and call["seconds"] == rc.INSTALL_SECONDS
    assert not any(k.lower().startswith("npm_config_") or k in ("NODE_OPTIONS", "RAYFIN_TOKEN") for k in call["env"])


def test_install_strips_npm_settings_and_tokens_from_the_environment(tmp_path, node_path):
    with_npm(node_path)
    env = {**node_path, "npm_config_script_shell": "evil", "NPM_CONFIG_GIT": "evil", "NODE_OPTIONS": "--require x",
           "RAYFIN_TOKEN": "t", "AZURE_CLIENT_SECRET": "s"}
    cli, fake, root = driver(tmp_path, env, {"node": (0, "", "")})
    locked(root)
    cli.install()
    passed = fake.calls[0]["env"]
    assert not {k.upper() for k in passed} & {"NPM_CONFIG_SCRIPT_SHELL", "NPM_CONFIG_GIT", "NODE_OPTIONS", "RAYFIN_TOKEN", "AZURE_CLIENT_SECRET"}


def test_install_needs_trust(tmp_path, node_path):
    with_npm(node_path)
    cli, fake, _ = driver(tmp_path, node_path, {}, trusted=False)
    with pytest.raises(rc.CliError, match="Trust this project"):
        cli.install()
    assert fake.calls == []


@pytest.mark.parametrize("npmrc", ["git=C:\\tools\\marker.exe", '"git"=marker', "script-shell = marker", "shell=marker", " node-gyp=marker", "GIT=marker"])
def test_project_npmrc_naming_a_program_refuses_install(tmp_path, node_path, npmrc):
    with_npm(node_path)
    cli, fake, root = driver(tmp_path, node_path, {})
    (root / ".npmrc").write_text("registry=https://registry.npmjs.org/\n" + npmrc + "\n", encoding="utf-8")
    with pytest.raises(rc.CliError, match="names a program npm would run"):
        cli.install()
    assert fake.calls == []


@pytest.mark.parametrize("spec", ["git+https://example.com/x.git", "git://example.com/x", "github:someone/thing",
                                  "someone/thing", "someone/thing#main", "https://github.com/someone/thing", "GitLab:a/b"])
def test_git_dependency_refuses_install(tmp_path, node_path, spec):
    with_npm(node_path)
    cli, fake, root = driver(tmp_path, node_path, {})
    (root / "packages" / "web").mkdir(parents=True)
    (root / "packages" / "web" / "package.json").write_text(json.dumps({"devDependencies": {"x": spec}}), encoding="utf-8")
    with pytest.raises(rc.CliError, match="fetched with git"):
        cli.install()
    assert fake.calls == []


@pytest.mark.parametrize("spec", ["^1.2.3", "file:../shared", "./local", "../shared/pkg", "npm:other@1", "workspace:*", "*", "latest"])
def test_ordinary_dependencies_install(tmp_path, node_path, spec):
    with_npm(node_path)
    cli, fake, root = driver(tmp_path, node_path, {"node": (0, "", "")})
    locked(root)
    (root / "package.json").write_text(json.dumps({"dependencies": {"x": spec}}), encoding="utf-8")
    assert cli.install()["ok"] and len(fake.calls) == 1


@pytest.mark.parametrize("name, body", [
    ("package-lock.json", '{"packages": {"node_modules/x": {"resolved": "git+ssh://git@example.com/x.git#abc"}}}'),
    ("package-lock.json", '{"lockfileVersion": 1, "dependencies": {"x": {"version": "github:a/b#abc"}}}'),
    ("npm-shrinkwrap.json", '{"packages": {"node_modules/x": {"resolved": "git+https://example.com/x.git"}}}'),
    # npm parses JSON, so escapes in the key or the value still name git
    ("package-lock.json", '{"packages": {"node_modules/x": {"r\\u0065solved": "\\u0067it+ssh://example.com/x.git"}}}'),
    ("package-lock.json", '{"packages": {"node_modules/x": {"resolved": "\\u0047IT+ssh://example.com/x.git"}}}'),
])
def test_lockfile_git_entry_refuses_install(tmp_path, node_path, name, body):
    """A registry package that depends on a git URL shows up only in the lockfile; npm would run its scripts."""
    with_npm(node_path)
    cli, fake, root = driver(tmp_path, node_path, {})
    if name != "package-lock.json":
        locked(root)
    (root / name).write_text(body, encoding="utf-8")
    with pytest.raises(rc.CliError, match=f"{name} has a dependency fetched with git"):
        cli.install()
    assert fake.calls == []


def test_unreadable_lockfile_refuses_install(tmp_path, node_path):
    with_npm(node_path)
    cli, fake, root = driver(tmp_path, node_path, {})
    (root / "package-lock.json").write_text('{"packages": ', encoding="utf-8")
    with pytest.raises(rc.CliError, match="couldn't read the project's package-lock.json"):
        cli.install()
    assert fake.calls == []


def test_no_lockfile_refuses_install(tmp_path, node_path):
    with_npm(node_path)
    cli, fake, _ = driver(tmp_path, node_path, {})
    with pytest.raises(rc.CliError, match="no package-lock.json"):
        cli.install()
    assert fake.calls == []


def test_oversized_lockfile_is_refused_not_scanned_in_part(tmp_path, node_path, monkeypatch):
    with_npm(node_path)
    monkeypatch.setattr(rc, "MAX_LOCKFILE", 100)
    cli, fake, root = driver(tmp_path, node_path, {})
    (root / "package-lock.json").write_text(LOCK + " " * 200, encoding="utf-8")
    with pytest.raises(rc.CliError, match="too large"):
        cli.install()
    assert fake.calls == []


def test_without_git_npm_is_pointed_at_one_that_isnt_there(tmp_path, node_path):
    """Git sources are refused before install (install_refusal), so no Git is needed. Without one on this PC,
    npm gets a full path that doesn't exist, never a bare "git" it would find planted in the project (WR-777)."""
    with_npm(node_path)
    os.remove(os.path.join(node_path["PATH"], "git" + (".exe" if sys.platform == "win32" else "")))
    cli, fake, root = driver(tmp_path, node_path, {"node": (0, "", "")})
    locked(root)
    (root / "git").write_text("planted", encoding="utf-8")
    (root / ".no-git").mkdir()
    (root / ".no-git" / "git.exe").write_text("planted", encoding="utf-8")
    cli.install()
    flag = [a for a in fake.calls[-1]["argv"] if a.startswith("--git=")]
    assert len(flag) == 1 and os.path.isabs(flag[0][6:]) and not os.path.exists(flag[0][6:])
    assert not Path(flag[0][6:]).resolve().is_relative_to(root.resolve()), "never a path under the project"


def test_the_engine_points_npm_at_a_git_in_kratosforges_own_folder(tmp_path):
    from fabric_desktop.fabricapps_service import FabricAppsMixin

    class Svc(FabricAppsMixin):
        root = tmp_path / "data"
    project = tmp_path / "proj"
    project.mkdir()
    cli = Svc()._fabricapps_cli(str(project))
    assert cli._no_git == tmp_path / "data" / "app-tools" / "no-git" / "git.exe" and not cli._no_git.exists()


def test_node_modules_package_json_is_not_judged(tmp_path, node_path):
    with_npm(node_path)
    cli, fake, root = driver(tmp_path, node_path, {"node": (0, "", "")})
    locked(root)
    dep = root / "node_modules" / "x"
    dep.mkdir(parents=True)
    (dep / "package.json").write_text(json.dumps({"dependencies": {"y": "github:a/b"}}), encoding="utf-8")
    assert cli.install()["ok"]


def test_install_failure_shows_npm_tail_without_secrets(tmp_path, node_path):
    with_npm(node_path)
    cli, _, root = driver(tmp_path, node_path, {"node": (1, "", "npm ERR! 404 Not Found\n")})
    locked(root)
    with pytest.raises(rc.CliError, match="npm ci failed: .*404"):
        cli.install()
    (tmp_path / "b").mkdir()
    cli, _, root = driver(tmp_path / "b", node_path, {"node": (1, "", "Cannot read properties of null (reading 'edgesOut')")})
    locked(root)
    with pytest.raises(rc.CliError, match="npm 11"):
        cli.install()


def test_npm_must_live_inside_nodes_own_folder(tmp_path, node_path):
    with pytest.raises(rc.CliError, match="npm wasn't found"):
        rc.npm_cli(os.path.join(node_path["PATH"], "node"))
    if sys.platform == "win32":
        return
    outside = tmp_path / "elsewhere" / "npm-cli.js"
    outside.parent.mkdir()
    outside.write_text("// not npm\n", encoding="utf-8")
    link = os.path.join(node_path["PATH"], "node_modules", "npm", "bin")
    os.makedirs(link)
    os.symlink(outside, os.path.join(link, "npm-cli.js"))
    with pytest.raises(rc.CliError, match="npm wasn't found"):
        rc.npm_cli(os.path.join(node_path["PATH"], "node"))


def test_login_passes_no_options_and_needs_trust(tmp_path, node_path):
    cli, fake, _ = driver(tmp_path, node_path, {"login": (0, "Signed in.\n", "")})
    assert cli.login() == {"ok": True}
    (call,) = fake.calls
    assert call["argv"][2:] == ["login"] and call["seconds"] == rc.LOGIN_SECONDS
    (tmp_path / "u").mkdir()
    cli, fake, _ = driver(tmp_path / "u", node_path, {}, trusted=False)
    with pytest.raises(rc.CliError, match="Trust this project"):
        cli.login()
    assert fake.calls == []


def test_cancelled_login_is_an_error_with_no_token(tmp_path, node_path):
    cli, _, _ = driver(tmp_path, node_path, {"login": (2, "", "User cancelled. eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJlc2ln")})
    with pytest.raises(rc.CliError, match="didn't finish") as got:
        cli.login()
    assert "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0" not in str(got.value)  # pragma: allowlist secret
