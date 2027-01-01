"""WR-882: the optional parts of the exercise standard (challenge, mistakes, practice, performance, templates,
level) and code snippets in DAX, KQL and TMDL: code completion in those languages, and a snippet to read on a
single or multiple answer question. Snippets are shown, never run. Nothing here touches the network."""

from __future__ import annotations

from typing import Any

import pytest

from fabric_desktop.academy import exam, exercises, registry

SRC = "https://learn.microsoft.com/fabric/x"
DAX = "Total Sales =\nSUMX ( Sales, Sales[Quantity] * Sales[Price] )"


def q(type_: str = "single", **kw: Any) -> dict[str, Any]:
    ids = "abcd"
    answer = {"single": ["a"], "multiple": ["a", "b"], "order": ["d", "c", "b", "a"]}[type_]
    return {"id": "1.1.1-q1", "type": type_, "stem": "Which result does the measure return?", "explanation": "Because.",
            "options": [{"id": i, "text": f"opt {i}"} for i in ids], "answer": answer, "source": SRC,
            "version": 1, "status": "draft", **kw}


def problems_of(question: dict[str, Any]) -> list[str]:
    return exam._question_problems("1.1.1", question, {})


def test_the_new_code_languages():
    assert {"dax": "DAX", "kql": "KQL", "tmdl": "TMDL"}.items() <= exam.CODE_LANGUAGES.items()
    assert exam.CODE_LANGUAGES["pyspark"] == "PySpark" and exam.CODE_LANGUAGES["tsql"] == "T-SQL"


@pytest.mark.parametrize("language", ["dax", "kql", "tmdl"])
def test_code_completion_in_dax_kql_and_tmdl(language):
    question = {"id": "1.1.1-q1", "type": "code", "language": language, "stem": "Complete it.", "explanation": "Because.",
                "snippet": "{{1}} ( Sales, Sales[Qty] * {{2}} )",
                "options": [{"id": i, "text": t} for i, t in zip("abc", ("SUMX", "Sales[Price]", "SUM"), strict=True)],
                "answer": ["a", "b"], "source": SRC, "version": 1, "status": "draft"}
    assert problems_of(question) == []


@pytest.mark.parametrize("type_", ["single", "multiple"])
def test_a_choice_question_may_show_a_snippet_to_read(type_):
    assert problems_of(q(type_, snippet=DAX, language="dax")) == []
    assert problems_of(q(type_, snippet=DAX, language="kql", snippet_label="KQL query")) == []
    # DAX compares with < and > freely; a snippet is shown as text, so that isn't mistaken for HTML
    assert problems_of(q(type_, snippet="IF ( [Qty] <Sales[Min], 1 )", language="dax")) == []


@pytest.mark.parametrize(("over", "message"), [
    ({"snippet": DAX}, "question 1.1.1-q1: language is one of pyspark, tsql, dax, kql, tmdl"),
    ({"snippet": DAX, "language": "python"}, "question 1.1.1-q1: language is one of pyspark, tsql, dax, kql, tmdl"),
    ({"language": "dax"}, "question 1.1.1-q1: snippet is empty"),
    ({"snippet": "  ", "language": "dax"}, "question 1.1.1-q1: snippet is empty"),
    ({"snippet": "SUMX ( {{1}} )", "language": "dax"},
     "question 1.1.1-q1: a snippet to read has no blanks. Use a code or hotarea question for gaps."),
    ({"snippet": "x" * (exam.MAX_SNIPPET + 1), "language": "dax"}, "question 1.1.1-q1: a snippet is at most 4000 characters"),
    ({"snippet": DAX, "language": "dax", "snippet_label": ""}, "question 1.1.1-q1 snippet_label is empty"),
])
def test_a_snippet_to_read_that_is_wrong(over, message):
    assert message in problems_of(q(**over))


def test_an_ordering_question_shows_no_snippet():
    assert "question 1.1.1-q1: only single and multiple answer questions show a snippet to read" in problems_of(
        q("order", snippet=DAX, language="dax"))


def test_the_screen_gets_the_snippet_and_its_label_but_never_the_answer():
    question = q(snippet=DAX, language="dax")
    shown = exam._shown(question, {"options": ["b", "a", "c", "d"]})
    assert shown == {"options": [{"id": "b", "text": "opt b"}, {"id": "a", "text": "opt a"}, {"id": "c", "text": "opt c"},
                                 {"id": "d", "text": "opt d"}], "snippet": DAX, "snippet_label": "DAX code"}
    assert exam._shown({**question, "snippet_label": "The measure"}, {"options": ["a"]})["snippet_label"] == "The measure"
    assert "snippet" not in exam._shown(q(), {"options": ["a"]})
    assert "snippet" not in exam._shown(q("order", snippet=DAX, language="dax"), {"options": ["a"]})


def test_a_snippet_question_is_marked_against_its_key():
    question = q(snippet=DAX, language="dax")
    assert exam._correct(question, ["a"]) and not exam._correct(question, ["b"])


# ---- the exercise standard's optional parts

def _ex_problems(tmp_path, **over: Any) -> list[str]:
    pack = "dp-700"
    eid = exercises.ids(pack)[0]
    ex = {**exercises.get(pack, eid), **over}
    cert = registry.certification(pack)
    return exercises._exercise_problems(pack, registry.ROOT / pack / "exercises" / eid, ex, cert, registry.ROOT)


