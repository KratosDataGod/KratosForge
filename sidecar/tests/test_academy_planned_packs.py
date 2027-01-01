"""ACP-02: DP-600, PL-300 and DP-900 as planned packs. Their objectives are Microsoft's words, read on
2026-12-03; a planned pack is never shown to a learner; the catalog fields and shared competencies are checked;
and the study guide check reads a weighted domain heading one level down (PL-300's "Model the data")."""

from __future__ import annotations

import json
import shutil

import pytest

from fabric_desktop.academy import exercises, guide_check, registry
from fabric_desktop.academy_exam_service import AcademyExamMixin
from fabric_desktop.academy_service import AcademyMixin

PLANNED = {"dp-600": (41, "2026-10-19", [(25, 30), (45, 50), (25, 30)]),
           "pl-300": (78, "2026-04-20", [(25, 30), (25, 30), (25, 30), (15, 20)]),
           "dp-900": (30, "2026-07-21", [(25, 30), (20, 25), (15, 20), (25, 30)])}

# Packs that started planned and are now published in Preview: their study guide checks still hold.
PUBLISHED = {"dp-600"}

# Each pack's skill areas and objective counts, from the study guide (Microsoft Learn, read 2026-12-03).
SHAPE = {"dp-600": {"1.1": 5, "1.2": 6, "2.1": 5, "2.2": 9, "2.3": 4, "3.1": 7, "3.2": 5},
         "pl-300": {"1.1": 4, "1.2": 3, "1.3": 10, "2.1": 5, "2.2": 8, "2.3": 3, "3.1": 11, "3.2": 13, "3.3": 6,
                    "4.1": 9, "4.2": 6},
         "dp-900": {"1.1": 3, "1.2": 3, "1.3": 2, "1.4": 3, "2.1": 4, "2.2": 2, "3.1": 3, "3.2": 2, "4.1": 3,
                    "4.2": 2, "4.3": 3}}

# A few objectives word for word, so a slip in the words is caught apart from the snapshot hash.
SPOT = {("dp-600", "3.1.4"): "Write calculations that use DAX variables and functions, such as iterators, table "
                             "filtering, windowing, and information functions",
        ("dp-600", "3.2.4"): "Choose between Direct Lake on OneLake and Direct Lake on SQL analytics endpoint",
        ("pl-300", "1.1.3"): "Choose between DirectLake, DirectQuery, and Import",
        ("pl-300", "3.2.12"): "Design and configure Power BI reports for accessibility",
        ("dp-900", "2.2.1"): "Describe the Azure SQL family of products, including Azure SQL Database, Azure SQL "
                             "Managed Instance, and SQL Server on Azure Virtual Machines"}


@pytest.mark.parametrize("pid", sorted(PLANNED))
def test_each_planned_pack_follows_its_study_guide(pid):
    count, version, weights = PLANNED[pid]
    cert = registry.certification(pid)
    published = pid in PUBLISHED
    assert (registry.pack(pid)["status"] == registry.PLANNED) is not published
    assert cert["version"] == cert["source"]["effective"] == version
    assert cert["verified_on"] == cert["source"]["read"] == "2026-12-03"
    assert [(d["weight"]["min"], d["weight"]["max"]) for d in cert["domains"]] == weights
    objs = registry.objectives(cert)
    assert len(objs) == count
    shape: dict[str, int] = {}
    for o in objs:
        shape[o["skill"]] = shape.get(o["skill"], 0) + 1
    assert shape == SHAPE[pid]
    assert cert["source"]["snapshot_sha256"] == registry.snapshot(cert)
    if published:  # a Preview pack: every objective is covered and every listed exercise is live
        assert all(o["status"] == "covered" and o["exercises"] for o in objs)
        status = {e["id"]: e["status"] for e in exercises.exercises(pid)}
        assert all(status.get(x) == "live" for o in objs for x in o["exercises"] + o.get("extras", []))
    else:
        assert all(o["status"] == "planned" for o in objs)
        assert all(o["exercises"] == [] == o.get("extras", []) for o in objs)
    assert all(bool(o["gaps"]) == o["fabric_required"] for o in objs)
    assert all(d.startswith("https://learn.microsoft.com/") for o in objs for d in o["docs"])
    assert "estimate" in cert["hours_estimate"]["note"]


def test_spot_checked_words():
    for (pid, oid), text in SPOT.items():
        assert registry.objective(registry.certification(pid), oid)["text"] == text


def test_planned_packs_stay_out_of_a_learners_sight(tmp_path):
    assert registry.learner_pack_ids() == ["dbx-de-associate", "dp-600", "dp-700"]
    for pid in sorted(set(PLANNED) - PUBLISHED):
        with pytest.raises(ValueError, match="planned"):
            registry.learner_pack(pid)

    class Svc(AcademyExamMixin):
        def __init__(self, root):
            self.root = root

    with pytest.raises(ValueError, match="planned"):
        Svc(tmp_path).academy_exam_home("dp-900")
    with pytest.raises(ValueError, match="planned"):
        Svc(tmp_path).academy_exam_start("pl-300", "practice")


