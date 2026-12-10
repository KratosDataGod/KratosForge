"""PB-062: a bundle saved from Settings holds what `fabric-desktop support-bundle` saves, file for file.

Both are built from one PC: the same data folder, policy file, user settings, engine and agent logs
(non-ASCII text and planted secrets among them). Settings is reached as the app reaches it, through the
engine's RPC methods (support_bundle_preview, then support_bundle_save); the CLI through cli.main.
"""

import json
import re
import zipfile
from pathlib import Path

import pytest

from fabric_desktop import app_settings, cli, server
from fabric_desktop.service import Service

JWT = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJhbm4ifQ.c2lnbmF0dXJlLXBhcml0eQ"  # pragma: allowlist secret
PASSWORD = "Pässwörd-Hunter2!"  # pragma: allowlist secret
EMAIL = "zoë.müller@contoso.com"
SECRETS = [JWT, PASSWORD, EMAIL, "zoë.müller"]
NON_ASCII = "Zürich café, 東京のレイクハウス, naïve ✓"

# What legitimately differs between the two bundles, normalised before comparing. Nothing else may.
#   about.json "created_at": each bundle records the second it was made, and the two are made one
#       after the other. (Its width is fixed, so the previews' byte counts still match exactly.)
#   The zip's own file name and its entries' zip timestamps: the save time, not the contents.
# There is no "saved from" field: neither bundle says whether the CLI or Settings made it.
NORMALISED = {"about.json": ("created_at",)}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """One PC: LOCALAPPDATA, ProgramData and an agent home, with every log a bundle can carry."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("FABRIC_DESKTOP_HOME", str(tmp_path / "agent"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    data = tmp_path / "la" / "FabricDesktop"
    data.mkdir(parents=True)
    (tmp_path / "pd" / "FabricDesktop").mkdir(parents=True)
    leak = f"token={JWT} Password={PASSWORD} user {EMAIL}"
    (data / "sidecar.log").write_text(f"started in {NON_ASCII}\nsign-in: {leak}\nBearer {JWT}\n", encoding="utf-8")
    (data / "sidecar.prev.log").write_text(f"before the restart: {NON_ASCII}\n{leak}\n", encoding="utf-8")
    (data / "app-crash.log").write_text(f"2026-11-28T09:00:00Z KratosForge abc panicked at src/main.rs:1: {leak}\n",
                                        encoding="utf-8")
    logs = tmp_path / "agent" / "logs"
    logs.mkdir(parents=True)
    (logs / "agent.log").write_text(f"agent up {NON_ASCII}\n{leak}\n", encoding="utf-16")  # with its BOM
    (logs / "agent-crash.log").write_text(f"Fatal Python error: Segmentation fault\n{leak}\n", encoding="utf-8")
    for name in ("engine-crash.prev.log", "engine-crash.log"):  # the engine's native crash reports (WR-825)
        (data / name).write_text(f"2026-12-08T09:00:00Z engine started, pid 7\nWindows fatal exception: access violation\n"
                                 f"  File \"C:\\Users\\{NON_ASCII}\\x.py\", line 1 in run\n{leak}\n", encoding="utf-8")
    app_settings.policy_path().write_text(json.dumps({"support_url": f"https://help.contoso.com/?u={EMAIL}"}),
                                          encoding="utf-8")
    app_settings.user_path().write_text(json.dumps({"sql_temp_dir": "C:\\Temp\\Zoë"}), encoding="utf-8")
    return data


def _rpc(svc, method, **params):
    reply = server.handle(svc, json.dumps({"id": 1, "method": method, "params": params}))
    assert "error" not in reply, reply
    return reply["result"]


def _zip(path):
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def _normalised(name, data):
    text = data.decode("utf-8")
    if name in NORMALISED:
        about = json.loads(text)
        for field in NORMALISED[name]:
            assert field in about, f"{name} no longer has {field}: take it out of NORMALISED"
            about[field] = "<normalised>"
        return about
    return text


def _cli_preview(capsys):
    """`support-bundle --preview` as printed: one `name  N bytes` line per file, a blank line, CONTENTS.txt."""
    capsys.readouterr()
    cli.main(["support-bundle", "--preview"])
    head, contents = capsys.readouterr().out.split("\n\n", 1)
    files = []
    for line in head.splitlines():
        m = re.fullmatch(r"(\S+)  ([\d,]+) bytes", line)
        assert m, line
        files.append({"name": m[1], "bytes": int(m[2].replace(",", ""))})
    return {"files": files, "contents": contents}


def _bundles(tmp_path, capsys):
    svc = Service(root=tmp_path / "la" / "FabricDesktop")
    settings_preview = _rpc(svc, "support_bundle_preview")
    saved = _rpc(svc, "support_bundle_save", folder=str(tmp_path / "from-settings"))
    cli_preview = _cli_preview(capsys)
    cli.main(["support-bundle", "--out", str(tmp_path / "from-cli")])
    [cli_zip] = (tmp_path / "from-cli").glob("fabric-desktop-support-*.zip")
    return settings_preview, _zip(saved["path"]), cli_preview, _zip(cli_zip)


def test_settings_and_the_cli_save_the_same_bundle(tmp_path, pc, capsys):
    settings_preview, settings_zip, cli_preview, cli_zip = _bundles(tmp_path, capsys)

    # Every file a bundle can carry is here, so a file only one path adds can't hide behind a missing log.
    assert list(settings_zip) == ["about.json", "sidecar.log", "agent.log", "sidecar.prev.log", "app-crash.log",
                                  "agent-crash.log", "engine-crash.prev.log", "engine-crash.log", "CONTENTS.txt"]
    assert list(cli_zip) == list(settings_zip), "the two bundles hold different files"
    for name in settings_zip:
        assert _normalised(name, cli_zip[name]) == _normalised(name, settings_zip[name]), f"{name} differs"

    # Each preview lists exactly what its zip holds, in order, byte for byte.
    for preview, held in ((settings_preview, settings_zip), (cli_preview, cli_zip)):
        assert [(f["name"], f["bytes"]) for f in preview["files"]] == [(n, len(d)) for n, d in held.items()]
        assert preview["contents"] == held["CONTENTS.txt"].decode("utf-8")
    assert settings_preview["missing"] == []
    for name in list(settings_zip)[:-1]:  # CONTENTS.txt lists every file but itself
        assert f"\n{name}\n" in settings_preview["contents"], f"CONTENTS.txt doesn't list {name}"

    # Neither carries a secret; the non-ASCII text survives in both, unmangled.
    for held in (settings_zip, cli_zip):
        text = "\n".join(d.decode("utf-8") for d in held.values())
        for secret in SECRETS:
            assert secret not in text
        assert NON_ASCII in held["sidecar.log"].decode("utf-8")
        assert NON_ASCII in held["agent.log"].decode("utf-8")
        assert "\ufffd" not in text


def test_a_pc_without_the_optional_logs_gives_the_same_bundle_both_ways(tmp_path, pc, capsys):
    for name in ("sidecar.log", "sidecar.prev.log", "app-crash.log", "engine-crash.log", "engine-crash.prev.log"):
        (pc / name).unlink()
    for name in ("agent.log", "agent-crash.log"):
        (tmp_path / "agent" / "logs" / name).unlink()
    settings_preview, settings_zip, cli_preview, cli_zip = _bundles(tmp_path, capsys)
    assert list(settings_zip) == list(cli_zip) == ["about.json", "CONTENTS.txt"]
    assert settings_zip["CONTENTS.txt"] == cli_zip["CONTENTS.txt"]
    assert settings_preview["missing"] == ["sidecar.log"]
    assert "sidecar.log (not found on this PC)" in cli_preview["contents"]


def test_the_save_dialog_describes_every_file_a_bundle_can_hold(tmp_path, pc):
    """Settings shows a "What it is" for each file (BUNDLE_FILES in settings.js). The names come from a real
    bundle with every log present, so a file added to the bundle without a description fails here."""
    src = (Path(__file__).resolve().parents[2] / "app" / "ui" / "settings.js").read_text(encoding="utf-8")
    block = re.search(r"const BUNDLE_FILES = \{(.*?)\n\};", src, re.S)
    assert block, "settings.js has no BUNDLE_FILES"
    described = dict(re.findall(r'^\s*"([^"]+)": "([^"]+)",?$', block.group(1), re.M))
    names = [f["name"] for f in Service(root=pc).support_bundle_preview()["files"]]
    assert len(names) == 9, names  # every file a bundle can carry
    assert [n for n in names if not described.get(n, "").strip()] == [], "files the save dialog doesn't describe"
    assert set(described) == set(names), "BUNDLE_FILES describes a file no bundle holds"
