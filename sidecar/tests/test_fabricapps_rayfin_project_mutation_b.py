"""More Rayfin project import (fabricapps/rayfin_project.py) tests, from a mutation run
(docs/quality/mutation/batch-718.md): the size and depth limits at their edges, the exact words and line of
each refusal, settings that aren't true or false, connectors that aren't a list, the ids and names made from
a long folder name, the template's name and the built site's folder. Reading only; nothing is changed."""

from __future__ import annotations

import pytest

from fabric_desktop.fabricapps import manifest as mf
from fabric_desktop.fabricapps import rayfin_project as rp
from tests.test_fabricapps_import import SANTA, project


def _refusal(tmp_path, yml):
    with pytest.raises(rp.ProjectError) as err:
        rp.read_project(project(tmp_path, yml))
    return str(err.value)


def _sized(size):
    head = SANTA + "# "
    return (head + "x" * (size - len(head.encode()) - 1) + "\n").encode()


def test_a_file_of_exactly_the_limit_is_read_and_one_byte_more_is_refused(tmp_path):
    root = project(tmp_path)
    yml = root / "rayfin" / "rayfin.yml"
    yml.write_bytes(_sized(256_000))
    assert rp.read_project(root)["manifest"]["identity"]["id"] == "santa-tracker"
    yml.write_bytes(_sized(256_001))
    with pytest.raises(rp.ProjectError) as err:
        rp.read_project(root)
    assert str(err.value) == "rayfin.yml is larger than 256 KB, so it wasn't read."


def _nested(levels):
    # the top mapping is one level; each [ is one more
    return "a: " + "[" * (levels - 1) + "]" * (levels - 1) + "\n"


def test_nesting_of_exactly_32_levels_is_read_and_33_is_refused(tmp_path):
    root = project(tmp_path, _nested(32))
    assert rp.read_project(root)["files"] == ["rayfin/rayfin.yml", "rayfin-template.yml"]
    (root / "rayfin" / "rayfin.yml").write_text(_nested(33), encoding="utf-8")
    with pytest.raises(rp.ProjectError) as err:
        rp.read_project(root)
    assert str(err.value) == "rayfin.yml is nested more than 32 levels deep."


def test_many_lists_side_by_side_are_not_deep(tmp_path):
    rp.read_project(project(tmp_path, "a: [" + ", ".join(["[]"] * 40) + "]\n"))


@pytest.mark.parametrize("yml, says", [
    ("name: one\nname: two\n", "rayfin.yml: line 2 gives 'name' a second time."),
    ("? [1, 2]\n: x\n", "rayfin.yml: line 1 has a key that isn't text."),
    ("base: {b: 1}\nc:\n  <<: {b: 2}\n", "rayfin.yml: line 3 uses a YAML merge key (<<), which App Studio doesn't read."),
    ("a: &x 1\n", "rayfin.yml uses YAML anchors or aliases, which App Studio doesn't read."),
    ("a: b: c\n", "rayfin.yml isn't valid YAML near line 1."),
    ("a: [\n", "rayfin.yml isn't valid YAML near line 2."),
    ("name: \x07\n", "rayfin.yml isn't valid YAML."),
])
def test_each_refusal_says_exactly_where(tmp_path, yml, says):
    assert _refusal(tmp_path, yml) == says


def test_the_templates_refusal_names_the_template_once(tmp_path):
    with pytest.raises(rp.ProjectError) as err:
        rp.read_project(project(tmp_path, SANTA, "metadata: &m {name: x}\n"))
    assert str(err.value) == "rayfin-template.yml uses YAML anchors or aliases, which App Studio doesn't read."


def test_a_setting_that_isnt_true_or_false_is_read_as_false(tmp_path):
    got = rp.read_project(project(tmp_path, SANTA.replace("  auth:\n    enabled: true", "  auth:\n    enabled: maybe", 1)))
    assert got["manifest"]["auth"]["enabled"] is False
    assert {"id": "import.not-a-flag", "level": "warning",
            "text": "services.auth.enabled isn't true or false; App Studio read it as False."} in got["findings"]


def test_connectors_that_arent_a_list_give_no_sources(tmp_path):
    got = rp.read_project(project(tmp_path, SANTA + "connectors: inventory\n"))
    assert got["manifest"]["sources"] == []
    assert "import.connectors" in [f["id"] for f in got["findings"]]


def test_a_long_folder_name_gives_the_longest_id_and_name_allowed(tmp_path):
    root = tmp_path / ("a" * 105)
    root.mkdir()
    yml = SANTA.replace("id: santa-tracker", "id: Not An Id").replace("name: santa-tracker", "name: '<x>'")
    m = rp.read_project(project(root, yml))["manifest"]
    assert m["identity"]["id"] == "a" * 63
    assert m["identity"]["name"] == "a" * 100
    assert mf.validate(m) == []


def test_a_folder_name_that_isnt_plain_ascii_gives_the_default_id(tmp_path):
    root = tmp_path / "café"
    root.mkdir()
    m = rp.read_project(project(root, SANTA.replace("id: santa-tracker", "id: Not An Id")))["manifest"]
    assert m["identity"]["id"] == "fabric-app"


def test_an_unknown_service_is_named_in_at_most_40_characters(tmp_path):
    name = "q" * 50
    got = rp.read_project(project(tmp_path, SANTA.replace("  functions:", f"  {name}:\n    enabled: true\n  functions:", 1)))
    texts = [f["text"] for f in got["findings"] if f["id"] == "import.service"]
    assert texts == [f"rayfin.yml turns on a service App Studio doesn't know yet ({'q' * 40})."]


def test_exactly_the_most_redirects_allowed_is_no_finding(tmp_path):
    uris = "".join(f"      - http://localhost:{5000 + i}\n" for i in range(mf.MAX_REDIRECTS))
    got = rp.read_project(project(tmp_path, SANTA.replace("      - http://localhost:5173\n", uris)))
    assert len(got["manifest"]["auth"]["redirect_uris"]) == mf.MAX_REDIRECTS
    assert not [f for f in got["findings"] if f["id"].startswith("import.redirect")]


@pytest.mark.parametrize("name", ["5", "Not An Id"])
def test_a_template_name_that_isnt_an_id_is_left_out(tmp_path, name):
    got = rp.read_project(project(tmp_path, SANTA, f"metadata:\n  name: {name}\n"))
    assert got["manifest"]["template"]["name"] == mf.new("app", "app")["template"]["name"]


def test_the_static_folder_is_kept_up_to_259_characters():
    assert rp._static_folder({"path": "a" * 259}) == "a" * 259
    assert rp._static_folder({"path": "a" * 260}) is None
    assert rp._static_folder({"folder": "b" * 260}) is None
