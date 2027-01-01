"""Pack fill-in templates (packs/<pack>/templates/<Tid>/, WR-882 ``templates`` ids): what registry.problems()
checks, and that an exercise's template ids resolve."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fabric_desktop.academy import registry

CERT = {"platform": "fabric", "domains": [{"id": "1", "skills": [{"id": "1.1", "objectives": [{"id": "1.1.1"}]}]}]}


def _template(d: Path, **kw: object) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "README.md").write_text("# Fill me in\n", encoding="utf-8")
    doc = {"schema": registry.TEMPLATE_SCHEMA, "id": d.name, "title": "A template", "objectives": ["1.1.1"],
           "files": ["README.md"], "sources": ["https://learn.microsoft.com/en-us/power-bi/x"],
           "label": "Native local: a document you fill in", **kw}
    (d / "template.json").write_text(json.dumps(doc), encoding="utf-8")
    return d


def _problems(pack: Path) -> list[str]:
    return registry._template_problems("p", pack, CERT)


def test_shipped_templates_check_out() -> None:
    assert [p for p in registry.problems() if "template" in p] == []


def test_a_good_template_has_no_problems(tmp_path: Path) -> None:
    d = _template(tmp_path / "templates" / "T37")
    (d / "skeleton").mkdir()
    (d / "skeleton" / ".gitignore").write_text(".pbi/localSettings.json\n", encoding="utf-8")
    json_doc = json.loads((d / "template.json").read_text(encoding="utf-8"))
    json_doc["files"].append("skeleton/.gitignore")
    (d / "template.json").write_text(json.dumps(json_doc), encoding="utf-8")
    assert _problems(tmp_path) == []
    assert registry.template_ids(tmp_path) == {"T37"}


def test_any_native_local_label_that_says_what_it_is(tmp_path: Path) -> None:
    _template(tmp_path / "templates" / "T07", label="Native local: TMDL files you copy into a Power BI project")
    assert _problems(tmp_path) == []


def test_no_templates_folder_is_fine(tmp_path: Path) -> None:
    assert _problems(tmp_path) == [] and registry.template_ids(tmp_path) == set()


@pytest.mark.parametrize(("change", "says"), [
    ({"schema": "x"}, "schema is"),
    ({"id": "T38"}, "doesn't match its folder"),
    ({"title": " "}, "needs a title"),
    ({"label": "Verified"}, "label is"),
    ({"label": "Native local: "}, "label is"),
    ({"label": "Native local: LOCAL VERIFIED"}, "label is"),
    ({"label": "Native local: " + "x" * 100}, "label is"),
    ({"objectives": []}, "objectives lists"),
    ({"objectives": ["9.9.9"]}, "objective 9.9.9 isn't in the certification"),
    ({"sources": ["https://example.com/a"]}, "sources lists learn.microsoft.com"),
    ({"files": []}, "files lists 1 to"),
    ({"files": ["README.md", "README.md"]}, "files lists 1 to"),
    ({"files": ["../README.md"]}, "is a path inside its folder"),
    ({"files": ["/etc/passwd"]}, "is a path inside its folder"),
    ({"files": ["C:/x.md"]}, "is a path inside its folder"),
    ({"files": ["README.md", "gone.md"]}, "file gone.md is missing"),
])
def test_template_problems(tmp_path: Path, change: dict, says: str) -> None:
    _template(tmp_path / "templates" / "T37", **change)
    assert any(says in p for p in _problems(tmp_path)), _problems(tmp_path)


def test_unlisted_big_and_binary_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    d = _template(tmp_path / "templates" / "T37", files=["README.md", "blob.bin"])
    (d / "blob.bin").write_bytes(b"\xff\xfe\x00")
    (d / "stray.md").write_text("x", encoding="utf-8")
    text = "\n".join(_problems(tmp_path))
    assert "blob.bin isn't UTF-8 text" in text and "stray.md isn't listed in files" in text
    monkeypatch.setattr(registry, "MAX_TEMPLATE_BYTES", 4)
    assert any("README.md is over" in p for p in _problems(tmp_path))


def test_links_are_refused(tmp_path: Path) -> None:
    d = _template(tmp_path / "templates" / "T37", files=["README.md", "link.md"])
    outside = tmp_path / "outside.md"
    outside.write_text("secret", encoding="utf-8")
    try:
        (d / "link.md").symlink_to(outside)
    except OSError:
        pytest.skip("this PC can't make links")
    assert any("link.md is reached through a link" in p for p in _problems(tmp_path))


def test_a_linked_templates_folder_is_refused_and_ships_nothing(tmp_path: Path) -> None:
    real = _template(tmp_path / "elsewhere" / "T37").parent
    pack = tmp_path / "pack"
    pack.mkdir()
    try:
        (pack / "templates").symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("this PC can't make links")
    assert _problems(pack) == ["p: templates/ is a folder, not a link"]
    assert registry.template_ids(pack) == set()


def test_a_linked_template_folder_is_refused(tmp_path: Path) -> None:
    real = _template(tmp_path / "elsewhere" / "T37")
    (tmp_path / "templates").mkdir()
    try:
        (tmp_path / "templates" / "T37").symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("this PC can't make links")
    assert any("templates/ holds only folders named by template id" in p for p in _problems(tmp_path))


def test_only_template_folders_sit_in_templates(tmp_path: Path) -> None:
    (tmp_path / "templates" / "notes").mkdir(parents=True)
    assert any("only folders named by template id" in p for p in _problems(tmp_path))
    (tmp_path / "templates" / "notes").rmdir()
    (tmp_path / "templates" / "T37").mkdir()
    assert any("template.json can't be read" in p for p in _problems(tmp_path))


def test_forge_block_templates_are_the_data_prep_range() -> None:
    assert registry.FORGE_TEMPLATES[0] == "T23" and registry.FORGE_TEMPLATES[-1] == "T36" and len(registry.FORGE_TEMPLATES) == 14


def test_an_exercise_may_name_a_template_its_pack_ships(monkeypatch: pytest.MonkeyPatch) -> None:
    from fabric_desktop.academy import exercises
    pack = "dp-700"
    eid = exercises.ids(pack)[0]
    cert = registry.certification(pack)
    ex = exercises.get(pack, eid)
    folder = registry.ROOT / pack / "exercises" / eid
    base = exercises._exercise_problems(pack, folder, ex, cert, registry.ROOT)
    named = {**ex, "templates": ["T37", "T25"]}
    assert any("template T37 isn't in" in p for p in exercises._exercise_problems(pack, folder, named, cert, registry.ROOT))
    monkeypatch.setattr(registry, "template_ids", lambda pack_folder: {"T37"})
    assert exercises._exercise_problems(pack, folder, named, cert, registry.ROOT) == base
