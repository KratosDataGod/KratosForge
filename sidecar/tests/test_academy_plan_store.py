"""ACP-07 WR-757: the study plan kept on this PC (academy/planstore.py) and its engine calls. Only ids, dates and
numbers are kept; on load every field is checked, titles come from the shipped pack, an unpublished exercise is
dropped and a file that doesn't pass reads as no plan."""

from __future__ import annotations

import datetime as dt
import json
import types

import pytest

from fabric_desktop import academy_service, audit, progress, server
from fabric_desktop.academy import planstore, readiness
from fabric_desktop.academy_service import METHODS, AcademyMixin

TODAY = dt.date.today()


class _FrozenDate(dt.date):
    @classmethod
    def today(cls):
        return TODAY


@pytest.fixture(autouse=True)
def _frozen_today(monkeypatch):
    """The service reads the date when it is called and this module reads it once, at import: pin the service
    to the same day, so a run that crosses midnight doesn't compare two different days."""
    monkeypatch.setattr(academy_service, "dt", types.SimpleNamespace(date=_FrozenDate))


def _in(days):
    return (TODAY + dt.timedelta(days=days)).isoformat()


class _Svc(AcademyMixin):
    def __init__(self, root):
        self.root = root

    def _profile_path(self):
        return self.root / "profile.json"


@pytest.fixture
def svc(tmp_path):
    return _Svc(tmp_path)


def _doc(**kw):
    r = readiness.readiness(progress.empty(), "dp-700")
    return planstore.make(r, "dp-700", today=TODAY.isoformat(), hours_per_week=kw.pop("hours", 6), **kw)


def test_methods_are_served_reads_unaudited_writes_audited():
    assert {"academy_plan", "academy_plan_make", "academy_plan_remove"} <= METHODS <= server.METHODS
    assert not audit.audited("academy_plan")
    assert audit.audited("academy_plan_make") and audit.audited("academy_plan_remove")


def test_make_keep_show_and_remove(svc, tmp_path):
    assert svc.academy_plan("dp-700") == {"plan": None, "passed": [], "today": TODAY.isoformat()}
    out = svc.academy_plan_make("dp-700", 6, target=_in(49))
    plan = out["plan"]
    assert plan["settings"] == {"hours_per_week": 6, "target": _in(49), "template": None, "made": TODAY.isoformat()}
    assert len(plan["weeks"]) == 7 and not plan["fits"] and plan["unplanned"]
    first = plan["weeks"][0]["items"][0]
    assert set(first) == {"kind", "exercise", "objective", "title", "mode", "class", "minutes"} and first["title"]
    stored = json.loads((tmp_path / "academy" / "plans" / "dp-700.json").read_text(encoding="utf-8"))
    assert "title" not in json.dumps(stored["weeks"]) and stored["schema"] == planstore.SCHEMA
    assert svc.academy_plan("dp-700")["plan"] == plan
    fit = svc.academy_plan_make("dp-700", plan["hours_per_week_to_fit"], target=_in(49))["plan"]
    assert fit["fits"] and fit["weeks"][-1]["items"][0]["kind"] == "practice_exam"
    assert svc.academy_plan_remove("dp-700") == {"removed": True}
    assert svc.academy_plan_remove("dp-700") == {"removed": False}
    assert svc.academy_plan("dp-700")["plan"] is None


def test_templates_and_self_paced(svc):
    assert len(svc.academy_plan_make("dp-700", 8, template="14")["plan"]["weeks"]) == 2
    sp = svc.academy_plan_make("dp-700", 8, template="self_paced")["plan"]
    assert sp["self_paced"] and sp["settings"]["template"] == "self_paced"


@pytest.mark.parametrize(("kwargs", "words"), [
    ({"hours_per_week": 6, "target": _in(800)}, "two years"),
    ({"hours_per_week": 6, "target": _in(-1)}, "after today"),
    ({"hours_per_week": 6, "target": "soon"}, "soon"),
    ({"hours_per_week": 0, "template": "7"}, "hours_per_week"),
    ({"hours_per_week": True, "template": "7"}, "hours_per_week"),
    ({"hours_per_week": 6, "template": "8"}, "template"),
    ({"hours_per_week": 6}, "target date or a template"),
])
def test_bad_settings_are_refused_and_nothing_is_written(svc, tmp_path, kwargs, words):
    with pytest.raises(ValueError, match=words):
        svc.academy_plan_make("dp-700", **kwargs)
    assert not (tmp_path / "academy").exists()


