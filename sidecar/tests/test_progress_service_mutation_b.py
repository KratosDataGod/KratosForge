"""Profile service (progress_service.py), mutation batch 692 (docs/quality/mutation/batch-692.md): a re-score
after the Skill trees tab (``profile_mastery``) and the saved sign-in (``_profile_user``) came in. Whose
profile it is, which class the tab opens on and how classes are ordered, an unknown class, each talent's
level names and next step, and the day each earned achievement was earned."""

from __future__ import annotations

import pytest

from fabric_desktop import progress, progress_service, service
from fabric_desktop.mastery import catalog, levels
from tests.test_mastery import award_cat, lab_pass, profile
from tests.test_profile import Auth, call, plain  # noqa: F401  (plain is a fixture)

CAT = catalog.load()


def test_the_saved_sign_in_is_whose_profile_it_is_even_before_the_client_is_built(tmp_path, monkeypatch):
    monkeypatch.setattr(service.Service, "_saved_account", lambda self: {"username": "saved@contoso.example"})
    s = service.Service(client_id="x", root=tmp_path / "app")
    assert getattr(s, "_auth", None) is None
    assert s._profile_user() == "saved@contoso.example"
    s._auth = Auth("other@contoso.example")
    assert s._profile_user() == "saved@contoso.example"  # the account the app shows wins
    monkeypatch.setattr(service.Service, "_saved_account", lambda self: {})
    assert s._profile_user() == "other@contoso.example"


def test_the_tab_opens_on_the_lakehouse_warden_when_no_class_leads(plain):  # noqa: F811
    out = plain.profile_mastery()
    assert out is not None and out["class"]["id"] == "lakehouse-warden"


def test_a_class_asked_for_is_the_one_shown(plain):  # noqa: F811
    assert plain.profile_mastery("sql-runemaster")["class"]["id"] == "sql-runemaster"


def test_an_unknown_class_is_refused_by_name(plain):  # noqa: F811
    with pytest.raises(ValueError, match="no-such-class isn't a developer class"):
        plain.profile_mastery("no-such-class")


def test_classes_are_listed_by_title_not_by_id(plain):  # noqa: F811
    ids = [c["id"] for c in plain.profile_mastery()["classes"]]
    by_title = [cid for cid, _ in sorted(CAT["classes"].items(), key=lambda kv: kv[1]["title"])]
    assert ids == by_title and ids != sorted(ids)  # "SQL Runemaster" sorts before "Semantic Archmage"


def test_each_talent_names_its_levels_and_its_next_step_up_to_its_ceiling(plain):  # noqa: F811
    seen_at_ceiling = 0
    for cid in ("lakehouse-warden", "sql-runemaster"):
        out = plain.profile_mastery(cid)
        for sp in out["class"]["specializations"]:
            for n in sp["nodes"]:
                assert isinstance(n, dict) and n["title"] and n["level_name"] == levels.LEVELS[n["level"]]
                assert n["banked_name"] == (levels.LEVELS[n["banked"]] if n["banked"] else "")
                if n["level"] < n["ceiling"]:
                    assert n["next"] == levels.next_step(CAT["skills"][n["skill"]], n["level"])
                else:
                    seen_at_ceiling += 1
                    assert n["next"] == n["ceiling_reason"] and n["ceiling_reason"]
    assert seen_at_ceiling  # a skill this PC can't teach stops at 0, its ceiling


class _TinyCatalog:
    def __init__(self, cat):
        self.cat = cat

    def load(self):
        return self.cat


def test_an_earned_achievement_gives_the_day_it_was_earned_and_an_unearned_one_none(plain, monkeypatch):  # noqa: F811
    cat = award_cat({"level": 3, "talents": ["alpha.01"]}, {"level": 3, "talents": ["beta.01"]})
    monkeypatch.setattr(progress_service, "mastery_catalog", _TinyCatalog(cat))
    progress.save(plain._profile_path(), profile(lab_pass("LM-00", "2026-09-01T10:00:00+00:00")))
    out = plain.profile_mastery("test-class")
    got = {a["id"]: (a["earned"], a["earned_on"]) for a in out["class"]["achievements"]}
    assert got == {"a0": (True, "2026-09-01"), "a1": (False, None)}
    assert out["class"]["earned"] == 1


def test_nothing_earned_means_no_dates_are_worked_out(plain, monkeypatch):  # noqa: F811
    def no(*a, **k):
        raise AssertionError("earned_on is only for a class with an earned achievement")

    monkeypatch.setattr(levels, "earned_on", no)
    out = plain.profile_mastery("lakehouse-warden")
    assert out["class"]["earned"] == 0 and all(a["earned_on"] is None for a in out["class"]["achievements"])
