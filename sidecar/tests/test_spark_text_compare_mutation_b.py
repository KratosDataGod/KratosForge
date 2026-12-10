"""spark_text_compare.py: the mutants that the module's other tests leave alive in the DataFrame API's side and the
concat decimals pass (docs/quality/mutation/batch-753.md)."""

from __future__ import annotations

import pytest
from sqlglot import parse_one
from sqlglot.schema import MappingSchema

from fabric_desktop import spark_text_compare as stc

COLUMNS = [("d", "DECIMAL(1,1)"), ("s", "VARCHAR"), ("n", "INTEGER")]
# sql.spark_text_cast's first branch, as DuckDB 1.5 writes a Column.cast("string") back (as test_spark_complex_text)
BODY = "CASE  WHEN ((typeof(kf_text) = 'TIMESTAMP WITH TIME ZONE')) THEN 'a' ELSE ')' END"
CAST = "list_transform(main.list_value({}), (lambda kf_text: " + BODY + "))[1]"
# the same cast as DuckDB 2 writes it back
CAST2 = "(LIST_TRANSFORM([{}], lambda kf_text: CAST(kf_text AS VARCHAR)))[1]"


def test_one_column_that_cant_be_read_leaves_the_others_fixed():
    out = stc.spark_text_comparison_columns(["s = 1", "(("], COLUMNS)
    assert len(out) == 2 and out[1] is None
    assert out[0] is not None and out[0][1] is None
    assert out[0][0].startswith("(CASE WHEN REGEXP_MATCHES(CAST(s AS TEXT)") and out[0][0].endswith(" = 1")


def test_the_cast_s_head_in_a_comment_doesnt_stop_the_fix():
    out = stc.spark_text_comparison_columns(["s = 1 /* list_transform(main.list_value( */"], COLUMNS)
    assert out[0] is not None and "REGEXP_MATCHES(CAST(s AS TEXT)" in out[0][0]


def test_a_quoted_frame_name_types_the_column():
    out = stc.spark_text_comparison_columns(['"My Frame".s = 1'], COLUMNS)
    assert out[0] is not None and 'REGEXP_MATCHES(CAST("My Frame".s AS TEXT)' in out[0][0]


def test_a_cast_alone_or_another_one_argument_call_is_no_change():
    assert stc.spark_text_comparison_columns([CAST.format("n"), "upper(s)", "abs(n) = 1"], COLUMNS) \
        == [None, None, None]


def test_a_cast_as_each_duckdb_writes_it_beside_a_fix_runs():
    out = stc.spark_text_comparison_columns([f"concat(d, {CAST.format('s')}, {CAST2.format('s')})"], COLUMNS)
    assert out[0] is not None and out[0][0].startswith("CONCAT((CASE WHEN TYPEOF(d) LIKE 'DECIMAL(%)'")
    assert "kf_frame_text" not in out[0][0]


@pytest.mark.parametrize(("text", "found"), [
    ("E'a'", True), ("concat(s, E'a')", True), ("concat(s,e'a')", True), ("se'a'", False), ("s_e'a'", False),
    ("'E''a'", False),
])
def test_an_e_string_is_found_where_a_name_cant_end(text, found):
    assert stc._has_e_string(text) is found


def test_concat_decimals_that_cant_be_typed_gives_back_the_same_statement(monkeypatch):
    def refuse(*args, **kwargs):
        raise ValueError("can't type")
    monkeypatch.setattr(stc, "qualify", refuse)
    statement = parse_one("SELECT concat(d, d) FROM t", read="duckdb")
    schema = MappingSchema({"t": {"d": "DECIMAL(1,1)"}}, dialect="duckdb", normalize=False)
    assert stc.spark_concat_decimals(statement, None, schema) is statement
    assert not any(stc._CONCAT_KEY in n.meta for n in statement.walk())
