"""WR-988, WR-989: Databricks SQL (ANSI on) stops on a zero divisor (DIVIDE_BY_ZERO). A division inside another
((i / z) / 1.0, (i % z) / 1.0) went unguarded: the outer guard held a copy of the division, and the inner
division's guard went to the original, so 7 / 0 was Infinity or NULL. pmod(7, 0) was NULL: its template's %
wasn't the query's own. Answers are PySpark 3.5.5's with spark.sql.ansi.enabled true."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect="databricks", z=0):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM (SELECT 7 AS i, {z} AS z)", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("code", [
    "(i / z) / 1.0", "(i % z) / 1.0", "(i / z) / 2", "(i / z) / 2.0D", "(i div z) / 1.0", "(1.5 / z) / 1.0",
    "1.0 / (i / z)", "((i / z) / 2) / 3", "(i % z) % 2", "pmod(7, z)", "pmod(7.5, z)", "pmod(pmod(7, z), 2)",
    "pmod(i / z, 2)",
])
def test_zero_divisor_inside_a_division_stops(session, code):
    got = _run(session, code)
    assert isinstance(got, str) and "DIVIDE_BY_ZERO" in got, got


@pytest.mark.parametrize("code, want", [
    ("(i / z) / 1.0", 3.5), ("(i % z) % 2", 1), ("pmod(-7, z)", 1), ("pmod(7, -z)", 1), ("pmod(-7.5, z)", 0.5),
    ("CAST((CAST(7.5 AS DECIMAL(5,2)) / z) / 3 AS STRING)", "1.250000000000000"),  # Spark 3.5.5 text
    ("typeof((i / z) / 1.0)", "double"),
])
def test_nonzero_divisor_answers_as_before(session, code, want):
    got = _run(session, code, z=2)
    assert got == want or (isinstance(want, float) and float(got) == want), got


@pytest.mark.parametrize("code", ["(NULL / z) / 1.0", "pmod(NULL, z)", "try_divide(7, z) / 1.0"])
def test_null_dividend_is_null_before_the_divisor(session, code):
    assert _run(session, code) is None


@pytest.mark.parametrize("code", ["(i / z) / 1.0", "pmod(7, z)", "(i % z) / 1.0"])
def test_spark_sql_ansi_off_gives_null(session, code):
    assert _run(session, code, "spark") is None


def _written_size(session, monkeypatch, code, dialect):
    """The longest DuckDB SQL the cell was written as."""
    from fabric_desktop import sql
    written = []
    real = sql.duckdb_sql

    def keep(statement):
        text = real(statement)
        written.append(len(text))
        return text
    monkeypatch.setattr(sql, "duckdb_sql", keep)
    got = _run(session, code, dialect, z=2)
    monkeypatch.setattr(sql, "duckdb_sql", real)
    assert not (isinstance(got, str) and got.startswith("error")), got
    return max(written)


def _nested(form, depth):
    code = "i"
    for _ in range(depth):
        code = form.format(code)
    return code


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("form", [
    "({} / z)", "(z / {})", "({} / CAST(1.5 AS DECIMAL(4,1)))", "pmod({}, 5)", "pmod(100, abs({}) + 1)", "({} % z)",
    "pmod({} / z, 3)",  # two forms a level: 16 levels is past the nesting this PC writes
])
def test_nested_divisions_and_pmod_grow_linearly(session, monkeypatch, form, dialect):
    """Each division reads its dividend and divisor once, and pmod its divisor and remainder once: a copy of either
    in its check made the SQL grow with every level (nested pmod exponentially, past memory at 12 levels)."""
    depth = 6 if form.startswith("pmod({} /") else 8
    small = _written_size(session, monkeypatch, _nested(form, depth), dialect)
    large = _written_size(session, monkeypatch, _nested(form, 2 * depth), dialect)
    assert large / small < 2.2, (small, large)


@pytest.mark.parametrize("code, spark, databricks", [  # PySpark 3.5.5, ANSI off and on
    ("pmod(-7, 3)", 2, 2), ("pmod(7, -3)", 1, 1), ("pmod(-7, -3)", -1, -1), ("pmod(-7.0D, 3)", 2.0, 2.0),
    ("CAST(pmod(CAST(-0.1 AS FLOAT), 3) AS STRING)", "2.9", "2.899999998509884"),
    ("CAST(pmod(CAST(-7.25 AS DECIMAL(5,2)), CAST(1.5 AS DECIMAL(3,1))) AS STRING)", "0.25", "0.25"),
    ("typeof(pmod(CAST(-7.25 AS DECIMAL(5,2)), CAST(1.5 AS DECIMAL(3,1))))", "decimal(4,2)", "decimal(4,2)"),
    ("pmod(pmod(-17, 5), 3)", 0, 0), ("pmod(-17, pmod(-5, 3))", 0, 0), ("pmod(NULL, 0)", None, None),
    ("CAST(pmod(-17 / 2, 3) AS STRING)", "0.5", "0.5"),
])
def test_pmod_answers_as_spark(session, code, spark, databricks):
    assert _run(session, code, "spark") == spark
    assert _run(session, code) == databricks


@pytest.mark.parametrize("code", ["pmod(-7, 0)", "pmod(-7.5, z)", "pmod(-7.0D, 0.0D)", "pmod(-7, 3) / z",
                                  "pmod(pmod(-17, z), 3)"])
def test_pmod_zero_divisor_stops_in_databricks_and_is_null_in_spark_sql(session, code):
    got = _run(session, code)
    assert isinstance(got, str) and "DIVIDE_BY_ZERO" in got, got
    assert _run(session, code, "spark") is None


@pytest.mark.parametrize("code, want", [  # PySpark 3.5.5 with ANSI on
    ("size(map(1, 2, 3, 4)) % 2", 0), ("size(map(1, 2)) / z", 0.5),
    ("array_min(flatten(array(array(1, NULL, 2), array(3)))) % 2", 1), ("pmod(size(map(1, 2)), z)", 1),
])
def test_an_operand_another_rewrite_replaces_is_still_read_once(session, code, want):
    """A later rewrite of the operand itself (size of a MAP, array_min) kept the division's check: it was refused."""
    assert _run(session, code, z=2) == want


