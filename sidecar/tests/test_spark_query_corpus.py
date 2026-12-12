"""WR-922: a seeded corpus of whole queries, answered as Apache Spark 3.5.3 answers them (WR-171).

tests/fixtures/spark_3_5_3_query_corpus.json holds queries over a small VALUES table (window functions, named
windows, GROUP BY aggregates, casts and decimal arithmetic, ORDER BY with NULLS FIRST/LAST, LIMIT and OFFSET) and
Spark's rows, column types or error for each. tools/capture_spark_query_corpus.py makes it, by hand, since CI has
no Spark. A case with ANSI mode off runs through a notebook's spark.sql, as Fabric runs Spark SQL; one with ANSI
on runs through the Databricks SQL cell path (engines.local_sql), as Databricks runs it. CI runs this on DuckDB
1.5.6 and 2.0, so a DuckDB upgrade that changes an answer fails here.

A case must give Spark's rows (and, through spark.sql, Spark's column types), or an error where Spark stops. A
case that doesn't must be named in KNOWN until it is fixed (and its entry removed); an entry no case needs any
more fails too, as in tests/test_spark_differential.py.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from fabric_desktop.duckdb_rows import duckdb_major
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig
from spark_differential import decode, same

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "spark_3_5_3_query_corpus.json"


@dataclass(frozen=True)
class Known:
    """A known gap: the cases whose SQL matches ``pattern`` on the ``path`` named ("notebook", ANSI off, or
    "databricks", ANSI on; "" for both) may answer ``kind`` ("wrong" or "error"), and only when what this PC gave
    matches ``says``: for rows that differ, each value that differs, written "Spark's -> this PC's"; otherwise the
    error, or the rows or types as text. ``duckdb`` names the one DuckDB major the gap shows on (0: every one)."""
    name: str
    kind: str
    pattern: str
    why: str
    says: str = ""
    path: str = ""
    duckdb: int = 0

    def applies(self, case: dict) -> bool:
        return self.duckdb in (0, duckdb_major()) and self.path in ("", _path(case))


# Each entry names a gap this corpus found. Fix it, then delete the entry: the test fails while an entry matches
# no case, so the list can't go stale.
KNOWN: list[Known] = [
    Known("count-if-of-no-true-rows", "wrong", r"\bcount_if\(",
          "count_if over a group with no row where the condition is true gives NULL here; Spark counts 0 (WR-923)",
          says=r"^0 -> None$"),
    Known("value-function-decimal-type", "wrong", r"\b(first|last)_value\(d / 3\) IGNORE NULLS",
          "first_value or last_value IGNORE NULLS of a decimal division keeps DuckDB's decimal(21,13) here; Spark "
          "types it decimal(14,6) (WR-924)", says=r"types .*decimal\(21,13\)", path="notebook"),
    Known("frame-on-lag-or-lead-in-a-window-clause", "wrong", r"\b(lag|lead)\(.*\) OVER w\b",
          "a frame on lag or lead is refused when written in OVER (...), but answered when it comes from a WINDOW "
          "clause; Spark refuses both (WR-925)", says=r"rows where Spark stops \(AnalysisException: Cannot specify "
          r"window frame", path="notebook"),
]


def _path(case: dict) -> str:
    return "databricks" if case["ansi"] else "notebook"


def load() -> tuple[str, list[dict]]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["spark"].startswith("3.5") and data["time_zone"] == "UTC"
    return data["data"], data["cases"]


DATA, CASES = load()


@pytest.fixture(scope="module")
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


@pytest.fixture(scope="module")
def session():
    s = local_sql.DuckDBSession(SessionConfig("corpus"))
    yield s
    s.close()


def alike(want: object, got: object) -> bool:
    if isinstance(want, list) or isinstance(got, list):
        return (isinstance(want, list) and isinstance(got, (list, tuple)) and len(want) == len(got)
                and all(alike(w, g) for w, g in zip(want, got, strict=True)))
    return same(decode(want), got)


def differing(want: list, got: list) -> list[str] | str:
    """Each value of ``got`` that isn't Spark's, as "Spark's -> this PC's"; the rows as text when their count or
    width differs."""
    if len(want) != len(got) or any(len(w) != len(g) for w, g in zip(want, got, strict=True)):
        return f"rows {got!r}"
    return [f"{decode(w)!r} -> {g!r}" for wr, gr in zip(want, got, strict=True) for w, g in zip(wr, gr, strict=True)
            if not alike(w, g)]


def outcome(case: dict, spark, session) -> tuple[str, object]:
    """("same" | "wrong" | "error", what this PC gave)."""
    sql = case["sql"].replace("{t}", DATA)
    try:
        if case["ansi"]:  # the SQL a Databricks SQL cell runs, fetched as values (the cell shows them as text)
            rows, types = [list(r) for r in session._con.sql(session._sql(sql, "databricks")).fetchall()], None
        else:
            df = spark.sql(sql)
            rows, types = [list(r) for r in df.collect()], [t for _, t in df.dtypes]
    except Exception as exc:  # noqa: BLE001 - silent-ok: an error is an outcome this test counts
        return ("same" if "error" in case else "error"), f"{type(exc).__name__}: {(str(exc).splitlines() or [''])[0]}"
    if "error" in case:
        return "wrong", f"rows where Spark stops ({case['error']}): {rows!r}"
    if not alike(case["rows"], rows):
        return "wrong", differing(case["rows"], rows)
    if types is not None and types != case["types"]:
        return "wrong", f"types {types}, Spark {case['types']}"
    return "same", rows


def known_for(case: dict, kind: str, got: object) -> Known | None:
    said = got if isinstance(got, list) else [got]
    return next((k for k in KNOWN if k.applies(case) and k.kind == kind and re.search(k.pattern, case["sql"])
                 and all(re.search(k.says, str(s)) for s in said)), None)


@pytest.mark.parametrize("start", range(0, len(CASES), 40))
def test_each_query_answers_as_spark_does(spark, session, start):
    unexplained = []
    for case in CASES[start:start + 40]:
        kind, got = outcome(case, spark, session)
        if kind != "same" and known_for(case, kind, got) is None:
            want = case.get("error") or case["rows"]
            unexplained.append(f"{kind} ({_path(case)}, case {case['n']}): {case['sql'][:300]}\n  Spark: {want!r}\n"
                               f"  here: {got!r}")
    assert not unexplained, f"{len(unexplained)} answers differ from Spark 3.5.3:\n" + "\n".join(unexplained)


def test_every_known_gap_still_shows(spark, session):
    left = []
    for k in KNOWN:
        matching = [c for c in CASES if k.applies(c) and re.search(k.pattern, c["sql"])]
        if not any(known_for(c, *outcome(c, spark, session)) is k for c in matching):
            left.append(f"{k.name}: {len(matching)} matching cases, none gives '{k.kind}' now; delete the entry")
    assert not left, "\n".join(left)


def test_the_corpus_covers_each_shape_and_both_paths():
    shapes = {("window" if " OVER " in c["sql"] else "group" if "GROUP BY" in c["sql"] else "order"
               if c["sql"].startswith("SELECT id FROM") else "expr", c["ansi"], "error" in c) for c in CASES}
    for kind in ("window", "group", "expr", "order"):
        assert {(kind, False, False), (kind, True, False)} <= shapes, kind
    assert any(error for _, _, error in shapes)
    assert all("{t}" in c["sql"] for c in CASES) and len(CASES) >= 120
