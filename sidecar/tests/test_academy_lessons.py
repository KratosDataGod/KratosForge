"""WR-762: academy_catalog carries Learn's live lessons (title, kind, minutes, done on this PC), and
academy_exercise its Read first lessons from the exercise's prerequisites. Finishing one is practice only."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import progress
from fabric_desktop.academy import exercises, readiness, registry
from fabric_desktop.academy_service import AcademyMixin
from fabric_desktop.learn import content


class _Svc(AcademyMixin):
    def __init__(self, root):
        self.root = root

    def _profile_path(self):
        return self.root / "profile.json"


@pytest.fixture
def svc(tmp_path):
    return _Svc(tmp_path)


def _finished(svc, mid):
    p = progress.empty()
    p["evidence"].append({"id": f"module.complete:{mid}:v1", "type": "module.complete", "ref": {"source": "learn", "id": mid, "revision": "v1"}})
    svc._profile_path().write_text(json.dumps(p), encoding="utf-8")


def test_the_catalog_lists_live_lessons_with_titles_and_nothing_done_yet(svc):
    les = svc.academy_catalog()["lessons"]
    live = {m["id"] for m in content.modules(include_drafts=False)}
    assert set(les) == live and "LM-12" in les
    assert les["LM-12"] == {"title": "Incremental loads: a watermark that misses nothing", "kind": "module", "minutes": 20, "done": False}
    assert les["LAB-03"]["kind"] == "lab"
    drafts = {m["id"] for m in content.modules()} - live
    assert not drafts & set(les)


def test_a_lesson_finished_on_this_pc_reads_done_but_proves_nothing(svc):
    before = readiness.readiness(progress.load(svc._profile_path()), "dp-700")
    _finished(svc, "LM-12")
    assert svc.academy_catalog()["lessons"]["LM-12"]["done"] is True
    after = readiness.readiness(progress.load(svc._profile_path()), "dp-700")
    state = lambda r: {o["id"]: o["state"] for o in r["objectives"]}  # noqa: E731
    assert state(after) == state(before)


def test_every_lesson_an_objective_names_is_in_the_catalog(svc):
    les = svc.academy_catalog()["lessons"]
    for o in registry.objectives(registry.certification("dp-700")):
        for m in o.get("lessons") or []:
            assert m in les, (o["id"], m)


def test_an_exercise_lists_its_read_first_lessons_in_order(svc):
    view = svc.academy_exercise("dp-700", "E22")
    assert [r["id"] for r in view["read_first"]] == [m for m in exercises.get("dp-700", "E22")["prerequisites"]
                                                    if m in svc.academy_catalog()["lessons"]]
    assert view["read_first"][0] == {"id": "LM-11", "title": "MERGE: update, insert and delete in one step", "kind": "module",
                                     "minutes": view["read_first"][0]["minutes"], "done": False}
