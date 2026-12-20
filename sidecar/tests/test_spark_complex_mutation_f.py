"""spark_complex.py's type helpers for lambdas (WR-976, WR-980), a sequence's try_cast end (WR-391), Databricks
SQL's to_json fallback and kinds (WR-973) and its element_at bounds (WR-377), at their edges
(docs/quality/mutation/batch-844.md)."""

from __future__ import annotations

import math

import pytest
from sqlglot import exp

from fabric_desktop import spark_complex as sc
from fabric_desktop import spark_decimals, spark_json, sql_dialects
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


def _t(text: str) -> exp.DataType:
    return exp.DataType.build(text)


def _typed(name: str, text: str) -> exp.Column:
    # a table's column keeps the type it is given: _value_type reads it as it is
    column = exp.column(name, table="t")
    column.type = _t(text)
    return column


class _Ansi:
    """Databricks SQL's typing (ANSI on), as spark_complex_types sets it."""

    def __enter__(self) -> None:
        self.token = sc._ANSI_TYPES.set(True)

    def __exit__(self, *exc: object) -> None:
        sc._ANSI_TYPES.reset(self.token)


def test_a_whole_number_with_text_or_a_decimal_has_no_wider_type():
    assert sc._wider(_t("INT"), _t("VARCHAR"), arithmetic=False) is None
    assert sc._wider(_t("DECIMAL(5, 2)"), _t("BIGINT"), arithmetic=True) is None
    assert sc._wider(_t("INT"), _t("BIGINT"), arithmetic=True) == _t("BIGINT")


def test_a_float_with_a_whole_number_is_a_float_with_ansi_off_and_untyped_with_it_on():
    # Spark SQL's coercions read _value_type outside spark_complex_types, so ANSI is off by default
    assert sc._wider(_t("FLOAT"), _t("INT"), arithmetic=True) == _t("FLOAT")
    with _Ansi():
        assert sc._wider(_t("FLOAT"), _t("INT"), arithmetic=True) is None
        assert sc._wider(_t("SMALLINT"), _t("FLOAT"), arithmetic=True) is None
        assert sc._wider(_t("FLOAT"), _t("DOUBLE"), arithmetic=True) == _t("DOUBLE")
        assert sc._wider(_t("FLOAT"), _t("INT"), arithmetic=False) == _t("FLOAT")  # an array function keeps it


def test_a_date_with_a_timestamp_is_that_timestamp():
    # Spark's tightest type: a timestamp without a zone stays one; any zone makes it TIMESTAMPTZ (WR-980)
    assert sc._wider(_t("DATE"), _t("TIMESTAMP"), arithmetic=False) == _t("TIMESTAMP")
    assert sc._wider(_t("TIMESTAMP"), _t("DATE"), arithmetic=False) == _t("TIMESTAMP")
    assert sc._wider(_t("DATE"), _t("TIMESTAMPTZ"), arithmetic=False) == _t("TIMESTAMPTZ")


def test_only_an_error_call_stops():
    assert sc._stops(exp.Anonymous(this="ERROR", expressions=[exp.Literal.string("x")]))
    assert not sc._stops(exp.Anonymous(this="LEN", expressions=[exp.column("a")]))
    assert not sc._stops(exp.column("error"))


def test_no_type_counts_as_more_unknown_parts_than_any():
    assert sc._unknowns(None) == math.inf
    assert sc._unknowns(None) > sc._unknowns(_t("MAP<UNKNOWN, UNKNOWN>")) == 2
    assert sc._unknowns(_t("ARRAY<INT>")) == 0


def test_a_division_of_whole_numbers_floats_or_doubles_is_a_double():
    assert sc._value_type(exp.Div(this=_typed("a", "INT"), expression=_typed("b", "INT")), {}) == _t("DOUBLE")
    assert sc._value_type(exp.Div(this=_typed("a", "FLOAT"), expression=_typed("b", "BIGINT")), {}) == _t("DOUBLE")
    # a decimal's quotient is a decimal in Spark: never typed a double here
    assert sc._value_type(exp.Div(this=_typed("a", "INT"), expression=_typed("b", "DECIMAL(4, 1)")), {}) is None


