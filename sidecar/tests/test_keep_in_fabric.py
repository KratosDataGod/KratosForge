"""keep_in_fabric_workspaces: workspaces whose data KratosForge never reads onto this PC (keep_in_fabric.py).
Matching is by id only; a name, an address that can't be parsed and a list that can't be read are refused;
the refusal happens at onelake.storage_options and the file API's reads, and is recorded once a minute."""

import json

import pytest

from fabric_desktop import app_settings, keep_in_fabric as kif, onelake

WS = "11111111-2222-3333-4444-555555555555"
KEY_GP = "keep_in_fabric_workspaces"
OTHER = "66666666-7777-8888-9999-000000000000"
HOST = "onelake.dfs.fabric.microsoft.com"


@pytest.fixture
def policy(tmp_path, monkeypatch):
    """Write this PC's policy.json; returns a function that sets the list (or any raw value)."""
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setattr(app_settings, "user_can_change", lambda path: False)
    monkeypatch.setattr(app_settings, "group_policy_unknown", lambda: frozenset())
    path = app_settings.policy_path()
    path.parent.mkdir(parents=True)
    kif._LAST.clear()
    monkeypatch.setattr(kif, "_LOG", None)  # a Service built by an earlier test in this worker set it

    def set_(value, raw: str | None = None) -> None:
        path.write_text(raw if raw is not None else json.dumps({kif.KEY: value}), encoding="utf-8")
    return set_


def table(ws: str = WS) -> str:
    return onelake.table_uri(onelake.lakehouse_root(ws, "22222222-3333-4444-5555-666666666666"), "dbo", "sales")


def test_no_policy_allows_everything(policy):
    assert kif.refusal(table(), "read") is None
    assert onelake.storage_options("tok", table())["bearer_token"] == "tok"


def test_a_listed_workspace_is_refused_and_another_is_not(policy):
    policy([WS.upper()])
    with pytest.raises(kif.KeptInFabric) as refused:
        onelake.storage_options("tok", table(), "read a table in a notebook on this PC")
    assert isinstance(refused.value, PermissionError) and "kept in Fabric by your organization" in str(refused.value)
    assert not refused.value.unreadable
    assert onelake.storage_options("tok", table(OTHER))["bearer_token"] == "tok"
    assert kif.kept(WS) and not kif.kept(OTHER)


def test_every_workspace_with_a_star(policy):
    policy(["*"])
    for ws in (WS, OTHER):
        with pytest.raises(kif.KeptInFabric):
            onelake.read_storage_options("tok", table(ws))


@pytest.mark.parametrize("address", [
    f"abfss://Contoso Finance@{HOST}/Gold.Lakehouse/Tables/dbo/sales",  # a name, not an id
    f"https://{HOST}/Finance/Gold.Lakehouse/Files/x.csv",
    f"abfss://@{HOST}/x",
    "abfss://onelake-broken",
    f"https://{HOST}./{WS}/lh/Files/x",  # a trailing dot
    f"abfss://{WS}@{HOST}./lh/Tables/t",
    f"https://onelake.table.fabric.microsoft.com/{WS}/lh",
    f"https://{WS.replace('-', '')}.z11.dfs.fabric.microsoft.com/{WS}/lh",  # private link
])
def test_an_address_by_name_or_unparsable_is_refused_while_any_workspace_is_kept(policy, address):
    policy([WS])
    with pytest.raises(kif.KeptInFabric):
        kif.check(address, "read")


def test_other_stores_and_local_folders_are_not_onelake(policy, tmp_path):
    policy(["*"])
    for address in (str(tmp_path / "Tables" / "sales"), "abfss://c@acct.dfs.core.windows.net/t", "s3://b/t"):
        assert kif.refusal(address, "read") is None


@pytest.mark.parametrize("address", [
    f"abfss://{WS}@{HOST}/lh/Tables/t", f"abfs://{WS}@{HOST}/lh", f"https://{HOST}/{WS}/lh/Files/a",
    f"abfss://{WS}@westus-onelake.dfs.fabric.microsoft.com/lh", f"https://onelake.blob.fabric.microsoft.com/{WS}/lh",
])
def test_every_onelake_form_names_the_workspace(address):
    assert kif.workspace_of(address) == (True, WS)


