"""Seeded fuzz tests for saved state read back from this PC and for Fabric replies, in four services:
Academy exam sessions (academy/exam.py ExamStore, through academy_exam_service), the Data health list
(dataops_service._dh_read), saved side-by-side runs (side_by_side_service._sbs_saved, as Monitor,
Placement advice and Accomplishments read them) and the Excellence Assessment's Fabric reads
(excellence_service.excellence_assess with a fake client).

Each case is a seeded mutation of a valid file or reply (tests/settings_fuzz.py, plus a mutation at a
random depth): torn, not UTF-8, a BOM, the wrong type, NaN, huge numbers, deep nesting, a field dropped.
A damaged file is read correctly or refused by name, never a crash, and a damaged exam or comparison is
never read as a pass or a higher score."""

from __future__ import annotations

import copy
import datetime as dt
import json
import math
import random
from pathlib import Path

import pytest

from fabric_desktop import advisor, progress
from fabric_desktop.academy import exam
from fabric_desktop.academy_exam_service import AcademyExamMixin
from fabric_desktop.service import Service
from fabric_desktop.side_by_side_service import SideBySideMixin

from tests.settings_fuzz import ODD_VALUES, mutations

CASES = 60
DEEP_CASES = 150
DEEP = b"[" * 30_000 + b"]" * 30_000  # parses only past Python's recursion limit
NOW = dt.datetime(2026, 11, 20, 12, tzinfo=dt.timezone.utc)


def _deep_mutation(valid: dict, rnd: random.Random) -> dict:
    """``valid`` with one value, at a random depth, swapped for an odd one or dropped."""
    data = copy.deepcopy(valid)
    node: dict | list = data
    while True:
        key = rnd.choice(list(node)) if isinstance(node, dict) else rnd.randrange(len(node))
        if isinstance(node[key], (dict, list)) and node[key] and rnd.random() < 0.6:
            node = node[key]
            continue
        if isinstance(node, dict) and rnd.random() < 0.25:
            del node[key]
        else:
            node[key] = copy.deepcopy(rnd.choice(ODD_VALUES))
        return data


def _cases(valid: dict, seed: int) -> list[tuple[str, bytes]]:
    rnd = random.Random(seed)
    out = list(mutations(valid, seed, CASES))
    out += [(f"deep {i}", json.dumps(_deep_mutation(valid, rnd), allow_nan=True).encode()) for i in range(DEEP_CASES)]
    return out


# ---- Academy exam sessions

class ExamSvc(AcademyExamMixin):
    def __init__(self, root):
        self.root = root


def _answer(item: dict) -> list[str]:
    if item["type"] == "code":
        return [o["id"] for o in item["options"][:len(item["parts"])]]
    if item.get("parts"):
        return [p["options"][0]["id"] for p in item["parts"]]
    return [o["id"] for o in item["options"]] if item["type"] == "order" else [item["options"][0]["id"]]


@pytest.fixture(scope="module")
def exams(tmp_path_factory):
    """An unfinished drill with some answers, and a finished practice exam, as saved files."""
    svc = ExamSvc(tmp_path_factory.mktemp("exams"))
    drill = svc.academy_exam_start("dp-700", "drill", objectives=["1.1.1", "1.1.2"])
    for it in drill["items"][:3]:
        svc.academy_exam_answer(drill["id"], it["q"], _answer(it))
    practice = svc.academy_exam_start("dp-700", "practice", timed=False)
    for it in practice["items"][:10]:
        svc.academy_exam_answer(practice["id"], it["q"], _answer(it))
    svc.academy_exam_finish(practice["id"])
    folder = Path(svc.root) / "academy" / "exams"
    return {k: json.loads((folder / f"{v['id']}.json").read_text(encoding="utf-8"))
            for k, v in (("in_progress", drill), ("finished", practice))}


def _fresh(tmp_path: Path, session: dict, raw: bytes) -> tuple[ExamSvc, Path]:
    svc = ExamSvc(tmp_path)
    folder = tmp_path / "academy" / "exams"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{session['id']}.json"
    path.write_bytes(raw)
    return svc, path


