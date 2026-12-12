"""deploy_preview.py from a targeted mutation run on #3843 (WR-529); see docs/quality/mutation/batch-818.md.

The diff caps, the binary sniff at 8000 bytes, JSON diffs, the dependency edges and their guards, the
order's self-edge rule, the logical-id and secret checks, and how findings are ranked and counted. Items
are built in memory; no Fabric is reached and nothing is written."""

from __future__ import annotations

import json

from fabric_desktop import deploy_preview as dp
from fabric_desktop.deploy_source import SourceItem, Target
from tests.module_time import own_time

WS = "11111111-2222-3333-4444-555555555555"
DEV_WS = "99999999-2222-3333-4444-555555555555"
NB_ID = "bbbbbbbb-0000-0000-0000-000000000002"
MISSING = "ffffffff-0000-0000-0000-000000000009"


def _nb(name: str, files: dict[str, bytes], kind: str = "Notebook", folder: str = "", logical: str = "") -> SourceItem:
    return SourceItem(kind, name, logical or f"lid-{name}", folder or f"{name}.{kind}", files)


def _meta(lakehouse: str, workspace: str) -> bytes:
    return (f'# META {{"dependencies": {{"lakehouse": {{"default_lakehouse": "{lakehouse}", '
            f'"default_lakehouse_workspace_id": "{workspace}"}}}}}}\n').encode()


def _compare(source: dict[str, bytes], workspace: dict[str, bytes]) -> dict:
    target = Target(WS, "w", [{"id": NB_ID, "type": "Notebook", "displayName": "nb"}])
    return dp.compare([_nb("nb", source)], target, lambda _i: workspace)["items"][0]


# ------------------------------------------------------------------ diffs


def test_a_diff_one_line_over_the_cap_says_one_more_line():
    new = "".join(f"l{i}\n" for i in range(398)).encode()  # 3 header lines + 398 = 401
    out = dp._diff("a.py", None, new)
    assert len(out) == 401 and out[-1] == "… 1 more lines" and out[-2] == "+l396"
    exact = dp._diff("a.py", None, "".join(f"l{i}\n" for i in range(397)).encode())
    assert len(exact) == 400 and exact[-1] == "+l396"


def test_the_total_cap_starts_after_exactly_20000_lines():
    body = "".join(f"l{i}\n" for i in range(397)).encode()  # each file's diff is exactly 400 lines
    files = {f"f{n:02}.py": body for n in range(51)}
    target = Target(WS, "w", [{"id": NB_ID, "type": "Notebook", "displayName": "nb"}])
    row = dp.compare([_nb("nb", files)], target, lambda _i: {})["items"][0]
    assert all(len(row["diffs"][f"f{n:02}.py"]) == 400 for n in range(50))
    assert row["diffs"]["f50.py"] == ["(diff not shown, because the preview's diffs are already long)"]


def test_diff_context_is_two_lines():
    old = b"a\nb\nc\nd\ne\nf\ng\n"
    new = b"a\nb\nc\nX\ne\nf\ng\n"
    assert dp._diff("a.py", old, new) == ["--- workspace", "+++ source", "@@ -2,5 +2,5 @@", " b", " c", "-d", "+X", " e", " f"]


def test_json_diffs_are_indented_by_two_sorted_and_keep_accents():
    out = dp._diff("a.json", b'{"b": 1, "a": "x"}', '{"b": 2, "a": "é"}'.encode())
    assert out[3:] == [' {', '-  "a": "x",', '-  "b": 1', '+  "a": "é",', '+  "b": 2', ' }']


def test_a_nul_at_byte_8000_is_still_text():
    text = b"x" * 8000 + b"\0" + b"\nmore\n"
    assert dp._diff("a.py", None, text)  # only the first 8000 bytes are sniffed
    # line endings alone are no change for text
    assert _compare({"a.py": text}, {"a.py": text.replace(b"\n", b"\r\n")})["state"] == "same"
    assert dp._norm("a.py", text) == text.rstrip(b"\n")


# ------------------------------------------------------------------ compare


def test_binary_parts_that_differ_are_changed():
    assert _compare({"a.bin": b"\0\1"}, {"a.bin": b"\0\2"})["state"] == "changed"
    assert _compare({"a.bin": b"\0\1"}, {"a.bin": b"\0\1"})["state"] == "same"


def test_json_parts_compare_by_value():
    assert _compare({"a.json": b'{"a": 1}'}, {"a.json": b'{"a": 2}'})["state"] == "changed"
    assert _compare({"a.json": b'{"a": 1, "b": 2}'}, {"a.json": b'{\n  "b": 2,\n  "a": 1\n}'})["state"] == "same"


# ------------------------------------------------------------------ dependencies


def _deps(items: list[SourceItem], target_items: list[dict] | None = None) -> dict:
    return dp.dependencies(items, Target(WS, "kf_test", target_items or []))


def test_an_empty_lakehouse_is_no_dependency_even_in_another_workspace():
    out = _deps([_nb("nb", {"notebook-content.py": _meta("", DEV_WS)})])
    assert out == {"edges": [], "findings": []}


def test_only_notebook_content_is_read_for_a_lakehouse():
    out = _deps([_nb("nb", {"README.md": _meta(MISSING, DEV_WS)})])
    assert out["findings"] == []
    out = _deps([_nb("nb", {"notebook-content.py": _meta(MISSING, DEV_WS)})])
    assert [f["id"] for f in out["findings"]] == ["dep.other-workspace"]


