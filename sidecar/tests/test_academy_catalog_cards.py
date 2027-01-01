"""ACP-07: Path > Choose a certification (board 11). One card per shipped pack, planned ones included but never
opened; counts come from the packs and the learner's readiness; a planned pack's detail lists its objectives word
for word with the skills it shares, both ways, and whether the learner proved them in the other pack."""

from __future__ import annotations

import pytest

from fabric_desktop import audit, server
from fabric_desktop.academy import catalog, registry
from fabric_desktop.academy_service import METHODS, AcademyMixin


def test_cards_cover_every_pack_in_order():
    cards = catalog.certifications()
    assert [c["id"] for c in cards] == ["dp-600", "dp-700", "dbx-de-associate", "dp-900", "pl-300"]
    assert [c["state"] for c in cards] == ["live", "live", "draft", "planned", "planned"]
    by = {c["id"]: c for c in cards}
    assert by["dp-700"]["objectives"] == 49 and by["dp-700"]["exercises"] >= 102 and by["dp-700"]["questions"] >= 574
    assert by["dp-700"]["code"] == "DP-700" and by["dbx-de-associate"]["code"] is None
    assert by["dp-600"]["exercises"] >= 124 and by["dp-600"]["questions"] >= 792 and by["dp-600"]["code"] == "DP-600"
    for pid in ("pl-300", "dp-900"):
        assert by[pid]["exercises"] == by[pid]["questions"] == by[pid]["proved"] == 0
    for pid in ("dp-600", "pl-300", "dp-900"):
        assert by[pid]["verified_on"] == "2026-12-03" and by[pid]["lifecycle"] == "active"
    assert by["dp-600"]["objectives"] == 41 and by["dp-600"]["shared_with"] == {"dp-700": 13, "pl-300": 7}
    assert by["dp-600"]["renewal"] == "yearly_assessment" and by["dp-900"]["renewal"] == "none"
    # Links count both ways: DP-700 names none itself, but DP-600 and PL-300 name it.
    assert by["dp-700"]["shared_with"]["dp-600"] == 13


def test_proved_counts_only_the_packs_own_objectives():
    cards = {c["id"]: c for c in catalog.certifications({"dp-700": {"1.3.1", "1.1.1", "9.9.9"}, "dp-600": {"1.1.1"}})}
    assert cards["dp-700"]["proved"] == 2
    assert cards["dp-600"]["proved"] == 1          # the caller decides; the service only passes learner packs


def test_detail_lists_objectives_and_shared_skills_both_ways():
    d = catalog.detail("dp-600", {"dp-700": {"1.3.1"}})
    assert d["state"] == "live" and d["hours_estimate"]["low"] == 60 and d["hours_estimate"]["high"] == 120
    assert [(x["id"], len(x["objectives"])) for x in d["domains"]] == [("1", 11), ("2", 18), ("3", 12)]
    first = d["domains"][0]["objectives"][0]
    assert first["id"] == "1.1.1" and first["text"] == "Implement workspace-level access controls"
    assert first["shared"] == [{"pack": "dp-700", "objective": "1.3.1", "proved": True}]
    links = [s for dm in d["domains"] for o in dm["objectives"] for s in o["shared"]]
    assert sum(s["pack"] == "dp-700" for s in links) == 13 and sum(s["pack"] == "pl-300" for s in links) == 7
    assert not any(s["proved"] for s in links if s["pack"] == "pl-300")
    assert d["source_url"].startswith("https://learn.microsoft.com/")
    # The reverse link is found from the other side.
    back = catalog.detail("dp-700")
    o = next(o for dm in back["domains"] for o in dm["objectives"] if o["id"] == "1.3.1")
    assert {"pack": "dp-600", "objective": "1.1.1", "proved": False} in o["shared"]
    assert {f'{s["pack"]}:{s["objective"]}' for s in o["shared"]} == set(registry.shared("dp-700", "1.3.1"))


def test_detail_refuses_an_unknown_pack():
    for bad in ("nope", "../dp-700", ""):
        with pytest.raises(ValueError):
            catalog.detail(bad)


def test_a_damaged_pack_is_left_out_not_fatal(monkeypatch):
    real = registry.certification

    def broken(pid, *a, **k):
        if pid == "pl-300":
            raise ValueError("damaged")
        return real(pid, *a, **k)

    monkeypatch.setattr(registry, "certification", broken)
    assert "pl-300" not in [c["id"] for c in catalog.certifications()]
    with pytest.raises(ValueError, match="can't be read"):
        catalog.detail("pl-300")


class _Svc(AcademyMixin):
    def __init__(self, tmp_path):
        self.root = tmp_path

    def _profile_path(self):
        return self.root / "profile.json"


def test_service_reads_only_and_survives_a_pack_without_readiness(tmp_path, monkeypatch):
    assert {"academy_certifications", "academy_certification"} <= METHODS <= server.METHODS
    assert not audit.audited("academy_certifications") and not audit.audited("academy_certification")
    out = _Svc(tmp_path).academy_certifications()["certifications"]
    assert out[0]["id"] == "dp-600" and out[0]["proved"] == 0
    assert _Svc(tmp_path).academy_certification("dp-600")["objectives"] == 41

    from fabric_desktop.academy import readiness

    def fails(profile, pid):
        raise RuntimeError("boom")

    monkeypatch.setattr(readiness, "readiness", fails)
    assert [c["proved"] for c in _Svc(tmp_path).academy_certifications()["certifications"]] == [0] * 5
    assert list(tmp_path.iterdir()) == []                # nothing written


def _cert(pid, *objs):
    return {"id": pid, "domains": [{"id": "1", "title": "D", "weight": {"min": 1, "max": 2},
                                    "objectives": [{"id": oid, "text": oid, "shared": links} for oid, links in objs]}]}


def test_a_link_to_another_pack_never_lands_on_the_same_id_here():
    # Objective ids like 1.1 repeat across packs: C naming B:1.1 is not a link to A:1.1.
    certs = {"a": _cert("a", ("1.1", [])), "b": _cert("b", ("1.1", [])), "c": _cert("c", ("2.1", ["b:1.1"]))}
    assert catalog._shared_links("a", certs["a"], certs) == {}
    assert catalog._shared_links("b", certs["b"], certs) == {"1.1": ["c:2.1"]}
    assert catalog._shared_links("c", certs["c"], certs) == {"2.1": ["b:1.1"]}


def test_a_damaged_exercises_file_still_shows_the_card(monkeypatch):
    from fabric_desktop.academy import exercises

    def broken(pid, *a, **k):
        raise ValueError("damaged")

    monkeypatch.setattr(exercises, "exercises", broken)
    cards = {c["id"]: c for c in catalog.certifications()}
    assert cards["dp-700"]["exercises"] == 0 and cards["dp-700"]["state"] == "draft"


def test_a_refused_pack_id_is_not_echoed_in_full():
    with pytest.raises(ValueError) as e:
        catalog.detail("x" * 5000)
    assert len(str(e.value)) < 120