def _score(result: dict) -> tuple:
    return result["correct"], result["percent"]


@pytest.mark.parametrize("which", ["in_progress", "finished"])
def test_a_damaged_exam_file_is_refused_by_name_and_never_scores_higher(exams, tmp_path, which):
    session = exams[which]
    sid, first = session["id"], session["items"][0]["q"]
    good_svc, good_path = _fresh(tmp_path / "good", session, json.dumps(session).encode())
    if which == "finished":
        want = _score(good_svc.academy_exam_open(sid)["result"])
    else:
        want = _score(good_svc.academy_exam_finish(sid)["result"])
    calls = {
        "open": lambda s: s.academy_exam_open(sid), "answer": lambda s: s.academy_exam_answer(sid, first, ["a"]),
        "flag": lambda s: s.academy_exam_flag(sid, first), "check": lambda s: s.academy_exam_check(sid, first),
        "heartbeat": lambda s: s.academy_exam_heartbeat(sid), "pause": lambda s: s.academy_exam_pause(sid),
        "review": lambda s: s.academy_exam_review(sid), "home": lambda s: s.academy_exam_home("dp-700"),
        "finish": lambda s: s.academy_exam_finish(sid)}
    for n, (label, raw) in enumerate(_cases(session, 11 if which == "finished" else 12)):
        for name, call in calls.items():
            svc, _ = _fresh(tmp_path / f"{n}-{name}", session, raw)
            try:
                out = call(svc)
            except exam.ExamError as exc:
                assert str(exc) and "Traceback" not in str(exc), (label, name)
                continue
            if name == "home":
                assert all(s.get("id") != sid or s.get("percent") in (None, want[1])
                           for s in out["unfinished"] + out["finished"]), label
            elif name in ("open", "finish") and isinstance(out.get("result"), dict):
                got = _score(out["result"])
                # A file that still reads gives the same score, never a higher one.
                assert got <= want if which == "in_progress" else got == want, (label, got, want)


def test_a_raised_stored_score_is_refused(exams, tmp_path):
    session = copy.deepcopy(exams["finished"])
    session["result"]["percent"] = 100
    svc, _ = _fresh(tmp_path, session, json.dumps(session).encode())
    with pytest.raises(exam.ExamError, match="damaged"):
        svc.academy_exam_open(session["id"])
    row = next(r for r in session["result"]["items"] if not r["correct"])   # unanswered ones are wrong
    session["result"]["percent"] = exams["finished"]["result"]["percent"]
    row.update(correct=True, parts_right=row["parts"])   # one row raised, the totals left as they were
    svc, _ = _fresh(tmp_path / "row", session, json.dumps(session).encode())
    with pytest.raises(exam.ExamError, match="damaged"):
        svc.academy_exam_open(session["id"])
    assert all(s["id"] != session["id"] for s in svc.academy_exam_home("dp-700")["finished"])
    assert exam.history(exam.ExamStore(tmp_path / "row" / "academy" / "exams").finished("dp-700")) == {}


def test_a_stored_answer_that_isnt_a_list_of_options_is_refused_not_scored(exams, tmp_path):
    session = copy.deepcopy(exams["in_progress"])
    bank = exam.load_bank("dp-700")
    it = next(i for i in session["items"] if bank["questions"][i["q"]]["type"] == "single")
    for junk in (bank["questions"][it["q"]]["answer"][0], ["zz"], [1], {"a": 1}):
        session["answers"][it["q"]] = junk     # a bare "b" would sort to ["b"] and score as right
        svc, _ = _fresh(tmp_path / str(len(str(junk))), session, json.dumps(session).encode())
        with pytest.raises(exam.ExamError, match="damaged"):
            svc.academy_exam_finish(session["id"])


@pytest.mark.parametrize("elapsed", [float("nan"), -600.0, float("inf"), "10", None, True])
def test_a_clock_that_cant_be_read_is_refused_so_time_is_never_unlimited(exams, tmp_path, elapsed):
    session = copy.deepcopy(exams["in_progress"])
    session["minutes"], session["elapsed"] = 10, elapsed
    svc, _ = _fresh(tmp_path, session, json.dumps(session, allow_nan=True).encode())
    with pytest.raises(exam.ExamError, match="damaged"):
        svc.academy_exam_open(session["id"])