@pytest.mark.parametrize("value", [["Contoso Finance"], [WS, 7], "not a list", [f" {WS}", ""]])
def test_a_list_with_anything_but_ids_and_star_keeps_every_workspace_and_says_it_couldnt_be_read(policy, value):
    policy(value)
    with pytest.raises(kif.KeptInFabric) as refused:
        kif.check(table(OTHER), "read")
    assert refused.value.unreadable and "couldn't be read" in str(refused.value)
    assert any("keep_in_fabric_workspaces" in p for p in app_settings.policy_problems())


def test_a_policy_file_that_cant_be_read_keeps_every_workspace(policy):
    policy(None, raw="{not json")
    rules = kif.policy()
    assert rules.every and rules.unreadable
    assert kif.summary()["unreadable"] is True


def test_an_unreadable_group_policy_subkey_keeps_every_workspace(policy, monkeypatch):
    monkeypatch.setattr(app_settings, "group_policy_unknown", lambda: frozenset({kif.KEY}))
    assert kif.policy().every and kif.policy().unreadable


def test_the_person_cant_set_or_clear_it(policy):
    assert kif.KEY not in app_settings.USER_KEYS
    assert app_settings.policy_effect(kif.KEY) == "restricts"
    assert kif.KEY not in app_settings.LOOSENING
    assert app_settings.RESTRICTED[kif.KEY] == ["*"]


def test_the_file_api_refuses_file_reads(policy, monkeypatch, tmp_path):
    policy([WS])
    store = onelake.FileStore(lambda: "tok")
    monkeypatch.setattr(store, "_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call")), raising=False)
    with pytest.raises(kif.KeptInFabric):
        store.read_bytes(WS, "lh", "Files/a.csv")
    with pytest.raises(kif.KeptInFabric):
        store.download(WS, "lh", "Files/a.csv", tmp_path / "a.csv")


def test_each_refusal_is_audited_once_a_minute_without_data(policy, tmp_path):
    policy([WS])
    for _ in range(3):
        with pytest.raises(kif.KeptInFabric):
            kif.check(table(), "read a table in a notebook on this PC")
    lines = [json.loads(line) for f in (tmp_path / "la" / "FabricDesktop" / "audit").glob("audit-*.jsonl")
             for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    refused = [e for e in lines if e["action"] == "keep_in_fabric_refused"]
    assert len(refused) == 1
    assert refused[0]["target"] == {"workspace_id": WS, "purpose": "read a table in a notebook on this PC",
                                    "unreadable": False}


def test_an_audit_failure_never_turns_a_refusal_into_an_allow(policy, monkeypatch):
    policy([WS])

    class Broken:
        def record(self, *a, **k):
            raise OSError("disk gone")
    kif.use_audit_log(Broken())
    try:
        with pytest.raises(kif.KeptInFabric):
            kif.check(table(), "read")
    finally:
        kif.use_audit_log(None)



@pytest.mark.parametrize("raw", [({KEY_GP: (WS, 1)}, {}),  # one REG_SZ value, not a subkey of items
                                 ({}, {KEY_GP: [WS, 7]})],  # an item that isn't text
                         ids=["one value", "item not text"])
def test_group_policy_setting_the_list_the_wrong_way_keeps_every_workspace_in_fabric(policy, monkeypatch, raw):
    """Set the wrong way in Group Policy, the list takes its most restrictive value, ["*"]: not ignored (which
    would let IT's list silently not apply), and the policy file's own value doesn't stand in for it."""
    from fabric_desktop import registry_policy
    out, problems, _ = registry_policy.read_all(lambda: raw)
    assert out[kif.KEY] == ["*"], (out, problems)
    assert any(kif.KEY in p for p in problems), problems
    policy([])  # the policy file keeps no workspace
    monkeypatch.setattr(registry_policy, "_reader", lambda: (lambda: raw))
    now = kif.policy()
    assert now.active and now.every, now
