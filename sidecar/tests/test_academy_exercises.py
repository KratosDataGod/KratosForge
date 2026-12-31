"""ACD-002/003: Academy exercises are well formed, each reference solution passes its own validation and
every planted wrong answer fails it, classes are honest, and the checker catches broken exercises."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import duckdb
import pytest

from fabric_desktop.academy import (configlab, exercises, gitlab, pipelab, pylab, pyspark_lab, quizlab, registry,
                                    sqlprojlab, workspace)

PACK = "dp-700"
PINS = Path(__file__).parent / "academy_pins" / PACK


def pinned_ids() -> list[str]:
    """The built exercises, one file per id, so Academy PRs that add exercises never edit the same line."""
    files = sorted(p for p in PINS.iterdir() if p.name != "README.md")
    for f in files:
        assert f.read_text(encoding="utf-8").strip() == f.name, f"{f.name}: a pin file holds its own id"
    return sorted((f.name for f in files), key=exercises.sort_key)


def test_exercise_ids_take_two_or_three_digits_and_sort_by_number():
    assert all(exercises._ID.fullmatch(e) for e in ("E01", "E99", "E100", "E999", "C1"))
    assert not any(exercises._ID.fullmatch(e) for e in ("E1", "E1000", "C10", "e100", "E10a"))
    assert registry._EXERCISE.fullmatch("E100") and not registry._EXERCISE.fullmatch("E1000")
    assert not registry._EXERCISE.fullmatch("E1")
    assert sorted(["E100", "E99", "C2", "E10", "C1", "E09"], key=exercises.sort_key) == [
        "C1", "C2", "E09", "E10", "E99", "E100"]


def test_bundled_exercises_have_no_problems():
    assert exercises.problems() == []
    assert exercises.ids(PACK) == pinned_ids()


# A PySpark exercise runs each answer in Python processes of its own (C1 takes over 100 s in all), so its
# answers are tests of their own, each well inside the per-test time limit on a slow runner.
PYSPARK = [e for e in exercises.ids(PACK) if exercises.get(PACK, e)["adapter"] == "pyspark_lab"]


@pytest.mark.parametrize("eid", [e for e in exercises.ids(PACK) if e not in PYSPARK])
def test_reference_passes_and_every_wrong_answer_fails(eid):
    result = exercises.self_test(PACK, eid)
    assert result["solution"]["passed"], result["solution"]
    assert len(result["wrong"]) >= 2
    for name, r in result["wrong"].items():
        assert not r["passed"], f"{eid} {name} should fail"
        assert all(c["detail"] for c in r["results"])


@pytest.mark.parametrize("eid", PYSPARK)
def test_a_pyspark_exercise_plants_at_least_two_wrong_answers(eid):
    assert len(pyspark_lab.reference(PACK, eid)["wrong"]) >= 2


@pytest.mark.parametrize("eid,answer", [(e, a) for e in PYSPARK for a in ["solution", *pyspark_lab.reference(PACK, e)["wrong"]]])
def test_a_pyspark_reference_passes_and_each_wrong_answer_fails(eid, answer):
    r = pyspark_lab.self_test_one(PACK, eid, answer)
    if answer == "solution":
        assert r["passed"], r
    else:
        assert not r["passed"], f"{eid} {answer} should fail"
        assert all(c["detail"] for c in r["results"])


def test_the_starter_does_not_pass_yet(tmp_path):
    for eid in exercises.ids(PACK):
        ex = exercises.get(PACK, eid)
        if ex["adapter"] == pipelab.ADAPTER:   # the starter pipeline, run as the learner's answer
            folder = registry.ROOT / PACK / "exercises" / eid
            work = tmp_path / eid
            work.mkdir()
            shutil.copy(folder / ex["starter"], work / ex["starter"])
            assert not pipelab.grade(work, ex, folder)["passed"], eid
            continue
        if ex["adapter"] in pylab.ADAPTERS:   # the starter script, run in the learner process
            folder = registry.ROOT / PACK / "exercises" / eid
            data_root = tmp_path / f"{eid}-data"
            work = workspace.workspace_dir(data_root, "starter", eid)
            work.mkdir(parents=True)
            pylab.prepare(work, folder, ex, (folder / ex["starter"]).read_text(encoding="utf-8"))
            res = pylab.grade(work, ex["starter"], ex["validation"], data_root, appcontainer_ok=pylab.appcontainer_ok(ex))
            assert not res["passed"], eid
            continue
        if ex["adapter"] == quizlab.ADAPTER:   # a quiz starts with no answers
            assert not ex.get("starter"), eid
            continue
        if ex["adapter"] == configlab.ADAPTER:   # the starter settings document, checked like any answer
            starter = (registry.ROOT / PACK / "exercises" / eid / ex["starter"]).read_text(encoding="utf-8")
            assert not configlab.grade(starter, ex)["passed"], eid
            continue
        if ex["adapter"] == gitlab.ADAPTER:   # the starter session, replayed in a fresh repository
            folder = registry.ROOT / PACK / "exercises" / eid
            assert not gitlab.grade((folder / ex["starter"]).read_text(encoding="utf-8"), folder, ex)["passed"], eid
            continue
        if ex["adapter"] == sqlprojlab.ADAPTER:   # the starter change set, applied and built
            folder = registry.ROOT / PACK / "exercises" / eid
            text = (folder / ex["starter"]).read_text(encoding="utf-8")
            assert not sqlprojlab.grade(text, folder, registry.ROOT / PACK / "grading" / eid, ex)["passed"], eid
            continue
        if ex["adapter"] == "pyspark_lab":   # the starter code, graded like any answer
            ref = pyspark_lab.reference(PACK, eid)
            res = pyspark_lab.grade(ex, ref["setup"], ref["hidden"], ref["starter"], ref["solution"], pyspark_lab.run_reference,
                                    ref["assets"])
            assert not res["passed"], eid
            continue
        ref = exercises.reference(PACK, eid)
        assert not exercises.grade(ref["setup"], ex["validation"], ref["starter"], ref["solution"])["passed"], eid


def test_grading_material_never_sits_with_the_learner_files():
    for eid in exercises.ids(PACK):
        folder = registry.ROOT / PACK / "exercises" / eid
        assert not [p for p in folder.iterdir() if p.name.startswith(("solution", "wrong-"))]
    with pytest.raises(ValueError):
        exercises.file_text(PACK, "E36", "../../grading/E36/solution.sql")


def test_a_learn_lab_exercise_is_reused_not_copied():
    ref = exercises.reference(PACK, "E37")
    assert "row_number()" in ref["solution"] and "CREATE TABLE silver_orders" in ref["setup"]
    assert not (registry.ROOT / PACK / "exercises" / "E37" / "starter.sql").exists()


def test_result_label_says_what_was_and_was_not_verified():
    lab = exercises.label(exercises.get(PACK, "E37"))
    assert lab["label"] == "LOCAL VERIFIED" and lab["engine"] == "DuckDB on this PC"
    assert lab["verifies"] and lab["does_not_verify"]


@pytest.mark.parametrize(("objective", "cls", "done"), [
    ("2.2.9", "local_verified", True),       # portable: local evidence completes it
    ("2.2.9", "simulated", False),
    ("2.2.9", "fabric_verified", True),
    ("2.2.2", "knowledge_only", True),       # a choice: knowledge is the best this PC gives
    ("2.2.1", "knowledge_only", False),      # a choice with a SIMULATED exercise (E74): the quiz alone isn't enough
    ("2.2.1", "simulated", True),
    ("2.3.3", "local_verified", False),      # needs Fabric: only FABRIC VERIFIED completes it
    ("2.3.3", "fabric_verified", True),
    ("1.1.1", "simulated", False),
    ("2.2.9", "made_up", False),
])
def test_completes(objective, cls, done):
    cert = registry.certification(PACK)
    assert exercises.completes(registry.objective(cert, objective), cls) is done


# --- the checker catches broken exercises ----------------------------------------------------------


@pytest.fixture
def broken(tmp_path):
    root = tmp_path / "packs"
    shutil.copytree(registry.ROOT, root)

    def edit(eid, change, files=None):
        path = root / PACK / "exercises" / eid / "exercise.json"
        ex = json.loads(path.read_text(encoding="utf-8"))
        ex.update(change)
        path.write_text(json.dumps(ex), encoding="utf-8")
        for rel, text in (files or {}).items():
            target = root / PACK / rel
            if text is None:
                target.unlink()
            else:
                target.write_text(text, encoding="utf-8")
        return exercises.problems(root)

    return edit


@pytest.mark.parametrize(("change", "message"), [
    ({"class": "fabric_verified"}, "only the fabric adapter can give FABRIC VERIFIED"),
    ({"adapter": "quiz"}, "LOCAL VERIFIED needs an adapter that runs"),
    ({"engine_label": "Fabric Spark"}, "can't claim a Fabric engine"),
    ({"verifies": ["Proves it works on the Fabric Warehouse."]}, "can't claim a Fabric engine"),
    ({"does_not_verify": []}, "needs does_not_verify"),
    ({"objectives": ["2.2.7"]}, "doesn't list this exercise"),
    ({"objectives": ["9.9.9"]}, "unknown objective 9.9.9"),
    ({"validation": [{"kind": "faster_than"}]}, "can't check faster_than"),
    ({"validation": [{"kind": "table_shape"}]}, "needs table"),
    ({"status": "live", "reviewed": None}, "needs the date it was last reviewed"),
    ({"prerequisites": ["LM-99"]}, "unknown prerequisite LM-99"),
    ({"remediation": ["LAB-99"]}, "unknown remediation lesson LAB-99"),
    ({"mode": "lecture"}, "mode is one of"),
    ({"mode": "troubleshoot"}, "needs a fault with summary"),
    ({"validation": [{"kind": "result_matches", "fail": ""}]}, "fail message is a sentence"),
], ids=["fabric-class", "quiz-local", "engine", "verifies", "does-not", "objective-list", "objective", "check",
        "check-needs", "live", "prereq", "remediation", "mode", "fault", "message"])
def test_bad_fields_are_caught(broken, change, message):
    assert any(message in p for p in broken("E36", change)), message


def test_missing_reference_solution_is_caught(broken):
    found = broken("E36", {}, {"grading/E36/solution.sql": None})
    assert any("independently runnable reference solution" in p for p in found)


def test_too_few_wrong_answers_are_caught(broken):
    found = broken("E36", {}, {"grading/E36/wrong-cube.sql": None, "grading/E36/wrong-order.sql": None,
                               "grading/E36/wrong-no-grand-total.sql": None, "grading/E36/wrong-reversed-rollup.sql": None})
    assert any("at least two planted wrong answers" in p for p in found)


def test_a_solution_beside_the_starter_is_caught(broken):
    found = broken("E36", {}, {"exercises/E36/solution.sql": "SELECT 1"})
    assert any("is grading material" in p for p in found)


def test_uses_must_name_a_real_learn_exercise(broken):
    assert any("isn't a Learn exercise" in p for p in broken("E37", {"uses": "LAB-04/nope"}))
    assert any("comes from the Learn lab" in p for p in broken("E37", {"starter": "starter.sql"}))


def test_raw_html_in_a_lesson_is_caught(broken):
    found = broken("E36", {}, {"exercises/E36/lesson.md": "# Hi\n\n<script>alert(1)</script>\n"})
    assert any("raw HTML" in p for p in found)


SETUP = """CREATE TABLE src (id INTEGER, v INTEGER); INSERT INTO src VALUES (1, 10), (2, 20);
CREATE TABLE log (run VARCHAR, status VARCHAR); INSERT INTO log VALUES ('r1', 'failed');
CREATE TABLE out (id INTEGER, v INTEGER);"""
FIX = "INSERT INTO out SELECT * FROM src;\nSELECT * FROM out ORDER BY id;"
KEEP = [{"kind": "unchanged", "tables": ["src", "log"]}]


def test_unchanged_passes_when_only_the_target_changes():
    res = exercises.grade(SETUP, KEEP, FIX, FIX)
    assert res["passed"], res
    assert "Nothing else changed" in res["results"][0]["detail"]


@pytest.mark.parametrize(("answer", "said"), [
    ("DELETE FROM log;\n" + FIX, "log went from 1 to 0 rows"),
    ("UPDATE src SET v = 0 WHERE id = 1;\n" + FIX, "src has 2 rows as before, but some of them changed"),
    ("INSERT INTO src VALUES (1, 10);\n" + FIX, "src went from 2 to 3 rows"),
    ("DROP TABLE log;\n" + FIX, "log is gone"),
])
def test_unchanged_fails_an_answer_that_touches_a_protected_table(answer, said):
    res = exercises.grade(SETUP, KEEP, answer, FIX)
    assert not res["passed"]
    assert said in res["results"][0]["detail"]


def test_unchanged_leaves_the_lab_as_it_was():
    con = duckdb.connect(":memory:")
    con.execute(SETUP)
    r = exercises.run_check(con, KEEP[0], "DELETE FROM log;", FIX)
    assert not r["passed"]
    assert con.execute("SELECT count(*) FROM log").fetchone() == (1,)   # rolled back


def test_no_findings_reads_the_answer_without_running_it():
    rule = [{"kind": "no_findings", "rules": ["SQ002"]}]
    wrapped = "SELECT count(*) FROM src WHERE year(d) = 2026"   # src has no column d: it would fail if run
    assert not exercises.grade(SETUP, rule, wrapped, FIX)["passed"]
    assert exercises.grade(SETUP, rule, "SELECT count(*) FROM src WHERE d >= DATE '2026-01-01'", FIX)["passed"]


def test_unchanged_and_no_findings_need_their_fields(broken):
    assert any("check unchanged needs tables" in p for p in broken("E36", {"validation": [{"kind": "unchanged"}]}))
    assert any("check no_findings needs rules" in p for p in broken("E36", {"validation": [{"kind": "no_findings"}]}))


# --- the offline audit (2026-11-26): a pack file damaged on disk after install ---------------------------


def test_one_unreadable_exercise_leaves_the_others_listed(tmp_path, caplog):   # D12
    root = tmp_path / "packs"
    shutil.copytree(registry.ROOT, root)
    (root / PACK / "exercises" / "E12" / "exercise.json").write_text("{ not json", encoding="utf-8")
    with caplog.at_level("WARNING"):
        got = [e["id"] for e in exercises.exercises(PACK, root)]
    assert "E12" not in got and "E21" in got and len(got) == len(exercises.ids(PACK, root)) - 1
    assert any("E12" in m for m in caplog.messages)
    assert any(p.startswith("E12: exercise.json can't be read") for p in exercises.problems(root))   # CI still names it


def test_an_unreadable_certification_is_said_plainly(tmp_path):   # D12
    from fabric_desktop.academy.errors import LabError
    root = tmp_path / "packs"
    shutil.copytree(registry.ROOT, root)
    (root / PACK / registry.pack(PACK, root)["certification"]).write_text("{ not json", encoding="utf-8")
    with pytest.raises(LabError) as got:
        registry.certification(PACK, root)
    assert str(got.value) == "This certification's files are damaged on this PC. Reinstall or update KratosForge to repair them."
