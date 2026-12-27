"""WR-894: fixed practice exam forms (exams.json), their checks, and the readiness estimate weighted by the
domain weights a pack declares. Uses a tiny pack built from three DP-700 objectives, so the DP-600 pack can stay
planned."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from fabric_desktop import progress
from fabric_desktop.academy import exam, readiness, registry

KEEP = ("1.2.1", "2.2.3", "3.3.1")
CASES = ("tidewater-releases", "fernway-telemetry")


def _tiny(tmp_path: Path) -> Path:
    """A pack with three objectives' questions and the two case studies they use."""
    packs = tmp_path / "packs"
    src, dst = exam.PACKS / "dp-700", packs / "tiny-100"
    (dst / "questions").mkdir(parents=True)
    pack = json.loads((src / "pack.json").read_text(encoding="utf-8"))
    (dst / "pack.json").write_text(json.dumps({**pack, "id": "tiny-100"}), encoding="utf-8")
    for o in KEEP:
        shutil.copy(src / "questions" / f"{o}.json", dst / "questions" / f"{o}.json")
    cases = json.loads((src / "cases.json").read_text(encoding="utf-8"))
    (dst / "cases.json").write_text(json.dumps({c: cases[c] for c in CASES}), encoding="utf-8")
    return packs


def _live(packs: Path, objective: str, case: str | None = "no-case") -> list[str]:
    doc = json.loads((packs / "tiny-100" / "questions" / f"{objective}.json").read_text(encoding="utf-8"))
    return [q["id"] for q in doc["questions"] if q["status"] == "live"
            and (case == "no-case" and not q.get("case") or case not in (None, "no-case") and q.get("case") == case)]


def _forms(packs: Path) -> dict:
    p1 = _live(packs, "1.2.1")[:2] + _live(packs, "2.2.3")[:2] + _live(packs, "1.2.1", "tidewater-releases")[:1] \
        + _live(packs, "2.2.3", "tidewater-releases")[:1]
    p2 = _live(packs, "1.2.1")[2:3] + _live(packs, "2.2.3")[2:4] + _live(packs, "3.3.1", "fernway-telemetry")[:2] \
        + _live(packs, "3.3.1")[:1]
    return {"schema": exam.EXAMS_SCHEMA, "minutes": 100, "exams": [
        {"id": "p1", "title": "Practice exam 1", "domains": _domains(p1), "questions": p1, "case": "tidewater-releases"},
        {"id": "p2", "title": "Practice exam 2", "domains": _domains(p2), "questions": p2, "case": "fernway-telemetry"}]}


