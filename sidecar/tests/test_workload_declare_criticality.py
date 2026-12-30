"""WR-455 (Chris tapped "Yes, build it" 2026-12-20): "Declare in the project" writes a table's criticality under
[objectives] in its entity file, through the same checks as saving the file, so the app and agents use one value.
The rest of the file is left as it was; a layout that can't be changed line by line is refused with nothing
written; the copy kept on this PC is cleared only when asked and only after the write; a declared value wins on
the workload page, with any copy still on this PC named as such; and the change is in the audit trail."""

from __future__ import annotations

import pytest

from fabric_desktop import audit
from fabric_desktop.meta import objectives
from fabric_desktop.workloads import model
from tests.test_workloads import USER, project, signed_in, svc  # noqa: F401 - fixtures


# ---- the text edit


@pytest.mark.parametrize("text, want", [
    ('name = "a"\n\n[source]\nfrom = "x"\n', 'name = "a"\n\n[source]\nfrom = "x"\n\n[objectives]\ncriticality = "high"\n'),
    ('name = "a"\n[objectives] # promise\nsuccess_rate = 99\n[load]\nmode = "x"\n',
     'name = "a"\n[objectives] # promise\ncriticality = "high"\nsuccess_rate = 99\n[load]\nmode = "x"\n'),
    ('name = "a"\n[objectives]\n  criticality = "low"  # was\nruns = 5\n',
     'name = "a"\n[objectives]\ncriticality = "high"  # was\nruns = 5\n'),  # a comment after the value stays
    ('name = "a"\n[objectives]\nruns = 5\n[load]\ncriticality = "low"\n',  # another table's key is left alone
     'name = "a"\n[objectives]\ncriticality = "high"\nruns = 5\n[load]\ncriticality = "low"\n'),
    ('name = "a"\r\n[objectives]\r\nruns = 5\r\n', 'name = "a"\r\n[objectives]\r\ncriticality = "high"\r\nruns = 5\r\n'),
    ('name = "a"', 'name = "a"\n\n[objectives]\ncriticality = "high"\n'),
])
def test_only_the_criticality_line_changes(text, want):
    assert objectives.with_criticality(text, "high") == want


@pytest.mark.parametrize("text", [
    'name = "a"\nobjectives = { runs = 3 }\n',  # an inline table
    'name = "a"\nobjectives.runs = 3\n',  # dotted keys
    'name = "a"\n[objectives]\ncriticality = """\nlow"""\n',  # a value over several lines
])
def test_a_layout_that_cant_be_changed_line_by_line_is_refused(text):
    with pytest.raises(ValueError, match="can't change line by line"):
        objectives.with_criticality(text, "high")


@pytest.mark.parametrize("text", ['\ufeffname = "a"\n', 'name = \n'])
def test_a_file_that_isnt_toml_is_refused_by_name(text):
    with pytest.raises(ValueError, match="can't be read as TOML"):
        objectives.with_criticality(text, "high")


def test_only_a_known_criticality_is_written():
    with pytest.raises(ValueError, match="criticality is one of critical, high, standard, low"):
        objectives.with_criticality('name = "a"\n', "urgent")


# ---- the workload


def entity(svc, project):  # noqa: F811
    name = sorted(project.entities)[0]
    return name, model.meta_id("proj", name), project.entities[name].path


def in_project(project, path):  # noqa: F811
    return path.relative_to(project.root).as_posix()  # as the Git page shows it


def test_declare_writes_the_file_clears_the_copy_and_the_page_shows_it_declared(svc, project):  # noqa: F811
    signed_in(svc)
    name, wid, path = entity(svc, project)
    svc.workload_assign(wid, {"criticality": "high"})
    page = svc.workload_detail(wid)
    file = in_project(project, path)
    assert page["criticality"]["source"] == "assigned" and page["criticality"]["file"] == file
    before = path.read_text(encoding="utf-8")
    out = svc.workload_declare_criticality(wid, "high")
    after = path.read_text(encoding="utf-8")
    assert after == objectives.with_criticality(before, "high")
    assert svc._project().entities[name].spec["objectives"]["criticality"] == "high"
    assert out["criticality"] == {"value": "high", "source": "declared", "where": file, "file": file}
    assert "criticality" not in svc.workload_store.assignments([wid]).get(wid, {})
    assert audit.audited("workload_declare_criticality")  # the call's own line, written where calls are dispatched
    sent = [(w["action"], w["entry"].get("target"), w["entry"].get("before"), w["entry"].get("after"))
            for w in svc.workload_store.audit_waiting()]
    assert sent[-2:] == [("declare_criticality", "criticality", "high", "high"),
                         ("assign", "criticality", "high", None)]  # the copy on this PC cleared, after the write