def test_the_query_s_own_placeholder_name_is_not_taken_for_a_check(session):
    got = _run(session, "CASE WHEN KF_PMOD_CHECK() THEN NULL ELSE 1 END")
    assert isinstance(got, str) and "KeyError" not in got and "kf_pmod_check" in got.lower(), got


def _lambda_depth(text):
    """How deep lambdas sit inside other lambdas' bodies in DuckDB SQL ``text``."""
    import sqlglot
    from sqlglot import exp

    def depth(node):
        d, child, parent = 0, node, node.parent
        while parent is not None:
            d += isinstance(parent, exp.Lambda) and child.arg_key == "this"
            child, parent = parent, parent.parent
        return d
    return max((depth(n) for n in sqlglot.parse_one(text, read="duckdb").find_all(exp.Lambda)), default=0)


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("form", ["pmod({}, 5)", "pmod(100, abs({}) + 1)", "pmod({} / z, 3)", "({} / z)"])
def test_nested_pmod_and_divisions_keep_their_lambdas_out_of_each_other(session, monkeypatch, form, dialect):
    """A form's operands are bound outside its lambdas, so a nested one never sits in a lambda's body: there DuckDB
    2.0 took memory exponentially in the depth (nested pmod, ~10 GB at 16 levels), though the SQL grew linearly."""
    from fabric_desktop import sql
    written = []
    real = sql.duckdb_sql

    def keep(statement):
        text = real(statement)
        written.append(text)
        return text
    monkeypatch.setattr(sql, "duckdb_sql", keep)
    depths = []
    for depth in (1, 3):  # deeper outruns sqlglot's recursive parser
        written.clear()
        got = _run(session, _nested(form, depth), dialect, z=2)
        assert not (isinstance(got, str) and got.startswith("error")), got
        depths.append(max(map(_lambda_depth, written)))
    assert depths[1] == depths[0], depths
