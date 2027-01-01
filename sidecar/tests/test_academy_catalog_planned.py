"""WR-761: academy_catalog names the planned packs (id and title only) for the header's certification picker,
which lists them as coming; they still never open."""

from __future__ import annotations

import pytest

from fabric_desktop.academy import registry
from fabric_desktop.academy_service import AcademyMixin


class _Svc(AcademyMixin):
    def __init__(self, root):
        self.root = root

    def _profile_path(self):   # the catalog also reads Learn progress for its lessons (WR-762)
        return self.root / "profile.json"


def test_the_catalog_lists_planned_packs_by_name_only(tmp_path):
    cat = _Svc(tmp_path).academy_catalog()
    learner = {p["pack"]["id"] for p in cat["packs"]}
    planned = {p["id"] for p in cat["planned"]}
    assert planned == set(registry.pack_ids()) - set(registry.learner_pack_ids()) and planned
    assert not planned & learner
    for p in cat["planned"]:
        assert set(p) == {"id", "title"} and p["title"] == registry.certification(p["id"])["title"]


def test_a_planned_pack_listed_as_coming_still_never_opens(tmp_path):
    for p in _Svc(tmp_path).academy_catalog()["planned"]:
        with pytest.raises(ValueError, match="planned"):
            registry.learner_pack(p["id"])