@pytest.mark.parametrize("raw", [DEEP, b"\xef\xbb\xbf{}", b"\xff\xfe", b'{"a": ' + b"9" * 5000 + b"}", b"[1]"])
def test_an_unreadable_exam_file_is_refused_by_name_and_left_out_of_the_lists(exams, tmp_path, raw):
    session = exams["finished"]
    svc, path = _fresh(tmp_path, session, raw)
    with pytest.raises(exam.ExamError):
        svc.academy_exam_open(session["id"])
    home = svc.academy_exam_home("dp-700")
    assert home["finished"] == [] and home["unfinished"] == []
    assert path.read_bytes() == raw   # kept as it is


def test_an_exam_file_named_for_another_exam_is_refused(exams, tmp_path):
    session = copy.deepcopy(exams["finished"])
    other = "f" * 32
    folder = tmp_path / "academy" / "exams"
    folder.mkdir(parents=True)
    (folder / f"{other}.json").write_text(json.dumps(session), encoding="utf-8")
    with pytest.raises(exam.ExamError, match="damaged"):
        ExamSvc(tmp_path).academy_exam_open(other)



def _rescore(session: dict) -> dict:
    """``session`` with its stored totals and tallies made to match its rows again, so a row-level change
    is caught by the check for that change, not by the totals."""
    res, rows = session["result"], session["result"]["items"]
    points = sum((exam._points(r) for r in rows), exam.Fraction(0))
    res.update(correct=exam._num(points), total=len(rows), percent=round(100 * points / len(rows)),
               by_objective=exam._tally(rows, "objective"), by_domain=exam._tally(rows, "domain"))
    return session


def _first_right(session: dict) -> dict:
    """The first scored row, made right (a fixture's random answers may have got none right)."""
    row = session["result"]["items"][0]
    row["correct"] = True
    if row.get("parts"):
        row["parts_right"] = row["parts"]
    return row


def _parts(it: dict) -> dict:
    it.pop("type", None)
    it["parts"] = [["a", "b"], ["c", "d"]]
    return it


def _with_options(session: dict) -> dict:
    """The first question that has options: a drill can start with a yes/no or hot-area one, which has none."""
    return next(it for it in session["items"] if it.get("options"))


FINISHED_DAMAGE = {
    "a scored question given twice": lambda s: s["result"]["items"].append(copy.deepcopy(_first_right(s))),
    "a part score that disagrees with correct": lambda s: _first_right(s).update(parts=2, parts_right=2, correct=False),
    "a part score above its parts": lambda s: _first_right(s).update(parts=2, parts_right=3),
    "a row's domain that isn't its objective's": lambda s: _first_right(s).update(domain="9"),
}
STORED_DAMAGE = {   # applied after _rescore, so only the stored figure is wrong
    "a whole-number score stored as a float": lambda r: r.update(correct=float(r["correct"])),
    "a percent stored as a float": lambda r: r.update(percent=float(r["percent"])),
    "a total stored as true": lambda r: r.update(total=True) if r["total"] == 1 else r.update(total=float(r["total"])),
    "a domain tally that doesn't add up": lambda r: r["by_domain"][0].update(correct=r["by_domain"][0]["total"] + 1),
    "an objective tally that doesn't add up": lambda r: r["by_objective"].pop(),
    "a result clock that isn't a number": lambda r: r.update(elapsed="60"),
    "a time-up flag that isn't true or false": lambda r: r.update(time_up=1),
}
SESSION_DAMAGE = {
    "a time limit past the most allowed": lambda s: s.update(minutes=exam.MAX_MINUTES + 1),
    "a running flag that isn't true or false": lambda s: s.update(running=1),
    "a question given twice": lambda s: s["items"].append(copy.deepcopy(s["items"][0])),
    "a question of an unknown type": lambda s: s["items"][0].update(type="essay"),
    "an answer to a question the exam doesn't have": lambda s: s["answers"].update({"no-such-q": ["a"]}),
    "the same option chosen twice": lambda s: (it := _with_options(s)) and s["answers"].update(
        {it["q"]: [it["options"][0]] * 2}),
    "a part answer that isn't one of that part's options": lambda s: (
        _parts(s["items"][0]), s["answers"].update({s["items"][0]["q"]: ["a", "z"]})),
    "a flag on a question the exam doesn't have": lambda s: s.update(flags=["no-such-q"]),
    "a checked answer for a question the exam doesn't have": lambda s: s.update(checked=["no-such-q"]),
}


