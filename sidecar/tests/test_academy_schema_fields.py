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
    ({"language": "dax"}, "question 1.1.1-q1 snippet is empty"),
    ({"snippet": "  ", "language": "dax"}, "question 1.1.1-q1 snippet is empty"),
    ({"snippet": "SUMX ( {{1}} )", "language": "dax"},
     "question 1.1.1-q1: a snippet to read has no blanks; use a code or hotarea question for gaps"),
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
            "performance": ["Integer keys compress better."], "templates": ["T01", "T12"], "level": "Advanced"}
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
])
def test_an_optional_part_that_is_wrong(tmp_path, over, message):
    assert any(p.endswith(message) for p in _ex_problems(tmp_path, **over)), _ex_problems(tmp_path, **over)


def test_the_bundled_exercises_still_have_no_problems():
    assert exercises.problems() == []
