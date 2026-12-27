"""OE-SLOW-CODE: scheduled notebooks whose code makes Spark do more work than it needs to (OE-020)."""

from __future__ import annotations

from test_opportunities import _daily, _nb, _run

from fabric_desktop.opportunities import analyzers

COLLECT = "rows = spark.read.table('sales').collect()\n"
LOOP = "for d in days:\n    df.filter(df.day == d).write.mode('append').saveAsTable('t')\n"
UDF = "from pyspark.sql.functions import udf\n@udf\ndef up(s):\n    return s.upper()\n"
CLEAN = "df = spark.read.table('bronze')\ndf.write.mode('append').saveAsTable('silver')\n"


def _slow(r: dict) -> list[dict]:
    return [o for o in r["opportunities"] if o["rule"] == "OE-SLOW-CODE"]


def test_a_scheduled_notebook_with_a_collect_is_slow_code_with_no_saving_claimed():
    (o,) = _slow(_run([("n1", "Notebook", "Daily sales", _nb([CLEAN, COLLECT]), _daily(30, 600))]))
    assert o["title"] == "Daily sales has code that makes every scheduled run do more work"
    assert o["current"] == ("Daily sales ran 30 times on a schedule in the last 30 days, and the notebook rules found 1 "
                            "place in its code that makes Spark do more work than it needs to.")
    assert (o["category"], o["action"], o["confidence"], o["effort"]) == (
        "inefficient_code", "optimize_in_place", "medium", "low")
    ev = o["evidence"][0]
    assert ev["kind"] == "slow_code" and ev["detail"]["rule"] == "NB003" and ev["detail"]["cell"] == 2
    assert o["impact"]["basis"] == "part of the workload" and o["impact"]["run_seconds_per_month"]["value"] is None
    assert o["impact"]["realizable"] is False and o["affects"] == ["n1"]


def test_several_rules_list_each_place_in_cell_order_and_raise_effort():
    (o,) = _slow(_run([("n1", "Notebook", "N", _nb([UDF, LOOP, COLLECT]), _daily(30, 600))]))
    got = [(e["detail"]["cell"], e["detail"]["rule"]) for e in o["evidence"] if e["kind"] == "slow_code"]
    assert got == [(1, "NB018"), (2, "NB010"), (3, "NB003")] and o["effort"] == "medium"
    assert "found 3 places" in o["current"]


def test_unscheduled_unread_or_clean_notebooks_arent_flagged():
    assert _slow(_run([("n1", "Notebook", "N", _nb([COLLECT]), _daily(30, 600, invoke="Manual"))])) == []
    assert _slow(_run([("n1", "Notebook", "N", _nb([COLLECT]), None)])) == []
    assert _slow(_run([("n1", "Notebook", "N", _nb([CLEAN]), _daily(30, 600))])) == []
    assert _slow(_run([("n1", "Notebook", "N", _nb(["rows = df.limit(10).collect()\n"]), _daily(30, 600))])) == []


def test_only_the_work_rules_count_not_style_or_reliability_rules():
    swallowed = "try:\n    x = 1\nexcept Exception:\n    pass\n"  # NB012, a reliability rule
    assert _slow(_run([("n1", "Notebook", "N", _nb([swallowed]), _daily(30, 600))])) == []


def test_past_ten_places_the_rest_are_counted(monkeypatch):
    monkeypatch.setattr(analyzers, "SLOW_SHOWN", 2)
    (o,) = _slow(_run([("n1", "Notebook", "N", _nb([COLLECT, COLLECT, COLLECT, COLLECT]), _daily(30, 600))]))
    assert [e["kind"] for e in o["evidence"]][:3] == ["slow_code", "slow_code", "more_findings"]
    assert o["evidence"][2]["text"] == "2 more findings weren't listed, because only the first 2 are."


def test_exactly_ten_places_are_all_listed_and_eleven_count_one_more():
    assert analyzers.SLOW_SHOWN == 10
    (o,) = _slow(_run([("n1", "Notebook", "N", _nb([COLLECT] * 10), _daily(30, 600))]))
    assert [e["kind"] for e in o["evidence"]].count("slow_code") == 10
    assert "more_findings" not in [e["kind"] for e in o["evidence"]]
    (o,) = _slow(_run([("n1", "Notebook", "N", _nb([COLLECT] * 11), _daily(30, 600))]))
    kinds = [e["kind"] for e in o["evidence"]]
    assert kinds.count("slow_code") == 10 and kinds[10] == "more_findings"
    assert o["evidence"][10]["text"] == "1 more finding wasn't listed, because only the first 10 are."
    assert o["next_step"]["label"] == "Measure both versions of the notebook"