def test_a_rescored_finished_exam_still_opens(exams, tmp_path):
    session = _rescore(copy.deepcopy(exams["finished"]))
    svc, _ = _fresh(tmp_path, session, json.dumps(session).encode())
    assert _score(svc.academy_exam_open(session["id"])["result"]) == _score(exams["finished"]["result"])


@pytest.mark.parametrize("damage", list(FINISHED_DAMAGE))
def test_a_finished_exam_whose_rows_were_changed_is_refused_even_with_matching_totals(exams, tmp_path, damage):
    session = copy.deepcopy(exams["finished"])
    FINISHED_DAMAGE[damage](session)
    session = _rescore(session)
    svc, _ = _fresh(tmp_path, session, json.dumps(session).encode())
    with pytest.raises(exam.ExamError, match="damaged"):
        svc.academy_exam_open(session["id"])
    assert all(s["id"] != session["id"] for s in svc.academy_exam_home("dp-700")["finished"])


@pytest.mark.parametrize("damage", list(STORED_DAMAGE))
def test_a_finished_exam_whose_stored_score_was_changed_is_refused(exams, tmp_path, damage):
    session = copy.deepcopy(exams["finished"])
    for row in session["result"]["items"]:   # whole points only, so the score is a whole number whichever
        row.pop("parts", None)               # questions were drawn (partial credit would make it a float)
        row.pop("parts_right", None)
    session = _rescore(session)
    assert type(session["result"]["correct"]) is int
    STORED_DAMAGE[damage](session["result"])
    svc, _ = _fresh(tmp_path, session, json.dumps(session).encode())
    with pytest.raises(exam.ExamError, match="damaged"):
        svc.academy_exam_open(session["id"])


@pytest.mark.parametrize("damage", list(SESSION_DAMAGE))
def test_an_unfinished_exam_with_one_damaged_field_is_refused(exams, tmp_path, damage):
    session = copy.deepcopy(exams["in_progress"])
    SESSION_DAMAGE[damage](session)
    svc, _ = _fresh(tmp_path, session, json.dumps(session).encode())
    with pytest.raises(exam.ExamError, match="damaged"):
        svc.academy_exam_open(session["id"])
    assert all(s["id"] != session["id"] for s in svc.academy_exam_home("dp-700")["unfinished"])


# ---- Data health list

def _dh_service(tmp_path: Path) -> Service:
    svc = Service(root=tmp_path / "app")
    svc.root.mkdir(parents=True, exist_ok=True)
    svc._wl_user = lambda: "me"
    return svc


DH_GOOD = {"watched": [{"entity": "silver.customers", "env": "dev", "added_at": "2026-01-01T00:00:00+00:00"}],
           "quiet": {"dev|silver.customers|volume|6": {"at": "2026-01-01T00:00:00+00:00", "by": "me", "until": None}},
           "reset": {"at": "2026-11-27T00:00:00+00:00", "copy": "data_health.json.corrupt-1"}}


def test_a_damaged_data_health_list_is_read_or_set_aside(tmp_path):
    svc = _dh_service(tmp_path)
    path = svc.root / "data_health.json"
    for label, raw in list(mutations(DH_GOOD, 21, 120)) + [("deep", DEEP)]:
        for f in svc.root.glob("data_health.json*"):
            f.unlink()
        path.write_bytes(raw)
        with svc._dh_locked():
            state = svc._dh_read()
        assert isinstance(state["watched"], list) and isinstance(state["quiet"], dict), label
        try:
            svc.meta_data_health_quiet("silver.customers", "dev", "volume", 7)
        except ValueError as exc:
            assert "isn't on the Data health list" in str(exc), label
        svc.meta_data_health_watch("silver.customers", "dev", False)