def test_keeping_the_copy_shows_it_as_local_and_a_different_one_isnt_used(svc, project):  # noqa: F811
    signed_in(svc)
    name, wid, _ = entity(svc, project)
    svc.workload_assign(wid, {"criticality": "low"})
    out = svc.workload_declare_criticality(wid, "critical", remove_local=False)
    assert out["criticality"]["value"] == "critical" and out["criticality"]["local"] == "low"
    assert svc.workload_store.assignments([wid])[wid]["criticality"]["value"] == "low"


def test_a_file_the_save_check_refuses_is_left_as_it_was_and_the_copy_stays(svc, project, monkeypatch):  # noqa: F811
    signed_in(svc)
    name, wid, path = entity(svc, project)
    svc.workload_assign(wid, {"criticality": "high"})
    first, rest = path.read_text(encoding="utf-8").split("\n", 1)
    path.write_text(f"{first}\nobjectives.runs = 3\n{rest}", encoding="utf-8")  # dotted keys: still a valid file
    svc._wl_records = None
    before = path.read_bytes()
    with pytest.raises(ValueError, match="can't change line by line"):
        svc.workload_declare_criticality(wid, "high")
    assert path.read_bytes() == before
    assert svc.workload_store.assignments([wid])[wid]["criticality"]["value"] == "high"


def test_only_a_metadata_table_and_a_known_value(svc, project):  # noqa: F811
    signed_in(svc)
    svc.notebooks.save("Daily load", [{"type": "code", "source": "x = 1"}])
    with pytest.raises(ValueError, match="Only a table in a metadata project"):
        svc.workload_declare_criticality(model.notebook_id("Daily load"), "high")
    _, wid, _ = entity(svc, project)
    with pytest.raises(ValueError, match="criticality is one of"):
        svc.workload_declare_criticality(wid, "urgent")


def test_a_declared_owner_names_its_file(svc, project):  # noqa: F811
    name, wid, path = entity(svc, project)
    owner = svc.workload_detail(wid)["owners"]["technical_owner"]
    assert owner["source"] == "declared" and owner["where"] == in_project(project, path)


@pytest.mark.parametrize("newline", ["\r\n", "\n"])
def test_the_file_keeps_its_own_line_endings(svc, project, newline):  # noqa: F811
    signed_in(svc)
    _, wid, path = entity(svc, project)
    text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))
    svc._wl_records = None
    svc.workload_declare_criticality(wid, "high")
    after = path.read_bytes().decode("utf-8")
    assert after == objectives.with_criticality(text, "high").replace("\n", newline)  # one line added, nothing else


def test_a_file_named_differently_from_its_table_is_refused(svc, project):  # noqa: F811
    signed_in(svc)
    name, wid, path = entity(svc, project)
    moved = path.with_name("renamed.toml")
    path.rename(moved)
    svc._wl_records = None
    before = moved.read_bytes()
    with pytest.raises(ValueError, match=r"a file named differently from the table.*Rename the file"):
        svc.workload_declare_criticality(wid, "high")
    assert moved.read_bytes() == before and not path.exists()  # no second file


def test_a_table_of_another_project_is_refused(svc, project, monkeypatch):  # noqa: F811
    signed_in(svc)
    _, wid, path = entity(svc, project)
    svc.workload_detail(wid)  # the page was read while this project was open
    from fabric_desktop import workload_service
    monkeypatch.setattr(workload_service.mesh_mod, "project_name", lambda p: "another")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="isn't in the metadata project that's open"):
        svc.workload_declare_criticality(wid, "high")
    assert path.read_bytes() == before
