"""Each setting in the Group Policy template (deploy/policy/KratosForge.admx) changes what the app does (WR-428).

For every policy the ADMX holds, the value the template would write is put in a stand-in registry (a
stand-in ``winreg``, with ``sys.platform`` set to "win32"), read through registry_policy's own Windows
reader, and the setting the app then uses is checked: app_settings.load() for its own settings, the
integrations and App Studio policy readers for theirs, and a feature that reads it where one is cheap to
call (sign-in's tenant check, the SQL limits, App Studio's connection check, receipt redactions). Settings
only the shell applies are read by the engine too (so policy_problems can report them) and are checked in
the shell's source: its Group Policy table (policy_registry.rs SHELL_KEYS) holds the value name with the
template's kind, and main.rs uses the setting.

The last tests compare the two lists both ways: the settings the template holds, and the ones the app
reads or names in its policy classes (app_settings, registry_policy, the shell's table). A setting on one
side only fails with its name, unless TEMPLATE_LEAVES_OUT says why the template doesn't hold it.

test_policy_schema.py checks the template's shape against policy_schema; test_policy_user_cannot_loosen.py
checks restrictions against the person's own settings; this file checks that each template setting reaches
the app. Nothing here touches a real registry or data folder: everything is under tmp_path."""

from __future__ import annotations

import functools
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop import app_settings, policy_schema, registry_policy
from fabric_desktop.appstudio import policy as appstudio_policy
from fabric_desktop.integrations import policy as integrations_policy
from fabric_desktop.receipts import REDACTIONS

from test_registry_policy_windows_paths import Key, _winreg

REPO = Path(__file__).resolve().parents[2]
ADMX = REPO / "deploy" / "policy" / "KratosForge.admx"
SHELL = REPO / "app" / "src-tauri" / "src"
PACKAGE = REPO / "sidecar" / "fabric_desktop"
DWORD, SZ = registry_policy.REG_DWORD, registry_policy.REG_SZ
TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"



@functools.cache
def _kinds() -> dict[str, policy_schema.Setting]:
    """policy_schema's settings by key. Read in each test, not at import: a setting the schema has no entry
    for raises KeyError there, and at import that would stop the whole module before any test could say so."""
    try:
        return {st.key: st for st in policy_schema.settings()}
    except KeyError as exc:
        pytest.fail(f"{exc.args[0]} is a policy setting (app_settings.POLICY_KEYS) with no entry in policy_schema "
                    "(_TEXT): add its category and text there, then regenerate the template "
                    "(python -m fabric_desktop.policy_schema)")

# A value for each text and list setting that its reader accepts and that differs from what applies
# without policy. On/off, choice and number settings get one from their kind (_value).
SAMPLES: dict[str, Any] = {
    "client_id": "22222222-3333-4444-5555-666666666666",
    "support_url": "https://help.contoso.example/kratosforge",
    "telemetry_connection_string": ("InstrumentationKey=00000000-0000-0000-0000-000000000001;"
                                    "IngestionEndpoint=https://westeurope-1.in.applicationinsights.azure.com/"),
    "sql_temp_dir": "D:\\KratosForge\\spill",
    "ui_skin": "contoso",
    "sign_in_tenant": "northwind.com",
    "notebook_package_folder": "\\\\files.contoso.example\\wheels",
    "dbconnect_index_url": "https://pypi.contoso.example/simple",
    "snowpark_index_url": "https://pypi.contoso.example/simple",
    "engine_download_url": "https://engine.contoso.example/kratosforge",
    "allowed_tenants": [TENANT],
    "keep_in_fabric_workspaces": ["11111111-2222-3333-4444-555555555555"],
    "allowed_run_workspaces": ["44444444-4444-4444-4444-444444444444"],
    "allowed_capacities": ["55555555-5555-5555-5555-555555555555"],
    "wh_monitoring_auto": ["33333333-3333-3333-3333-333333333333"],
    "lineage_hosts": ["lineage.contoso.com"],
    "integrations_max_permissions": ["READ_METADATA"],
    "integrations_extensions": ["notebook-outline"],
    "receipt_redactions": [next(iter(REDACTIONS))],
    "appstudio_providers": ["ollama"],
    "appstudio_hosts": ["contoso.openai.azure.com"],
    "fabric_view_sign_in_hosts": ["adfs.contoso.com"],
}
# Where the engine's other readers put each setting they read from policy.
INTEGRATION_FIELDS = {"integrations": "enabled", "integrations_max_permissions": "max_permissions",
                      "integrations_extensions": "extensions", "integrations_editors": "editors",
                      "integrations_http": "http"}
