"""WR-697: differential test of the notebook's Spark SQL and Databricks SQL over arrays, maps, lambdas and windows,
against real Spark 3.5.5.

tests/fixtures/spark_3_5_5_complex_differential.json holds seeded generated queries over one small table and the
answer Spark gave each: ANSI off for Spark SQL (as Fabric runs it), ANSI on for Databricks SQL. It is made by
tools/capture_spark_complex_differential.py, by hand, since CI has no Spark. Each query is asked again here in a
local notebook SQL session and must give the same rows, or fail where Spark fails.

The fixture holds only queries this PC answers as Spark does: the capture tool leaves the others out and lists
them in tools/spark_complex_differential_pending.txt until they are fixed, so no wrong answer is ever recorded as
the expected one.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import math
import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "spark_3_5_5_complex_differential.json"
CHUNK = 60

# Where Spark stops, this PC must stop for the same reason: each Spark error class and the local messages that
# name the same cause. Any other local error is a difference, so a query that fails here for an unrelated reason
# (a binder error, say) can't pass as "both stopped".
CAUSES = {
    "INVALID_INDEX_OF_ZERO": r"index 0 is invalid",
    "INVALID_ARRAY_INDEX": r"INVALID_ARRAY_INDEX\] The index -?\d+ is out of bounds",
    "INVALID_ARRAY_INDEX_IN_ELEMENT_AT": r"INVALID_ARRAY_INDEX(_IN_ELEMENT_AT)?\] The index -?\d+ is out of bounds",
    "NULL_MAP_KEY": r"Map keys can not be NULL|NULL_MAP_KEY",
    "FIELD_NOT_FOUND": r'Could not find key "\d+" in struct|two of its arrays are named',
    "DISTINCT_WINDOW_FUNCTION_UNSUPPORTED": r"can't take DISTINCT inside a window",
}


def load() -> dict:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["spark"].startswith("3.5") and data["time_zone"] == "UTC"
    return data


def tagged(value: object) -> object:
    """A local value in the fixture's form: maps, structs, decimals, doubles and dates tagged."""
    if isinstance(value, dict):
        return {"struct": [tagged(v) for v in value.values()]}
    if isinstance(value, list):
        # Of all the types here, only a map comes back from pyarrow's to_pylist as a list of (key, value) tuples
        if value and all(isinstance(v, tuple) and len(v) == 2 for v in value):
            return {"map": [[tagged(k), tagged(v)] for k, v in value]}
        return [tagged(v) for v in value]
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    if isinstance(value, float):
        return {"double": repr(value)}
    if isinstance(value, (dt.date, dt.datetime)):
        return {"date": value.isoformat()}
    return value


def _number(value: object) -> float | None:
    if isinstance(value, dict) and len(value) == 1 and next(iter(value)) in ("decimal", "double"):
        return float(next(iter(value.values())))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def same(want: object, got: object) -> bool:
    """Equal values: numbers by value (a BIGINT and an INT, or a decimal and a double, can agree), maps whatever
    their key order, and an empty map equal to an empty map in either form."""
    if isinstance(want, bool) or isinstance(got, bool):   # True isn't 1
        return type(want) is type(got) and want == got
    a, b = _number(want), _number(got)
    if a is not None and b is not None:
        return (math.isnan(a) and math.isnan(b)) or math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(want, dict) and isinstance(got, dict) and "map" in want and "map" in got:
        x, y = sorted(want["map"], key=repr), sorted(got["map"], key=repr)
        return len(x) == len(y) and all(same(p[0], q[0]) and same(p[1], q[1]) for p, q in zip(x, y, strict=True))
    if isinstance(want, dict) and isinstance(got, dict) and "struct" in want and "struct" in got:
        return same(want["struct"], got["struct"])
    if isinstance(want, dict) and want.get("map") == [] and got == []:
        return True
    if isinstance(want, list) and isinstance(got, list):
        return len(want) == len(got) and all(same(x, y) for x, y in zip(want, got, strict=True))
    return want == got


Run = Callable[[str, str], list]


@contextlib.contextmanager
def sessions() -> Iterator[Run]:
    """``run(dialect, sql)``: the rows a local notebook session gives, one session per dialect with table t."""
    table = load()["table"]
    open_: dict[str, local_sql.DuckDBSession] = {}
    try:
        for dialect in ("spark", "databricks"):
            session = open_[dialect] = local_sql.DuckDBSession(SessionConfig("nb"))
            made = session.execute(CellRequest(f"CREATE TABLE t AS {table}", "sql", dialect))
            assert made.status == "ok", made.outputs

        def run(dialect: str, text: str) -> list:
            result, _ = open_[dialect]._run_cell(CellRequest(text, "sql", dialect))
            assert result is not None
            return [[tagged(v) for v in row.values()] for row in result.to_pylist()]
        yield run
    finally:
        for session in open_.values():
            session.close()


def outcome(run: Run, case: dict) -> str | None:
    """None when this PC answers ``case`` as Spark did; otherwise what differs."""
    try:
        got = run(case["dialect"], case["sql"])
    except Exception as exc:  # noqa: BLE001 - silent-ok: any error is compared with Spark's answer below
        text = (str(exc).splitlines() or [""])[0]
        if "error" not in case:
            return f"stops here ({text[:160]}), Spark answers"
        cls = re.match(r"\[([A-Z_]+)", case["error"])
        cause = CAUSES.get(cls.group(1) if cls else "")
        return None if cause and re.search(cause, text) else f"stops here for another reason ({text[:160]}): {case['error']}"
    if "error" in case:
        return f"answers here, Spark stops: {case['error']}"
    return None if same(case["rows"], got) else f"Spark gives {case['rows']}, this PC gives {got}"


@pytest.fixture(scope="module")
def run() -> Iterator[Run]:
    with sessions() as run:
        yield run


CASES = load()["cases"]


def test_the_fixture_covers_both_dialects_and_each_family():
    texts = {c["dialect"] for c in CASES}
    assert texts == {"spark", "databricks"}
    every = " ".join(c["sql"] for c in CASES)
    for name in ("transform(", "filter(", "aggregate(", "zip_with(", "element_at(", "map_filter(", "transform_keys(",
                 "sequence(", "array_insert(", " OVER (", "ROWS BETWEEN", "RANGE BETWEEN", "lag(", "nth_value("):
        assert name in every, name
    assert len(CASES) >= 400


@pytest.mark.parametrize("part", range(math.ceil(len(CASES) / CHUNK)))
def test_local_spark_sql_answers_as_spark_3_5_5(run, part):
    wrong = [(c["dialect"], c["sql"], why) for c in CASES[part * CHUNK:(part + 1) * CHUNK]
             if (why := outcome(run, c)) is not None]
    assert not wrong, "\n".join(f"[{d}] {s}\n    {w}" for d, s, w in wrong)