def test_a_nul_at_byte_8000_still_reads_the_lakehouse():
    meta = _meta(MISSING, WS)
    raw = meta + b"x" * (8000 - len(meta)) + b"\0"
    assert raw.index(b"\0") == 8000
    out = _deps([_nb("nb", {"notebook-content.py": raw})])
    assert [f["id"] for f in out["findings"]] == ["dep.missing"]


def _pipe(name: str, nb, workspace=WS, kind: str = "DataPipeline", rel: str = "pipeline-content.json") -> SourceItem:
    doc = {"properties": {"activities": [{"type": "TridentNotebook",
                                          "typeProperties": {"notebookId": nb, "workspaceId": workspace}}]}}
    return _nb(name, {rel: json.dumps(doc).encode()}, kind=kind)


def test_a_notebook_id_that_isnt_a_guid_is_no_finding():
    assert _deps([_pipe("pl", "lid-unknown")]) == {"edges": [], "findings": []}
    assert [f["id"] for f in _deps([_pipe("pl", MISSING)])["findings"]] == ["dep.missing"]


def test_an_empty_notebook_id_is_skipped():
    assert _deps([_pipe("pl", "", DEV_WS)]) == {"edges": [], "findings": []}


def test_only_pipelines_have_activities():
    assert _deps([_pipe("x", MISSING, kind="Notebook", rel="other.json")])["findings"] == []


def test_activities_come_only_from_activity_lists():
    assert dp._activities({"parameters": [{"x": 1}], "activities": [{"a": 1}]}) == [{"a": 1}]


def _report(name: str, path: str) -> SourceItem:
    return _nb(name, {"definition.pbir": json.dumps({"datasetReference": {"byPath": {"path": path}}}).encode()}, kind="Report")


def test_an_empty_model_path_is_skipped():
    assert _deps([_report("r", "")]) == {"edges": [], "findings": []}


def test_a_report_model_in_the_workspace_is_found_by_its_name():
    out = _deps([_report("r", "../sm.SemanticModel")], [{"id": NB_ID, "type": "SemanticModel", "displayName": "sm"}])
    assert out == {"edges": [{"item": "r.Report", "needs": "sm.SemanticModel", "kind": "semantic model",
                              "where": "in the workspace"}], "findings": []}


def test_a_model_in_a_subfolder_is_found_by_its_folder_name():
    model = _nb("sm", {"definition.pbism": b"{}"}, kind="SemanticModel", folder="sub/sm.SemanticModel")
    out = _deps([_report("r", "../sm.SemanticModel"), model])
    assert out["findings"] == [] and out["edges"][0]["where"] == "deployed first"


# ------------------------------------------------------------------ order, checks, preview


def test_a_self_edge_is_ignored_in_the_order():
    a, b = _nb("a", {}), _nb("b", {})
    assert dp.order([a, b], [{"item": "a.Notebook", "needs": "a.Notebook"}]) == ["a.Notebook", "b.Notebook"]


def test_logical_id_warning_only_for_items_without_one():
    with_id = _nb("p", {})
    without = SourceItem("Notebook", "n", "", "n.Notebook", {})
    out = dp.checks([with_id, without])
    assert [(f["id"], f["where"]) for f in out] == [("check.logical-id", "n.Notebook/.platform")]


def test_a_secret_finding_names_its_line():
    raw = b'x = 1\nconn = "Server=x;Password=Hunter2Secret!"\n'  # pragma: allowlist secret (test value)
    out = [f for f in dp.checks([_nb("n", {"notebook-content.py": raw})]) if f["id"] == "check.secret"]
    assert out and all(f["where"] == "n.Notebook/notebook-content.py:2" for f in out)


def test_errors_come_first_and_are_counted():
    bad = SourceItem("DataPipeline", "p", "", "p.DataPipeline", {"a.json": b"{not json", "b.json": b"[1,"})
    prepared = {"items": [bad], "findings": [], "environment": "TEST", "parameter_file": "", "replacements": []}
    out = dp.preview(prepared, Target(WS, "w", []), lambda _i: {})
    assert [f["id"] for f in out["findings"]] == ["check.json", "check.json", "check.logical-id"]
    assert out["errors"] == 2 and out["ready"] is False


def test_an_item_whose_needs_are_met_waits_only_for_them():
    a, b, c = _nb("a", {}), _nb("b", {}), _nb("c", {})
    assert dp.order([a, b, c], [{"item": "a.Notebook", "needs": "c.Notebook"}]) == ["b.Notebook", "c.Notebook", "a.Notebook"]


def test_a_pipeline_notebook_in_another_workspace_is_an_error():
    assert [f["id"] for f in _deps([_pipe("pl", NB_ID, DEV_WS)])["findings"]] == ["dep.other-workspace"]


def test_a_token_before_a_nul_at_byte_8000_is_found():
    raw = b'id = "$items.Lakehouse.lh.$id"\n' + b"x" * (8000 - 31) + b"\0"
    assert len(raw) == 8001 and raw[8000:] == b"\0"
    assert "check.token" in {f["id"] for f in dp.checks([_nb("n", {"notebook-content.py": raw})])}


def test_one_line_left_in_the_total_cap_still_shows_a_diff(monkeypatch):
    monkeypatch.setattr(dp, "MAX_TOTAL_DIFF_LINES", 1)
    row = _compare({"a.py": b"new\n"}, {"a.py": b"old\n"})
    assert row["diffs"]["a.py"][-1] == "+new"


def test_the_definition_deadline_is_inclusive(monkeypatch):
    monkeypatch.setattr(own_time(monkeypatch, dp), "monotonic", lambda: 100.0)
    monkeypatch.setattr(dp, "DEFINITION_SECONDS", 0.0)
    assert _compare({"a.py": b"x"}, {"a.py": b"x"})["state"] == "same"
