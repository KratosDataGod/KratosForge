"""WR-456: a Group Policy list that widens what KratosForge trusts (lineage_hosts, fabric_view_sign_in_hosts,
wh_monitoring_auto) set in a form that can't be read, a value where a subkey of items belongs or a subkey
with items that aren't strings, counts as unknown, as a key that can't be read does. IT meant to set it, so
neither the policy file's list nor the person's own takes its place, and the lineage paths send nothing
(app_settings._unknown). A well-formed list, or one Group Policy doesn't set, is unchanged."""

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
    assert any(p.startswith(f"Group Policy value {name} should be a subkey of items, so {name} is kept as it is")
               and p.endswith(f"Ask IT to fix {name} in Group Policy.") for p in problems)
    assert app_settings._unknown(name, unknown)


@pytest.mark.parametrize("items", [[1], [HOST, 7], [None, b"x"]])
def test_a_subkey_with_items_that_arent_strings_is_unknown(gp, items):  # noqa: F811
    gp(lists={"lineage_hosts": items})
    out, problems, unknown = registry_policy.read_all()
    assert unknown == {"lineage_hosts"} and "lineage_hosts" not in out  # not even the items that are strings
    assert any(p.startswith("Group Policy value lineage_hosts has items that aren't strings, so lineage_hosts is "
                            "kept as it is") for p in problems)


def test_neither_the_policy_file_nor_the_person_takes_its_place(policy, gp):  # noqa: F811
    policy({"lineage_hosts": ["files.contoso.com"]})
    gp(lists={"lineage_hosts": [HOST, 7]})
    data, _ = app_settings.read_policy()
    assert "lineage_hosts" not in data  # the file's list doesn't stand in for the one IT set
    assert app_settings._unknown("lineage_hosts", app_settings.group_policy_unknown())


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