@pytest.mark.parametrize("node", [exp.Add, exp.Sub, exp.Mul])
def test_arithmetic_is_typed_only_for_whole_numbers_floats_and_doubles(node):
    assert sc._value_type(node(this=_typed("a", "INT"), expression=_typed("b", "SMALLINT")), {}) == _t("INT")
    # the same decimal or text on both sides is no type of Spark's +, - or *, though an array function keeps it
    assert sc._value_type(node(this=_typed("a", "DECIMAL(4, 1)"), expression=_typed("b", "DECIMAL(4, 1)")), {}) is None
    assert sc._value_type(node(this=_typed("a", "VARCHAR"), expression=_typed("b", "VARCHAR")), {}) is None
    with _Ansi():
        assert sc._value_type(node(this=_typed("a", "FLOAT"), expression=_typed("b", "INT")), {}) is None


def test_a_try_cast_end_of_a_sequence_has_its_targets_type():
    # Databricks' try_to_date(s) is a TRY_CAST sqlglot leaves untyped (WR-391)
    end = exp.TryCast(this=exp.column("s"), to=_t("DATE"))
    assert sc._sequence_end_type(end, {}) == _t("DATE")
    assert sc._sequence_end_type(exp.TryCast(this=exp.column("s"), to=_t("BIGINT")), {}) == _t("BIGINT")


class _NoTables:
    """A connection whose tables can't be read, so no type is worked out."""

    def execute(self, *args: object, **kwargs: object) -> object:
        raise RuntimeError("no tables here")


@pytest.fixture
def untyped(monkeypatch):
    def fail(conn: object) -> object:
        raise RuntimeError("no tables here")
    monkeypatch.setattr(spark_decimals, "_schema", fail)


def _marked(text: str, kind: str) -> tuple[exp.Expr, exp.Expr]:
    statement = sql_dialects.parse_one(text, read="spark")
    node = statement.find(exp.JSONFormat) if kind == "to_json" else statement.find(exp.ArraySize)
    assert node is not None
    sc._mark(node, kind, node.this)
    return statement, node


def test_an_untyped_to_json_is_refused_in_spark_sql(untyped):
    statement, _ = _marked("SELECT TO_JSON(m) FROM t", "to_json")
    with pytest.raises(spark_json.Refused):
        sc._complex_types(statement, _NoTables())


def test_an_untyped_to_json_keeps_duckdbs_in_databricks_sql(untyped):
    statement, node = _marked("SELECT TO_JSON(m) FROM t", "to_json")
    out = sc._complex_types(statement, _NoTables(), (sc._OR_DUCKDB,))
    assert out.find(exp.JSONFormat) is node
    assert sc._KEY not in node.meta and sc._ARG not in node.this.meta


def test_an_untyped_size_is_left_as_it_was(untyped):
    statement, node = _marked("SELECT size(m) FROM t", "size")
    out = sc._complex_types(statement, _NoTables())
    assert out.find(exp.ArraySize) is node
    assert sc._KEY not in node.meta


def test_databricks_sql_fixes_only_its_kinds_beside_to_json(untyped):
    # with to_json_or_duckdb, a mark of a kind not asked for stays for a later pass, untouched
    statement, node = _marked("SELECT size(m) FROM t", "size")
    out = sc._complex_types(statement, _NoTables(), (sc._OR_DUCKDB,))
    assert out is statement
    assert node.meta.get(sc._KEY) == "size"
    assert node.this.meta.get(sc._ARG)


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


def _answer(session, text: str, dialect: str) -> object:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))


def test_element_at_past_the_end_stops_only_in_databricks_sql(session):
    # Databricks SQL (ANSI on) stops with INVALID_ARRAY_INDEX_IN_ELEMENT_AT; Spark SQL (ANSI off) gives NULL (WR-377)
    stopped = _answer(session, "element_at(array(1, 2), 9)", "databricks")
    assert isinstance(stopped, str) and "INVALID_ARRAY_INDEX_IN_ELEMENT_AT" in stopped, stopped
    assert _answer(session, "element_at(array(1, 2), 9)", "spark") is None
    assert _answer(session, "element_at(array(1, 2), 2)", "databricks") == 2
