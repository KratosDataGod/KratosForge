"""dax_lab wiring (WR-890, files in grading/<id>/dax_lab/ as WR-891 ships them): the exercise side of daxlab.py, and how exercises.py and registry.py treat
EXTERNAL VERIFIED. Nothing here runs Power BI Desktop: self_test grades recorded results."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fabric_desktop.academy import daxlab, daxspec, exercises, registry

QUERY = "EVALUATE SUMMARIZECOLUMNS('Date'[Year], \"Sales\", [Total Sales])"
WRONG_A = "EVALUATE SUMMARIZECOLUMNS('Date'[Year], \"Sales\", [Total Cost])"
WRONG_B = "EVALUATE ROW(\"Sales\", [Total Sales])"
EXPECTED = {"columns": ["Date[Year]", "[Sales]"], "rows": [[2025, 100.0], [2026, 120.5]]}


def _ex(**kw: object) -> dict:
    return {"id": "E89", "adapter": "dax_lab", "class": "external_verified",
            "validation": [{"kind": "result_matches"}], **kw}


def _write(path: Path, doc: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


@pytest.fixture()
def pack(tmp_path: Path) -> tuple[Path, Path]:
    grading = tmp_path / "packs" / "dp-600" / "grading" / "E89"
    dax = grading / "dax_lab"
    _write(dax / "model" / "Lab.pbip", {"version": "1.0"})
    _write(dax / "model" / "Lab.SemanticModel" / "definition" / "roles" / "Region managers.tmdl", "role 'Region managers'\n")
    _write(dax / "expected.json", EXPECTED)
    _write(dax / "starter.dax", "EVALUATE\n")
    _write(dax / "solution.dax", QUERY)
    _write(dax / "wrong-cost.dax", WRONG_A)
    _write(dax / "wrong-total.dax", WRONG_B)
    _write(dax / "recorded.json", {
        "solution.dax": {**EXPECTED, "engine_version": "2.140"},
        "wrong-cost.dax": {"columns": EXPECTED["columns"], "rows": [[2025, 60.0], [2026, 70.0]], "engine_version": "2.140"},
        "wrong-total.dax": {"columns": ["[Sales]"], "rows": [[220.5]], "engine_version": "2.140"},
    })
    return tmp_path, grading


def _recorded(grading: Path) -> dict:
    return json.loads((grading / "dax_lab" / "recorded.json").read_text(encoding="utf-8"))


def test_a_complete_exercise_has_no_problems(pack: tuple[Path, Path]) -> None:
    root, grading = pack
    assert daxspec.problems("E89", grading, _ex(), root) == []


def test_self_test_passes_the_solution_and_fails_every_wrong_query(pack: tuple[Path, Path]) -> None:
    _, grading = pack
    out = daxspec.self_test(grading, _ex())
    assert out["solution"]["passed"] is True
    assert set(out["wrong"]) == {"wrong-cost.dax", "wrong-total.dax"}
    assert not any(r["passed"] for r in out["wrong"].values())


def test_a_wrong_query_that_passes_shows_in_self_test(pack: tuple[Path, Path]) -> None:
    _, grading = pack
    rec = _recorded(grading)
    rec["wrong-cost.dax"] = {**EXPECTED, "engine_version": "2.140"}
    _write(grading / "dax_lab" / "recorded.json", rec)
    assert daxspec.self_test(grading, _ex())["wrong"]["wrong-cost.dax"]["passed"] is True


def test_the_lab_is_the_one_pbip_in_model(pack: tuple[Path, Path]) -> None:
    _, grading = pack
    dax = grading / "dax_lab"
    assert daxspec.lab_path(dax).name == "Lab.pbip"
    _write(dax / "model" / "Other.pbip", {})
    with pytest.raises(ValueError, match="one .pbip, not 2"):
        daxspec.lab_path(dax)


def test_a_missing_model_is_a_problem(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="needs the lab's Power BI project"):
        daxspec.lab_path(tmp_path)


def test_a_model_reached_through_a_link_is_refused(pack: tuple[Path, Path], tmp_path: Path) -> None:
    _, grading = pack
    outside = tmp_path / "elsewhere"
    _write(outside / "secret.tmdl", "x")
    try:
        (grading / "dax_lab" / "model" / "Linked").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this PC can't make links")
    with pytest.raises(ValueError, match="through a link"):
        daxspec.lab_path(grading / "dax_lab")


def test_a_model_with_too_many_files_is_refused(pack: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    _, grading = pack
    monkeypatch.setattr(daxspec, "MAX_MODEL_FILES", 2)
    with pytest.raises(ValueError, match="over 2 files"):
        daxspec.lab_path(grading / "dax_lab")


def test_problems_name_each_missing_part(tmp_path: Path) -> None:
    grading = tmp_path / "grading" / "E89"
    (grading / "dax_lab").mkdir(parents=True)
    text = "\n".join(daxspec.problems("E89", grading, _ex(), tmp_path))
    for part in ("Power BI project at dax_lab/model/", "starter.dax", "expected.json", "solution.dax",
                 "two planted wrong queries", "recorded.json"):
        assert part in text


def test_class_check_and_reload_after_are_checked(pack: tuple[Path, Path]) -> None:
    root, grading = pack
    bad = _ex(**{"class": "local_verified", "validation": [{"kind": "schema_matches"}], "reload_after": "yes"})
    text = "\n".join(daxspec.problems("E89", grading, bad, root))
    assert "EXTERNAL VERIFIED" in text and "result_matches only" in text and "reload_after" in text
    assert any("result_matches only" in p for p in daxspec.problems("E89", grading, _ex(validation=["x"]), root))


def test_a_query_daxlab_would_refuse_is_a_problem(pack: tuple[Path, Path]) -> None:
    root, grading = pack
    _write(grading / "dax_lab" / "wrong-write.dax", "SELECT 1")
    rec = _recorded(grading)
    rec["wrong-write.dax"] = {"columns": ["x"], "rows": [[1]]}
    _write(grading / "dax_lab" / "recorded.json", rec)
    text = "\n".join(daxspec.problems("E89", grading, _ex(), root))
    assert "wrong-write.dax isn't a DAX query" in text


def test_recorded_needs_a_result_for_every_query(pack: tuple[Path, Path]) -> None:
    root, grading = pack
    rec = _recorded(grading)
    del rec["wrong-total.dax"]
    _write(grading / "dax_lab" / "recorded.json", rec)
    assert any("no result for wrong-total.dax" in p for p in daxspec.problems("E89", grading, _ex(), root))


# ---- row-level security cases (E10)

CASES = {"columns": ["[Sales]"], "ordered": True, "tolerance": 1e-6, "cases": [
    {"role": "Region managers", "user": "ana@harbor.example", "rows": [[1050.0]]},
    {"role": "Region managers", "user": "ben@harbor.example", "rows": [[1585.0]]},
    {"role": "Region managers", "user": "cho@harbor.example", "rows": [[None]]}]}


def _case_runs(values: list) -> dict:
    return {"cases": [{"role": c["role"], "user": c["user"], "columns": ["[Sales]"], "rows": [[v]], "engine_version": "2.160"}
                      for c, v in zip(CASES["cases"], values, strict=True)]}


@pytest.fixture()
def rls(pack: tuple[Path, Path]) -> tuple[Path, Path]:
    root, grading = pack
    dax = grading / "dax_lab"
    _write(dax / "expected.json", CASES)
    _write(dax / "recorded.json", {"solution.dax": _case_runs([1050.0, 1585.0, None]),
                                   "wrong-cost.dax": _case_runs([1050.0, 1050.0, None]),
                                   "wrong-total.dax": _case_runs([2635.0, 2635.0, 2635.0])})
    return root, grading


def test_cases_check_out_and_self_test(rls: tuple[Path, Path]) -> None:
    root, grading = rls
    assert daxspec.problems("E10", grading, _ex(), root) == []
    out = daxspec.self_test(grading, _ex())
    assert out["solution"]["passed"] and not any(r["passed"] for r in out["wrong"].values())
    detail = out["wrong"]["wrong-cost.dax"]["results"][0]["detail"]
    assert detail.startswith("Run as Region managers as ben@harbor.example:") and "1585" not in detail


def test_a_case_role_the_model_doesnt_define_is_a_problem(rls: tuple[Path, Path]) -> None:
    root, grading = rls
    doc = json.loads(json.dumps(CASES))
    doc["cases"][0]["role"] = "Auditors"
    _write(grading / "dax_lab" / "expected.json", doc)
    text = "\n".join(daxspec.problems("E10", grading, _ex(), root))
    assert "role 'Auditors', which the lab model doesn't define" in text


@pytest.mark.parametrize(("case", "says"), [
    ({"role": "Region managers;Data Source=evil", "rows": [[1]]}, "role name can't be used"),
    ({"user": "ana@harbor.example", "rows": [[1]]}, "role name can't be used"),
    ({"role": "Region managers", "user": "not an email", "rows": [[1]]}, "test user name can't be used"),
    ({"role": "Region managers", "rows": [[1, 2]]}, "row 1 has 2 values"),
])
def test_case_problems(case: dict, says: str) -> None:
    assert any(says in p for p in daxspec.table_problems("e", {"columns": ["[Sales]"], "cases": [case]}))


def test_cases_shape_rules() -> None:
    assert any("rows or cases, not both" in p for p in daxspec.table_problems("e", {"columns": ["a"], "rows": [], "cases": [{"role": "R", "rows": []}]}))
    assert any("cases lists 1 to" in p for p in daxspec.table_problems("e", {"columns": ["a"], "cases": []}))


def test_recorded_cases_must_follow_expected(rls: tuple[Path, Path]) -> None:
    root, grading = rls
    rec = _recorded(grading)
    rec["wrong-cost.dax"]["cases"][1]["user"] = "cho@harbor.example"
    rec["wrong-total.dax"] = {"columns": ["[Sales]"], "rows": [[1]]}
    _write(grading / "dax_lab" / "recorded.json", rec)
    text = "\n".join(daxspec.problems("E10", grading, _ex(), root))
    assert "wrong-cost.dax case 2 ran as another role or user" in text and "wrong-total.dax needs cases" in text


def test_grade_counts_runs() -> None:
    run = daxlab.QueryResult(["[Sales]"], [[1050.0]], "2.160")
    assert not daxspec.grade([run], CASES)["passed"]
    assert not daxspec.grade([run, run], EXPECTED)["passed"]


@pytest.mark.parametrize(("doc", "says"), [
    ([], "isn't an object"),
    ({"columns": [], "rows": []}, "needs columns"),
    ({"columns": ["a"], "rows": "x"}, "needs rows"),
    ({"columns": ["a", "b"], "rows": [[1]]}, "row 1 has 1 values"),
    ({"columns": ["a"], "rows": [[{"x": 1}]]}, "every value"),
    ({"columns": ["a"], "rows": [[1]], "tolerance": 2}, "tolerance"),
    ({"columns": ["a"], "rows": [[1]], "tolerance": True}, "tolerance"),
])
def test_table_problems(doc: object, says: str) -> None:
    assert any(says in p for p in daxspec.table_problems("t", doc))


def test_oversized_json_is_refused(pack: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root, grading = pack
    monkeypatch.setattr(daxspec, "MAX_JSON_BYTES", 10)
    text = "\n".join(daxspec.problems("E89", grading, _ex(), root))
    assert "expected rows at grading/E89/dax_lab/expected.json (over 0 MB)" in text


def test_prediction_must_be_true(pack: tuple[Path, Path]) -> None:
    root, grading = pack
    assert any("prediction is true" in p for p in daxspec.problems("E89", grading, _ex(prediction="yes"), root))
    assert any("quiz.json" in p for p in daxspec.problems("E89", grading, _ex(prediction=True), root))


def test_completes_needs_every_check_passed_on_a_whole_result() -> None:
    whole = daxlab.QueryResult(["a"], [[1]], "2.140")
    cut = daxlab.QueryResult(["a"], [[1]], "2.140", truncated=True)
    ok = {"results": [{"kind": "result_matches", "passed": True}]}
    assert daxspec.completes(ok, [whole]) and daxspec.completes(ok, [whole, whole])
    assert not daxspec.completes(ok, [whole, cut])
    assert not daxspec.completes(ok, [])
    assert not daxspec.completes({"results": []}, [whole])
    assert not daxspec.completes({"results": [{"kind": "result_matches", "passed": False}]}, [whole])
    assert not daxspec.completes({"results": [{"kind": "assessment", "passed": True}]}, [whole])


def test_external_verified_label_and_strength() -> None:
    assert exercises.LABELS["external_verified"] == "EXTERNAL VERIFIED"
    assert exercises.STRENGTH["simulated"] < exercises.STRENGTH["external_verified"] < exercises.STRENGTH["local_verified"]
    assert "dax_lab" in exercises.ADAPTERS and "dax_lab" not in exercises.EXECUTING
    assert exercises.ADAPTER_CHECKS["dax_lab"] == ("result_matches",)
    assert "external_verified" in registry.CLASSES and "external_verified" not in registry.PLATFORM_CLASSES


def test_external_verified_never_completes_a_platform_required_objective() -> None:
    for platform, plat in registry.PLATFORMS.items():
        objective = {plat["required"]: True}
        assert not exercises.completes(objective, "external_verified", platform)
        assert exercises.completes(objective, plat["verified"], platform)


def test_external_verified_completes_a_local_objective_it_reaches() -> None:
    plat = registry.PLATFORMS[registry.DEFAULT_PLATFORM]
    assert exercises.completes({plat["required"]: False, "best_local": "simulated"}, "external_verified")
    assert not exercises.completes({plat["required"]: False, "best_local": "local_verified"}, "external_verified")
    assert exercises.completes({plat["required"]: False, "best_local": "external_verified"}, "external_verified")


def test_a_platform_verified_class_still_never_counts_for_another_platform() -> None:
    names = list(registry.PLATFORMS)
    if len(names) < 2:
        pytest.skip("one platform")
    a, b = registry.PLATFORMS[names[0]], registry.PLATFORMS[names[1]]
    assert not exercises.completes({b["required"]: False, "best_local": "simulated"}, a["verified"], names[1])


def test_best_local_may_be_external_verified() -> None:
    plat = registry.PLATFORMS[registry.DEFAULT_PLATFORM]
    o = {"text": "t", "competency": "c", "best_local": "external_verified", "status": "live", plat["required"]: False}
    assert not any("best_local" in p for p in registry._objective_problems(o, "x", set(), set(), plat))


def test_a_linked_dax_lab_folder_is_refused(pack: tuple[Path, Path], tmp_path: Path) -> None:
    _, grading = pack
    other = tmp_path / "other"
    (grading / "dax_lab").rename(other)
    try:
        (grading / "dax_lab").symlink_to(other, target_is_directory=True)
    except OSError:
        pytest.skip("this PC can't make links")
    with pytest.raises(ValueError, match="not a link"):
        daxspec.lab_path(grading / "dax_lab")