APPSTUDIO_FIELDS = {"appstudio_models": "enabled", "appstudio_providers": "providers",
                    "appstudio_hosts": "hosts", "appstudio_sample_rows": "sample_rows"}
SHELL_KIND = {"bool": "Bool", "enum": "Text", "text": "Text", "list": "List"}

# Settings the app reads or classifies that the template doesn't hold, each on purpose. A key listed
# here that the template gains, or that the app stops reading, fails test_template_leaves_out_only_what_it_says.
TEMPLATE_LEAVES_OUT = {
    # Structured values (an object, or a list of objects): an ADMX box holds only text, numbers and
    # lists of strings, so these stay in policy.json (policy_schema._JSON).
    "platform": "a list of workspace objects; only policy.json can hold it",
    "incident_sla": "an object of minutes per priority; only policy.json can hold it",
    "editor_key_overrides": "a map of editor command to key; only policy.json can hold it",
    # Where the engine's code comes from: the shell reads it only from an admin-only policy.json
    # (engine_folder.rs), never from the registry (policy_schema._JSON).
    "engine_folder": "read by the shell only from an admin-only policy.json, by design",
}


def _template_keys() -> set[str]:
    return set(re.findall(r'<policy name="([A-Za-z0-9_]+)"', ADMX.read_text(encoding="utf-8")))


TEMPLATE = sorted(_template_keys())


def _rust() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(SHELL.glob("*.rs"))}


def _shell_registry_table() -> dict[str, str]:
    """The value names the shell reads from Group Policy, with their kind (policy_registry.rs SHELL_KEYS)."""
    return dict(re.findall(r'\(\s*"([a-z_]+)",\s*Kind::(\w+)\s*\)', _rust()["policy_registry.rs"]))


# ---- the stand-in registry

@pytest.fixture
def windows(monkeypatch, tmp_path):
    """Runs as on Windows with an empty data folder under tmp_path; returns a function that puts
    ({value: (data, type)}, {list: [items]}) in Group Policy's key."""
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(registry_policy, "_opener", lambda: None)  # no ctypes.windll here; nothing is written

    def install(values: dict[str, tuple[Any, int]] | None = None, lists: dict[str, list[str]] | None = None) -> None:
        subkeys: dict[str, Key | OSError] = {
            name: Key([(str(i), item, SZ) for i, item in enumerate(items, 1)]) for name, items in (lists or {}).items()}
        key = Key([(name, data, kind) for name, (data, kind) in (values or {}).items()], subkeys)
        monkeypatch.setitem(sys.modules, "winreg", _winreg({policy_schema.REGISTRY_KEY: key}))
    install()
    return install


def _value(key: str) -> Any:
    """A value of ``key`` the template can write, other than the one that applies without policy."""
    st = _kinds()[key]
    if key in SAMPLES:
        return SAMPLES[key]
    before = _without_policy(key)
    if st.kind == "bool":
        return not before if isinstance(before, bool) else False
    if st.kind == "enum":
        return next(c for c in st.choices if c != before)
    if st.kind == "int":
        return next(n for n in (st.low, st.low + 1, st.high) if n != before and st.low <= n <= st.high)
    pytest.fail(f"{key} is a {st.kind} setting with no sample value: add one the app accepts to SAMPLES")


def _without_policy(key: str) -> Any:
    if key in app_settings.DEFAULTS:
        return app_settings.DEFAULTS[key]
    return {"integrations": None, "integrations_http": True, "integrations_editors": True,
            "appstudio_models": True, "appstudio_sample_rows": True, "register_link_scheme": True}.get(key)


def _set(install, key: str, value: Any) -> None:
    """Writes ``value`` for ``key`` as the template does: a DWORD, a string, or a subkey of numbered items."""
    if isinstance(value, list):
        install({}, {key: value})
    elif isinstance(value, (bool, int)):
        install({key: (int(value), DWORD)})
    else:
        install({key: (value, SZ)})


def _effective(key: str) -> Any:
    """What the app uses for ``key`` now, from the reader that applies it."""
    if key in app_settings.DEFAULTS:
        return app_settings.load()[key]
    if key == "receipt_redactions":
        return integrations_policy.receipt_redactions()
    if key in INTEGRATION_FIELDS:
        return integrations_policy.current()[INTEGRATION_FIELDS[key]]
    if key in APPSTUDIO_FIELDS:
        return appstudio_policy.current()[APPSTUDIO_FIELDS[key]]
    if key in app_settings.SHELL_KEYS:
        return app_settings.read_policy()[0].get(key)
    pytest.fail(f"{key} is in the template but this test knows no reader for it: add the reader that applies it "
                "to _effective")


