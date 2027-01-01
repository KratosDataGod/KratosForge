"""WR-1272: semantic link (sempy) and semantic-link-labs work only in Fabric. Validate says so and points
at Runs on, instead of reporting them like a package this PC is missing."""
import pytest

from fabric_desktop import validate


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


def _packages(source, runs_on="pc"):
    found = validate.check([{"type": "code", "source": source}], None, runs_on, {})["findings"]
    return [f for f in found if f["code"] in {"fabric_only", "package_missing_pc", "package_unknown_fabric"}]


@pytest.mark.parametrize("source, module", [
    ("import sempy.fabric as fabric\nfabric.list_datasets()", "sempy"),
    ("from sempy import fabric\nfabric.evaluate_dax('SM_Gold', 'EVALUATE ROW(\"x\", 1)')", "sempy"),
    ("import sempy_labs as labs\nlabs.run_model_bpa('SM_Gold')", "sempy_labs"),
    ("from sempy_labs.tom import connect_semantic_model", "sempy_labs"),
])
def test_semantic_link_is_fabric_only_and_points_at_runs_on(source, module):
    [f] = _packages(source)
    assert (f["severity"], f["code"], f["title"], f["fix"], f["cell"]) == (
        "error", "fabric_only", f"{module} runs only in Fabric", "Set Runs on to Fabric.", 1)
    assert "only" in f["text"] and "Fabric" in f["text"]


@pytest.mark.parametrize("runs_on, severity, fix", [("pc", "error", "Set Runs on to Fabric."),
                                                    (None, "warning", "Set Runs on to Fabric."),
                                                    ("fabric", "info", "")])
def test_how_serious_depends_on_runs_on(runs_on, severity, fix):
    [f] = _packages("import sempy.fabric as fabric", runs_on)
    assert (f["severity"], f["fix"]) == (severity, fix)


def test_semantic_link_labs_says_to_install_it_in_fabric():
    [f] = _packages("import sempy_labs")
    assert "%pip install semantic-link-labs" in f["text"]
    [f] = _packages("import sempy")
    assert "Fabric Runtime 1.2 and later include it." in f["text"]


def test_both_in_one_notebook_give_one_finding_each():
    assert [f["title"] for f in _packages("import sempy.fabric as fabric\nimport sempy_labs as labs")] == [
        "sempy runs only in Fabric", "sempy_labs runs only in Fabric"]


def test_an_optional_import_gives_no_finding():
    assert _packages("try:\n    import sempy.fabric as fabric\nexcept ImportError:\n    fabric = None") == []


def test_a_package_that_just_isnt_installed_is_reported_as_before():
    assert [f["code"] for f in _packages("import nosuchpkg_xyz")] == ["package_missing_pc", "package_unknown_fabric"]


def test_semantic_link_labs_in_fabric_warns_until_the_notebook_installs_it():
    # Fabric doesn't include semantic-link-labs, so a Fabric run without %pip fails at the import.
    [f] = _packages("import sempy_labs as labs", "fabric")
    assert (f["severity"], f["fix"]) == ("warning", "Add %pip install semantic-link-labs to the notebook.")
    cells = [{"type": "code", "source": "%pip install semantic-link-labs==0.17.1"},
             {"type": "code", "source": "import sempy_labs as labs"}]
    [f] = [f for f in validate.check(cells, None, "fabric", {})["findings"] if f["code"] == "fabric_only"]
    assert (f["severity"], f["fix"]) == ("info", "")


def test_semantic_link_in_fabric_is_info_without_pip():
    [f] = _packages("import sempy.fabric as fabric", "fabric")
    assert (f["severity"], f["fix"]) == ("info", "")
