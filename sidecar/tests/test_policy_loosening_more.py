"""The catalogs run lineage goes to without asking (lineage_hosts), the workspaces whose warehouses get
monitoring views without asking (wh_monitoring_auto) and the folder query results spill to (sql_temp_dir)
are loosening settings: a policy source only administrators could have written sets them, and one the
person could change doesn't (test_policy_classes checks that for every loosening setting). The pages
that list the loosening settings for IT name every one."""

from __future__ import annotations

from pathlib import Path

import pytest

from fabric_desktop import app_settings, registry_policy

from test_policy_loosening import gp, key_changeable, policy  # noqa: F401 - fixtures

REPO = Path(__file__).resolve().parents[2]
VALUES = {"lineage_hosts": ["lineage.contoso.com"],
          "wh_monitoring_auto": ["0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"],
          "sql_temp_dir": "D:\\kf-spill"}


@pytest.mark.parametrize("key", sorted(VALUES))
def test_they_are_loosening_settings(key):
    assert app_settings.policy_effect(key) == "loosens"


@pytest.mark.parametrize("key", sorted(VALUES))
def test_a_policy_file_only_administrators_could_write_sets_them(key, policy, gp):  # noqa: F811
    policy({key: VALUES[key]})
    assert app_settings.read_policy()[0][key] == VALUES[key]
    assert app_settings.load()[key] == {"value": VALUES[key], "source": "policy"}


@pytest.mark.parametrize("key", sorted(VALUES))
def test_a_group_policy_key_only_administrators_could_write_sets_them(key, policy, gp):  # noqa: F811
    value = VALUES[key]
    if isinstance(value, list):
        gp({}, {key: value})
    else:
        gp({key: (value, registry_policy.REG_SZ)})
    assert app_settings.read_policy()[0][key] == value


@pytest.mark.parametrize("key", sorted(VALUES))
def test_from_a_changeable_group_policy_key_the_files_value_stays(key, policy, gp, key_changeable):  # noqa: F811
    policy({key: VALUES[key]})
    other = ["other.example.com"] if isinstance(VALUES[key], list) else "E:\\elsewhere"
    if isinstance(other, list):
        gp({}, {key: other})
    else:
        gp({key: (other, registry_policy.REG_SZ)})
    assert app_settings.read_policy()[0][key] == VALUES[key]


# The engine's loosening settings, as IT reads about them. The shell's (SHELL_LOOSENING) are named on these
# pages in a sentence of their own.
PAGES = ("deploy/policy/README.md", "docs/security.md", "docs/enterprise-install.md")


@pytest.mark.parametrize("page", PAGES)
def test_each_page_that_lists_the_loosening_settings_names_every_one(page):
    text = (REPO / page).read_text(encoding="utf-8")
    missing = [key for key in app_settings.LOOSENING if f"`{key}`" not in text]
    assert not missing, f"{page} doesn't name {missing}"
