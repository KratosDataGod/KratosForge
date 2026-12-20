"""WR-452: the policy record in the audit trail names the trust-widening settings that are ignored because
the file or Group Policy key setting them isn't one only administrators could have written, by where they were
set, so a log store can alert on it without opening Settings on the PC. A change in that list is recorded even
when the file's bytes didn't change; a policy whose settings all apply records no ``ignored`` at all."""

import pytest

from fabric_desktop import app_settings, registry_policy
from tests.test_policy_watch import pc  # noqa: F401 - this PC's policy file, profile and audit trail

UNTRUSTED = "another account can change it"


@pytest.fixture
def gp(monkeypatch):
    held: dict = {"values": {}, "lists": {}}
    monkeypatch.setattr(registry_policy, "_reader", lambda: (lambda: (held["values"], held["lists"])))
    monkeypatch.setattr(registry_policy, "_opener", lambda: None)

    def set_(values=None, lists=None):
        held["values"], held["lists"] = dict(values or {}), dict(lists or {})
    return set_


def test_an_admin_only_file_records_nothing_ignored(pc):  # noqa: F811
    pc.write({"lineage_hosts": ["lineage.contoso.com"], "show_preview": False})
    record = pc.check()
    assert record["ignored"] == {}
    assert "ignored" not in pc.entries()[-1]["target"]
    assert "ignored" not in app_settings.policy_fingerprint()


def test_a_file_people_could_change_names_the_settings_left_out(pc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: UNTRUSTED)
    pc.write({"sql_temp_dir": "D:\\spill", "lineage_hosts": ["lineage.contoso.com"], "show_preview": False})
    pc.check()
    [entry] = pc.entries()
    assert entry["action"] == "policy_file_seen"
    assert entry["target"]["ignored"] == {"file": ["lineage_hosts", "sql_temp_dir"]}
    assert UNTRUSTED not in str(entry)  # names only: why is shown in Settings, not copied to the trail


def test_a_group_policy_key_people_could_change_is_named_as_registry(pc, gp, monkeypatch):  # noqa: F811
    monkeypatch.setattr(app_settings, "registry_key_untrusted", lambda lists: "Group Policy's key isn't admin-only")
    gp({"support_url": ("https://help.contoso.com", registry_policy.REG_SZ)})
    pc.check()
    assert pc.entries()[-1]["target"]["ignored"] == {"registry": ["support_url"]}


def test_the_same_bytes_becoming_untrusted_is_recorded_as_a_change(pc, monkeypatch):  # noqa: F811
    sha = pc.write({"lineage_hosts": ["lineage.contoso.com"]})
    pc.check()
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: UNTRUSTED)
    record = pc.check()
    assert record["sha256"] == sha and record["previous"] == sha and record["ignored"] == {"file": ["lineage_hosts"]}
    seen, changed = pc.entries()
    assert changed["action"] == "policy_file_changed" and changed["target"]["ignored"] == {"file": ["lineage_hosts"]}
    pc.check()
    assert len(pc.entries()) == 2  # unchanged since: nothing new
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: None)  # IT fixed who can write it
    assert pc.check()["ignored"] == {}
    last = pc.entries()[-1]
    assert last["action"] == "policy_file_changed" and "ignored" not in last["target"]


def test_a_record_saved_before_this_counts_nothing_ignored_as_unchanged(pc):  # noqa: F811
    import json
    pc.write({"show_preview": False})
    pc.check()
    seen = pc.root / "policy-seen.json"
    old = json.loads(seen.read_text(encoding="utf-8"))
    old.pop("ignored")
    seen.write_text(json.dumps(old), encoding="utf-8")
    pc.check()
    assert len(pc.entries()) == 1  # an earlier version's record: no spurious change line


def test_a_record_saved_before_this_meeting_an_untrusted_file_records_one_change(pc, monkeypatch):  # noqa: F811
    import json
    sha = pc.write({"lineage_hosts": ["lineage.contoso.com"]})
    pc.check()
    seen = pc.root / "policy-seen.json"
    old = json.loads(seen.read_text(encoding="utf-8"))
    old.pop("ignored")
    seen.write_text(json.dumps(old), encoding="utf-8")  # as an earlier version saved it
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: UNTRUSTED)  # and the file is untrusted now
    record = pc.check()
    assert record["sha256"] == sha and record["ignored"] == {"file": ["lineage_hosts"]}
    first, changed = pc.entries()  # exactly one change line
    assert changed["action"] == "policy_file_changed" and changed["target"]["ignored"] == {"file": ["lineage_hosts"]}
    pc.check()
    assert len(pc.entries()) == 2  # and nothing more once it's recorded