def test_a_data_health_list_nested_too_deeply_is_kept_aside_and_the_list_starts_again(tmp_path):
    svc = _dh_service(tmp_path)
    (svc.root / "data_health.json").write_bytes(DEEP)
    with svc._dh_locked():
        state = svc._dh_read()
    assert state["watched"] == [] and state["reset"]["copy"].startswith("data_health.json.corrupt-")
    [kept] = svc.root.glob("data_health.json.corrupt-*")
    assert kept.read_bytes() == DEEP


# ---- saved side-by-side runs

class SbsHost(SideBySideMixin):
    def __init__(self, root):
        self.root = root


SBS_GOOD = {
    "id": "20261101-101010-abcdef", "name": "nb", "state": "done", "started_at": "2026-11-01T10:10:10+00:00",
    "finished_at": "2026-11-01T10:20:10+00:00", "message": "",
    "lakehouse": {"name": "lh", "workspace_name": "ws", "workspace_id": "11111111-2222-3333-4444-555555555555",
                  "lakehouse_id": "22222222-2222-3333-4444-555555555555"},
    "workspace_id": "11111111-2222-3333-4444-555555555555", "workspace_name": "ws", "machine": {"cores": 4},
    "code_revision": "rev1", "local": {"status": "ok", "seconds": 12.5, "cell": None, "cells_total": 2},
    "fabric": {"status": "ok", "engine": "spark", "vcores": 8, "total_seconds": 50.0, "job_id": "j"},
    "tables": [{"name": "t", "result": "match"}], "verdict": {"same": True, "text": "Same."},
    "speed": {"end_to_end": "This PC was 4x faster"}}
SBS_DIFFERENT = {**SBS_GOOD, "id": "20261102-101010-abcdef", "tables": [{"name": "t", "result": "differ"}],
                 "verdict": {"same": False, "text": "Results differ in 1 of 1 table."}}
COMPAT = {"local": {"reasons": [], "ok": True}, "fabric": {"reasons": [], "ok": True}}


def _advice(host: SbsHost) -> dict:
    done = [c for c in host.side_by_side_list("nb", 10) if c.get("state") == "done"]
    return advisor.advise("nb", "rev1", COMPAT, [], done)


def test_a_damaged_saved_run_never_crashes_monitor_placement_or_accomplishments(tmp_path):
    host = SbsHost(tmp_path)
    path = tmp_path / "side_by_side.jsonl"
    for label, raw in _cases(SBS_DIFFERENT, 31):
        for f in tmp_path.glob("side_by_side.jsonl*"):
            f.unlink()
        path.write_bytes(json.dumps(SBS_GOOD).encode() + b"\n" + raw.replace(b"\n", b" ") + b"\n")
        listed = host.side_by_side_list("nb")
        if list(tmp_path.glob("side_by_side.jsonl.corrupt-*")) and not listed:
            continue   # not UTF-8 at all: the file is kept aside whole and the list starts again, by design
        assert any(r["id"] == SBS_GOOD["id"] for r in listed), label
        rows = [progress.from_side_by_side(r) for r in host._sbs_saved()]
        # Only the good run, which matched, is evidence; the damaged copy of a run that differed never is.
        assert [r["ref"]["id"] for r in rows if r] in ([SBS_GOOD["id"]], [SBS_GOOD["id"], SBS_GOOD["id"]]), label
        _advice(host)


@pytest.mark.parametrize("same", ["no", "false", 0, 1, [False]])
def test_a_saved_verdict_that_isnt_true_or_false_is_never_read_as_the_same(tmp_path, same):
    host = SbsHost(tmp_path)
    run = {**SBS_DIFFERENT, "verdict": {"same": same, "text": "Results differ in 1 of 1 table."}}
    (tmp_path / "side_by_side.jsonl").write_text(json.dumps(run) + "\n", encoding="utf-8")
    texts = [r["text"] for r in _advice(host)["reasons"]]
    assert not any("found the results the same" in t for t in texts), texts


