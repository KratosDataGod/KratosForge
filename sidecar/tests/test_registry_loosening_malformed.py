"""WR-456: a Group Policy setting that widens what KratosForge trusts (LOOSENING) set in a form that can't be
read counts as unknown, as a key that can't be read does: a list given as a value where its subkey of items
belongs or as a subkey with items that aren't strings, and a text or number setting of the wrong registry
type. IT meant to set it, so neither the policy file's value, the environment's nor the person's own takes its
place: it takes its default, can only be made stricter, and the lineage paths send nothing
(app_settings._unknown). A well-formed setting, or one Group Policy doesn't set, is unchanged."""

from __future__ import annotations

import pytest

from fabric_desktop import app_settings, registry_policy

from test_policy_loosening import gp, policy  # noqa: F401 - fixtures

SZ = registry_policy.REG_SZ
HOST = "lineage.contoso.com"


@pytest.mark.parametrize("name", ["lineage_hosts", "fabric_view_sign_in_hosts", "wh_monitoring_auto"])
def test_a_value_where_the_subkey_belongs_is_unknown(gp, name):  # noqa: F811
    gp(values={name: (HOST, SZ)})
    out, problems, unknown = registry_policy.read_all()
    assert name in unknown and name not in out
    assert any(p.startswith(f"Group Policy value {name} should be a subkey of items, so {name} takes its default")
               and p.endswith(f"Ask IT to fix {name} in Group Policy.") for p in problems)
    assert app_settings._unknown(name, unknown)


@pytest.mark.parametrize("items", [[1], [HOST, 7], [None, b"x"]])
def test_a_subkey_with_items_that_arent_strings_is_unknown(gp, items):  # noqa: F811
    gp(lists={"lineage_hosts": items})
    out, problems, unknown = registry_policy.read_all()
    assert unknown == {"lineage_hosts"} and "lineage_hosts" not in out  # not even the items that are strings
    assert any(p.startswith("Group Policy value lineage_hosts has items that aren't strings, so lineage_hosts "
                            "takes its default") for p in problems)


def test_neither_the_policy_file_nor_the_person_takes_its_place(policy, gp):  # noqa: F811
    policy({"lineage_hosts": ["files.contoso.com"]})
    gp(lists={"lineage_hosts": [HOST, 7]})
    data, _ = app_settings.read_policy()
    assert "lineage_hosts" not in data  # the file's list doesn't stand in for the one IT set
    assert app_settings._unknown("lineage_hosts", app_settings.group_policy_unknown())
    assert app_settings.load()["lineage_hosts"] == {"value": [], "source": "default"}


def test_the_persons_saved_list_doesnt_take_its_place(policy, gp):  # noqa: F811
    gp()
    app_settings.save({"lineage_hosts": ["mine.example.com"]})
    assert app_settings.load()["lineage_hosts"] == {"value": ["mine.example.com"], "source": "user"}
    gp(lists={"lineage_hosts": [HOST, 7]})
    assert app_settings.load()["lineage_hosts"] == {"value": [], "source": "default"}  # not the person's hosts
    with pytest.raises(ValueError, match="^Group Policy on this PC sets lineage_hosts, but KratosForge can't read or use its "
                                         "value, so lineage_hosts can't be changed here until IT fixes it. Ask IT to check "
                                         "lineage_hosts in Group Policy.$"):
        app_settings.save({"lineage_hosts": ["other.example.com"]})
    gp(lists={"lineage_hosts": [HOST]})  # fixed: IT's list applies again
    assert app_settings.load()["lineage_hosts"] == {"value": [HOST], "source": "policy"}


def test_nor_the_environment(policy, gp, monkeypatch):  # noqa: F811
    monkeypatch.setenv(app_settings.ENV_VARS["client_id"], "22222222-2222-2222-2222-222222222222")
    gp()
    assert app_settings.load()["client_id"]["source"] == "environment"
    gp(values={"client_id": (5, registry_policy.REG_DWORD)})
    assert app_settings.load()["client_id"] == {"value": app_settings.DEFAULTS["client_id"], "source": "default"}


@pytest.mark.parametrize(("name", "data", "kind"), [
    ("sql_temp_dir", 1, registry_policy.REG_DWORD),
    ("sign_in_tenant", b"contoso.com", registry_policy.REG_SZ),
    ("dbconnect_index_url", 0, registry_policy.REG_DWORD),
    ("audit_retention_days", "30", SZ),
    ("receipt_retention_days", 30, SZ),
])
def test_a_text_or_number_setting_of_the_wrong_type_is_unknown(policy, gp, name, data, kind):  # noqa: F811
    gp(values={name: (data, kind)})
    out, problems, unknown = registry_policy.read_all()
    assert unknown == {name} and name not in out
    assert any(p.startswith(f"Group Policy value {name} should be a ") and f"so {name} takes its default" in p
               for p in problems)
    assert app_settings.load()[name] == {"value": app_settings.DEFAULTS[name], "source": "default"}


def test_a_well_formed_text_setting_is_as_before(policy, gp):  # noqa: F811
    gp(values={"sql_temp_dir": ("D:\\kf-temp", SZ)})
    out, _, unknown = registry_policy.read_all()
    assert out["sql_temp_dir"] == "D:\\kf-temp" and not unknown


def test_a_well_formed_list_and_one_not_set_are_as_before(gp):  # noqa: F811
    gp(lists={"lineage_hosts": [HOST]})
    out, _, unknown = registry_policy.read_all()
    assert out["lineage_hosts"] == [HOST] and not unknown
    gp(lists={"lineage_hosts": []})  # Not Configured: sets nothing, the file's value applies
    out, _, unknown = registry_policy.read_all()
    assert "lineage_hosts" not in out and not unknown


def test_a_restriction_list_with_bad_items_still_takes_its_most_restrictive_value(gp):  # noqa: F811
    gp(lists={"appstudio_hosts": ["api.contoso.com", 3]})
    out, _, unknown = registry_policy.read_all()
    assert out["appstudio_hosts"] == [] and not unknown  # a restriction: unchanged by WR-456
