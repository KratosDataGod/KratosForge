"""dax_lab wiring (WR-890): the exercise side of daxlab.py, and how exercises.py and registry.py treat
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
    return {"id": "E89", "adapter": "dax_lab", "class": "external_verified", "lab": "E89/Sales.pbip",
            "validation": [{"kind": "result_matches"}], **kw}


def _write(path: Path, doc: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


@pytest.fixture()
def pack(tmp_path: Path) -> tuple[Path, Path]:
    folder = tmp_path / "packs" / "dp-600"
    _write(folder / "labs" / "E89" / "Sales.pbip", {"version": "1.0"})
    grading = folder / "grading" / "E89"
    _write(grading / "expected.json", EXPECTED)
    _write(grading / "solution.dax", QUERY)
    _write(grading / "wrong-cost.dax", WRONG_A)
    _write(grading / "wrong-total.dax", WRONG_B)
    _write(grading / "recorded.json", {
        "solution.dax": {**EXPECTED, "engine_version": "2.140"},
        "wrong-cost.dax": {"columns": EXPECTED["columns"], "rows": [[2025, 60.0], [2026, 70.0]], "engine_version": "2.140"},
        "wrong-total.dax": {"columns": ["[Sales]"], "rows": [[220.5]], "engine_version": "2.140"},
    })
    return folder, grading


def test_a_complete_exercise_has_no_problems(pack: tuple[Path, Path]) -> None:
    folder, grading = pack
    assert daxspec.problems("E89", folder, grading, _ex(), folder.parent) == []


def test_self_test_passes_the_solution_and_fails_every_wrong_query(pack: tuple[Path, Path]) -> None:
    _, grading = pack
    out = daxspec.self_test(grading, _ex())
    assert out["solution"]["passed"] is True
    assert set(out["wrong"]) == {"wrong-cost.dax", "wrong-total.dax"}
    assert not any(r["passed"] for r in out["wrong"].values())


def test_a_wrong_query_that_passes_shows_in_self_test(pack: tuple[Path, Path]) -> None:
    _, grading = pack
    rec = json.loads((grading / "recorded.json").read_text(encoding="utf-8"))
    rec["wrong-cost.dax"] = {**EXPECTED, "engine_version": "2.140"}
    _write(grading / "recorded.json", rec)
    assert daxspec.self_test(grading, _ex())["wrong"]["wrong-cost.dax"]["passed"] is True


@pytest.mark.parametrize("lab", ["../E89/Sales.pbip", "/E89/Sales.pbip", "E89/Sales.pbix", "E89/./Sales.pbip", "", None])
def test_lab_must_be_a_pbip_under_labs(pack: tuple[Path, Path], lab: object) -> None:
    folder, _ = pack
    with pytest.raises(ValueError):
        daxspec.lab_path(folder, lab)


def test_lab_must_exist(pack: tuple[Path, Path]) -> None:
    folder, _ = pack
    with pytest.raises(ValueError, match="missing"):
        daxspec.lab_path(folder, "E90/Other.pbip")


def test_lab_through_a_link_is_refused(pack: tuple[Path, Path], tmp_path: Path) -> None:
    folder, _ = pack
    outside = tmp_path / "elsewhere"
    _write(outside / "Sales.pbip", {})
    try:
        (folder / "labs" / "Linked").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this PC can't make links")
    with pytest.raises(ValueError, match="link"):
        daxspec.lab_path(folder, "Linked/Sales.pbip")


def test_problems_name_each_missing_part(tmp_path: Path) -> None:
    folder = tmp_path / "packs" / "dp-600"
    grading = folder / "grading" / "E89"
    grading.mkdir(parents=True)
    text = "\n".join(daxspec.problems("E89", folder, grading, _ex(), tmp_path))
    for part in ("lab E89/Sales.pbip is missing", "expected.json", "solution.dax", "two planted wrong queries", "recorded.json"):
        assert part in text


def test_class_check_and_reload_after_are_checked(pack: tuple[Path, Path]) -> None:
    folder, grading = pack
    bad = _ex(**{"class": "local_verified", "validation": [{"kind": "schema_matches"}], "reload_after": "yes"})
    text = "\n".join(daxspec.problems("E89", folder, grading, bad, folder.parent))
    assert "EXTERNAL VERIFIED" in text and "result_matches only" in text and "reload_after" in text


def test_a_query_daxlab_would_refuse_is_a_problem(pack: tuple[Path, Path]) -> None:
    folder, grading = pack
    _write(grading / "wrong-write.dax", "SELECT 1")
    rec = json.loads((grading / "recorded.json").read_text(encoding="utf-8"))
    rec["wrong-write.dax"] = {"columns": ["x"], "rows": [[1]]}
    _write(grading / "recorded.json", rec)
    text = "\n".join(daxspec.problems("E89", folder, grading, _ex(), folder.parent))
    assert "wrong-write.dax isn't a DAX query" in text


def test_recorded_needs_a_result_for_every_query(pack: tuple[Path, Path]) -> None:
    folder, grading = pack
    rec = json.loads((grading / "recorded.json").read_text(encoding="utf-8"))
    del rec["wrong-total.dax"]
    _write(grading / "recorded.json", rec)
    assert any("no result for wrong-total.dax" in p for p in daxspec.problems("E89", folder, grading, _ex(), folder.parent))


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
    folder, grading = pack
    monkeypatch.setattr(daxspec, "MAX_JSON_BYTES", 10)
    text = "\n".join(daxspec.problems("E89", folder, grading, _ex(), folder.parent))
    assert "expected rows at grading/E89/expected.json (over 0 MB)" in text


def test_prediction_must_be_true(pack: tuple[Path, Path]) -> None:
    folder, grading = pack
    assert any("prediction is true" in p for p in daxspec.problems("E89", folder, grading, _ex(prediction="yes"), folder.parent))
    assert any("quiz.json" in p for p in daxspec.problems("E89", folder, grading, _ex(prediction=True), folder.parent))


def test_completes_needs_every_check_passed_on_a_whole_result() -> None:
    whole = daxlab.QueryResult(["a"], [[1]], "2.140")
    cut = daxlab.QueryResult(["a"], [[1]], "2.140", truncated=True)
    ok = {"results": [{"kind": "result_matches", "passed": True}]}
    assert daxspec.completes(ok, whole)
    assert not daxspec.completes(ok, cut)
    assert not daxspec.completes(ok, None)
    assert not daxspec.completes({"results": []}, whole)
    assert not daxspec.completes({"results": [{"kind": "result_matches", "passed": False}]}, whole)
    assert not daxspec.completes({"results": [{"kind": "assessment", "passed": True}]}, whole)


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