@pytest.mark.parametrize("change", [{"fabric": 1.5}, {"tables": "t"}, {"verdict": 3}, {"speed": True},
                                    {"verdict": {"same": False, "text": 5}},
                                    {"speed": {"end_to_end": 4}}, {"tables": 2.5}, {"local": []},
                                    {"tables": ["match"]}, {"local": {"status": ["ok"]}}])
def test_a_saved_field_of_the_wrong_type_is_read_as_not_recorded_and_the_run_still_shows(tmp_path, change):
    host = SbsHost(tmp_path)
    (tmp_path / "side_by_side.jsonl").write_text(
        json.dumps(SBS_GOOD) + "\n" + json.dumps({**SBS_DIFFERENT, **change}) + "\n", encoding="utf-8")
    listed = {r["id"]: r for r in host.side_by_side_list("nb")}
    assert sorted(listed) == sorted([SBS_GOOD["id"], SBS_DIFFERENT["id"]])
    assert listed[SBS_DIFFERENT["id"]][next(iter(change))] is None
    assert [r["ref"]["id"] for r in map(progress.from_side_by_side, host._sbs_saved()) if r] == [SBS_GOOD["id"]]
    _advice(host)


# ---- Excellence Assessment: Fabric's replies

WSID = "11111111-2222-3333-4444-555555555555"
CAPID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
LHID = "bbbbbbbb-1111-2222-3333-444444444444"
REPLIES = {
    "ws": {"id": WSID, "displayName": "Sales", "capacityId": CAPID, "description": "Sales reporting"},
    "roles": [{"id": "r1", "role": "Admin", "principal": {"id": "p", "type": "User", "displayName": "a"}}],
    "caps": [{"id": CAPID, "displayName": "F64", "sku": "F64", "state": "Active", "region": "West Europe"}],
    "lh": {"id": LHID, "properties": {"defaultSchema": "dbo", "sqlEndpointProperties": {"provisioningStatus": "Success"}}},
    "git": {"gitConnectionState": "ConnectedAndInitialized", "gitProviderDetails": {"branchName": "main"}},
    "status": {"changes": [], "workspaceHead": "a", "remoteCommitHash": "a"},
}


class FakeFabric:
    def __init__(self, replies):
        self.r = replies

    def get_workspace(self, ws):
        return self.r["ws"]

    def list_role_assignments(self, ws):
        return self.r["roles"]

    def list_capacities(self):
        return self.r["caps"]

    def get_lakehouse(self, ws, lh):
        return self.r["lh"]

    def git_connection(self, ws):
        return self.r["git"]

    def git_status(self, ws):
        return self.r["status"]

    def __getattr__(self, name):  # every other read fails, as a call Fabric refused would
        raise RuntimeError(f"{name} isn't faked")


def _finite(x) -> None:
    if isinstance(x, float):
        assert math.isfinite(x)
    elif isinstance(x, dict):
        for v in x.values():
            _finite(v)
    elif isinstance(x, list):
        for v in x:
            _finite(v)


def test_junk_fabric_replies_never_crash_the_assessment_or_give_nan(tmp_path, monkeypatch):
    replies: dict = {}
    monkeypatch.setattr(Service, "fabric", property(lambda self: FakeFabric(replies)))
    monkeypatch.setattr(Service, "_silent_client", lambda self, scopes: FakeFabric(replies))
    svc = Service(root=tmp_path / "app")
    rnd = random.Random(41)
    for i in range(60):
        replies.clear()
        replies.update(copy.deepcopy(REPLIES))
        key = rnd.choice(list(REPLIES))
        replies[key] = _deep_mutation({"v": REPLIES[key]}, rnd).get("v", None)
        result = svc.excellence_assess(workspace_id=WSID)
        json.dumps(result, allow_nan=False)
        _finite(result["scores"])
        assert result["fixture"] is False, i