def test_the_reader_used_here_is_the_windows_one(windows):
    windows({"telemetry": (0, DWORD)})
    assert registry_policy._reader() is registry_policy._winreg_read
    assert registry_policy.read() == ({"telemetry": False}, [])


@pytest.mark.parametrize("key", TEMPLATE)
def test_each_template_setting_changes_what_the_app_uses(key, windows):
    before = _effective(key)
    value = _value(key)
    _set(windows, key, value)
    data, problems = registry_policy.read()
    assert problems == [] and data == {key: value}, f"{key}: Group Policy's {value!r} read as {data!r}, {problems}"
    after = _effective(key)
    if key in app_settings.DEFAULTS:
        assert before["source"] != "policy", f"{key} came from policy with an empty Group Policy key"
        expected = {"value": value, "source": "policy"}
        assert after == expected, f"{key}: Group Policy set {value!r}, but the app uses {after!r}"
    else:
        expected = [p for p in REDACTIONS if p in value] if key == "receipt_redactions" else value
        assert after == expected, f"{key}: Group Policy set {value!r}, but the app uses {after!r}"
        assert before != after, f"{key}: the app used {after!r} before Group Policy set it too"


# ---- features that read the setting

def test_allowed_tenants_from_group_policy_limits_sign_in(windows):
    assert app_settings.tenant_allowed(OTHER_TENANT)
    windows({}, {"allowed_tenants": [TENANT]})
    assert app_settings.tenant_allowed(TENANT) and not app_settings.tenant_allowed(OTHER_TENANT)


@pytest.mark.parametrize("key", sorted(app_settings.SQL_RANGES))
def test_a_sql_limit_from_group_policy_is_the_sql_pages_limit(key, windows):
    value = _value(key)
    _set(windows, key, value)
    limits = app_settings.sql_limits()
    assert limits[key] == value
    assert limits["sql_time_limit_by_policy"] is (key == "sql_time_limit_minutes")


def test_forge_animations_off_from_group_policy_turns_motion_off(windows):
    windows({"forge_animations": (0, DWORD)})
    assert app_settings.load()["motion_level"] == {"value": 0, "source": "policy"}


def test_appstudio_settings_from_group_policy_decide_which_connections_are_allowed(windows):
    allowed = {"provider": "azure-openai", "endpoint": "https://contoso.openai.azure.com/"}
    other = {"provider": "azure-openai", "endpoint": "https://elsewhere.example/"}
    assert appstudio_policy.refusals(other) == []
    windows({}, {"appstudio_hosts": ["contoso.openai.azure.com"]})
    assert appstudio_policy.refusals(allowed) == [] and appstudio_policy.refusals(other)
    windows({}, {"appstudio_providers": ["ollama"]})
    assert appstudio_policy.refusals(allowed) and appstudio_policy.refusals({"provider": "ollama"}) == []
    windows({"appstudio_sample_rows": (0, DWORD)})
    assert appstudio_policy.refusals({"provider": "ollama", "consent": {"sample_rows": True}})
    windows({"appstudio_models": (0, DWORD)})
    assert appstudio_policy.refusals({"provider": "ollama"}) == [appstudio_policy.OFF]


def test_receipt_redactions_from_group_policy_are_left_out_of_every_export(windows):
    assert integrations_policy.receipt_redactions() == []
    part = next(iter(REDACTIONS))
    windows({}, {"receipt_redactions": [part]})
    assert integrations_policy.receipt_redactions() == [part]


def test_a_restriction_from_group_policy_holds_over_the_persons_own_choice(windows):
    path = app_settings.user_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"telemetry": True, "sql_warehouse_writes": True}), encoding="utf-8")
    windows({"telemetry": (0, DWORD), "sql_warehouse_writes": (0, DWORD)})
    got = app_settings.load()
    assert got["telemetry"] == {"value": False, "source": "policy"}
    assert got["sql_warehouse_writes"] == {"value": False, "source": "policy"}


# ---- settings the shell applies

