"""WR-283: TO_BOOLEAN nested in TO_BOOLEAN grows linearly with nesting. The column's name was taken from sqlglot's
DuckDB form of TO_BOOLEAN, a CASE that holds its value four times, so the name of TO_BOOLEAN(TO_BOOLEAN(...)::VARCHAR)
grew four times with each level, and 8 deep was 30 MB of SQL."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf

_FORMS = ["TO_BOOLEAN({}::VARCHAR)", "TRY_TO_BOOLEAN({}::VARCHAR)", "TO_BOOLEAN({})", "{}::VARCHAR::BOOLEAN",
          "TRY_CAST({}::VARCHAR AS BOOLEAN)"]


def _nested(form: str, depth: int, inner: str = "x") -> str:
    for _ in range(depth):
        inner = form.format(inner)
    return inner


def _size(form: str, depth: int) -> int:
    translation = sf.translate(f"SELECT {_nested(form, depth)} FROM t")
    assert translation.runnable, translation.first_refusal()
    return len(translation.duckdb_sql)


@pytest.mark.parametrize("form", _FORMS)
def test_the_sql_grows_linearly_with_nesting(form: str) -> None:
    four, eight, sixteen = _size(form, 4), _size(form, 8), _size(form, 16)
    assert sixteen - eight <= 2 * (eight - four) + 200  # a level costs the same at any depth
    assert sixteen < 40_000  # it was 30 MB at 8 deep


@pytest.mark.parametrize("word, want", [("yes", True), ("off", False), ("1", True), ("f", False)])
def test_nested_text_to_boolean_answers_as_snowflake(word: str, want: bool) -> None:
    # data-types-logical, "Conversion to BOOLEAN" and "Conversion from BOOLEAN": a BOOLEAN as text is 'true' or
    # 'false', which reads back as the same BOOLEAN
    translation = sf.translate(f"SELECT {_nested('TO_BOOLEAN({}::VARCHAR)', 3)} FROM (VALUES ('{word}')) AS v(x)")
    assert translation.runnable, translation.first_refusal()
    assert duckdb.connect().sql(translation.duckdb_sql).fetchall() == [(want,)]


def test_the_column_is_named_by_the_call() -> None:
    translation = sf.translate("SELECT TO_BOOLEAN(TO_BOOLEAN(x::VARCHAR)::VARCHAR) FROM (VALUES ('on')) AS v(x)")
    assert translation.runnable, translation.first_refusal()
    names = [column[0] for column in duckdb.connect().sql(translation.duckdb_sql).description]
    assert names == ["TO_BOOLEAN(CAST(TO_BOOLEAN(CAST(x AS TEXT)) AS TEXT))"]
