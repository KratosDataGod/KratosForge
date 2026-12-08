"""PB-062 slice 1: the support bundle's policy state, its preview, and that no planted secret reaches it."""

import json
import zipfile

import pytest

from fabric_desktop import app_settings, cli, support_bundle

JWT = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl"
TENANT = "72f988bf-86f1-41af-91ab-2d7cd011db47"
# One of each kind of secret or personal detail, as it could turn up in a log line or a setting.
PLANTED = {
    "jwt": JWT,
    "bearer": "Bearer abcdefghijklmnop0123",
    "sas": "https://acct.blob.core.windows.net/c/f?sv=2024&sig=SECRETSIGNATUREVALUE123",
    "password": "Server=tcp:x.database.windows.net;User ID=sa;Password=Hunter2Secret!",
    "account_key": "DefaultEndpointsProtocol=https;AccountName=acct;AccountKey=QUJDREVGR0hJSktMTU5PUA==",
    "client_secret": "client_secret=abc8Q~verysecretvalue0123456789abcdefgh",
    "email": "ann.lee@contoso.com",
    "user_path": "C:\\Users\\Ann Lee\\AppData\\Local\\x.py",
    "tenant": TENANT,
}
LEAKS = [JWT, "abcdefghijklmnop0123", "SECRETSIGNATUREVALUE123", "Hunter2Secret!", "QUJDREVGR0hJSktMTU5PUA==",
         "verysecretvalue", "ann.lee", "Ann Lee", TENANT]


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A PC with its own settings, policy and engine log folders."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    data = tmp_path / "la" / "FabricDesktop"
    data.mkdir(parents=True)
    (tmp_path / "pd" / "FabricDesktop").mkdir(parents=True)
    return data


def _bundle(tmp_path, *extra):
    cli.main(["support-bundle", "--out", str(tmp_path / "out"), *extra])
    [path] = list((tmp_path / "out").glob("fabric-desktop-support-*.zip"))
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name).decode() for name in z.namelist()}


def test_no_planted_secret_reaches_the_zip(tmp_path, pc):
    lines = "\n".join(f"{kind}: {value}" for kind, value in PLANTED.items())
    (pc / "sidecar.log").write_text(f"start\n{lines}\nend\n")
    (pc / "sidecar.prev.log").write_text(f"crashed\n{lines}\n")
    (pc / "app-crash.log").write_text(f"2026-11-09T01:05:03Z KratosForge abc panicked in thread 'main' at src/main.rs:1: {lines}\n")
    agent = tmp_path / "agent"
    (agent / "logs").mkdir(parents=True)
    (agent / "logs" / "agent.log").write_text(lines + "\n")
    (agent / "logs" / "agent-crash.log").write_text(f"Fatal Python error: Segmentation fault\n{lines}\n")
    app_settings.policy_path().write_text(json.dumps({
        "allowed_tenants": [TENANT], "support_url": f"https://help.contoso.com/?u={PLANTED['email']}",
        "telemetry_connection_string": f"InstrumentationKey={TENANT};IngestionEndpoint=https://x/;Secret=Hunter2Secret!",
        "dbconnect_index_url": "https://ann.lee:Hunter2Secret!@pkgs.contoso.com/simple"}))
    app_settings.user_path().write_text(json.dumps({"sql_temp_dir": PLANTED["user_path"]}))
    files = _bundle(tmp_path, "--agent-home", str(agent))
    assert set(files) == {"about.json", "sidecar.log", "sidecar.prev.log", "app-crash.log", "agent.log", "agent-crash.log",
                          "CONTENTS.txt"}
    for name, text in files.items():
        for leaked in LEAKS:
            assert leaked not in text, f"{leaked!r} reached {name}"
    about = json.loads(files["about.json"])
    assert about["settings"]["telemetry_connection_string"]["value"] == "set"  # a secret: only whether it's set
    assert about["settings"]["support_url"]["value"] == "set"
    assert about["settings"]["dbconnect_index_url"]["value"] == "set"  # an internal mirror's host names the organization
    assert "contoso" not in files["about.json"]
    assert "start" in files["sidecar.log"] and "end" in files["sidecar.log"]


def test_the_last_runs_log_is_included_only_when_there_is_one(tmp_path, pc):
    (pc / "sidecar.log").write_text("after the restart\n")
    first = _bundle(tmp_path)
    assert "sidecar.prev.log" not in first and "sidecar.prev.log" not in first["CONTENTS.txt"]
    (pc / "sidecar.prev.log").write_text("Traceback: the crash\n")
    second = _bundle(tmp_path / "again")
    assert second["sidecar.prev.log"] == "Traceback: the crash\n"
    assert "sidecar.prev.log" in second["CONTENTS.txt"]


