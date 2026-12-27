"""WR-325: an integer multiplied before it is widened overflows DuckDB's INT32. time_from_seconds(3600) was
3600 * 1000000 in INT32 (#3469, mutation batch 577). Each translator's SQL templates are scanned for a value
times a whole number (or a {placeholder}) whose value isn't already BIGINT, HUGEINT, DECIMAL or DOUBLE; each one
found is either fixed (and tested at the INT32 edge below) or listed in SAFE with why it can't overflow."""

from __future__ import annotations

import ast
import datetime as dt
import re
from pathlib import Path

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf

ROOT = Path(__file__).resolve().parents[1] / "fabric_desktop"
TRANSLATORS = ["snowflake_sql.py", "databricks_builtins_sql.py", "spark_builtins_sql.py", "localdata/tsql.py",
               "localdata/tsql_format.py", "localdata/tsql_types.py", "localdata/tsql_tables.py"]
_OPERAND = r"(?:[A-Za-z_]\w*(?:\.\w+)?|\{[^{}]+\}|\))"
_FACTOR = r"(?:\d+(?![.\d])|\{[^{}]+\})"
_MULTIPLY = re.compile(rf"(?P<left>{_OPERAND})\s*\*\s*(?P<right>{_FACTOR})")
_SQL = re.compile(r"\b(CAST|SELECT|CASE|WHEN|INTERVAL|TRUNC|EPOCH|MAKE_|TO_MICRO|fj_arg|_a\b|kf_)", re.I)
_WIDE = re.compile(r"AS (BIGINT|HUGEINT|INT128|DECIMAL\(\d+, [^()]+\)|DOUBLE)\)$|::HUGEINT$|epoch_us\(.*\)$", re.I)

# (file, the text from 40 characters before the multiply through it) -> why it can't overflow INT32
SAFE = {
    ("databricks_builtins_sql.py", "epoch_us(CAST(_a AS TIME)) // {n} * {n}"): "epoch_us is a BIGINT",
    ("databricks_builtins_sql.py", "S TIMESTAMP) AS TIME)) // {step} * {step}"): "epoch_us is a BIGINT",
    ("databricks_builtins_sql.py", "(floor(random() * 62"): "random() is a DOUBLE",
    ("databricks_builtins_sql.py", "to_days(CAST(_c * 7"):
        "weeks as days in INTEGER, as Databricks' make_interval is; an overflow is TRY's NULL there too",
    ("snowflake_sql.py", "epoch_us(LOCALTIME) // {step} * {step}"): "epoch_us is a BIGINT",
    ("snowflake_sql.py", "THEN kf_n * 1000000"): "kf_n is TRY_CAST(... AS HUGEINT)",
    ("snowflake_sql.py", "THEN kf_n * 1000"): "kf_n is TRY_CAST(... AS HUGEINT)",
    ("snowflake_sql.py", "CAST(ROUND({0} * {1}"): "two DECIMALs, with the scale Snowflake gives",
    ("spark_builtins_sql.py", "TO_MICROSECONDS({count} * {scale}"): "count is a BIGINT expression",
    ("spark_builtins_sql.py", "EPOCH(CAST(fj_arg1 AS INTERVAL)) * 1000000"): "EPOCH is a DOUBLE",
    ("spark_builtins_sql.py", "TRUNC({double} * {scale}"): "a DOUBLE",
    ("snowflake_sql.py", "0.1::REAL * 3"): "a docstring's example, not SQL that runs",
    ("spark_builtins_sql.py", "kf_i * 8"): "a byte index",
    ("tsql_types.py", "{half}) // {step} * {step}"): "EPOCH_US is a BIGINT",
    ("snowflake_sql.py", "__sf_m -> CAST((year(__sf_m[1]) * 12"): "year() is a BIGINT",
    ("snowflake_sql.py", "- (year(__sf_m[2]) * 12"): "year() is a BIGINT",
    ("snowflake_sql.py", "(day(__sf_m[1]) - day(__sf_m[2])) * 86400"): "day() is a BIGINT",
}


def _strings(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.lineno, node.value
        elif isinstance(node, ast.JoinedStr):
            yield node.lineno, "".join(v.value if isinstance(v, ast.Constant) else
                                       "{" + ast.unparse(v.value) + "}" for v in node.values
                                       if isinstance(v, (ast.Constant, ast.FormattedValue)))


def _found() -> list[tuple[str, int, str]]:
    hits = []
    for name in TRANSLATORS:
        tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
        for line, text in _strings(tree):
            if not _SQL.search(text):
                continue
            for m in _MULTIPLY.finditer(text):
                before = text[:m.start("right")].rstrip(" *")
                if m["left"] == ")" and _WIDE.search(before):
                    continue  # CAST(x AS BIGINT) * n, and the like
                hits.append((Path(name).name, line, text[max(0, m.start() - 40):m.end()]))
    return hits


def test_every_multiply_before_a_widening_is_wide_or_listed_safe():
    unexplained = [(f, line, ctx) for f, line, ctx in _found()
                   if not any(f == sf_ and key in ctx for (sf_, key) in SAFE)]
    assert unexplained == [], "an integer multiply that may overflow INT32; widen it first or add it to SAFE"


def test_every_safe_entry_still_matches_something():
    found = _found()
    stale = [key for key in SAFE if not any(f == key[0] and key[1] in ctx for f, _, ctx in found)]
    assert stale == []


# The hits this scan found, at the INT32 edge


@pytest.mark.parametrize(("hour", "minute", "second"), [
    (596523, 0, 0),      # 596523 * 3600 still fits INT32
    (596524, 0, 0),      # 596524 * 3600 doesn't
    (0, 35791394, 0),    # 35791394 * 60 fits
    (0, 35791395, 0),    # 35791395 * 60 doesn't
    (0, 40000000, 0), (-596524, 0, 0), (25, 0, -1),
])
def test_snowflake_timestamp_from_parts_carries_large_hours_and_minutes(hour, minute, second):
    """SFX-017 carries an hour or minute outside its range over, as Snowflake does; 596524 hours was
    596524 * 3600 in INT32 and stopped."""
    sql = sf.translate(f"SELECT TIMESTAMP_FROM_PARTS(2024, 1, 1, {hour}, {minute}, {second})").duckdb_sql
    want = dt.datetime(2024, 1, 1) + dt.timedelta(hours=hour, minutes=minute, seconds=second)
    assert duckdb.connect().execute(sql).fetchall() == [(want,)]


@pytest.mark.parametrize(("seconds", "want"), [
    # Spark 3.5.3's text of the interval (#3833 writes it as Spark does; DuckDB wrote 00:35:47)
    ("2147", "INTERVAL '0 00:35:47' DAY TO SECOND"), ("2148", "INTERVAL '0 00:35:48' DAY TO SECOND"),
    ("3600", "INTERVAL '0 01:00:00' DAY TO SECOND"), ("-3600", "INTERVAL '-0 01:00:00' DAY TO SECOND"),
    ("86399.999999", "INTERVAL '0 23:59:59.999999' DAY TO SECOND"),
    ("CAST(3600 AS BIGINT)", "INTERVAL '0 01:00:00' DAY TO SECOND"),
])
def test_databricks_make_dt_interval_seconds_past_2147(seconds, want):
    """make_dt_interval's seconds went to microseconds in INT32 and wrapped round: 3600 gave -00:11:34.967296."""
    from fabric_desktop import sql
    got = sql.run(f"SELECT CAST(make_dt_interval(0, 0, 0, {seconds}) AS STRING) AS v").to_pylist()
    assert got == [{"v": want}]
