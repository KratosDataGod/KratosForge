"""WR-1070: ARRAY_DISTINCT and ARRAY_INSERT nested in themselves grew about 4 and 10 times with each level (8 levels
of ARRAY_DISTINCT were 897 KB of SQL and took 4 to 5 s to rewrite). The outer call was rewritten first around a copy
of the inner one, which was then never rewritten, and sqlglot writes that copy with its array four times
(ARRAY_INSERT three times). Each is now rewritten innermost first and reads its array once."""

from __future__ import annotations

import gc
import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf

_FORMS = ["ARRAY_DISTINCT({})", "ARRAY_INSERT({}, 5, 1)", "ARRAY_INSERT({}, 0, 9)",
          "ARRAY_DISTINCT(ARRAY_INSERT({}, 1, 3))", "ARRAY_DISTINCT({})::VARCHAR"]


def _nested(form: str, depth: int) -> str:
    inner = "a"
    for _ in range(depth):
        inner = form.format(inner)
    return f"SELECT {inner} FROM t"


def _size(form: str, depth: int) -> int:
    translation = sf.translate(_nested(form, depth))
    assert translation.runnable, translation.first_refusal()
    return len(translation.duckdb_sql)


@pytest.mark.parametrize("form", _FORMS[:4])
def test_the_sql_grows_linearly_with_nesting(form: str) -> None:
    four, eight, sixteen = _size(form, 4), _size(form, 8), _size(form, 16)
    assert sixteen - eight <= 2 * (eight - four) + 200  # a level costs the same at any depth
    assert sixteen < 20_000  # 8 levels of ARRAY_DISTINCT were 897 KB


@pytest.mark.parametrize("form", _FORMS[:4])
def test_the_time_to_rewrite_grows_linearly_with_nesting(form: str) -> None:
    # Each sample times 8 rewrites, so even depth 4 (6 to 15 ms a rewrite) spans several of Windows' 15.6 ms
    # thread_time ticks and never reads 0. Linear growth takes 4 to 6 times as long at four times the depth; the
    # old growth took 4 to the 12th times as long. The 0.1 s added covers a loaded runner's noise. Collection is
    # paused while it times: a full collection of a long test run's heap counts as this thread's CPU time, and
    # landed more often in the longer depth-16 samples (8.6 times as long on CI; 10.5 here beside 10M objects).
    # The depths take turns, three rounds, so a busy spell on the runner (other test workers sharing its cores
    # and caches) slows both depths' samples rather than only the depth-16 ones (8.8 times as long on CI with
    # collection paused, when depth 16 was sampled after depth 4).
    def took(depth: int) -> float:
        code = _nested(form, depth)
        collecting = gc.isenabled()
        gc.disable()
        try:
            start = time.thread_time()
            for _ in range(8):
                sf.translate(code)
            return time.thread_time() - start
        finally:
            if collecting:
                gc.enable()
    fours, sixteens = [], []
    for _ in range(3):
        fours.append(took(4))
        sixteens.append(took(16))
    four, sixteen = min(fours), min(sixteens)
    assert sixteen < 8 * four + 0.1


def test_a_text_cast_of_nested_distinct_stays_linear() -> None:
    eight, sixteen = _size(_FORMS[4], 8), _size(_FORMS[4], 16)
    assert sixteen < 3 * eight


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    con.execute("CREATE TABLE t AS SELECT [3, 1, 3, NULL, 1, NULL]::INTEGER[] AS a")
    return con


@pytest.mark.parametrize("code, want", [
    ("SELECT ARRAY_DISTINCT(ARRAY_DISTINCT(ARRAY_DISTINCT(a))) FROM t", [3, 1, None]),
    ("SELECT ARRAY_INSERT(ARRAY_INSERT(a, 0, 9), 2, 8) FROM t", [9, 3, 8, 1, 3, None, 1, None]),
    ("SELECT ARRAY_INSERT(ARRAY_INSERT(a, 8, 7), 10, 6) FROM t", [3, 1, 3, None, 1, None, None, None, 7, None, 6]),
    ("SELECT ARRAY_DISTINCT(ARRAY_INSERT(ARRAY_DISTINCT(a), 1, 3)) FROM t", [3, 1, None]),
    # Snowflake's reference for ARRAY_INSERT: past the end, the gap is filled
    ("SELECT ARRAY_INSERT(ARRAY_CONSTRUCT(0, 1, 2, 3), 2, 'hello')", [0, 1, "hello", 2, 3]),
    ("SELECT ARRAY_INSERT(ARRAY_CONSTRUCT(0, 1, 2, 3), 5, 'hello')", [0, 1, 2, 3, None, "hello"]),
])
def test_nested_calls_answer_as_before(con, code, want) -> None:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    assert con.execute(translation.duckdb_sql).fetchall() == [(want,)]