@pytest.mark.parametrize("pid", ["dp-600", "nope", "../dp-700", "dp-700/../x"])
def test_planned_or_unknown_packs_are_refused(svc, tmp_path, pid):
    for call in (lambda: svc.academy_plan(pid), lambda: svc.academy_plan_make(pid, 6, template="7"),
                 lambda: svc.academy_plan_remove(pid)):
        with pytest.raises(ValueError):
            call()
    assert not (tmp_path / "academy").exists()


def test_an_edited_file_never_puts_its_own_words_on_screen(svc, tmp_path):
    doc = _doc(target=_in(30))
    doc["weeks"][0]["items"].insert(0, {"kind": "exercise", "exercise": "E01", "objective": "1.1.1", "title": "<img src=x>"})
    doc["weeks"][0]["items"].append({"kind": "exercise", "exercise": "E999", "objective": "1.1.1"})   # not published
    doc["weeks"][0]["items"].append({"kind": "exercise", "exercise": "../E01", "objective": "1.1.1"})
    doc["uncovered"] = ["1.1.1", "<b>", 7]
    planstore.save(tmp_path, doc)
    plan = svc.academy_plan("dp-700")["plan"]
    items = plan["weeks"][0]["items"]
    assert items[0]["title"] != "<img src=x>" and items[0]["exercise"] == "E01"
    assert all(i.get("exercise") not in ("E999", "../E01") for i in items)
    assert plan["uncovered"] == ["1.1.1"] and plan["note"]


@pytest.mark.parametrize("damage", [
    lambda d: d.update(schema="other"), lambda d: d.update(pack="dbx-de-associate"),
    lambda d: d.update(weeks="x"), lambda d: d.update(weeks=[]), lambda d: d["weeks"][0].update(start="soon"),
    lambda d: d["weeks"][0].update(minutes=-1), lambda d: d["weeks"][0].update(minutes=True),
    lambda d: d["weeks"][0]["items"].append({"kind": "run_this"}), lambda d: d["weeks"][0]["items"].append("E01"),
    lambda d: d["settings"].update(hours_per_week=500), lambda d: d["settings"].update(template="7"),
    lambda d: d.update(unplanned="E01"), lambda d: d.update(unplanned=[1]), lambda d: d.update(days=10 ** 9),
    lambda d: d.update(hours_per_week_to_fit="lots"), lambda d: d["weeks"][0].update(items=[{"kind": "exercise"}] * 501),
    lambda d: d["settings"].update(target=None, template="8"), lambda d: d.update(weeks=d["weeks"] * 30),
])
def test_a_file_that_doesnt_pass_reads_as_no_plan(svc, tmp_path, damage):
    doc = _doc(target=_in(30))
    damage(doc)
    planstore.save(tmp_path, doc)
    assert svc.academy_plan("dp-700")["plan"] is None


def test_a_file_that_isnt_json_is_set_aside(svc, tmp_path):
    p = planstore.path(tmp_path, "dp-700")
    p.parent.mkdir(parents=True)
    p.write_text("{not json", encoding="utf-8")
    assert svc.academy_plan("dp-700")["plan"] is None
    assert not p.exists()


def test_passed_exercises_are_ticked(svc, tmp_path, monkeypatch):
    real = readiness.readiness

    def with_pass(profile, pid):
        r = real(profile, pid)
        r["objectives"][0]["measures"]["guided"] = ["dp-700/E01"]
        return r

    monkeypatch.setattr(readiness, "readiness", with_pass)
    assert svc.academy_plan("dp-700")["passed"] == ["E01"]


@pytest.mark.parametrize("pid", ["../x", "dp-600", "nope", "dp-700/../dp-700"])
def test_the_plan_path_itself_refuses_planned_unknown_and_traversal_ids(tmp_path, pid):
    with pytest.raises(ValueError):
        planstore.path(tmp_path, pid)


def test_an_exercise_no_longer_published_is_dropped(svc, tmp_path, monkeypatch):
    doc = _doc(target=_in(30))
    first = next(i for i in doc["weeks"][0]["items"] if i["kind"] == "exercise")["exercise"]
    planstore.save(tmp_path, doc)
    real = planstore.exercises.exercises

    def drafted(pid, *a, **k):
        return [{**e, "status": "draft"} if e["id"] == first else e for e in real(pid, *a, **k)]

    monkeypatch.setattr(planstore.exercises, "exercises", drafted)
    plan = svc.academy_plan("dp-700")["plan"]
    assert first not in {i.get("exercise") for w in plan["weeks"] for i in w["items"]}
    assert plan["weeks"][0]["items"]


def test_fits_is_true_only_when_it_says_true(svc, tmp_path):
    doc = _doc(target=_in(30))
    doc["fits"] = "yes"
    planstore.save(tmp_path, doc)
    assert svc.academy_plan("dp-700")["plan"]["fits"] is False