@pytest.mark.parametrize("folder", ["\\\\fs01.contoso.local\\scratch\\kf", "//fs01.contoso.local/scratch/kf"])
def test_a_network_temp_folder_shows_only_that_it_is_one(tmp_path, pc, folder):
    app_settings.user_path().write_text(json.dumps({"sql_temp_dir": folder}))
    about = json.loads(_bundle(tmp_path)["about.json"])
    assert about["settings"]["sql_temp_dir"]["value"] == "a network folder"
    assert "contoso" not in json.dumps(about)


def test_a_local_temp_folder_still_shows(tmp_path, pc):
    app_settings.user_path().write_text(json.dumps({"sql_temp_dir": "D:\\Temp\\kf"}))
    assert json.loads(_bundle(tmp_path)["about.json"])["settings"]["sql_temp_dir"]["value"] == "D:\\Temp\\kf"


def test_policy_state_names_what_it_sets_but_never_a_value(tmp_path, pc):
    app_settings.policy_path().write_text(json.dumps({"allow_fabric_runs": False, "channel": "preview",
                                                      "allowed_tenants": [TENANT], "call Ann on 555-0100": 1}))
    policy = json.loads(_bundle(tmp_path)["about.json"])["policy"]
    assert policy["state"] == "applied" and policy["problem"] == ""
    assert policy["sets"] == ["allow_fabric_runs", "allowed_tenants", "channel"]
    assert policy["unknown_keys"] == 1 and "555-0100" not in json.dumps(policy)  # a key that isn't a setting is only counted
    assert {"allow_fabric_runs", "allowed_tenants", "channel"} <= set(policy["from_policy"])
    assert "preview" not in json.dumps(policy) and TENANT not in json.dumps(policy)


def test_policy_state_says_when_the_last_good_copy_or_nothing_applies(tmp_path, pc):
    assert support_bundle.policy_state()["state"] == "none"
    app_settings.policy_path().write_text(json.dumps({"telemetry": False}))
    assert support_bundle.policy_state()["state"] == "applied"  # this read also keeps a copy
    app_settings.policy_path().write_text("{ broken")
    state = support_bundle.policy_state()
    assert state["state"] == "last_known_good" and state["sets"] == ["telemetry"] and "last copy" in state["problem"]
    app_settings.saved_policy_path().unlink()
    state = support_bundle.policy_state()
    assert state["state"] == "unreadable" and state["sets"] == [] and "most restrictive" in state["problem"]


def test_the_preview_lists_what_the_saved_bundle_holds(tmp_path, pc, capsys):
    (pc / "sidecar.log").write_text(f"one {PLANTED['email']}\ntwo\n")
    shown = support_bundle.preview()
    files = _bundle(tmp_path)
    assert [f["name"] for f in shown["files"]] == list(files)
    sizes = {f["name"]: f["bytes"] for f in shown["files"]}
    for name in ("sidecar.log", "CONTENTS.txt"):  # about.json carries its own time, so only these match byte for byte
        assert sizes[name] == len(files[name].encode("utf-8"))
    assert shown["contents"] == files["CONTENTS.txt"]
    capsys.readouterr()
    cli.main(["support-bundle", "--preview", "--out", str(tmp_path / "nothing")])
    out = capsys.readouterr().out
    assert "sidecar.log" in out and "never their values" in out
    assert not (tmp_path / "nothing").exists(), "a preview saves nothing"


def test_tail_reads_only_the_end_of_a_big_log(tmp_path):
    log = tmp_path / "sidecar.log"
    log.write_bytes(b"".join(b"line %d\r\n" % i for i in range(50_000)))
    assert support_bundle._tail(log, lines=3) == "line 49997\nline 49998\nline 49999\n"
    cut = support_bundle._tail(log, lines=10**6, max_bytes=100)
    assert cut.endswith("line 49999\n") and len(cut) <= 100
    assert all(line.startswith("line ") for line in cut.splitlines())  # the line cut in half is dropped
    assert support_bundle._tail(tmp_path / "missing.log") is None


def test_about_has_the_policy_files_hash_and_its_last_recorded_change_and_writes_nothing(tmp_path, pc):
    import hashlib
    from fabric_desktop import policy_watch
    from fabric_desktop.audit import AuditLog
    assert json.loads(_bundle(tmp_path)["about.json"])["policy_record"] == {
        "sha256": None, "managed": None, "last_change": None}  # no policy file, never checked
    shutil_out(tmp_path)
    policy = app_settings.policy_path()
    policy.write_text(json.dumps({"show_preview": False}))
    sha = hashlib.sha256(policy.read_bytes()).hexdigest()
    policy_watch.check(pc, AuditLog(pc / "audit"))  # what the app does at start
    policy.write_text(json.dumps({"show_preview": True}))
    now = hashlib.sha256(policy.read_bytes()).hexdigest()
    seen_before = (pc / policy_watch.SEEN).read_text()
    record = json.loads(_bundle(tmp_path)["about.json"])["policy_record"]
    assert record["sha256"] == now and record["managed"] is True  # the tests' conftest: only administrators
    assert record["last_change"]["sha256"] == sha and record["last_change"]["first"] is True
    assert record["last_change"]["changed_at"]
    # The bundle only reads: the change since the last look is left for the app to record.
    assert (pc / policy_watch.SEEN).read_text() == seen_before
    assert not [e for e in AuditLog(pc / "audit").entries() if e["action"] == "policy_file_changed"]


