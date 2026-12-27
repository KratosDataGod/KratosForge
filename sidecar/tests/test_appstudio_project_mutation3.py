"""Mutation tests for App Studio project folders (appstudio/project.py) that add kills to main's
test_appstudio_project_mutation.py: a zip member outside the project's own paths, a specification on
disk that no longer validates, and the 64 MB zip limit at its edge. Found by tools/mutate.py."""

import io
import json
import zipfile

import pytest

from fabric_desktop.appstudio import project
from fabric_desktop.appstudio.project import ProjectError
from fabric_desktop.appstudio.spec import SpecError
from tests.test_appstudio import sales

SET_TITLE = [{"op": "set", "id": "c_rev", "field": "title", "value": "Total revenue"}]
MB = 1024 * 1024


@pytest.fixture
def folder(tmp_path):
    return project.create(tmp_path, "Sales", sales())


def test_a_change_to_a_specification_that_no_longer_validates_is_refused_even_one_that_would_fix_it(folder):
    spec = json.loads((folder / project.SPEC).read_text(encoding="utf-8"))
    [rev] = [c for page in spec["pages"] for c in page["components"] if c["id"] == "c_rev"]
    rev["title"] = "password=hunter2xyz"  # pragma: allowlist secret
    (folder / project.SPEC).write_text(json.dumps(spec), encoding="utf-8")
    assert not project.open_project(folder)["valid"]
    with pytest.raises(SpecError):
        project.change(folder, SET_TITLE)
    assert not (folder / project.HISTORY).exists()


def test_only_a_projects_own_paths_are_taken_from_a_zip():
    for name in ("../app.json", "/app.json", "versions\\0001.json", "versions/../app.json", "other.json"):
        assert project._member_ok(name) is False, name
    assert project._member_ok("versions/0001.json") is True


def test_a_zip_of_64_mb_is_read_and_one_byte_more_is_refused(tmp_path):
    def zipped(size):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(project.HISTORY, b"\n" * size)
        return buf.getvalue()

    with pytest.raises(ProjectError, match="no app.json or kfapp.json"):
        project.import_(zipped(64 * MB), tmp_path)
    with pytest.raises(ProjectError, match="larger than an App Studio project"):
        project.import_(zipped(64 * MB + 1), tmp_path)