@pytest.mark.parametrize("key", sorted(_shell_registry_table()))
def test_the_shell_reads_its_settings_from_the_templates_key_with_the_templates_kind(key):
    rust = _rust()
    registry_key = re.search(r'pub const KEY: &str = r"([^"]+)";', rust["policy_registry.rs"])
    assert registry_key and registry_key.group(1) == policy_schema.REGISTRY_KEY, \
        "the shell reads Group Policy from a key other than the one the template writes"
    kinds = _kinds()
    assert key in kinds and kinds[key].kind != "json", f"the shell reads {key} from Group Policy, but the template doesn't hold it"
    assert _shell_registry_table()[key] == SHELL_KIND[kinds[key].kind], \
        f"the shell reads {key} as Kind::{_shell_registry_table()[key]}, but the template writes a {kinds[key].kind}"
    used = (re.search(rf'\bvalue\.get\("{key}"\)', rust["main.rs"]) or re.search(rf'\bsetting\(policy, "{key}"\)', rust["main.rs"])
            or re.search(rf'\bsets\(&found, "{key}"\)', rust["main.rs"]))
    assert used, f"the shell reads {key} from Group Policy, but main.rs doesn't use it"


def _shell_policy_reads() -> set[str]:
    """The settings main.rs reads from the policy text (policy.json with Group Policy laid over it)."""
    main = _rust()["main.rs"]
    return set(re.findall(r'\bvalue\.get\("([a-z_]+)"\)', main)) | set(re.findall(r'\bsetting\(policy, "([a-z_]+)"\)', main))


def test_the_scan_of_the_shell_finds_its_policy_settings():
    assert {"auto_update", "channel", "register_link_scheme"} <= _shell_policy_reads()


@pytest.mark.parametrize("key", sorted((set(app_settings.SHELL_KEYS) | _shell_policy_reads()) & _template_keys()))
def test_a_template_setting_the_shell_applies_is_in_its_group_policy_table(key):
    assert key in _shell_registry_table(), \
        f"{key} is applied by the shell, but policy_registry.rs SHELL_KEYS doesn't read it from Group Policy"


# ---- the template against what the app reads, both ways

def _module_reads(module: str) -> set[str]:
    text = (PACKAGE / module).read_text(encoding="utf-8")
    return {a or b for a, b in re.findall(r'raw\["([a-z_]+)"\]|"([a-z_]+)" in raw', text)}


def _app_reads() -> set[str]:
    """The settings a reader applies: app_settings.load(), integrations/policy.py, appstudio/policy.py and the
    shell's Group Policy table."""
    return ((set(app_settings.DEFAULTS) - app_settings.PERSON_ONLY) | _module_reads("integrations/policy.py") | _module_reads("appstudio/policy.py")
            | set(_shell_registry_table()))


def _app_names() -> set[str]:
    """Every setting the app reads or classifies: the readers, app_settings' policy classes, and the values
    registry_policy gives a setting it can't read."""
    return (_app_reads() | set(app_settings.POLICY_RESTRICTS) | set(app_settings.LOOSENING)
            | set(app_settings.SHELL_LOOSENING) | set(app_settings.RESTRICTED) | set(app_settings.POLICY_NEUTRAL)
            | set(app_settings.POLICY_KEYS) | set(registry_policy._safest()))


def test_every_template_setting_is_one_the_app_reads():
    template_only = sorted(_template_keys() - _app_reads())
    assert not template_only, (f"the Group Policy template holds {template_only}, but no reader in the app applies "
                               "them: read each where it takes effect, or take it out of app_settings.POLICY_KEYS")


def test_every_setting_the_app_reads_is_in_the_template():
    app_only = sorted(_app_names() - _template_keys() - set(TEMPLATE_LEAVES_OUT))
    assert not app_only, (f"the app reads {app_only} from policy, but the Group Policy template doesn't hold them: "
                          "regenerate it (python -m fabric_desktop.policy_schema), or add each to TEMPLATE_LEAVES_OUT "
                          "with why the template can't hold it")


def test_template_leaves_out_only_what_it_says():
    for key, why in TEMPLATE_LEAVES_OUT.items():
        assert key not in _template_keys(), f"{key} is in the template now: take it out of TEMPLATE_LEAVES_OUT"
        assert key in _app_names(), f"the app no longer reads {key}: take it out of TEMPLATE_LEAVES_OUT"
        assert _kinds()[key].kind == "json", f"{key}: the template can hold a {_kinds()[key].kind}, so it belongs there"
        assert len(why) >= 20, key
    assert set(TEMPLATE_LEAVES_OUT) == {key for key, st in _kinds().items() if st.kind == "json"}