def test_a_policy_hash_that_cant_be_read_still_makes_a_bundle(tmp_path, pc, monkeypatch):
    def broken():
        raise OSError("access denied")
    monkeypatch.setattr(app_settings, "policy_fingerprint", broken)
    (pc / "policy-seen.json").write_text("not json")
    record = json.loads(_bundle(tmp_path)["about.json"])["policy_record"]
    assert record == {"sha256": None, "managed": None, "last_change": None}


def shutil_out(tmp_path):
    import shutil
    shutil.rmtree(tmp_path / "out", ignore_errors=True)


def test_the_apps_crash_log_is_included_only_when_the_app_has_crashed(tmp_path, pc):
    (pc / "sidecar.log").write_text("running\n")
    first = _bundle(tmp_path)
    assert "app-crash.log" not in first and "app-crash.log" not in first["CONTENTS.txt"]
    assert "Nothing is uploaded" in first["CONTENTS.txt"]
    (pc / "app-crash.log").write_text("2026-11-09T01:05:03Z KratosForge abc panicked in thread 'main' at src/main.rs:1: boom\n")
    second = _bundle(tmp_path / "again")
    assert second["app-crash.log"].endswith("panicked in thread 'main' at src/main.rs:1: boom\n")
    assert "app-crash.log" in second["CONTENTS.txt"]


def test_the_agents_crash_log_is_included_only_when_the_agent_has_crashed(tmp_path, pc):
    (pc / "sidecar.log").write_text("running\n")
    agent = tmp_path / "agent"
    (agent / "logs").mkdir(parents=True)
    (agent / "logs" / "agent.log").write_text("ok\n")
    (agent / "logs" / "agent-crash.log").write_text("2026-11-10T19:00:00Z agent started, pid 7\n")  # a line per start
    first = _bundle(tmp_path, "--agent-home", str(agent))
    assert "agent-crash.log" not in first and "agent-crash.log" not in first["CONTENTS.txt"]
    (agent / "logs" / "agent-crash.log").write_text('Fatal Python error: Segmentation fault\n  File "x.py", line 1 in run\n')
    second = _bundle(tmp_path / "again", "--agent-home", str(agent))
    assert second["agent-crash.log"].startswith("Fatal Python error") and "agent-crash.log" in second["CONTENTS.txt"]


def _fault(where: str) -> str:
    return f"Windows fatal exception: access violation\n\nCurrent thread 0x1 (most recent call first):\n  File \"{where}\", line 1 in run\n\n"


def test_the_engines_crash_log_keeps_each_starts_last_report_and_counts_the_rest(tmp_path, pc):
    """On Windows faulthandler also reports faults the engine ran on after (thousands, opening Delta tables on
    OneLake). The bundle keeps the report a crash would leave, each start's last, and counts the others (WR-825)."""
    (pc / "sidecar.log").write_text("running\n")
    (pc / "engine-crash.log").write_text("2026-12-08T09:00:00Z engine started, pid 7\n")
    first = _bundle(tmp_path)
    assert "engine-crash.log" not in first and "engine-crash.log" not in first["CONTENTS.txt"]  # no fault at all
    (pc / "engine-crash.log").write_text(
        "2026-12-08T09:00:00Z engine started, pid 7\n" + _fault("survived.py") * 3000 + _fault("crashed.py")
        + "2026-12-08T10:00:00Z engine started, pid 8\n" + _fault("later.py"))
    text = _bundle(tmp_path / "again")["engine-crash.log"]
    assert text.count("crashed.py") == 1 and "survived.py" not in text and text.count("later.py") == 1
    assert "(3000 earlier fault reports left out, because the process ran on after them)" in text
    assert text.index("pid 7") < text.index("3000 earlier") < text.index("crashed.py") < text.index("pid 8") < text.index("later.py")
    assert len(text) < 2000


def test_a_trimmed_crash_log_still_reads_as_a_crash_log(tmp_path, pc):
    from fabric_desktop import logs
    (pc / "sidecar.log").write_text("running\n")
    (pc / "engine-crash.log").write_text(logs.CRASH_LOG_TRIMMED + "\n")  # the cut left no whole report
    assert "engine-crash.log" not in _bundle(tmp_path)
    (pc / "engine-crash.prev.log").write_text(f"  File \"cut.py\", line 1 in run\n\n{_fault('last.py')}")
    text = _bundle(tmp_path / "again")["engine-crash.prev.log"]
    assert "cut.py" in text and text.count("last.py") == 1  # a report whose start was cut off stays as it is