def test_planned_packs_have_no_readiness_and_export_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("fabric_desktop.known_folders.export_folder", lambda: tmp_path / "Downloads")

    class Svc(AcademyMixin):
        def _profile_path(self):
            return tmp_path / "profile.json"

    for pid in sorted(set(PLANNED) - PUBLISHED):
        with pytest.raises(ValueError, match="planned"):
            Svc().academy_readiness(pid)
        with pytest.raises(ValueError, match="planned"):
            Svc().academy_readiness_export(pid)
    assert not (tmp_path / "Downloads").exists()
    assert Svc().academy_readiness("dp-700")["objectives"]


def test_shared_competencies_link_both_ways():
    assert "dp-700:1.3.1" in registry.shared("dp-600", "1.1.1")
    both = registry.shared("dp-700", "1.3.1")
    assert {"dp-600:1.1.1", "pl-300:4.2.1"} <= set(both)
    assert "pl-300:1.1.3" in registry.shared("dp-600", "3.1.1")


@pytest.fixture
def broken(tmp_path):
    """Copy the packs, apply a change to one pack's certification.json, and return the problems."""
    def make(pid, change, pack_change=None):
        root = tmp_path / "packs"
        if root.exists():
            shutil.rmtree(root)
        shutil.copytree(registry.ROOT, root, ignore=shutil.ignore_patterns("exercises", "grading", "questions"))
        # Without exercises the live packs would fail for that reason alone; keep only the pack under test.
        for other in registry.pack_ids(root):
            if other != pid:
                shutil.rmtree(root / other)
        path = root / pid / "certification.json"
        cert = json.loads(path.read_text(encoding="utf-8"))
        change(cert)
        path.write_text(json.dumps(cert), encoding="utf-8")
        if pack_change:
            p = json.loads((root / pid / "pack.json").read_text(encoding="utf-8"))
            pack_change(p)
            (root / pid / "pack.json").write_text(json.dumps(p), encoding="utf-8")
        return registry.problems(root)
    return make


def _first(cert):
    return cert["domains"][0]["skills"][0]["objectives"][0]


def test_a_copied_planned_pack_alone_is_clean(broken):
    assert broken("dp-900", lambda c: None) == []


def test_a_planned_pack_objective_must_say_planned(broken):
    assert any("status is planned" in p for p in broken("dp-900", lambda c: _first(c).update(status="covered")))


def test_a_draft_pack_still_needs_exercises(broken):
    got = broken("dp-900", lambda c: None, lambda p: p.update(status="draft"))
    assert any("needs at least one exercise" in p for p in got)
    assert any("needs the validators" in p for p in got)


@pytest.mark.parametrize("change, words", [
    (lambda c: c.update(credential_type="badge"), "credential_type is one of"),
    (lambda c: c.update(credential=""), "credential is the certification's name"),
    (lambda c: c.update(lifecycle={"state": "retired"}), "gives lifecycle.date"),
    (lambda c: c.update(lifecycle={"state": "gone"}), "lifecycle.state is one of"),
    (lambda c: c.update(renewal="monthly"), "renewal is one of"),
    (lambda c: c.update(verified_on="03/12/2026"), "verified_on is YYYY-MM-DD"),
    (lambda c: c.update(hours_estimate={"low": 30, "high": 15, "note": "estimate"}), "low first"),
    (lambda c: c.update(hours_estimate={"low": 15, "high": 30}), "not the vendor's"),
    (lambda c: _first(c).update(shared=["dp-700"]), "like dp-700:1.3.1"),
    (lambda c: _first(c).update(shared=["dp-900:1.1.2"]), "another pack's objective"),
    (lambda c: _first(c).update(shared=["dp-700:9.9.9"]), "doesn't exist"),
])
def test_catalog_fields_and_links_are_checked(broken, change, words):
    assert any(words in p for p in broken("dp-900", change))


def test_a_retired_certification_with_its_date_is_fine(broken):
    assert broken("dp-900", lambda c: c.update(lifecycle={"state": "retired", "date": "2027-01-31"})) == []


def test_a_weighted_h4_is_read_as_a_domain():
    page = ("<h2>Skills measured as of April 20, 2026</h2>"
            "<h3>Prepare the data (25–30%)</h3><h4>Get or connect to data</h4><ul><li>Create and modify parameters</li></ul>"
            "<h4>Model the data (25–30%)</h4><h4>Design and implement a data model</h4>"
            "<ul><li>Create a common date table</li></ul><h2>Study resources</h2>")
    got = guide_check.extract(page)["domains"]
    assert [(d["title"], [s["title"] for s in d["skills"]]) for d in got] == [
        ("Prepare the data", ["Get or connect to data"]), ("Model the data", ["Design and implement a data model"])]
