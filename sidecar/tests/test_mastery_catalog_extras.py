"""An extra exercise (beyond the exam bullets, WR-882) never makes an objective's hook count as practised."""

from __future__ import annotations

from fabric_desktop.academy import exercises, registry
from fabric_desktop.mastery import catalog


def test_an_extra_exercise_is_its_own_source_but_not_its_objectives(monkeypatch) -> None:
    pack = registry.pack_ids()[0]
    oid = registry.objectives(registry.certification(pack))[0]["id"]
    fake = [{"id": "E901", "status": "live", "class": "local_verified", "objectives": [oid], "extra": True},
            {"id": "E902", "status": "live", "class": "local_verified", "objectives": [oid]}]
    monkeypatch.setattr(exercises, "exercises", lambda p, include_drafts=False: fake if p == pack else [])
    catalog.hook_sources.cache_clear()
    try:
        got = catalog.hook_sources()
    finally:
        catalog.hook_sources.cache_clear()
    assert got[f"{pack}/E901"] == {"practice": {f"{pack}/E901"}}
    assert got[f"{pack}:{oid}"] == {"practice": {f"{pack}/E902"}}