def _domains(qids: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for q in qids:
        out[q[0]] = out.get(q[0], 0) + 1
    return out


def _write(packs: Path, doc: dict) -> None:
    (packs / "tiny-100" / "exams.json").write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture
def tiny(tmp_path):
    packs = _tiny(tmp_path)
    _write(packs, _forms(packs))
    return packs


def test_the_tiny_pack_and_its_forms_have_no_problems(tiny):
    assert exam.problems("tiny-100", list(KEEP), tiny) == []


def test_forms_read_with_the_files_minutes(tiny):
    forms = exam.forms("tiny-100", tiny)
    assert [f["id"] for f in forms] == ["p1", "p2"] and {f["minutes"] for f in forms} == {100}


def test_a_pack_without_exams_json_has_no_forms_and_no_form_problems(tmp_path):
    packs = _tiny(tmp_path)
    assert exam.forms("tiny-100", packs) == [] and exam.problems("tiny-100", list(KEEP), packs) == []


def test_a_form_uses_exactly_its_questions_in_a_seeded_order(tiny):
    bank = exam.load_bank("tiny-100", tiny)
    form = exam.forms("tiny-100", tiny)[0]
    a = exam.build(bank, cert_version="v", form=form, seed=1, minutes=form["minutes"])
    b = exam.build(bank, cert_version="v", form=form, seed=1, minutes=form["minutes"])
    c = exam.build(bank, cert_version="v", form=form, seed=2)
    assert sorted(it["q"] for it in a["items"]) == sorted(form["questions"]) == sorted(it["q"] for it in c["items"])
    assert a["items"] == b["items"] and a["minutes"] == 100 and c["minutes"] is None
    assert [it["q"] for it in a["items"]] != [it["q"] for it in c["items"]] or \
        [it["options"] for it in a["items"]] != [it["options"] for it in c["items"]]
    assert a["form"] == {"id": "p1", "title": "Practice exam 1"} and "form_note" not in a
    shown = exam.view(a, bank)
    assert shown["form"]["id"] == "p1" and "same questions" in shown["form_note"]


def test_a_form_ignores_history_count_and_objectives(tiny):
    bank = exam.load_bank("tiny-100", tiny)
    form = exam.forms("tiny-100", tiny)[0]
    seen = {q: "right" for q in form["questions"]}
    s = exam.build(bank, cert_version="v", form=form, seed=3, history=seen, count=1, objectives=["3.3.1"])
    assert sorted(it["q"] for it in s["items"]) == sorted(form["questions"])


def test_case_questions_in_a_form_still_sit_together(tiny):
    bank = exam.load_bank("tiny-100", tiny)
    s = exam.build(bank, cert_version="v", form=exam.forms("tiny-100", tiny)[0], seed=5)
    flags = [bool(bank["questions"][it["q"]].get("case")) for it in s["items"]]
    first = flags.index(True)
    assert flags[first:first + 2] == [True, True]


def test_a_form_naming_a_question_the_bank_lacks_is_refused(tiny):
    bank = exam.load_bank("tiny-100", tiny)
    with pytest.raises(exam.ExamError, match="aren't available"):
        exam.build(bank, cert_version="v", form={"id": "x", "questions": ["9.9.9-q1"]}, seed=1)


def test_without_a_form_build_is_unchanged(tiny):
    bank = exam.load_bank("tiny-100", tiny)
    s = exam.build(bank, cert_version="v", count=4, seed=9)
    assert len(s["items"]) == 4 and "form" not in s and exam.view(s, bank)["form"] is None


@pytest.mark.parametrize("form", [{"id": "p1"}, {"id": "p1", "title": 5}, {"id": "x" * 500, "title": "t"},
                                  {"id": "p1", "title": "t", "note": "<b>"}, "p1"])
def test_a_saved_session_with_a_damaged_form_is_not_loaded(tiny, form):
    bank = exam.load_bank("tiny-100", tiny)
    s = exam.build(bank, cert_version="v", form=exam.forms("tiny-100", tiny)[0], seed=1)
    assert exam._session_problem(s, s["id"]) is None
    assert exam._session_problem({**s, "form": form}, s["id"]) == "its practice exam name is unreadable"


def _broken(tiny, change) -> list[str]:
    doc = _forms(tiny)
    change(doc)
    _write(tiny, doc)
    return exam.problems("tiny-100", list(KEEP), tiny)


def _qfile(tiny, objective, change):
    f = tiny / "tiny-100" / "questions" / f"{objective}.json"
    doc = json.loads(f.read_text(encoding="utf-8"))
    change(doc)
    f.write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize(("change", "expect"), [
    (lambda d: d.update(schema="x"), "schema is kratosforge/academy-exams@1"),
    (lambda d: d.update(minutes=0), "minutes is a whole number"),
    (lambda d: d.update(exams=[]), "lists at least one exam"),
    (lambda d: d["exams"][1].update(id="p1"), "id used twice"),
    (lambda d: d["exams"][0]["questions"].append("9.9.9-q1"), "question 9.9.9-q1 doesn't exist"),
    (lambda d: d["exams"][1]["questions"].append(d["exams"][0]["questions"][0]), "is also in exam p1"),
    (lambda d: d["exams"][0]["domains"].update({"1": 9}), "questions; domains says 9"),
    (lambda d: d["exams"][0].update(case="fernway-telemetry"), "an exam has one case"),
    (lambda d: d["exams"][0].update(case="nowhere"), "case nowhere isn't in cases.json"),
    (lambda d: d["exams"][0]["questions"].append(d["exams"][0]["questions"][0]), "listed twice"),
    (lambda d: d["exams"][0].update(case=["x"]), "case is a cases.json id"),
    (lambda d: d["exams"][0].update(title="T" * 121), "title is at most 120 characters"),
    (lambda d: d["exams"][0].update(id="p" + "-x" * 60), "id is at most 120 characters"),
])
def test_problems_catch_broken_forms(tiny, change, expect):
    assert any(expect in p for p in _broken(tiny, change)), _broken(tiny, change)


def test_problems_catch_a_form_question_that_is_not_live(tiny):
    qid = _forms(tiny)["exams"][0]["questions"][0]
    _qfile(tiny, qid.split("-")[0], lambda d: next(q for q in d["questions"] if q["id"] == qid).update(status="draft"))
    assert any(f"question {qid} is draft" in p for p in exam.problems("tiny-100", list(KEEP), tiny))


# ---------------------------------------------------------------- readiness weighted by domain

def _state(domain, correct, answered):
    return {"domain": domain, "measures": {"knowledge": {"correct": correct, "answered": answered}}}


def test_the_estimate_rolls_up_by_the_declared_weights():
    states = [_state("1", 3, 4), _state("1", 1, 2), _state("2", 4.5, 10), _state("3", 0, 0)]
    est = readiness.knowledge_estimate(states, {"1": 27.5, "2": 47.5, "3": 27.5})
    d = {x["id"]: x for x in est["domains"]}
    assert d["1"]["share"] == round(4 / 6, 3) and d["2"]["share"] == 0.45 and d["3"]["share"] is None
    assert est["share"] == round((27.5 * 4 / 6 + 47.5 * 0.45) / 75, 3)
    assert est["weight_covered"] == round(75 / 102.5, 3) and est["label"] == readiness.ESTIMATE_LABEL


def test_no_weights_no_estimate_and_nothing_answered_no_share():
    assert readiness.knowledge_estimate([_state("1", 1, 1)], None) is None
    est = readiness.knowledge_estimate([_state("1", 0, 0)], {"1": 50})
    assert est["share"] is None and est["weight_covered"] == 0.0


def test_a_pack_without_weights_reads_as_today():
    r = readiness.readiness(progress.empty(), "dp-700")
    assert r["knowledge_estimate"] is None
    assert "weighted by the study guide" not in readiness.report(r, "DP-700", "2026-12-13")


def test_readiness_of_a_pack_declaring_weights_returns_the_estimate(monkeypatch):
    real = registry.pack
    monkeypatch.setattr(registry, "pack", lambda pid, *a, **k: {**real(pid, *a, **k),
                                                                "knowledge_weights": {"1": 30, "2": 35, "3": 35}})
    est = readiness.readiness(progress.empty(), "dp-700")["knowledge_estimate"]
    assert est is not None and est["label"] == readiness.ESTIMATE_LABEL
    assert [d["id"] for d in est["domains"]] == ["1", "2", "3"] and est["share"] is None and est["weight_covered"] == 0.0


def test_the_report_shows_the_weighted_estimate_when_there_is_one():
    r = readiness.readiness(progress.empty(), "dp-700")
    r["knowledge_estimate"] = {"label": readiness.ESTIMATE_LABEL, "share": 0.725, "weight_covered": 0.5, "domains": []}
    text = readiness.report(r, "DP-700", "2026-12-13")
    assert "weighted by the study guide's domain weights: 72% of question points right" in text
    assert "holding 50% of the weight" in text


def _weights_pack(tmp_path, weights) -> list[str]:
    root = tmp_path / "packs"
    shutil.copytree(registry.ROOT / "dp-900", root / "dp-900",
                    ignore=shutil.ignore_patterns("exercises", "grading", "questions"))
    p = root / "dp-900" / "pack.json"
    p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), "knowledge_weights": weights}), encoding="utf-8")
    return registry.problems(root)


def test_declared_weights_are_checked_against_the_study_guide(tmp_path):
    cert = registry.certification("dp-900")
    mid = {d["id"]: (d["weight"]["min"] + d["weight"]["max"]) / 2 for d in cert["domains"]}
    assert _weights_pack(tmp_path / "ok", mid) == []
    assert any("one weight for each domain" in p for p in _weights_pack(tmp_path / "a", {"1": 20}))
    high = {**mid, "1": 99}
    assert any("domain 1 is 99" in p for p in _weights_pack(tmp_path / "b", high))
    assert any("positive number" in p for p in _weights_pack(tmp_path / "c", {**mid, "1": -1}))


def test_a_form_at_the_length_limit_passes_the_check_and_its_session_loads(tiny):
    doc = _forms(tiny)
    doc["exams"][0]["title"] = "T" * exam.MAX_FORM_TEXT
    _write(tiny, doc)
    assert exam.problems("tiny-100", list(KEEP), tiny) == []
    bank = exam.load_bank("tiny-100", tiny)
    s = exam.build(bank, cert_version="v", form=exam.forms("tiny-100", tiny)[0], seed=1)
    assert exam._session_problem(s, s["id"]) is None