def test_the_optional_parts_are_accepted(tmp_path):
    good = {"challenge": "Build it again for the Returns table without the guide.",
            "mistakes": ["Leaving the key visible."], "practice": ["Name keys the same in every model."],
            "performance": ["Integer keys compress better."], "templates": ["T24", "T36"], "level": "Advanced"}
    base = _ex_problems(tmp_path)
    assert _ex_problems(tmp_path, **good) == base


@pytest.mark.parametrize(("over", "message"), [
    ({"challenge": ""}, "challenge is the independent task, in words"),
    ({"challenge": ["no"]}, "challenge is the independent task, in words"),
    ({"mistakes": "one"}, "mistakes is a list of sentences"),
    ({"practice": [""]}, "practice is a list of sentences"),
    ({"performance": [3]}, "performance is a list of sentences"),
    ({"templates": ["T1"]}, "templates lists template ids like T01, each once"),
    ({"templates": ["T01", "T01"]}, "templates lists template ids like T01, each once"),
    ({"templates": "T01"}, "templates lists template ids like T01, each once"),
    ({"level": "Hard"}, "level is one of Beginner, Intermediate, Advanced, Expert"),
    ({"templates": ["T01"]}, "template T01 isn't in the pack's templates/ or a Forge Blocks template"),
])
def test_an_optional_part_that_is_wrong(tmp_path, over, message):
    assert any(p.endswith(message) for p in _ex_problems(tmp_path, **over)), _ex_problems(tmp_path, **over)


def test_the_bundled_exercises_still_have_no_problems():
    assert exercises.problems() == []


# ---- extra material (beyond the exam bullets)

def test_an_extra_exercise_is_listed_under_extras_not_exercises(tmp_path, monkeypatch):
    pack = "dp-700"
    eid = next(e for e in exercises.ids(pack) if e.startswith("E") and len(exercises.get(pack, e)["objectives"]) == 1)
    ex = exercises.get(pack, eid)
    oid = ex["objectives"][0]
    cert = registry.certification(pack)
    folder = registry.ROOT / pack / "exercises" / eid
    original = registry.objectives(cert)

    def problems(extra, listed):
        objs = [{**o, "exercises": [e for e in o["exercises"] if e != eid] if listed == "extras" else o["exercises"],
                 **({"extras": [eid]} if listed == "extras" and o["id"] == oid else {})} for o in original]
        monkeypatch.setattr(registry, "objectives", lambda c: objs)
        return exercises._exercise_problems(pack, folder, {**ex, **({"extra": extra} if extra is not None else {})}, cert,
                                            registry.ROOT)

    assert not [p for p in problems(True, "extras") if "registry" in p]
    assert f"{eid}: an extra exercise is listed in objective {oid}'s extras in the registry" in problems(True, "exercises")
    assert f"{eid}: objective {oid} doesn't list this exercise in the registry" in problems(None, "extras")
    assert f"{eid}: extra is true or false" in problems("yes", "exercises")


def test_the_registry_checks_extras():
    plat = registry.PLATFORMS[registry.DEFAULT_PLATFORM]
    o = {"text": "x", "competency": "c", "best_local": "local_verified", "status": "live", plat["required"]: False,
         "exercises": ["E01"], "extras": ["E02", "X9", "E01"], "validation": ["result_matches"], "questions_planned": 4}
    out = registry._objective_problems(o, "1.1.1", set(), set(), plat)
    assert "1.1.1: 'X9' in extras isn't an exercise id like E01" in out
    assert "1.1.1: E01 is in both exercises and extras" in out


def test_an_extra_pass_is_evidence_that_counts_toward_no_objective():
    from fabric_desktop import progress
    cert = {"id": "dp-700", "version": "2026-01-01"}
    ex = {"id": "E79", "status": "live", "version": 1, "objectives": ["2.1.1"], "class": "local_verified", "mode": "guided",
          "title": "Extra"}
    result = {"passed": True, "results": [{"kind": "result_matches", "passed": True}]}
    plain = progress.from_academy(result, ex, cert)
    extra = progress.from_academy(result, {**ex, "extra": True}, cert)
    assert plain["detail"]["objectives"] == ["2.1.1"] and "extra" not in plain["detail"]
    assert extra["detail"]["objectives"] == [] and extra["detail"]["extra"] is True


def test_next_exercises_never_suggests_extra_material(monkeypatch):
    from fabric_desktop.academy import readiness
    exs = [{"id": "E01", "title": "a", "objectives": ["1.1.1"], "mode": "guided", "class": "local_verified", "minutes": 5,
            "extra": True},
           {"id": "E02", "title": "b", "objectives": ["1.1.1"], "mode": "guided", "class": "local_verified", "minutes": 5}]
    monkeypatch.setattr(readiness.exercises, "exercises", lambda pack, include_drafts=False: exs)
    states = [{"id": "1.1.1", "domain": "1", "state": "not_started",
               "measures": {m: [] for m in readiness.MEASURES}}]
    assert [p["exercise"] for p in readiness.next_exercises(states, "dp-700")] == ["E02"]
