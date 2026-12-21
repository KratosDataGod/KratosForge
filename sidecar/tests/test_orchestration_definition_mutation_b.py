"""Pipeline definition reading and export (orchestration/definition.py) at the edges the batch 669
re-score (docs/quality/mutation/batch-669.md) showed no test checked: nesting of exactly the limit is
read and one level more is refused, a pipeline without properties keeps its name, and a changed Git
folder exported as a Git folder keeps its other files."""

from __future__ import annotations

import json

import pytest

from fabric_desktop.orchestration import DefinitionError, definition, export, load, loads
from fabric_desktop.orchestration.definition import CONTENT_PART, PLATFORM_PART, build


def _nested(levels: int) -> str:
    """A definition whose deepest list is ``levels`` objects and arrays down, counting the definition itself."""
    inner = "[" * (levels - 2) + "]" * (levels - 2)  # the definition and properties are two levels
    return '{"name": "p", "properties": {"activities": [], "annotations": ' + inner + "}}"


def test_nesting_of_exactly_the_limit_is_read():
    assert definition.MAX_NESTING == 500
    imp = loads(_nested(500))
    assert imp.pipeline.name == "p"


def test_one_level_past_the_limit_is_refused_naming_it():
    with pytest.raises(DefinitionError) as caught:
        loads(_nested(501))
    assert caught.value.code == "too_deep"
    assert str(caught.value) == "The definition is nested more than 500 levels deep."


def test_a_pipeline_without_properties_keeps_its_name():
    p = build({"name": "daily"})
    assert p.name == "daily"
    assert [e.code for e in p.problems] == ["missing_properties"]
    assert build({}, "hint").name == "hint"


def test_a_changed_git_folder_exported_as_a_git_folder_keeps_its_other_files(tmp_path):
    folder = tmp_path / "daily.DataPipeline"
    folder.mkdir()
    (folder / CONTENT_PART).write_bytes(json.dumps({"properties": {"activities": []}}).encode())
    platform = json.dumps({"metadata": {"type": "DataPipeline", "displayName": "daily"}})
    (folder / PLATFORM_PART).write_bytes(platform.encode())
    (folder / "README.md").write_bytes(b"notes")
    imp = load(folder)
    imp.pipeline.content["properties"]["description"] = "changed"
    assert imp.changed
    files = export(imp, "git_folder")
    assert sorted(files) == [PLATFORM_PART, "README.md", CONTENT_PART]
    assert files["README.md"] == "notes" and files[PLATFORM_PART] == platform
    assert json.loads(files[CONTENT_PART])["properties"]["description"] == "changed"
