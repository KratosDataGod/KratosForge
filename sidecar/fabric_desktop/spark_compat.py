"""PySpark calls DuckDB's Spark API doesn't have yet, so Fabric and Databricks notebooks run here.

``spark`` on this PC is DuckDB's PySpark-compatible API (spark_local). It covers most DataFrame
work but leaves out window functions, ``df.agg``, ``selectExpr``, ``fillna``/``na``, ``pivot``
and a set of functions that are everyday Spark (``row_number``, ``explode``, ``date_format``...).
This module adds them on top of DuckDB SQL: each function is written as the Spark SQL call it
is and translated with sqlglot (the translator the SQL page uses), so its meaning follows Spark's.
Nothing here writes anywhere; it only builds queries. ``install()`` is called by spark_local.
"""

from __future__ import annotations

import builtins
import functools
import inspect
import itertools
import logging
import json
import re
import sys
import types
from typing import Any, Callable, cast

import duckdb
import sqlglot
from duckdb.experimental.spark.sql import functions as F
from duckdb.experimental.spark.sql.column import Column
from duckdb.experimental.spark.sql.dataframe import DataFrame
from duckdb.experimental.spark.sql.group import GroupedData
from sqlglot import exp
from . import spark_aggregates, spark_builtins_sql, spark_complex, spark_sql_names, spark_windows, sql_dialects
from . import sql as spark_sql
from .duckdb_rows import duckdb_major, one_row

_ids = itertools.count()
_log = logging.getLogger(__name__)


def _sql(text: str) -> Column:
    return Column(duckdb.SQLExpression(text))


def _col_sql(c: Any) -> str:
    """DuckDB SQL for a column or a column name ("*" stays a star)."""
    if isinstance(c, Column):
        return str(c.expr)
    if c == "*":
        return "*"
    return '"' + str(c).replace('"', '""') + '"'


def spark_expr(text: str) -> str:
    """One Spark SQL expression as DuckDB SQL."""
    tree = spark_complex.mark_calls(spark_builtins_sql.mark(_parse(text)))
    # concat and || with text write their parts as Spark does. Parts of columns alone aren't guarded here
    # (sql._guard_concat_parts): its lambda would keep the DataFrame pass that writes a decimal part as Spark does
    # (spark_text_compare.spark_text_comparison_columns) from reading the expression.
    tree = spark_sql._spark_concat_text(tree)
    return spark_sql.duckdb_sql(spark_complex.spark_complex_results(
        spark_sql.spark_legacy_times(spark_builtins_sql.rewrite(spark_sql.spark_substring(
            spark_sql.spark_integer_casts(tree))))))


def _parse(text: str) -> exp.Expression:
    """One Spark SQL expression as sqlglot reads it (it types the result as its base Expr)."""
    return cast(exp.Expression, sql_dialects.parse_one(text, read="spark"))


def _literal(text: str) -> Callable[[re.Match[str]], str]:
    """A re.sub replacement that puts ``text`` in as it is (a string would read its backslashes)."""
    return lambda _m: text


def _call(spark_sql: str, *cols: Any) -> Column:
    """A Spark SQL call with ``{0}``, ``{1}``... for columns, translated to DuckDB SQL."""
    holes = [f"__fdc{i}__" for i in range(len(cols))]
    text = spark_expr(spark_sql.format(*holes))
    for hole, c in zip(holes, cols, strict=True):
        text = re.sub(rf'"?{hole}"?', _literal(f"({_col_sql(c)})" if _col_sql(c) != "*" else "*"), text)
    return _sql(text)


def _name_of(c: Any) -> str:
    """A column's name, given its name or a plain column; a string literal is named by its text, as in Spark."""
    if isinstance(c, str):
        return c
    return _spark_text(c)


def _lit(value: Any) -> str:
    """A literal in Spark SQL, for _call (Spark escapes a quote as \\')."""
    return exp.convert(value).sql("spark")


def _duck_lit(value: Any) -> str:
    """A literal in DuckDB SQL (a quote doubled; a backslash is just a backslash)."""
    return exp.convert(value).sql("duckdb")


# ---- functions

def row_number() -> Column:
    return _sql("row_number()")


def rank() -> Column:
    return _sql("rank()")


def dense_rank() -> Column:
    return _sql("dense_rank()")


def percent_rank() -> Column:
    return _sql("percent_rank()")


def cume_dist() -> Column:
    return _sql("cume_dist()")


def ntile(n: int) -> Column:
    return _sql(f"ntile({int(n)})")


def lag(col: Any, offset: int = 1, default: Any = None) -> Column:
    out = _call(f"lag({{0}}, {int(offset)}, {_lit(default)})", col)
    out._fd_shift = -int(offset)  # type: ignore[attr-defined]  # Spark's frame for it (spark_windows)
    return out


def lead(col: Any, offset: int = 1, default: Any = None) -> Column:
    out = _call(f"lead({{0}}, {int(offset)}, {_lit(default)})", col)
    out._fd_shift = int(offset)  # type: ignore[attr-defined]
    return out


def explode(col: Any) -> Column:
    return _typed("explode", _call("explode({0})", col), col)


def explode_outer(col: Any) -> Column:
    # A null or empty array gives one row with null, where explode gives none.
    return _typed("explode_outer", _sql(f"unnest(CASE WHEN len({_col_sql(col)}) > 0 THEN {_col_sql(col)} ELSE [NULL] END)"),
                  col)


def posexplode(col: Any) -> Column:
    """One row per element with its position from 0 (``pos`` and ``col``; a map gives ``pos``, ``key`` and
    ``value``), as in Spark. The columns are made in select; anywhere else this is the element alone."""
    return _typed("posexplode", explode(col), col)


def posexplode_outer(col: Any) -> Column:
    """posexplode, keeping a row of NULLs for an empty or NULL array or map, as in Spark."""
    return _typed("posexplode_outer", explode_outer(col), col)


def map_concat(*cols: Any) -> Column:
    """The maps' entries together; a key in more than one map stops the query, as with Spark's default
    spark.sql.mapKeyDedupPolicy (spark_complex)."""
    cols = _flat(cols)
    if len(cols) == 1:
        return _call("{0}", cols[0])
    return _call(f"map_concat({', '.join('{' + str(i) + '}' for i in range(len(cols)))})", *cols)


def reverse(col: Any) -> Column:
    """Text backwards, or an array's elements in reverse order, as in Spark."""
    return _typed("reverse", _call("reverse({0})", col), col)


def sequence(start: Any, stop: Any, step: Any = None) -> Column:
    """Whole numbers (or dates) from start to stop, counting down when stop is below start, as in Spark."""
    if step is not None:
        return _typed("sequence", _call("sequence({0}, {1}, {2})", start, stop, step), start, stop, step)
    return _typed("sequence", _call("sequence({0}, {1})", start, stop), start, stop)


def cardinality(col: Any) -> Column:
    return size(col)


def current_timestamp() -> Column:
    # The session's time zone is UTC (spark_local), as in Fabric; Spark's is a plain timestamp.
    return _sql("CAST(current_timestamp AS TIMESTAMP)")


def date_format(col: Any, format: str) -> Column:  # noqa: A002 - PySpark's name
    return _call(f"date_format({{0}}, {_lit(format)})", col)


def date_add(col: Any, days: Any) -> Column:
    n = _col_sql(days) if isinstance(days, Column) else int(days)
    return _sql(f"CAST(CAST({_col_sql(col)} AS DATE) + to_days(CAST({n} AS INTEGER)) AS DATE)")


def date_sub(col: Any, days: Any) -> Column:
    n = _col_sql(days) if isinstance(days, Column) else int(days)
    return _sql(f"CAST(CAST({_col_sql(col)} AS DATE) - to_days(CAST({n} AS INTEGER)) AS DATE)")


def datediff(end: Any, start: Any) -> Column:
    return _call("datediff({0}, {1})", end, start)


def months_between(date1: Any, date2: Any, roundOff: bool = True) -> Column:  # noqa: N803
    """Months from ``date2`` to ``date1``, counting the time of day and rounded to 8 digits unless
    ``roundOff`` is False, as in Spark."""
    flag = "true" if roundOff else "false"
    return _call(f"months_between({{0}}, {{1}}, {flag})", date1, date2).alias(
        f"months_between({_name_of(date1)}, {_name_of(date2)}, {flag})")


def from_unixtime(timestamp: Any, format: str = "yyyy-MM-dd HH:mm:ss") -> Column:  # noqa: A002
    return _call(f"from_unixtime({{0}}, {_lit(format)})", timestamp)


def unix_timestamp(timestamp: Any = None, format: str = "yyyy-MM-dd HH:mm:ss") -> Column:  # noqa: A002
    """Seconds since 1970 of a date, a timestamp or text in ``format``, as Spark names it."""
    if timestamp is None:
        return _sql("CAST(epoch(current_timestamp) AS BIGINT)").alias(f"unix_timestamp(current_timestamp(), {format})")
    return _call(f"unix_timestamp({{0}}, {_lit(format)})", timestamp).alias(f"unix_timestamp({_name_of(timestamp)}, {format})")


def size(col: Any) -> Column:
    return _typed("size", _call("size({0})", col), col)


# ---- functions whose answer for a map, or a count down, depends on a column's type (WR-110)

# Each such function's Column SQL, written for an array, and what to work out from its arguments' types
# when a select, withColumn or filter knows them. Kept by its SQL text, which stays the same inside any
# expression built on it (size(m) + 1).
_TYPED: dict[str, tuple[str, tuple[str, ...]]] = {}
_TYPED_KEPT = 4096
_GENERATORS = ("explode", "explode_outer", "posexplode", "posexplode_outer")


def _typed(kind: str, col: Column, *args: Any) -> Column:
    if len(_TYPED) >= _TYPED_KEPT:
        _TYPED.pop(next(iter(_TYPED)))
    _TYPED[str(col.expr)] = (kind, tuple(f"({_col_sql(a)})" for a in args))
    return col


_TO_JSON = "to_json:"  # a _TYPED kind, then the options as JSON text


def _typed_to_json(original: Any) -> Any:
    """F.to_json(col, options), noted so a select writes it by col's type (_typed_sql)."""
    def to_json(col: Any, options: dict[str, Any] | None = None) -> Column:
        from . import spark_json
        if options is not None and not isinstance(options, dict):
            raise TypeError(f"to_json's options take a dict, such as {{'timestampFormat': 'yyyy-MM-dd'}}, not "
                            f"{type(options).__name__}.")
        named = spark_json.named_options({str(k): str(v) for k, v in (options or {}).items()})
        return _typed(_TO_JSON + json.dumps(named, sort_keys=True), original(col), col)
    to_json.__doc__ = original.__doc__
    return to_json


def _typed_columns(df: DataFrame, cols: Any, generators: bool = True) -> list[Any]:
    """``cols`` with each function in _TYPED given the form its arguments' types call for: size of a map
    counts its keys, reverse of an array reverses it, sequence of whole numbers counts down, and explode
    and posexplode give Spark's columns (``key`` and ``value`` for a map, ``pos`` first). A column whose
    types can't be worked out keeps the array form."""
    out: list[Any] = []
    for c in cols:
        text = str(c.expr) if isinstance(c, Column) else ""
        found = [key for key in _TYPED if key in text] if text else []
        if not found:
            out.append(c)
            continue
        kind, args = _TYPED[text] if text in _TYPED else ("", ())
        if generators and kind in _GENERATORS:
            # The array a generator reads takes its own typed form first: explode(sequence(1, n)) counts down
            # for a negative n, as sequence(1, n) alone does (WR-1058)
            a = args[0]
            for key in found:
                new = _typed_sql(df, *_TYPED[key]) if key != text else None
                if new is not None:
                    a = a.replace(key, new)
            made_columns = _generator_columns(df, kind, a)
            if made_columns:
                out.extend(made_columns)
                continue
        for key in found:
            new = _typed_sql(df, *_TYPED[key])
            if new is not None:
                text = text.replace(key, new)
        if text == str(c.expr):
            out.append(c)
            continue
        made = Column(duckdb.SQLExpression(text).alias(c.expr.get_name()))
        for attr in ("_fd_name", "_fd_alias", "_fd_top"):
            if attr in vars(c):
                setattr(made, attr, vars(c)[attr])
        out.append(made)
    return out


def _arg_types(df: DataFrame, args: tuple[str, ...]) -> list[str] | None:
    try:  # binding a projection runs nothing
        return [str(t) for t in df.relation.project(", ".join(args)).types]
    except duckdb.Error as exc:
        _log.debug("Spark typed form not applied: %s", exc)
        return None


_WHOLE_TYPES = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT")


def _typed_sql(df: DataFrame, kind: str, args: tuple[str, ...]) -> str | None:
    types = _arg_types(df, args)
    if not types:
        return None
    a = args[0]
    if kind == "size" and types[0].startswith("MAP("):
        return f"CASE WHEN {a} IS NULL THEN -1 ELSE CAST(cardinality({a}) AS INTEGER) END"
    if kind == "reverse" and types[0].endswith("[]"):
        return f"list_reverse({a})"
    if kind.startswith("date_interval_") and types[0] == "DATE":
        # a date plus or minus days, months or years is a date in Spark (date_add, add_months), where DuckDB gives a
        # timestamp without a time zone; plus hours, minutes or seconds it is Spark's timestamp (WR-1314)
        _, _, sign, result = kind.split("_")
        return f"CAST({a} {'+' if sign == 'plus' else '-'} {args[1]} AS {'DATE' if result == 'date' else 'TIMESTAMPTZ'})"
    if kind.startswith(_TO_JSON):
        # to_json written by its argument's type, as spark.sql writes it (spark_json): a NULL struct field is left
        # out, as Spark leaves it out; DuckDB's to_json wrote "x":null (WR-1316)
        from . import spark_json
        options = json.loads(kind[len(_TO_JSON):])
        body = spark_json.to_json_sql("kf_once.kf_a", exp.DataType.build(types[0], dialect="duckdb"), options)
        # read and written again as spark.sql writes it, so its lambdas suit this DuckDB (spark_complex._to_json)
        from . import spark_complex
        return spark_complex._sql(spark_complex._parse(
            f"(LIST_TRANSFORM([{{'kf_a': kf_json_value}}], kf_once -> {body}))[1]")).replace("kf_json_value", a, 1)
    if kind == "sequence" and all(t in _WHOLE_TYPES for t in types):
        whole = "BIGINT" if "BIGINT" in types else "INTEGER"
        s, e = args[:2]
        by = args[2] if len(args) == 3 else f"CASE WHEN {s} <= {e} THEN 1 ELSE -1 END"
        return f"CAST(generate_series({s}, {e}, {by}) AS {whole}[])"
    return None


def _generator_columns(df: DataFrame, kind: str, a: str) -> list[Column] | None:
    types = _arg_types(df, (a,))
    if types is None:
        return None
    is_map = types[0].startswith("MAP(")
    outer = kind.endswith("_outer")

    def items(of: str) -> str:
        return f"CASE WHEN {a} IS NULL OR len({of}) = 0 THEN [NULL] ELSE {of} END" if outer else of
    count = f"cardinality({a})" if is_map else f"len({a})"
    pos = f"CASE WHEN {a} IS NULL THEN NULL ELSE CAST(range(CAST({count} AS BIGINT)) AS INTEGER[]) END"
    made = [duckdb.SQLExpression(f"unnest({items(f'map_keys({a})')})").alias("key"),
            duckdb.SQLExpression(f"unnest({items(f'map_values({a})')})").alias("value")] if is_map else \
        [duckdb.SQLExpression(f"unnest({items(a)})").alias("col")]
    if kind.startswith("pos"):
        made.insert(0, duckdb.SQLExpression(f"unnest({items(pos)})").alias("pos"))
    elif not is_map:
        return None  # explode of an array is already right
    return [Column(m) for m in made]


def array_contains(col: Any, value: Any) -> Column:
    # NULL when the value isn't found and the array holds a NULL, as in Spark (spark_complex).
    return _call(f"array_contains({{0}}, {_lit(value)})", col) if not isinstance(value, Column) else \
        _call("array_contains({0}, {1})", col, value)


def array_position(col: Any, value: Any) -> Column:
    return _call(f"array_position({{0}}, {_lit(value)})", col)


def flatten(col: Any) -> Column:
    return _call("flatten({0})", col)


def element_at(col: Any, extraction: Any) -> Column:
    """An array's element (1-based; index 0 is refused) or a map's value, as in Spark."""
    if isinstance(extraction, Column):
        return _call("element_at({0}, {1})", col, extraction).alias(
            f"element_at({_name_of(col)}, {_name_of(extraction)})")
    return _call(f"element_at({{0}}, {_lit(extraction)})", col).alias(f"element_at({_name_of(col)}, {extraction})")


def get_json_object(col: Any, path: str) -> Column:
    return _call(f"get_json_object({{0}}, {_lit(path)})", col)


def collect_set(col: Any) -> Column:
    # No row with a value gives [], as in Spark (spark_aggregates); NULLs are left out.
    return _sql(spark_aggregates.empty_array(str(_call("collect_set({0})", col).expr)))


def collect_list(col: Any) -> Column:
    return _sql(spark_aggregates.empty_array(str(_call("collect_list({0})", col).expr)))


def approx_count_distinct(col: Any, rsd: float | None = None) -> Column:
    # DuckDB's estimate has its own error; rsd doesn't change it (docs/sql-compatibility.md).
    return _call("approx_count_distinct({0})", col)


def count_distinct(col: Any, *cols: Any) -> Column:
    if cols:  # rows where any of the columns is null aren't counted, as in Spark
        every = [col, *cols]
        return _sql(f"count(DISTINCT CASE WHEN {' AND '.join(f'{_col_sql(c)} IS NOT NULL' for c in every)} "
                    f"THEN row({', '.join(_col_sql(c) for c in every)}) END)")
    return _call("count(DISTINCT {0})", col)


def sum_distinct(col: Any) -> Column:
    return _call("sum(DISTINCT {0})", col)


def max_by(col: Any, ord: Any) -> Column:  # noqa: A002 - PySpark's name
    return _call("max_by({0}, {1})", col, ord)


def min_by(col: Any, ord: Any) -> Column:  # noqa: A002
    return _call("min_by({0}, {1})", col, ord)


def monotonically_increasing_id() -> Column:
    # Increasing and unique, as Spark promises; Spark's values have gaps between partitions.
    return _sql("(row_number() OVER () - 1)")


def percentile_approx(col: Any, percentage: Any, accuracy: int = 10000) -> Column:
    """DuckDB's approximate quantile of ``col``. A percentage outside 0.0 to 1.0 is refused, as in Spark and in
    percentile() (WR-371): DuckDB read a negative one as from the top."""
    many = isinstance(percentage, (list, tuple))
    if many and any(isinstance(p, Column) for p in percentage):
        raise ValueError(_COLUMN_IN_LIST.format(fn="percentile_approx"))
    given = list(percentage) if many else [_percentage_value(percentage)]  # lit(0.5) read as 0.5
    for p in given:
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0.0 <= float(p) <= 1.0:
            raise ValueError(_PERCENTAGE_RANGE.replace("percentile()", "percentile_approx()").format(value=p))
    if accuracy != 10000:
        print("Note: percentile_approx's accuracy is ignored on this PC; DuckDB's approximation is used.")
    none = " FILTER (WHERE FALSE)" if many and not given else ""  # [] is NULL in Spark, DuckDB's [] (WR-199)
    return _call(f"percentile_approx({{0}}, {_lit(given if many else given[0])}){none}", col)


def median(col: Any) -> Column:
    """The values read as doubles, as Spark's Percentile reads them (WR-172): DuckDB's median of a decimal kept
    its scale, so the median of 1 and 2 as DECIMAL(10,0) was 1, not 1.5."""
    return _call("median(CAST({0} AS DOUBLE))", col)


def percentile(col: Any, percentage: Any, frequency: Any = 1) -> Column:
    """Spark's exact percentile (WR-188): the values read as doubles and interpolated, as Spark's Percentile does,
    so a double (an array of doubles for a list of percentages); of an interval column, an interval of the same
    kind, cut toward zero (WR-178, through spark_decimal_columns as F.median's, WR-192). ``percentage`` is a
    number from 0 to 1, a list or tuple of them, or lit() of one. A frequency other than 1 is refused, as in Spark
    SQL here (WR-177): each value would be counted once, where Spark counts it that many times."""
    if not _frequency_is_1(frequency):
        raise ValueError(_PERCENTILE_FREQUENCY)
    many = isinstance(percentage, (list, tuple))
    if many and any(isinstance(p, Column) for p in percentage):
        raise ValueError(_COLUMN_IN_LIST.format(fn="percentile"))
    given = list(percentage) if many else [_percentage_value(percentage)]
    for p in given:
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0.0 <= float(p) <= 1.0:
            raise ValueError(_PERCENTAGE_RANGE.format(value=p))
    shown = [_spark_text(p) for p in given]  # as Spark names them: 0.5, 1, 1.0E-5, array(0.25, 0.75) (WR-197)
    spark_name = f"array({', '.join(shown)})" if many else shown[0]
    numbers = [repr(float(p)) for p in given]
    duck = f"[{', '.join(numbers)}]" if many else numbers[0]
    # the values read as doubles as F.median reads them, so an interval column is found the same way (WR-192)
    value = _col_sql(_call("median(CAST({0} AS DOUBLE))", col))
    if not (value.lower().startswith("median(") and value.endswith(")")):  # DuckDB wrote it back another way
        raise ValueError(f"percentile() of {_name_of(col)} couldn't be written for DuckDB here, so nothing ran. "
                         "Write it as percentile() in spark.sql() instead.")
    none = " FILTER (WHERE FALSE)" if many and not given else ""  # [] is NULL in Spark, DuckDB's [] (WR-199)
    return _sql(f"quantile_cont({value[len('median('):-1]}, {duck}){none}").alias(f"percentile({_name_of(col)}, {spark_name}, 1)")


_PERCENTILE_FREQUENCY = ("percentile() with a frequency other than 1 isn't supported on this PC, so nothing ran. It "
                         "would count each value once, where Spark counts it that many times. Leave the frequency out "
                         "or make it 1, or repeat each row that many times first.")
_PERCENTAGE_RANGE = "percentile()'s percentage must be a number from 0.0 to 1.0, as in Spark (current value = {value})."


def _frequency_is_1(frequency: Any) -> bool:
    """The frequency 1, given as an int or as lit(1), as Spark takes it."""
    if isinstance(frequency, Column):
        number = _LIT_NUMBER.fullmatch(str(frequency.expr).strip())
        return number is not None and number[1] == "1"
    return isinstance(frequency, int) and not isinstance(frequency, bool) and frequency == 1


def _percentage_value(percentage: Any) -> Any:
    """A percentage given as a number, or as lit() of one (its constant)."""
    if isinstance(percentage, Column):
        text = str(percentage.expr).strip()
        if len(text) > _CONSTANT_TEXT_MAX:  # lit(0.5) under 4 casts is under 200 characters
            return text
        inner = text
        for _ in range(4):  # lit(0.5).cast("double") is a cast of lit()'s own CAST, written over a few lines on 2.0
            peeled = _peel_number_cast(inner)
            if peeled is None:
                break
            inner = peeled
        number = _LIT_NUMBER.fullmatch(inner)
        if number is None:
            return text  # not a constant number: refused by the range check
        return int(number[1]) if number[1].lstrip("-").isdigit() else float(number[1])  # lit(1) is named 1, as Spark
    return percentage


_CONSTANT_TEXT_MAX = 512
# PySpark's lit() of a list refuses a Column in it, so F.percentile(c, [F.lit(0.25), 0.75]) stops there (WR-197)
_COLUMN_IN_LIST = ("{fn}()'s list of percentages can't hold a column, as in PySpark (COLUMN_IN_LIST), so nothing "
                   "ran. Give the numbers themselves, as in [0.25, 0.75].")


def _peel_number_cast(text: str) -> str | None:
    """``text`` inside a number type's CAST, or None: CAST(x AS DOUBLE), and CAST((\\nx\\n) AS DOUBLE) as DuckDB 2.0
    writes lit(0.5).cast("double"). String checks and an end-anchored type match, so the work is linear (Security)."""
    if not text[:5].upper() == "CAST(":
        return None
    suffix = _NUMBER_TYPE_END.search(text)
    if suffix is None:
        return None
    inner = text[5:suffix.start()].strip()
    if inner.startswith("(") and inner.endswith(")"):
        inner = inner[1:-1].strip()
    return inner


# " AS <number type>)" at the end of a CAST: the type's name is at most a few characters
_NUMBER_TYPE_END = re.compile(r' AS "?(?:DOUBLE|FLOAT|REAL|DECIMAL\(\d{1,2},\s?\d{1,2}\))"?\)\Z', re.I)


# lit(0.5) as DuckDB writes it back: 0.5, or CAST(0.5 AS "DOUBLE")
_LIT_NUMBER = re.compile(r'\(?(?:CAST\()?\s*(-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)\s*(?:AS "?[A-Z]+"?\))?\)?', re.I)


def _each_over(col: Column) -> Column:
    """``col`` marked as this engine's rewrite of one Spark aggregate, so .over(w) puts OVER on each
    aggregate call inside it (WR-1060)."""
    col._fd_each_over = True  # type: ignore[attr-defined]
    return col


# skewness and corr are Spark's (population skewness, NULL for no spread) on every DuckDB, not DuckDB's
# own; DuckDB's Spark API gives its sample skewness and NaN on 1.x
def kurtosis(col: Any) -> Column:
    return _each_over(_call("kurtosis({0})", col))


def skewness(col: Any) -> Column:
    return _each_over(_call("skewness({0})", col))


def corr(col1: Any, col2: Any) -> Column:
    return _each_over(_call("corr({0}, {1})", col1, col2))


def array_agg(col: Any) -> Column:  # Spark's collect_list: NULLs left out
    return collect_list(col)


_TRUNC = {"year": "year", "yyyy": "year", "yy": "year", "quarter": "quarter", "month": "month", "mon": "month",
          "mm": "month", "week": "week"}


def trunc(date: Any, format: str) -> Column:  # noqa: A002
    unit = _TRUNC.get(format.lower())
    if unit is None:  # Spark gives null for a format it doesn't know
        return _sql("CAST(NULL AS DATE)")
    return _sql(f"CAST(date_trunc('{unit}', CAST({_col_sql(date)} AS DATE)) AS DATE)")


def next_day(date: Any, dayOfWeek: str) -> Column:  # noqa: N803
    return _call(f"next_day({{0}}, {_lit(dayOfWeek)})", date)


def from_utc_timestamp(timestamp: Any, tz: str) -> Column:
    return _call(f"from_utc_timestamp({{0}}, {_lit(tz)})", timestamp)


def to_utc_timestamp(timestamp: Any, tz: str) -> Column:
    return _call(f"to_utc_timestamp({{0}}, {_lit(tz)})", timestamp)


def sha1(col: Any) -> Column:
    return _call("sha1({0})", col)


def crc32(col: Any) -> Column:
    return _call("crc32({0})", col)


def xxhash64(*cols: Any) -> Column:
    return _call(f"xxhash64({', '.join('{%d}' % i for i in range(len(cols)))})", *cols)


def _spark_hash(*cols: Any) -> Column:
    """F.hash: Spark's hash (named apart here so this module keeps Python's own hash)."""
    return _call(f"hash({', '.join('{%d}' % i for i in range(len(cols)))})", *cols)


def uuid() -> Column:
    return _sql("CAST(uuid() AS VARCHAR)")


def nanvl(col1: Any, col2: Any) -> Column:
    return _sql(f"CASE WHEN isnan({_col_sql(col1)}) THEN {_col_sql(col2)} ELSE {_col_sql(col1)} END")


def format_number(col: Any, d: int) -> Column:
    """#,###,###.## rounded half-even to d places, as Spark's DecimalFormat does. A decimal or an
    integer is rounded by its value. A double is rounded from the digits Java prints for it, padded with
    zeros past them: its shortest digits (2.345, not 2.34500000000000019...), but the exact whole number for
    a whole double from 2**53 to 2**62 (Java prints those). When those digits fall on a tie at
    the last place, the double's exact binary value decides (2.345 is a little above 2.345, so 2.35;
    2.675 a little below, so 2.67; 0.125 is exactly a tie, so 0.12). DuckDB's round_even does none of
    this the same on 1.x and 2.0, so it is done on exact decimals by hand and printed from their digits."""
    x, d = _col_sql(col), int(d)
    if d < 0:  # NULL text in Spark, which answered with the number's digits here (WR-1310)
        return _sql("CAST(NULL AS VARCHAR)")
    if not 0 <= d <= 18:
        return _sql(f"printf('%,.{max(d, 0)}f', {x})")
    double = f"CAST({x} AS DOUBLE)"
    negative = f"({x} < 0 OR ({x} = 0 AND CAST({double} AS VARCHAR) LIKE '-%'))"  # -0.0 prints -0, as in Java
    unit = f"CAST('1e-{d}' AS DECIMAL(38, 20))"
    # printf prints a double's exact digits; a VARCHAR, its shortest ones.
    exact = f"CAST(printf('%.20f', {double}) AS DECIMAL(38, 20))"
    shortest = f"CAST(CAST({double} AS VARCHAR) AS DECIMAL(38, 20))"
    # Which side of its shortest digits the exact value lies (-1, 0, 1). Below 1, 37 places show it.
    side = (f"CASE WHEN abs({double}) < 1 THEN sign(CAST(printf('%.37f', {double}) AS DECIMAL(38, 37)) - "
            f"CAST(CAST({double} AS VARCHAR) AS DECIMAL(38, 37))) ELSE sign({exact} - {shortest}) END")
    near = f"round({shortest}, {d})"  # half away from zero
    tie = f"abs({shortest} - {near}) * 2 = {unit}"
    from_shortest = (f"CASE WHEN NOT ({tie}) THEN {near} WHEN {side} * sign({double}) > 0 THEN {near} "
                     f"WHEN {side} * sign({double}) < 0 THEN {near} - sign({double}) * {unit} "
                     f"ELSE {_half_even(shortest, d)} END")
    whole = f"CAST(printf('%.0f', {double}) AS DECIMAL(38, 0))"  # from 2**53 to 2**62 (a whole double), its exact digits
    whole_shortest = f"CAST(CAST({double} AS VARCHAR) AS DECIMAL(38, 0))"  # from 2**62, its shortest digits
    # Beyond the exact decimals DuckDB's own rounding prints it, as before. NaN and infinity print as
    # DecimalFormat prints them.
    big = f"printf('%,.{d}f', round_even({x}, {d}))"
    special = (f"WHEN isnan({double}) THEN 'NaN' WHEN isinf({double}) THEN "
               f"CASE WHEN {x} < 0 THEN '-∞' ELSE '∞' END")
    return _sql(f"CASE WHEN typeof({x}) IN ('DOUBLE', 'FLOAT') THEN (CASE {special} "
                f"WHEN abs({x}) >= 9007199254740992 AND abs({x}) < 4611686018427387904 THEN {_printed(whole, d, negative)} "
                f"WHEN abs({x}) < 1e17 THEN {_printed(from_shortest, d, negative)} "
                f"WHEN abs({x}) < 1e37 THEN {_printed(whole_shortest, d, negative)} ELSE {big} END) "
                f"WHEN abs({double}) < 1e20 THEN "
                f"{_printed(_half_even(f'CAST({x} AS DECIMAL(38, 18))', d), d, negative)} ELSE {big} END")


def _half_even(v: str, d: int) -> str:
    """``v``, an exact decimal, rounded half-even to ``d`` places (a decimal). A NULL stays NULL."""
    unit = f"CAST('1e-{d}' AS DECIMAL(38, 20))"
    r = f"round({v}, {d})"  # half away from zero, exact on a decimal
    tie_to_odd = f"abs({v} - {r}) * 2 = {unit} AND CAST({r} * CAST('1e{d}' AS DECIMAL(38, 0)) AS HUGEINT) % 2 <> 0"
    return f"CASE WHEN {tie_to_odd} THEN {r} - sign({v}) * {unit} ELSE {r} END"


def _printed(rounded: str, d: int, negative: str) -> str:
    """``rounded``, a decimal with no more than ``d`` places, with thousands separators and ``d``
    places, from its digits rather than through a double, so all of them are exact (BIGINT's largest is
    9,223,372,036,854,775,807). A negative value that rounds to zero keeps its sign, as DecimalFormat
    prints it (-0.25 -> -0)."""
    whole = f"trunc(abs({rounded}))"
    places = "" if d == 0 else (f" || '.' || lpad(CAST(CAST((abs({rounded}) - {whole}) * CAST('1e{d}' AS "
                                f"DECIMAL(38, 0)) AS HUGEINT) AS VARCHAR), {d}, '0')")
    return f"CASE WHEN {negative} THEN '-' ELSE '' END || format('{{:,}}', CAST({whole} AS HUGEINT)){places}"


def to_json(col: Any, options: Any = None) -> Column:
    """DuckDB's to_json; install wraps it (_typed_to_json) so a select writes it as Spark does, options and all."""
    return _call("to_json({0})", col)


def substring(str: Any, pos: int, len: int) -> Column:  # noqa: A002
    """Position 0 counts as 1, and a negative length takes nothing (WR-1313; DuckDB counted back from pos), as in
    Spark."""
    return _call(f"substring({{0}}, {int(pos)}, {max(int(len), 0)})", str).alias(
        f"substring({_name_of(str)}, {int(pos)}, {int(len)})")


def concat(*cols: Any) -> Column:
    """NULL when any input is NULL, as in Spark (DuckDB's concat skips NULLs)."""
    return _call(f"concat({', '.join('{%d}' % i for i in range(len(cols)))})", *cols).alias(
        f"concat({', '.join(_name_of(c) for c in cols)})")


def slice(x: Any, start: Any, length: Any) -> Column:  # noqa: A001
    """``length`` elements from ``start`` (1-based; negative counts from the end), as in Spark."""
    cols = [x] + [v for v in (start, length) if not isinstance(v, int)]
    holes = iter(f"{{{i}}}" for i in range(1, len(cols)))
    args = ", ".join(str(v) if isinstance(v, int) else next(holes) for v in (start, length))
    return _call(f"slice({{0}}, {args})", *cols).alias(
        f"slice({_name_of(x)}, {', '.join(str(v) if isinstance(v, int) else _name_of(v) for v in (start, length))})")


def add_months(start: Any, months: Any) -> Column:
    """A date ``months`` months after ``start``, also for text or a timestamp, as in Spark."""
    if isinstance(months, int):
        return _call(f"add_months({{0}}, {months})", start).alias(f"add_months({_name_of(start)}, {months})")
    return _call("add_months({0}, {1})", start, months).alias(
        f"add_months({_name_of(start)}, {_name_of(months)})")


def initcap(col: Any) -> Column:
    """Each word's first letter upper case and the rest lower case, as in Spark (DuckDB's initcap
    only upper-cases first letters)."""
    return _call("initcap({0})", col).alias(f"initcap({_name_of(col)})")


def expr(text: str) -> Column:
    """A Spark SQL expression, read as spark.sql reads one. ``AS name`` names the column;
    otherwise it is named as Spark names the expression, not after its DuckDB SQL. An aggregate with a FILTER
    clause is marked, so .over(w) refuses it as Spark does (WR-1050)."""
    read = _parse(text)
    col = _expr(read, text)
    body = read.this if isinstance(read, exp.Alias) else read  # "sum(x) FILTER (WHERE x > 1) AS s" too
    if isinstance(body, exp.Filter):
        col._fd_filtered = spark_windows.filtered_window(body)  # type: ignore[attr-defined]
    return col


def _expr(read: exp.Expression, text: str) -> Column:
    # as spark.sql reads it, in a SELECT (a rewrite replaces a node in its parent)
    select = spark_sql.spark_legacy_times(spark_sql.spark_fixes(spark_sql.spark_legacy_casts(exp.select(read.copy()))))
    item = cast(exp.Select, select).expressions[0]
    body = item.this if isinstance(item, exp.Alias) else item
    _typed_sequences(body)
    _typed_date_intervals(body)
    if isinstance(read, exp.Alias):
        aliased = _sql(spark_sql.duckdb_sql(body)).alias(read.alias)
        aliased._fd_spark, aliased._fd_spark_text = read, text  # type: ignore[attr-defined]  # MISSING_GROUP_BY
        return aliased
    col = _sql(spark_sql.duckdb_sql(body))
    col._fd_spark, col._fd_spark_text = read, text  # type: ignore[attr-defined]  # .over(w) checks it (WR-934)
    if isinstance(read, (exp.Column, exp.Star)):
        return col
    named = spark_sql_names.column_name(read)
    if named is not None:
        return _named(col, named)
    shown = read.copy()  # Spark's name drops a string literal's quotes
    for literal in list(shown.find_all(exp.Literal)):
        if literal.is_string:
            if literal is shown:
                return _named(col, literal.this)
            literal.replace(exp.Var(this=literal.this))
    return _named(col, spark_sql.spark_name(shown))


def _typed_sequences(body: exp.Expression) -> None:
    """Each sequence(start, stop[, step]) in an F.expr or selectExpr text, noted as F.sequence notes it, so a
    select gives it the form its arguments' types call for: generate_series alone counts up only, so
    sequence(1, a) gave [] for a negative a (WR-1058)."""
    for node in body.find_all(exp.GenerateSeries):
        if node.args.get("is_end_exclusive"):
            continue
        parts = [node.args[k] for k in ("start", "end", "step") if node.args.get(k) is not None]
        key = str(duckdb.SQLExpression(spark_sql.duckdb_sql(node)))
        if len(_TYPED) >= _TYPED_KEPT:
            _TYPED.pop(next(iter(_TYPED)))
        _TYPED[key] = ("sequence", tuple(f"({spark_sql.duckdb_sql(p)})" for p in parts))


def _interval_unit_result(node: exp.Expression) -> str | None:
    """"date" or "time" for an INTERVAL n <unit> of one unit (_interval_result's rule), else None."""
    unit = node.args.get("unit") if isinstance(node, exp.Interval) else None
    name = unit.name.upper() if isinstance(unit, exp.Var) else ""
    return "date" if name in _DATE_UNITS else "time" if name in _TIME_UNITS else None


def _typed_date_intervals(body: exp.Expression) -> None:
    """Each date + or - INTERVAL n <unit> inside an F.expr or selectExpr text, noted as Column + F.expr("INTERVAL
    ...") notes it, so a select types it as Spark does when the other side is a date: F.expr("d + INTERVAL 1 DAY")
    was DuckDB's timestamp, where Spark gives a date (WR-1317)."""
    for node in body.find_all(exp.Add, exp.Sub):
        sign = "minus" if isinstance(node, exp.Sub) else "plus"
        if result := _interval_unit_result(node.expression):
            date, interval = node.this, node.expression
        elif sign == "plus" and (result := _interval_unit_result(node.this)):
            date, interval = node.expression, node.this
        else:
            continue
        key = str(duckdb.SQLExpression(spark_sql.duckdb_sql(node)))
        if len(_TYPED) >= _TYPED_KEPT:
            _TYPED.pop(next(iter(_TYPED)))
        _TYPED[key] = (f"date_interval_{sign}_{result}",
                       (f"({spark_sql.duckdb_sql(date)})", f"({spark_sql.duckdb_sql(interval)})"))


def to_date(col: Any, format: str | None = None) -> Column:  # noqa: A002 - PySpark's name
    """A date from a date, timestamp or text, in ``format`` when given. Text that isn't a date gives
    NULL, as in Spark with ANSI off (EA-015); DuckDB's own to_date stops the query, and refuses a format."""
    named = f"to_date({_name_of(col)}" + ("" if format is None else f", {format}") + ")"
    call = "to_date({0})" if format is None else f"to_date({{0}}, {_lit(format)})"
    return _call(call, col).alias(named)


def to_timestamp(col: Any, format: str | None = None) -> Column:  # noqa: A002
    """A timestamp from a date, timestamp or text, in ``format`` when given. Text that isn't one gives
    NULL, as in Spark with ANSI off (EA-015)."""
    named = f"to_timestamp({_name_of(col)}" + ("" if format is None else f", {format}") + ")"
    call = "to_timestamp({0})" if format is None else f"to_timestamp({{0}}, {_lit(format)})"
    return _call(call, col).alias(named)


_count = F.count
_first, _last = F.first, F.last


def first(col: Any, ignorenulls: bool = False) -> Column:
    """``ignorenulls=True`` gives the first value that isn't NULL, as in Spark."""
    if not ignorenulls:
        return _first(col)
    q = _col_sql(col)
    return _sql(f"first({q}) FILTER (WHERE {q} IS NOT NULL)").alias(f"first({_name_of(col)})")


def last(col: Any, ignorenulls: bool = False) -> Column:
    """``ignorenulls=True`` gives the last value that isn't NULL, as in Spark."""
    if not ignorenulls:
        return _last(col)
    q = _col_sql(col)
    return _sql(f"last({q}) FILTER (WHERE {q} IS NOT NULL)").alias(f"last({_name_of(col)})")


def count(col: Any) -> Column:
    """``count("*")`` counts rows, as in Spark."""
    return _sql("count(*)") if isinstance(col, str) and col == "*" else _count(col)


def _arg(value: Any) -> str:
    """DuckDB SQL for a function argument: a name is a column, as in PySpark; a number is a literal."""
    return _col_sql(value) if isinstance(value, str) else _operand_sql(value)


def _text(value: str) -> str:
    """A Python string as a DuckDB string literal."""
    return str(duckdb.ConstantExpression(str(value)))


def bool_and(col: Any) -> Column:
    return _sql(f"bool_and({_arg(col)})")


def every(col: Any) -> Column:
    return bool_and(col)


def bool_or(col: Any) -> Column:
    return _sql(f"bool_or({_arg(col)})")


def some(col: Any) -> Column:
    return bool_or(col)


def count_if(col: Any) -> Column:
    return _sql(f"CAST(coalesce(count_if({_arg(col)}), 0) AS BIGINT)")


def bit_and(col: Any) -> Column:
    return _sql(f"bit_and({_arg(col)})")


def bit_or(col: Any) -> Column:
    return _sql(f"bit_or({_arg(col)})")


def bit_xor(col: Any) -> Column:
    return _sql(f"bit_xor({_arg(col)})")


def _positive_log(col: Any, sql: str, above: str = "0") -> Column:
    """A logarithm, NULL where Spark's is (at or below ``above``); DuckDB's stops the query there."""
    x = f"CAST({_arg(col)} AS DOUBLE)"
    return _sql(f"(CASE WHEN {x} > {above} THEN {sql.replace('{x}', x)} END)")


def ln(col: Any) -> Column:
    return _positive_log(col, "ln({x})")


def log(arg1: Any, arg2: Any = None) -> Column:
    """``log(col)`` is the natural logarithm; ``log(base, col)`` the logarithm in ``base``. NULL at or
    below zero, as in Spark."""
    if arg2 is None:
        return ln(arg1)
    base = f"CAST({_arg(arg1)} AS DOUBLE)"
    return _positive_log(arg2, f"(CASE WHEN {base} > 0 THEN ln({{x}}) / ln({base}) END)")


def log10(col: Any) -> Column:
    return _positive_log(col, "log10({x})")


def log2(col: Any) -> Column:
    return _positive_log(col, "(ln({x}) / ln(2.0))")  # Spark's: log(x) / log(2)


def log1p(col: Any) -> Column:
    # ln(1 + x), accurate for a tiny x too: ln(u) * x / (u - 1) with u = 1 + x
    return _positive_log(col, "(CASE WHEN 1 + {x} = 1 THEN {x} ELSE ln(1 + {x}) * {x} / ((1 + {x}) - 1) END)", "-1")


def pow(col1: Any, col2: Any) -> Column:  # noqa: A001 - PySpark's name
    return _sql(f"pow(CAST({_arg(col1)} AS DOUBLE), CAST({_arg(col2)} AS DOUBLE))")


def power(col1: Any, col2: Any) -> Column:
    return pow(col1, col2)


def ceil(col: Any) -> Column:
    """Spark's ceil: a BIGINT of a double, float, whole number or text, and decimal(p - s + 1, 0) of a
    decimal(p, s), as the frame types it (spark_decimals). DuckDB 2.0's own makes even a decimal's a BIGINT."""
    return _sql(f"CEIL({_arg(col)})")


def ceiling(col: Any) -> Column:
    return ceil(col)


def floor(col: Any) -> Column:
    """Spark's floor, typed as ceil is."""
    return _sql(f"FLOOR({_arg(col)})")


def factorial(col: Any) -> Column:
    """n! as a BIGINT, NULL below 0 or above 20, as in Spark."""
    x = _arg(col)
    return _sql(f"(CASE WHEN {x} BETWEEN 0 AND 20 THEN CAST(factorial(CAST({x} AS INTEGER)) AS BIGINT) END)")


def bin(col: Any) -> Column:  # noqa: A001 - PySpark's name
    """The value as a whole number in binary; a negative one in 64-bit two's complement, as in Spark."""
    return _sql(f"bin(CAST(trunc({_arg(col)}) AS BIGINT))")


def locate(substr: str, str: Any, pos: int = 1) -> Column:  # noqa: A002 - PySpark's name
    """The 1-based place of ``substr`` in ``str`` from ``pos`` on, 0 when it isn't there, as in Spark."""
    s, pos = _arg(str), int(pos)
    if pos < 1 or substr == "":  # Spark: 0 before the first character; an empty substr is found at 1
        return _sql(f"(CASE WHEN {s} IS NOT NULL THEN {0 if pos < 1 else 1} END)")
    found = f"instr(substring({s}, {pos}), {_text(substr)})"
    return _sql(f"CAST((CASE WHEN {found} = 0 THEN 0 ELSE {found} + {pos - 1} END) AS INTEGER)")


def substring_index(str: Any, delim: str, count: int) -> Column:  # noqa: A002 - PySpark's name
    """The text before the ``count``-th ``delim`` (after it, counting from the end, when negative)."""
    s, count = _arg(str), int(count)
    if count == 0 or delim == "":
        return _sql(f"(CASE WHEN {s} IS NOT NULL THEN '' END)")
    parts = f"string_split({s}, {_text(delim)})"
    picked = f"{parts}[1:{count}]" if count > 0 else f"{parts}[{count}:]"
    return _sql(f"array_to_string({picked}, {_text(delim)})")


def translate(srcCol: Any, matching: str, replace: str) -> Column:  # noqa: N803 - PySpark's name
    return _sql(f"translate({_arg(srcCol)}, {_text(matching)}, {_text(replace)})")


def char_length(str: Any) -> Column:  # noqa: A002 - PySpark's name
    return _sql(f"CAST(length(CAST({_arg(str)} AS VARCHAR)) AS INTEGER)")


def character_length(str: Any) -> Column:  # noqa: A002
    return char_length(str)


def split(str: Any, pattern: str, limit: int = -1) -> Column:  # noqa: A002 - PySpark's name
    """``str`` split around matches of the regex ``pattern``; with ``limit`` above 0, at most that many
    parts, the last holding the rest, as in Spark. An empty pattern splits into characters."""
    s, limit = _arg(str), int(limit)
    if pattern == "":
        # empty text is [""], as in Spark (DuckDB 2.0.1 splits '' around '' into []); the text is read once
        chars = "string_split(kf_s, '')" if limit <= 0 else f"string_split(kf_s, '')[1:{limit}]"
        return _sql(f"(list_transform([{s}], lambda kf_s: CASE WHEN kf_s = '' THEN [''] ELSE {chars} END))[1]")
    parts = f"regexp_split_to_array({s}, {_text(pattern)})"
    if limit <= 0:
        return _sql(parts)
    seps = f"regexp_extract_all({s}, {_text(pattern)})"
    before = (f"coalesce(list_sum(list_transform({parts}[1:{limit - 1}], lambda kf_p: length(kf_p))), 0) + "
              f"coalesce(list_sum(list_transform({seps}[1:{limit - 1}], lambda kf_p: length(kf_p))), 0)")
    return _sql(f"(CASE WHEN {s} IS NULL THEN NULL WHEN len({parts}) <= {limit} THEN {parts} "
                f"ELSE list_concat({parts}[1:{limit - 1}], [substring({s}, CAST({before} + 1 AS BIGINT))]) END)")


def isnan(col: Any) -> Column:
    """Whether the value is NaN: false, not NULL, for a NULL, as in Spark."""
    return _sql(f"coalesce(isnan(CAST({_arg(col)} AS DOUBLE)), false)")


# DuckDB 1.5 writes a column's lambda back as (lambda x: ...), in parentheses sqlglot doesn't read. Quoted
# text is matched first and kept, so a string that holds "(lambda x: " is left as it is. ("(lambda" is never
# inside a quoted name's match: a quoted text alternative starts at a quote.)
_LAMBDA_NAME = r"""(?:[A-Za-z_]\w*|"(?:[^"]|"")+")"""  # DuckDB quotes a name it made, such as "=t"
_PAREN_LAMBDA = re.compile(rf"""('(?:[^']|'')*'|"(?:[^"]|"")*")|\(lambda ({_LAMBDA_NAME}(?:, {_LAMBDA_NAME})*): """)


def _readable(text: str) -> str:
    """A column's DuckDB SQL as sqlglot reads it: (lambda x: ...) as (x -> ...)."""
    def arrow(m: re.Match[str]) -> str:
        if m[1]:
            return m[1]
        return f"({m[2]} -> " if "," not in m[2] else f"(({m[2]}) -> "
    return _PAREN_LAMBDA.sub(arrow, text)


def _over_columns(template: exp.Expression, cols: Any) -> Column:
    """A Spark SQL rewrite (fj_arg0, fj_arg1, ... for the columns) written as DuckDB SQL."""
    args = [cast(exp.Expression, sqlglot.parse_one(_readable(_col_sql(c)), read="duckdb")) for c in cols]
    return _sql(spark_sql.duckdb_sql(spark_builtins_sql._with_args(template, args)))


def format_string(format: str, *cols: Any) -> Column:  # noqa: A002 - PySpark's name
    """Java's String.format over the columns, as in Spark: a NULL prints as null (false for %b)."""
    return _over_columns(cast(exp.Expression, sqlglot.parse_one(
        spark_builtins_sql.java_format_sql(format, len(cols)), read="duckdb")), cols)


def printf(format: Any, *cols: Any) -> Column:  # noqa: A002 - PySpark's name
    """format_string, with the format as a literal Column (F.lit("%s")) or as text."""
    if isinstance(format, Column):
        text = str(format.expr)
        if not (text.startswith("'") and text.endswith("'")):
            raise TypeError("printf() takes its format as text or F.lit(...) on this PC, not a column.")
        format = text[1:-1].replace("''", "'")  # noqa: A001
    return format_string(format, *cols)


def conv(col: Any, fromBase: int, toBase: int) -> Column:  # noqa: N803 - PySpark's names
    """A number written in ``fromBase`` rewritten in ``toBase`` (negative: signed), as in Spark."""
    template = spark_sql._from_template(spark_sql._ANON_TEMPLATES["CONV"],
                                        [exp.column("fj_arg0"), exp.Literal.number(int(fromBase)),
                                         exp.Literal.number(int(toBase))])
    return _over_columns(template, [col])


def _seeded(seed: int, salt: int) -> str:
    """A number in [0, 1) for each row, the same each run for a seed: the row's place hashed with it."""
    return f"(CAST(hash(row_number() OVER (), {int(seed)}, {salt}) >> 11 AS DOUBLE) / 9007199254740992.0)"


def rand(seed: int | None = None) -> Column:
    """Uniform in [0, 1). A seed gives the same numbers each run on this PC (not Spark's numbers)."""
    return _sql("random()" if seed is None else _seeded(seed, 0))


def randn(seed: int | None = None) -> Column:
    """Standard normal. A seed gives the same numbers each run on this PC (not Spark's numbers)."""
    u1, u2 = ("(1.0 - random())", "random()") if seed is None else (f"(1.0 - {_seeded(seed, 1)})", _seeded(seed, 2))
    return _sql(f"(sqrt(-2.0 * ln({u1})) * cos(2.0 * pi() * {u2}))")


FUNCTIONS = {name: obj for name, obj in list(globals().items())
             if callable(obj) and not name.startswith("_") and getattr(obj, "__module__", "") == __name__
             and name not in ("spark_expr", "install")}
FUNCTIONS |= {"countDistinct": count_distinct, "sumDistinct": sum_distinct, "count": count, "hash": _spark_hash}


# ---- windows

class WindowSpec:
    """``Window.partitionBy(...).orderBy(...).rowsBetween(...)``, used with ``Column.over``."""

    def __init__(self, partition: tuple = (), order: tuple = (), frame: str = ""):
        self._partition, self._order, self._frame = partition, order, frame

    def partitionBy(self, *cols: Any) -> WindowSpec:  # noqa: N802
        return WindowSpec(_flat(cols), self._order, self._frame)

    def orderBy(self, *cols: Any) -> WindowSpec:  # noqa: N802
        return WindowSpec(self._partition, _flat(cols), self._frame)

    def rowsBetween(self, start: int, end: int) -> WindowSpec:  # noqa: N802
        return WindowSpec(self._partition, self._order, f"ROWS BETWEEN {_bound(start)} AND {_bound(end)}")

    def rangeBetween(self, start: int, end: int) -> WindowSpec:  # noqa: N802
        return WindowSpec(self._partition, self._order, f"RANGE BETWEEN {_bound(start)} AND {_bound(end)}")

    def sql(self) -> str:
        parts = []
        if self._partition:
            parts.append("PARTITION BY " + ", ".join(_col_sql(c) for c in self._partition))
        if self._order:
            parts.append("ORDER BY " + ", ".join(f"{_col_sql(c)} {_order_of(c)}"
                                                 for c in self._order))
        if self._frame:
            parts.append(self._frame)
        return " ".join(parts)


class Window:
    unboundedPreceding = -sys.maxsize - 1  # noqa: N815 - PySpark's names
    unboundedFollowing = sys.maxsize  # noqa: N815
    currentRow = 0  # noqa: N815

    @staticmethod
    def partitionBy(*cols: Any) -> WindowSpec:  # noqa: N802
        return WindowSpec().partitionBy(*cols)

    @staticmethod
    def orderBy(*cols: Any) -> WindowSpec:  # noqa: N802
        return WindowSpec().orderBy(*cols)

    @staticmethod
    def rowsBetween(start: int, end: int) -> WindowSpec:  # noqa: N802
        return WindowSpec().rowsBetween(start, end)

    @staticmethod
    def rangeBetween(start: int, end: int) -> WindowSpec:  # noqa: N802
        return WindowSpec().rangeBetween(start, end)


def _flat(cols: tuple) -> tuple:
    return tuple(cols[0]) if len(cols) == 1 and isinstance(cols[0], (list, tuple)) else cols


def _bound(n: int) -> str:
    if n <= Window.unboundedPreceding:
        return "UNBOUNDED PRECEDING"
    if n >= Window.unboundedFollowing:
        return "UNBOUNDED FOLLOWING"
    if n == 0:
        return "CURRENT ROW"
    return f"{abs(int(n))} {'PRECEDING' if n < 0 else 'FOLLOWING'}"


# Spark's sort orders. DuckDB's sort expressions don't print their direction, so a window's
# ORDER BY reads it from here.
_ORDERS = {"asc": "ASC NULLS FIRST", "desc": "DESC NULLS LAST", "asc_nulls_first": "ASC NULLS FIRST",
           "asc_nulls_last": "ASC NULLS LAST", "desc_nulls_first": "DESC NULLS FIRST", "desc_nulls_last": "DESC NULLS LAST"}


def _order_of(c: Any) -> str:
    """The sort order ``.asc()``/``.desc()`` set on ``c``. Read from the instance itself: DuckDB's
    ``Column.__getattr__`` answers any other name with a struct-field column, so getattr's default
    would never be used."""
    return vars(c).get("_fd_order", "ASC NULLS FIRST") if isinstance(c, Column) else "ASC NULLS FIRST"


# A column's name with DuckDB's relation qualifier (unnamed_relation_<hex>.age) left out, as Spark shows it.
# DuckDB's own name for a frame: unnamed_relation_<hex>, or arrow_object_<hex> for one read from Arrow
# (a polars or pyarrow frame, or inferred rows)
_RELATION = re.compile(r'"?\b(?:unnamed_relation|arrow_object)_[0-9a-f]+"?\.')  # quoted on DuckDB 2.0
# A quoted identifier ("name", quoted as a keyword) or a string literal ('x') in DuckDB's name, read
# left to right in one pass so a quote inside one never pairs with the next: Spark writes each bare.
_QUOTED = re.compile(r'"((?:[^"]|"")*)"|\'((?:[^\']|\'\')*)\'')


def _named(col: Column, name: str) -> Column:
    """``col`` carrying Spark's name for it, which select and agg give it (see _spark_named_cols). An
    alias would name it too, but DuckDB writes an alias inside a function's arguments as name := ...,
    which would then show in the name of any function around it."""
    col._fd_name = name  # type: ignore[attr-defined]
    return col


def _spark_named_cols(cols: Any) -> Any:
    """Columns given to select or agg, each one that carries Spark's name aliased to it."""
    return [c.alias(vars(c).get("_fd_top") or vars(c)["_fd_name"]) if isinstance(c, Column) and vars(c).get("_fd_name")
            else c for c in cols]


def _field_names(frame: Any, cols: Any) -> Any:
    """``col[key]`` and ``col.key`` are named col.key when col is a struct (its field) and col[key] when
    it's a map, as in Spark; which one is known only from the frame's types, here."""
    relation = getattr(frame, "relation", None)
    if relation is None:  # not `or`: a relation's truth value is its row count, which runs it
        relation = getattr(getattr(frame, "_df", None), "relation", None)
    for c in cols:
        field = vars(c).get("_fd_field") if isinstance(c, Column) else None
        if field is None or relation is None or "_fd_top" in vars(c):
            continue
        base, key = field
        try:
            kind = str(relation.project(_col_sql(base)).types[0])
        except duckdb.Error:  # the frame can't read it; the select itself says why
            continue
        if kind.upper().startswith("STRUCT"):
            c._fd_name = f"{_spark_text(base)}.{key}"
    return cols


def _naming(fn: Any) -> Any:
    """DataFrame.select, DataFrame.agg and GroupedData.agg, giving their columns Spark's names."""
    def call(self: Any, *cols: Any) -> Any:
        if len(cols) == 1 and isinstance(cols[0], list):
            return fn(self, _spark_named_cols(_field_names(self, cols[0])))
        return fn(self, *_spark_named_cols(_field_names(self, list(cols))))
    call.__name__ = getattr(fn, "__name__", "call")
    call.__doc__ = fn.__doc__
    return call


def _unquote(m: re.Match[str]) -> str:
    return m.group(1).replace('""', '"') if m.group(1) is not None else m.group(2).replace("''", "'")


def _spark_text(value: Any) -> str:
    """``value`` as Spark writes it inside a generated column name: a column by its name, a string as
    is, None as NULL, a double as Java writes it."""
    if isinstance(value, Column):
        if (name := vars(value).get("_fd_name")) is not None:
            return str(name)
        return _QUOTED.sub(_unquote, _RELATION.sub("", value.expr.get_name()))
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return _java_double(value)
    return str(value)


def _operand_sql(value: Any) -> str:
    """``value`` as DuckDB SQL: a column's own expression, or a literal (NaN and infinities spelled out,
    which DuckDB's constant would print as NULL)."""
    if isinstance(value, Column):
        return _col_sql(value)
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return f"CAST('{value!r}' AS DOUBLE)"
    return str(duckdb.ConstantExpression(value))


def _double_lit(fn: Any) -> Any:
    """F.lit of a Python float is a DOUBLE in Spark. DuckDB 1.5 writes its constant as bare digits (0.285), which
    the decimal rules (spark_decimals.spark_decimal_columns) read back as a decimal literal, so round(lit(0.285),
    2) came back a Decimal; DuckDB 2.0 writes 0.285::DOUBLE. Written as a cast, it reads as a double on both."""
    @functools.wraps(fn)
    def lit(col: Any) -> Any:
        if isinstance(col, float):
            text = f"CAST('{col!r}' AS DOUBLE)" if col != col or col in (float("inf"), float("-inf")) else \
                f"CAST({col!r} AS DOUBLE)"
            return Column(duckdb.SQLExpression(text))
        return fn(col)
    return lit


def _between(self: Column, lowerBound: Any, upperBound: Any) -> Column:  # noqa: N803 - PySpark's names
    """Column.between: lower <= x <= upper, both ends included, named as Spark names it."""
    me, lo, hi = _operand_sql(self), _operand_sql(lowerBound), _operand_sql(upperBound)
    name = f"(({_spark_text(self)} >= {_spark_text(lowerBound)}) AND ({_spark_text(self)} <= {_spark_text(upperBound)}))"
    return _named(_sql(f"(({me} >= {lo}) AND ({me} <= {hi}))"), name)


def _substr(self: Column, startPos: Any, length: Any) -> Column:  # noqa: N803 - PySpark's names
    """Column.substr: ``length`` characters from 1-based ``startPos`` (Spark's substring), both ints or
    both Columns, as PySpark requires; none for a negative length."""
    ints = all(isinstance(v, int) and not isinstance(v, bool) for v in (startPos, length))
    if not ints and not (isinstance(startPos, Column) and isinstance(length, Column)):
        raise TypeError(f"startPos and length must both be ints or both be Columns, got "
                        f"{type(startPos).__name__} and {type(length).__name__}")
    name = f"substring({_spark_text(self)}, {_spark_text(startPos)}, {_spark_text(length)})"
    # a negative length takes nothing, as in Spark (DuckDB counted back from startPos, WR-1313)
    if ints:
        return _named(_call(f"substring({{0}}, {startPos}, {max(length, 0)})", self), name)
    return _named(_call("substring({0}, {1}, CASE WHEN {2} < 0 THEN 0 ELSE {2} END)", self, startPos, length), name)


def _bitwise(operator: str) -> Any:
    """Column.bitwiseAND, bitwiseOR and bitwiseXOR, named as Spark names them: (a & b)."""
    sql = {"&": "({a} & {b})", "|": "({a} | {b})", "^": "xor({a}, {b})"}[operator]

    def bitwise(self: Column, other: Any) -> Column:
        text = sql.format(a=_operand_sql(self), b=_operand_sql(other))
        return _named(_sql(text), f"({_spark_text(self)} {operator} {_spark_text(other)})")
    return bitwise


def _eq_null_safe(self: Column, other: Any) -> Column:
    """Column.eqNullSafe: equal, with NULL equal to NULL (Spark's <=>), never NULL itself."""
    text = f"({_operand_sql(self)} IS NOT DISTINCT FROM {_operand_sql(other)})"
    return _named(_sql(text), f"({_spark_text(self)} <=> {_spark_text(other)})")


def _get_item(self: Column, key: Any) -> Column:
    """``col.getItem(key)`` and ``col[key]``: a whole number is an array's 0-based position (NULL
    outside the array, as Spark gives without ANSI mode); text is a map's key or a struct's field."""
    if isinstance(key, Column):
        raise NotImplementedError("getItem with a column doesn't run on this PC yet: "
                                  "use F.element_at(col, position + 1) for an array, or a map's key as text")
    if isinstance(key, bool) or not isinstance(key, (int, str)):
        raise TypeError(f"getItem takes a whole number or text, not {type(key).__name__}")
    if isinstance(key, int):
        return _named(_sql(f"({_col_sql(self)})[{key + 1 if key >= 0 else 0}]"), f"{_spark_text(self)}[{key}]")
    if "_fd_struct" in vars(self):  # a field of a withField/dropFields struct, worked out with it
        from .spark_struct_fields import field_of
        return field_of(self, key)
    out = _named(_sql(f"({_col_sql(self)})[{_duck_lit(key)}]"), f"{_spark_text(self)}[{key}]")
    out._fd_field = (self, key)  # type: ignore[attr-defined]  # a struct's field is named col.key; see _field_names
    return out


def _getitem(original: Any) -> Any:
    def getitem(self: Column, key: Any) -> Column:
        return original(self, key) if isinstance(key, builtins.slice) else _get_item(self, key)
    return getitem


def _get_field(self: Column, name: str) -> Column:
    """``col.getField(name)``: a struct's field, named ``col.name`` as in Spark."""
    if not isinstance(name, str):
        raise TypeError(f"getField takes a field name, not {type(name).__name__}")
    if "_fd_struct" in vars(self):
        from .spark_struct_fields import field_of
        return field_of(self, name)
    return _named(_sql(f"({_col_sql(self)})[{_duck_lit(name)}]"), f"{_spark_text(self)}.{name}")


def _ordered(name: str, fn: Any) -> Any:
    def order(self: Column) -> Column:
        out = fn(self)
        out._fd_order = _ORDERS[name]
        return out
    return order


def _ordered_function(name: str, fn: Any) -> Any:
    """``F.desc(x)`` and the other sort-order functions, as ``x.desc()``: a window reads the order from the
    column, which DuckDB's own functions leave unset."""
    def order(col: Any) -> Column:
        if not isinstance(col, (str, Column)):
            raise TypeError(f"F.{name}() takes a Column or a column name, and this call gives it {col!r}, so nothing "
                            "ran. Spark stops on it too.")
        return getattr(F.col(col) if isinstance(col, str) else col, name)()
    order.__doc__ = fn.__doc__
    return order


# DuckDB 1.x prints "first"(x) FILTER (WHERE (x IS NOT NULL)); 2.0 drops the quotes and the inner parentheses.
# F.first(x, True) writes x IS NOT NULL; F.expr("first(x, true)") and first_value(x) IGNORE NULLS write NOT (x IS NULL),
# which DuckDB 2.0 writes as FIRST(x) FILTER(WHERE NOT x IS NULL)
_IGNORING_NULLS = re.compile(r'^"?(first|last)"?\((.*)\) FILTER ?\(WHERE '
                             r'(?:(\()?\2 IS NOT NULL(?(3)\))|\(NOT \(\2 IS NULL\)\)|NOT \2 IS NULL)\)$', re.S | re.I)


# Spark's window functions, as DuckDB writes them: their checks and int types are spark_windows'.
_WINDOW_CALL = re.compile(r'^"?(row_number|rank|dense_rank|ntile|percent_rank|cume_dist|lag|lead)"?\(', re.I)
# F.median's text, bare or in F.expr's cast to DOUBLE (DuckDB 1.5 and 2.0)
_MEDIAN_CALL = re.compile(r'(?:list_transform\(main\.list_value\(|\(LIST_TRANSFORM\(\[)?"?median"?\(', re.I)
# Spark's name for F.expr("percentile_cont(...) WITHIN GROUP (...)"): its DuckDB text is F.percentile's quantile_cont
_WHOLE_PARTITION_NAME = re.compile(r"(median|percentile_cont|percentile_disc)\(", re.I)


def _whole_partition_call(col: Column, text: str) -> str | None:
    """median, percentile_cont or percentile_disc when ``col`` is one of them (by Spark's name, else by its text)."""
    named = vars(col).get("_fd_name")
    if isinstance(named, str) and (m := _WHOLE_PARTITION_NAME.match(named)):
        return m.group(1).lower()
    return "median" if _MEDIAN_CALL.match(text) else None
_SPARK_RANK_NAMES = {"rank": "RANK()", "dense_rank": "DENSE_RANK()", "percent_rank": "PERCENT_RANK()"}


def _over(self: Column, window: WindowSpec) -> Column:
    if why := vars(self).get("_fd_filtered"):  # F.expr("sum(x) FILTER (WHERE x > 1)").over(w) (WR-1050)
        raise ValueError(why)
    text = str(self.expr)
    if m := _IGNORING_NULLS.fullmatch(text):  # F.first(x, True).over(w): a window takes IGNORE NULLS, not FILTER
        text = f"{m.group(1).lower()}_value({m.group(2)} IGNORE NULLS)"
    called = m.group(1).lower() if (m := _WINDOW_CALL.match(text)) else None
    read: exp.Expression | None = None
    one_call = False
    if (spark := vars(self).get("_fd_spark")) is not None:  # F.expr's own Spark SQL, not its rewrite (WR-934)
        one_call = spark_windows.check_over(spark, spark=True, shown=vars(self).get("_fd_spark_text"))
    else:
        try:
            read = cast(exp.Expression, sqlglot.parse_one(text, read="duckdb"))
        except sqlglot.errors.SqlglotError:
            pass  # silent-ok: not a call sqlglot reads; DuckDB reads it below as before
        else:  # F.countDistinct("n").over(w): Spark stops on it, as in SQL (WR-368)
            spark_windows.check_distinct(exp.Window(this=read))
    if called is not None and (why := spark_windows.refusal(called, bool(window._order), window._frame or None)):
        raise ValueError(why)
    if (whole := _whole_partition_call(self, text)) and (why := spark_windows.whole_partition_refusal(
            whole, bool(window._order), window._frame or None)):  # F.median, F.expr("median(x)") (WR-198)
        raise ValueError(why)
    run = WindowSpec(window._partition, window._order, spark_windows.checked_frame(window._frame)) \
        if window._frame else window  # the frame as SQL's: wrong way round refused, an empty one empty
    over = spark_windows.over_each(text, run.sql()) if vars(self).get("_fd_each_over") else \
        spark_windows.over_wrapped(text, run.sql(), one_call)
    if over is None and read is not None:  # (F.sum(x) + 1).over(w): Spark names it; DuckDB gave a parser error
        spark_windows.check_over(read, spark=False)
    over = over or f"{text} OVER ({run.sql()})"
    if called in ("row_number", "rank", "dense_rank", "ntile"):  # an int in Spark, a bigint in DuckDB
        over = f"CAST({over} AS INTEGER)"
    out = _sql(over)
    name = _window_name(self, called, window)
    return _named(out, name) if name is not None else out


def _window_name(col: Column, called: str | None, window: WindowSpec) -> str | None:
    """Spark's name for ``col`` over ``window``: its frame is written out, the one it was given or its
    default. None for a RANGE frame with offsets, whose name depends on the ordering column's type."""
    frame = window._frame
    if frame:
        if frame.startswith("RANGE") and re.search(r"\d", frame):
            return None
        frame = re.sub(r"\b(\d+) PRECEDING", r"-\1 FOLLOWING", frame)  # rowsBetween(-1, 1): a literal -1
    elif called in ("lag", "lead"):
        n = vars(col).get("_fd_shift", -1 if called == "lag" else 1)
        frame = f"ROWS BETWEEN {n} FOLLOWING AND {n} FOLLOWING"
    elif called is not None:
        frame = spark_windows.required_frame(called)
    elif window._order:
        frame = "RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW"
    else:
        frame = "ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING"
    parts = []
    if window._partition:
        parts.append("PARTITION BY " + ", ".join(_name_of(c) for c in window._partition))
    if window._order:
        parts.append("ORDER BY " + ", ".join(f"{_name_of(c)} {_order_of(c)}" for c in window._order))
    parts.append(frame)
    inner = _SPARK_RANK_NAMES.get(called or "") or _spark_text(col)
    return f"{inner} OVER ({' '.join(parts)})"


# ---- Spark's generated column names
# A Column made by an operator, a CASE or a null check is named as Spark names it ((age > 3),
# CASE WHEN (age > 3) THEN 1 ELSE 0 END, (age IS NULL)); DuckDB's own names carry its relation
# (unnamed_relation_<hex>.age) and its SQL spelling. Only the name changes: str(col.expr), which
# the SQL is built from, leaves the alias out.

# Spark's text for each operator: how the two sides (self, other) are written.
_OPERATORS = {
    "__eq__": "({a} = {b})", "__ne__": "(NOT ({a} = {b}))", "__lt__": "({a} < {b})", "__le__": "({a} <= {b})",
    "__gt__": "({a} > {b})", "__ge__": "({a} >= {b})", "__add__": "({a} + {b})", "__sub__": "({a} - {b})",
    "__mul__": "({a} * {b})", "__truediv__": "({a} / {b})", "__div__": "({a} / {b})", "__mod__": "({a} % {b})",
    "__pow__": "POWER({a}, {b})", "__and__": "({a} AND {b})", "__or__": "({a} OR {b})",
    # PySpark's reverse operators: + * AND OR keep the column first, the others put the value first
    "__radd__": "({a} + {b})", "__rmul__": "({a} * {b})", "__rand__": "({a} AND {b})", "__ror__": "({a} OR {b})",
    "__rsub__": "({b} - {a})", "__rtruediv__": "({b} / {a})", "__rdiv__": "({b} / {a})", "__rmod__": "({b} % {a})",
    "__rpow__": "POWER({b}, {a})",
}
_UNARY = {"__neg__": "(- {a})", "__invert__": "(NOT {a})", "isNull": "({a} IS NULL)",
          "isNotNull": "({a} IS NOT NULL)"}


def _spark_named(name: str, fn: Any) -> Any:
    template = _OPERATORS.get(name) or _UNARY[name]

    def named(self: Column, *other: Any) -> Any:
        out = fn(self, *other)
        if not isinstance(out, Column):  # NotImplemented, for Python to try the other side
            return out
        return _named(out, template.format(a=_spark_text(self), b=_spark_text(other[0]) if other else ""))
    named.__name__ = name
    named.__doc__ = fn.__doc__
    return named


def _isin_named(fn: Any) -> Any:
    def isin(self: Column, *cols: Any) -> Column:
        values = cols[0] if len(cols) == 1 and isinstance(cols[0], (list, set, tuple)) else cols
        return _named(fn(self, *cols), f"({_spark_text(self)} IN ({', '.join(_spark_text(v) for v in values)}))")
    isin.__doc__ = fn.__doc__
    return isin


def _case_named(fn: Any) -> Any:
    """F.when: CASE WHEN c THEN v END."""
    def when(condition: Any, value: Any) -> Column:
        return _named(fn(condition, value), f"CASE WHEN {_spark_text(condition)} THEN {_spark_text(value)} END")
    when.__doc__ = fn.__doc__
    return when


def _case_step(fn: Any, kind: str) -> Any:
    """Column.when and Column.otherwise on a CASE: its name gains WHEN c THEN v, or ELSE v."""
    def step(self: Column, *args: Any) -> Column:
        out = fn(self, *args)
        name = _spark_text(self)
        if not (name.startswith("CASE WHEN ") and name.endswith(" END")):
            return out
        part = f"WHEN {_spark_text(args[0])} THEN {_spark_text(args[1])}" if kind == "when" else f"ELSE {_spark_text(args[0])}"
        return _named(out, f"{name[:-4]} {part} END")
    step.__doc__ = fn.__doc__
    return step


# F functions whose argument at this place Spark casts to text (upper(14) is '14'), and its name.
_TEXT_ARGS = {"upper": 0, "lower": 0, "trim": 0, "ltrim": 0, "rtrim": 0, "initcap": 0, "ascii": 0, "length": 0,
              "char_length": 0, "character_length": 0, "instr": 0, "locate": 1, "split": 0, "regexp_replace": 0,
              "translate": 0, "lpad": 0, "rpad": 0, "repeat": 0, "left": 0, "right": 0, "replace": 0}


def _text_argument(name: str, at: int, fn: Any) -> Any:
    """F.<name> with its text argument cast as Spark casts it (spark_builtins_sql.spark_text_arg); the
    argument keeps its own name, so the column is still named upper(i)."""
    @functools.wraps(fn)
    def call(*args: Any, **kwargs: Any) -> Any:
        if len(args) > at and isinstance(args[at], (Column, str)):
            given = F.col(args[at]) if isinstance(args[at], str) else args[at]
            text = _named(_sql(spark_builtins_sql.spark_text_arg_sql(_col_sql(given), name)), _spark_text(given))
            args = (*args[:at], text, *args[at + 1:])
        return fn(*args, **kwargs)
    return call


def _refusing_struct_edits(fn: Any) -> Any:
    """groupBy, orderBy, sort and agg refuse an edited struct inside an expression by name, as select
    does (spark_struct_fields), before DuckDB's own error about it."""
    @functools.wraps(fn)
    def call(self: Any, *cols: Any, **kwargs: Any) -> Any:
        from .spark_struct_fields import refuse_unresolved
        refuse_unresolved(list(_flat(cols)) + [c for c in kwargs.values() if isinstance(c, Column)])
        return fn(self, *cols, **kwargs)
    return call


def _install_spark_names() -> None:
    for name in (*_OPERATORS, *_UNARY):
        if hasattr(Column, name):
            setattr(Column, name, _spark_named(name, getattr(Column, name)))
    Column.isin = _isin_named(Column.isin)  # type: ignore[method-assign]
    Column.when = _case_step(Column.when, "when")  # type: ignore[method-assign]
    Column.otherwise = _case_step(Column.otherwise, "otherwise")  # type: ignore[method-assign]
    F.when = _case_named(F.when)
    for name, template in _TEXT_METHODS.items():
        if hasattr(Column, name):
            setattr(Column, name, _text_method_named(template, getattr(Column, name)))
    Column.cast = _cast_named(Column.cast)  # type: ignore[method-assign]
    for name, fn in list(vars(F).items()):
        if (inspect.isfunction(fn) and not name.startswith("_") and name not in _UNNAMED_FUNCTIONS
                and not getattr(fn, "_fd_named", False)):
            setattr(F, name, _function_named(name, fn))


# Column methods that Spark names as text, not as an operator.
_TEXT_METHODS = {"like": "{a} LIKE {b}", "rlike": "RLIKE({a}, {b})", "ilike": "ilike({a}, {b})",
                 "contains": "contains({a}, {b})", "startswith": "startswith({a}, {b})",
                 "endswith": "endswith({a}, {b})"}


def _text_method_named(template: str, fn: Any) -> Any:
    def method(self: Column, other: Any, *rest: Any) -> Any:
        out = fn(self, other, *rest)
        return _named(out, template.format(a=_spark_text(self), b=_spark_text(other))) if isinstance(out, Column) else out
    method.__doc__ = fn.__doc__
    return method


# A plain column, as DuckDB writes one: relation.name ("relation"."name" on DuckDB 2.0), "name" or name.
_PLAIN_COLUMN = re.compile(r'^(?:"?(?:unnamed_relation|arrow_object)_[0-9a-f]+"?\.)?(?:"(?:[^"]|"")*"|[A-Za-z_][A-Za-z0-9_]*)$')
# Spark's SQL name for a type, from its simpleString (DuckDB's spells some types Spark's long way).
_TYPE_SQL = {"integer": "INT", "long": "BIGINT", "short": "SMALLINT", "byte": "TINYINT"}


def _cast_named(fn: Any) -> Any:
    """Column.cast: named CAST(x AS TYPE), as in Spark, but a plain column selected as it is keeps its name."""
    def cast(self: Column, dataType: Any) -> Column:  # noqa: N803 - PySpark's name
        out = fn(self, dataType)
        simple = dataType if isinstance(dataType, str) else dataType.simpleString()
        type_sql = _TYPE_SQL.get(simple.lower(), simple.upper())
        named = _named(out, f"CAST({_spark_text(self)} AS {type_sql})")
        if "_fd_name" not in vars(self) and _PLAIN_COLUMN.fullmatch(str(self.expr)):
            named._fd_top = _spark_text(self)  # type: ignore[attr-defined]  # selected, it keeps its name
        return named
    cast.__doc__ = fn.__doc__
    return cast


# Functions that keep the name they give: a column or literal as it is, SQL text, sort orders,
# window and grouping functions (named with their window or grouping), UDF makers.
_UNNAMED_FUNCTIONS = {"col", "column", "expr", "when", "udf", "pandas_udf", "broadcast", "asc", "desc",
                      "asc_nulls_first", "asc_nulls_last", "desc_nulls_first", "desc_nulls_last", "grouping",
                      "grouping_id", "row_number", "rank", "dense_rank", "percent_rank", "cume_dist", "ntile", "lag",
                      "lead", "nth_value", "posexplode", "posexplode_outer", "inline", "inline_outer", "window",
                      "session_window", "call_function", "call_udf", "struct_field"}

# Spark's name for a function where it isn't the function's own name over its arguments: {0}, {1}...
# are the arguments, {args} all of them. Captured from Apache Spark 3.5.3.
_FUNCTION_NAMES = {
    "mean": "avg({args})", "variance": "var_samp({args})", "array_agg": "collect_list({args})",
    "sumDistinct": "sum(DISTINCT {args})", "sum_distinct": "sum(DISTINCT {args})",
    "countDistinct": "count(DISTINCT {args})", "count_distinct": "count(DISTINCT {args})",
    "approx_count_distinct": "approx_count_distinct({0})",  # rsd is a setting, not shown
    "pow": "POWER({args})", "power": "POWER({args})", "positive": "(+ {0})", "isnull": "({0} IS NULL)",
    "isnotnull": "({0} IS NOT NULL)", "explode": "col", "explode_outer": "col", "lit": "{0}",
    **{f: f.upper() + "({args})" for f in ("sqrt", "exp", "log10", "log2", "log1p", "expm1", "ceil", "ceiling",
                                           "floor", "signum", "cbrt", "sin", "cos", "tan", "asin", "acos", "atan",
                                           "sinh", "cosh", "tanh", "degrees", "radians", "rint", "cot", "sec", "csc")},
}
# A list given for one argument that Spark names as array(...): percentile_approx(n, array(0.25, 0.75), 10000)
_ARRAY_ARGUMENTS = {"percentile_approx": ("percentage",), "approx_percentile": ("percentage",)}
# Arguments Spark shows that PySpark leaves out, by function: (number of arguments given, text added).
_FUNCTION_DEFAULTS = {"round": (1, "0"), "bround": (1, "0"), "split": (2, "-1"), "regexp_replace": (3, "1"),
                      "percentile_approx": (2, "10000"), "locate": (2, "1"),
                      "from_unixtime": (1, "yyyy-MM-dd HH:mm:ss")}


def _aliased(col: Column) -> bool:
    """Whether ``col`` was given a name with alias (by spark_compat's own function): DuckDB's name for
    an expression can differ from its SQL text without one (DuckDB 2.0 names count(*) count_star())."""
    return bool(vars(col).get("_fd_alias", False))


def _alias_marked(fn: Any) -> Any:
    """Column.alias, marking the Column it gives as aliased (see _aliased)."""
    def alias(self: Column, *names: Any, **kwargs: Any) -> Column:
        metadata = kwargs.pop("metadata", None)
        if metadata is not None and not isinstance(metadata, dict):
            raise TypeError("metadata is a dict.")
        out = fn(self, *names, **kwargs)
        out._fd_alias = True
        if "_fd_filtered" in vars(self):  # F.expr("sum(x) FILTER (...)").alias("s").over(w) refused too (WR-1050)
            out._fd_filtered = vars(self)["_fd_filtered"]
        if metadata is not None and names:  # kept on the DataFrame a select makes (spark_df_more)
            out._fd_col_metadata = (str(names[0]), dict(metadata))
        if "_fd_struct" in vars(self):  # a withField/dropFields column, worked out at select (spark_struct_fields)
            out._fd_struct = vars(self)["_fd_struct"]
            out._fd_struct_alias = names[0] if names else None
            out._fd_struct_named = vars(self).get("_fd_name")
        out._fd_alias_of = self  # Spark writes it "x AS name" inside update_fields' name (spark_struct_fields)
        return cast(Column, out)
    alias.__doc__ = fn.__doc__
    return alias


def _function_named(name: str, fn: Any) -> Any:
    """An F function whose Column carries Spark's name: the function over its arguments' names."""
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):  # silent-ok: a builtin without a signature keeps DuckDB's name
        return fn

    def call(*args: Any, **kwargs: Any) -> Any:
        out = fn(*args, **kwargs)
        if not isinstance(out, Column):
            return out
        if "_fd_name" not in vars(out) and _aliased(out):  # named by the function itself (spark_compat's own)
            return _named(out, out.expr.get_name())  # already Spark's text: unquoting it again would pair its quotes
        # otherwise its own name, also over one a function it calls gave (nvl over coalesce)
        try:
            bound = signature.bind(*args, **kwargs)
        except TypeError:  # silent-ok: fn already took these; only the name is skipped
            return out
        texts: list[str] = []
        for key, value in bound.arguments.items():
            if not isinstance(value, (list, tuple)):
                texts.append(_spark_text(value))
            elif key in _ARRAY_ARGUMENTS.get(name, ()):  # one argument, a literal array in Spark's name
                texts.append(f"array({', '.join(_spark_text(v) for v in value)})")
            else:
                texts.extend(_spark_text(v) for v in value)
        if name == "count" and texts == ["*"]:
            return _named(out, "count(1)")
        if name in ("first", "last", "first_value", "last_value"):  # Spark leaves ignorenulls out
            return _named(out, f"{name}({texts[0]})")
        if name == "log":
            return _named(out, f"ln({texts[0]})" if len(texts) == 1 else f"LOG({', '.join(texts)})")
        if name == "sort_array":
            asc = bound.arguments.get("asc", True)
            return _named(out, f"sort_array({texts[0]}, {'true' if asc else 'false'})")
        if (default := _FUNCTION_DEFAULTS.get(name)) and len(texts) == default[0]:
            texts.append(default[1])
        template = _FUNCTION_NAMES.get(name, f"{name}({{args}})")
        return _named(out, template.format(*texts, args=", ".join(texts)))
    call.__name__ = name
    call.__doc__ = fn.__doc__
    call._fd_named = True  # type: ignore[attr-defined]
    return call


# ---- DataFrame

_SAMPLE_ROW = "__fd_row"


def _frame(df: DataFrame, relation: Any) -> DataFrame:
    """A DataFrame on ``relation``, built from ``df``'s with DuckDB's relation API. No view is
    named for it: a named view lives on the session and keeps its data in memory until the
    kernel restarts, and a notebook's own view could share the name."""
    return DataFrame(relation, df.session)


# The rules read only the expressions' text and the frame's column types, and a frame's column is often
# worked out again by a later select or withColumn: on DuckDB 2.x, whose text sqlglot reads (1.5's
# "(lambda x: ...)" it doesn't), a long expression took a second each time (WR-181).
@functools.lru_cache(maxsize=32)
def _text_rules(texts: tuple[str, ...], types: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str | None] | None, ...]:
    from .spark_text_compare import spark_text_comparison_columns
    return tuple(spark_text_comparison_columns(list(texts), list(types)))


@functools.lru_cache(maxsize=32)
def _decimal_rules(texts: tuple[str, ...], types: tuple[tuple[str, str], ...], past_max: bool
                   ) -> tuple[tuple[str, str | None] | None, ...]:
    # past_max is in the key: a connection without __kf_decimal_op (an Academy lab's) gets other answers (WR-190)
    from .spark_decimals import spark_decimal_columns
    return tuple(spark_decimal_columns(list(texts), list(types), past_max=past_max))


def _spark_decimals(df: DataFrame, cols: Any) -> list[Any]:
    """``cols`` (columns and column names over ``df``) with Spark's decimal result types for ``+ - * /``,
    ``sum`` and ``avg`` of decimals (EA-004, #1682), by the rules Spark SQL on this PC follows
    (spark_decimals). Each column keeps the name it had; one whose types can't be worked out, a name
    and a star are left as they were."""
    from .spark_struct_fields import resolved
    cols = resolved(df.relation, list(cols))
    at = [i for i, c in enumerate(cols) if isinstance(c, Column)]
    texts = [str(cols[i].expr) for i in at]
    if not at or any(t.strip() == "*" or t.endswith(".*") for t in texts):
        return cols
    texts = [_unqualified(t, getattr(df.relation, "alias", "")) for t in texts]  # df.d is the frame's own d
    types = tuple(_types(df))
    for i, compared in zip(at, _text_rules(tuple(texts), types), strict=True):
        if compared is not None:  # text compared with a number as Spark compares them (WR-254)
            cols[i] = Column(duckdb.SQLExpression(compared[0]).alias(compared[1] or _bound_name(df, cols[i].expr)))
            texts[at.index(i)] = str(cols[i].expr)
    from .spark_decimals import _has_decimal_op, decimal_rules_apply
    if not decimal_rules_apply(texts, list(types)):
        return cols
    conn = getattr(getattr(df, "session", None), "conn", None)  # whether it has __kf_decimal_op (WR-190)
    past_max = conn is None or _has_decimal_op(conn)
    for i, new in zip(at, _decimal_rules(tuple(texts), types, past_max), strict=True):
        if new is not None:
            # The rewritten column keeps the column's name: its alias, or the name DuckDB gives the expression.
            cols[i] = Column(duckdb.SQLExpression(new[0]).alias(new[1] or _bound_name(df, cols[i].expr)))
    return cols


def _unqualified(text: str, alias: str) -> str:
    """``text`` with the frame's own name taken off its columns (df.d is written <relation>.d), outside
    string literals, so the rules over the frame's columns (spark_decimals) see them by name."""
    if not alias:
        return text
    own = re.compile(r'(?<![\w"])(?:"' + re.escape(alias.replace('"', '""')) + r'"|' + re.escape(alias) + r')\.(?=["\w])')
    parts = text.split("'")
    return "'".join(own.sub("", part) if i % 2 == 0 else part for i, part in enumerate(parts))


def _bound_name(df: DataFrame, expression: Any) -> str:
    """The name DuckDB gives ``expression`` as a column of ``df``: binding it runs nothing. An aggregate
    binds only in aggregate(); DuckDB 2.0 quotes column names in get_name() but not in this name."""
    for bind in (lambda: df.relation.select(expression), lambda: df.relation.aggregate([expression])):
        try:
            return str(bind().columns[0])
        except duckdb.Error:
            continue
    return str(expression.get_name())


def _decimal_select(fn: Any) -> Any:
    def select(self: DataFrame, *cols: Any) -> DataFrame:
        return fn(self, *_spark_decimals(self, _typed_columns(self, _flat(cols))))
    select.__doc__ = fn.__doc__
    return select


def _decimal_with_column(fn: Any) -> Any:
    def withColumn(self: DataFrame, colName: str, col: Any) -> DataFrame:  # noqa: N802, N803
        return fn(self, colName, *_spark_decimals(self, _typed_columns(self, [col], generators=False)))
    withColumn.__doc__ = fn.__doc__
    return withColumn


def _decimal_with_columns(fn: Any) -> Any:
    def withColumns(self: DataFrame, *colsMap: Any) -> DataFrame:  # noqa: N802, N803
        if len(colsMap) == 1 and isinstance(colsMap[0], dict):
            names = list(colsMap[0])
            typed = _typed_columns(self, [colsMap[0][n] for n in names], generators=False)
            colsMap = (dict(zip(names, _spark_decimals(self, typed), strict=True)),)
        return fn(self, *colsMap)
    withColumns.__doc__ = fn.__doc__
    return withColumns


def _agg(self: DataFrame, *exprs: Any) -> DataFrame:
    if len(exprs) == 1 and isinstance(exprs[0], dict):
        exprs = tuple(_dict_agg(self, exprs[0]))
    return DataFrame(self.relation.aggregate([c.expr for c in _spark_decimals(self, exprs)]), self.session)


def _zero_signed_keys(df: DataFrame, keys: list[str]) -> DataFrame:
    """``df`` with its float and double ``keys``, and those inside a struct or array key, written so -0.0 is 0.0,
    as Spark gives a grouping, DISTINCT or dropDuplicates key back normalized (WR-173, WR-180; spark_float_keys
    does it for SQL)."""
    if len(set(df.columns)) < len(df.columns):
        return df
    from .spark_float_keys import normalized_sql
    # a struct or array key's floats too, field by field and element by element (WR-180)
    written = dict(zip(df.columns, (str(t) for t in df.relation.types), strict=True))
    given = {k: normalized_sql(k, written[k]) for k in keys if k in written}
    if not any(given.values()):
        return df
    parts = [f"({given[c]}) AS {_col_sql(c)}" if given.get(c) else _col_sql(c) for c in df.columns]
    return _frame(df, df.relation.project(", ".join(parts)))


def _keys_given_back(fn: Any) -> Any:
    """GroupedData's own aggregates (count and the like): its grouping columns, first, with -0.0 as 0.0."""
    def api(self: GroupedData, *args: Any) -> DataFrame:
        out = fn(self, *args)
        return _zero_signed_keys(out, out.columns[:len(self._grouping._cols)])
    return api


def _distinct(fn: Any) -> Any:
    def distinct(self: DataFrame) -> DataFrame:
        return _zero_signed_keys(fn(self), self.columns)
    distinct.__doc__ = fn.__doc__
    return distinct


def _grouped_agg(fn: Any) -> Any:
    """``df.groupBy("k").agg({"x": "avg"})``: DuckDB's GroupedData takes only columns."""
    def agg(self: GroupedData, *exprs: Any) -> DataFrame:
        if len(exprs) == 1 and isinstance(exprs[0], dict):
            exprs = tuple(_dict_agg(self._df, exprs[0]))
        if not self._grouping._type and any(_is_grouping(e) for e in exprs):
            from duckdb.experimental.spark.errors import AnalysisException
            raise AnalysisException("grouping()/grouping_id() can only be used with GroupingSets/Cube/Rollup")
        if not self._grouping._cols:  # groupBy() with no columns: one row over the whole frame, as in Spark
            return _agg(self._df, *exprs)
        exprs = tuple(_all_grouping_id(self, e) for e in exprs)
        out = fn(self, *_spark_decimals(self._df, exprs))
        return _zero_signed_keys(out, out.columns[:len(self._grouping._cols)])
    agg.__doc__ = fn.__doc__
    return agg


_GROUPING_ID_ALL = "grouping_id()"  # F.grouping_id() with no columns: every grouping column, known at agg
# What F.grouping_id() holds until agg knows the grouping columns: used anywhere else, it stops the query.
_GROUPING_ID_MARK = ("CAST(error('grouping_id() without columns works only in agg after groupBy, cube or rollup')"
                     " AS BIGINT)")


def _is_grouping(expr: Any) -> bool:
    """Whether ``expr`` uses grouping() or grouping_id(), which Spark allows only under cube or rollup
    (DuckDB gives 0 under a plain GROUP BY)."""
    if not isinstance(expr, Column):
        return False
    text = str(expr.expr)
    return "GROUPING(" in text.upper() or text == str(_sql(_GROUPING_ID_MARK).expr)


def _all_grouping_id(grouped: GroupedData, expr: Any) -> Any:
    """F.grouping_id() in ``agg``: Spark's grouping_id over all the grouping columns, named as Spark names it."""
    if isinstance(expr, Column) and str(expr.expr) == str(_sql(_GROUPING_ID_MARK).expr):
        # the name it was given: grouping_id(), or an alias of the user's
        return _sql(f"CAST(GROUPING({grouped._grouping.get_columns()}) AS BIGINT)").alias(expr.expr.get_name())
    return expr


def _grouping(col: Any) -> Column:
    """F.grouping: 1 on a row that a cube or rollup totals over ``col``, else 0 (Spark's tinyint)."""
    name = col if isinstance(col, str) else str(col.expr).strip('"')
    return _sql(f"CAST(GROUPING({_col_sql(col)}) AS TINYINT)").alias(f"grouping({name})")


def _grouping_id(*cols: Any) -> Column:
    """F.grouping_id: the grouping level as a bit vector (Spark's bigint), over ``cols`` or, with none,
    over every grouping column."""
    if not cols:
        return _sql(_GROUPING_ID_MARK).alias(_GROUPING_ID_ALL)
    names = ", ".join(c if isinstance(c, str) else str(c.expr).strip('"') for c in cols)
    return _sql(f"CAST(GROUPING({', '.join(_col_sql(c) for c in cols)}) AS BIGINT)").alias(f"grouping_id({names})")


def _grouping_sets(kind: str) -> Any:
    """DataFrame.cube and rollup: groupBy over every combination (cube) or every prefix (rollup) of the
    columns, with NULL where a row totals over a column."""
    def grouped(self: DataFrame, *cols: Any) -> GroupedData:
        from duckdb.experimental.spark.sql.group import Grouping
        columns = cols[0] if len(cols) == 1 and isinstance(cols[0], list) else cols
        return GroupedData(Grouping(*columns, special=kind) if columns else Grouping(), self)
    grouped.__name__ = kind
    return grouped


def _dict_agg(df: DataFrame, spec: dict[str, str]) -> list[Column]:
    """Spark's {column: function} form, its columns named as Spark names them (``avg(x)``, also for
    "mean"; ``count(1)`` for {"*": "count"}), the column in the frame's own spelling."""
    names = {"avg": "avg", "mean": "avg", "sum": "sum", "min": "min", "max": "max", "count": "count", "first": "first",
             "last": "last", "stddev": "stddev_samp", "variance": "var_samp"}
    shown = {"mean": "avg"}
    out = []
    for column, fn in spec.items():
        if fn.lower() not in names:
            raise ValueError(f"agg doesn't know {fn!r}. Use one of: {', '.join(sorted(names))}.")
        label = shown.get(fn.lower(), fn.lower())
        if column == "*" and fn.lower() == "count":
            out.append(_sql("count(*)").alias("count(1)"))
            continue
        column = _known(df, column)[0]
        out.append(_sql(f"{names[fn.lower()]}({_col_sql(column)})").alias(f"{label}({column})"))
    return out


def _global_select(fn: Any) -> Any:
    """``df.select(F.max("x"))``: Spark aggregates the whole frame; DuckDB needs an aggregate for that."""
    def select(self: DataFrame, *cols: Any) -> DataFrame:
        try:
            return fn(self, *cols)
        except duckdb.BinderException as exc:
            if "Aggregates cannot be present" not in str(exc):
                raise
            return _agg(self, *[F.col(c) if isinstance(c, str) else c for c in _flat(cols)])
    select.__doc__ = fn.__doc__
    return select


# ``a."*"``: what DuckDB's col("a.*") writes; each name before the star plain or double-quoted.
_STAR_REF = re.compile(r'^((?:"(?:[^"]|"")*"|[^."()\s]+)(?:\.(?:"(?:[^"]|"")*"|[^."()\s]+))*)\."\*"$')
_STAR_PART = re.compile(r'"((?:[^"]|"")*)"|([^."]+)')


def _star_prefix(c: Any) -> list[str] | None:
    """The names before ``.*`` when ``c`` is ``"a.*"`` or ``col("a.*")`` (a DataFrame alias's columns, or a
    struct's fields), else None. A backquoted name (```a.b`.*``) is one name, as in Spark."""
    if isinstance(c, str):
        if not c.endswith(".*") or c == ".*":
            return None
        text = c[:-2]
        parts, i = [], 0
        while i < len(text):
            if text[i] == "`":
                end = text.find("`", i + 1)
                if end < 0:
                    return None
                parts.append(text[i + 1:end])
                i = end + 1
            else:
                end = text.find(".", i)
                end = len(text) if end < 0 else end
                parts.append(text[i:end])
                i = end
            if i < len(text):
                if text[i] != ".":
                    return None
                i += 1
        return parts if parts and all(parts) else None
    if isinstance(c, Column):
        m = _STAR_REF.fullmatch(str(c.expr))
        if m is None:
            return None
        names = [p.group(1).replace('""', '"') if p.group(1) is not None else p.group(2)
                 for p in _STAR_PART.finditer(m.group(1))]
        whole = ".".join(names)
        if len(whole) > 1 and whole[0] == whole[-1] == "`":  # col("`a.b`.*"): DuckDB split the quoted name
            return [whole[1:-1]]
        return names
    return None


def _star_expr(df: DataFrame, star: list[str]) -> Column:
    """The columns ``x.*`` stands for: every column of the DataFrame aliased x, or every field of the struct
    x names (``s.*``, ``s.i.*``, ``a.s.*``), each name double-quoted. Spark's error when x is neither, or
    names a column that isn't a struct."""
    from duckdb.experimental.spark.errors import AnalysisException
    path = ".".join('"' + p.replace('"', '""') + '"' for p in star)
    name = ".".join(star)
    if len(star) == 1:  # a DataFrame alias first, as Spark resolves it, then a struct column
        try:
            df.relation.project(f"{path}.*")
            return Column(duckdb.SQLExpression(f"{path}.*"))
        except duckdb.Error:  # silent-ok: not an alias or a struct; which error Spark gives is found below
            pass
    try:
        kind = str(df.relation.project(path).types[0])
    except duckdb.Error:  # not a column or field either
        raise AnalysisException(message=f"[CANNOT_RESOLVE_STAR_EXPAND] Cannot resolve `{name}`.* given input "
                                        f"columns {', '.join(f'`{x}`' for x in df.columns)}. Please check that the "
                                        "specified table or struct exists and is accessible in the input "
                                        "columns.") from None
    if not kind.upper().startswith("STRUCT"):
        raise AnalysisException(message="Can only star expand struct data types. Attribute: "
                                        f"`ArrayBuffer({', '.join(star)})`.")
    return Column(duckdb.SQLExpression(f"unnest({path})"))  # DuckDB writes s.i.* as unnest: its .* takes one name


def _star_select(fn: Any) -> Any:
    """``select("a.*")`` and ``select(col("a.*"))``: every column of the DataFrame aliased ``a`` (after
    ``df.alias("a").join(...)``) or every field of struct ``a`` (also a nested one, ``s.i.*``), as in Spark;
    DuckDB's col reads ``*`` as a column name."""
    def select(self: DataFrame, *cols: Any) -> DataFrame:
        flat = list(cols[0]) if len(cols) == 1 and isinstance(cols[0], list) else list(cols)
        stars = [_star_prefix(c) for c in flat]
        if not any(stars):
            return fn(self, *cols)
        return fn(self, *[_star_expr(self, star) if star else c for c, star in zip(flat, stars, strict=True)])
    select.__doc__ = fn.__doc__
    return select


def _select_expr(self: DataFrame, *exprs: str) -> DataFrame:
    return self.select(*[expr(e) for e in _flat(exprs)])


_NUMERIC = re.compile(r"^(tinyint|smallint|int|integer|bigint|hugeint|float|double|real|decimal.*|utinyint|usmallint|uinteger|ubigint)$", re.I)


def _fillable(dtype: str, value: Any) -> bool:
    """Spark fills a column only with a value of its own kind."""
    if isinstance(value, bool):
        return dtype.lower() == "boolean"
    if isinstance(value, (int, float)):
        return bool(_NUMERIC.fullmatch(dtype))
    if isinstance(value, str):
        return dtype.lower() in ("varchar", "string")
    return False


def _known(df: DataFrame, names: Any) -> list[str]:
    """Column names as Spark resolves them, ignoring case, in the frame's own spelling; one that
    isn't there is an error, as in Spark, not skipped."""
    from duckdb.experimental.spark.errors import AnalysisException
    by_lower = {c.lower(): c for c in df.columns}
    out = []
    for name in [names] if isinstance(names, str) else list(names):
        if name in df.columns:
            out.append(name)
        elif (found := by_lower.get(str(name).lower())) is not None:
            out.append(found)
        else:
            raise AnalysisException(message=f"[UNRESOLVED_COLUMN.WITH_SUGGESTION] A column or function parameter "
                                    f"with name `{name}` cannot be resolved. Did you mean one of the following? "
                                    f"{df.columns}.")
    return out


_WHOLE = re.compile(r"^(tinyint|smallint|int|integer|bigint)$", re.I)


def _number_aggregate(fn: str, col: str, type_: str) -> Column:
    """``fn(col)`` as GroupedData names it; the sum of whole numbers is a bigint, as in Spark (DuckDB 1.x
    makes it a hugeint)."""
    out = getattr(F, fn)(F.col(col))
    return out.cast("bigint").alias(f"sum({col})") if fn == "sum" and _WHOLE.fullmatch(type_) else out


def _numeric_aggregate(name: str) -> Any:
    """GroupedData.max/min/sum/avg/mean as Spark's: the named number columns, or every number column
    (grouping ones too) when none is named, each as ``fn(col)``; a column that isn't a number is an error."""
    fn = "avg" if name == "mean" else name

    def aggregate(self: GroupedData, *cols: str) -> DataFrame:
        from duckdb.experimental.spark.errors import AnalysisException
        df = self._df
        types_ = dict(_types(df))
        names = _known(df, list(_flat(cols)))
        for c in names:
            if not _NUMERIC.fullmatch(types_[c]):
                raise AnalysisException(message=f'"{c}" is not a numeric column. Aggregation function can only '
                                        "be applied on a numeric column.")
        names = names or [c for c, t in _types(df) if _NUMERIC.fullmatch(t)]
        return self.agg(*(_number_aggregate(fn, c, types_[c]) for c in names)) if names else self.agg()

    aggregate.__name__ = name
    return aggregate


def _fillna(self: DataFrame, value: Any, subset: Any = None) -> DataFrame:
    if isinstance(value, dict):
        fills = dict(zip(_known(self, value), value.values(), strict=True))
    else:
        if not isinstance(value, (bool, int, float, str)):
            raise TypeError("fillna takes a number, text, a boolean or a dict of column to value.")
        wanted = _known(self, subset) if subset else [c for c, _ in _types(self)]
        fills = {c: value for c, t in _types(self) if c in wanted and _fillable(t, value)}
    cols = []
    for c, t in _types(self):
        if c in fills:
            # The value cast as Spark casts it to the column's type: a float into an int column is cut toward
            # zero, not rounded, and NaN or infinity give what Spark's cast gives (WR-1056)
            cols.append(F.coalesce(F.col(c), _cast_value(fills[c], t)).alias(c))
        else:
            cols.append(F.col(c))
    return self.select(*cols)


def _cast_value(value: Any, dtype: str) -> Column:
    """``value`` as a column of ``dtype``, through this engine's Spark cast (which cuts a float toward zero
    for a whole-number type). None is a NULL of that type."""
    return F.lit(value).cast(dtype)


def _types(df: DataFrame) -> list[tuple[str, str]]:
    return [(name, str(t)) for name, t in zip(df.relation.columns, df.relation.types, strict=True)]


def _dropna(self: DataFrame, how: str | None = "any", thresh: int | None = None, subset: Any = None) -> DataFrame:
    if how is not None and how not in ("any", "all"):  # None counts as "all", as in PySpark
        raise ValueError(f"how ({how!r}) should be 'any' or 'all'")  # PySpark's own check
    cols = _known(self, subset) if subset else self.columns
    if not cols:
        return self
    present = " + ".join(f"CAST({_col_sql(c)} IS NOT NULL AS INT)" for c in cols)
    need = thresh if thresh is not None else (len(cols) if how == "any" else 1)
    return _frame(self, self.relation.filter(f"({present}) >= {int(need)}"))


def _replace(self: DataFrame, to_replace: Any, value: Any = None, subset: Any = None) -> DataFrame:
    if isinstance(to_replace, (list, tuple)) and isinstance(value, (list, tuple)) and len(to_replace) != len(value):
        raise ValueError("to_replace and value lists should be of the same length. "
                         f"Got {len(to_replace)} and {len(value)}")  # PySpark's own check
    mapping = to_replace if isinstance(to_replace, dict) else (
        dict(zip(to_replace, value if isinstance(value, (list, tuple)) else [value] * len(to_replace), strict=True))
        if isinstance(to_replace, (list, tuple)) else {to_replace: value})
    wanted = _known(self, subset) if subset else self.columns
    sample = next(iter(mapping))
    cols = []
    for c, t in _types(self):
        if c in wanted and _fillable(t, sample):
            # Each new value is cast to the column's type, as in Spark: an int column stays an int column, and
            # 11.5 into it is 11 (WR-1056)
            replaced = None
            for k, v in mapping.items():
                hit = F.col(c) == F.lit(k)
                replaced = F.when(hit, _cast_value(v, t)) if replaced is None else replaced.when(hit, _cast_value(v, t))
            cols.append((replaced.otherwise(F.col(c)) if replaced is not None else F.col(c)).alias(c))
        else:
            cols.append(F.col(c))
    return self.select(*cols)


class DataFrameNaFunctions:
    """``df.na.fill``, ``df.na.drop`` and ``df.na.replace``."""

    def __init__(self, df: DataFrame):
        self._df = df

    def fill(self, value: Any, subset: Any = None) -> DataFrame:
        return _fillna(self._df, value, subset)

    def drop(self, how: str = "any", thresh: int | None = None, subset: Any = None) -> DataFrame:
        return _dropna(self._df, how, thresh, subset)

    def replace(self, to_replace: Any, value: Any = None, subset: Any = None) -> DataFrame:
        return _replace(self._df, to_replace, value, subset)


def _df_count(self: DataFrame) -> int:
    """The number of rows, with the count's result read to its end. DuckDB 1.x's own count() reads it with
    fetchone(), which leaves the result open; the next statement on the session's connection that fails
    (a read of a file that isn't there, say) then leaves every later one failing with "Current transaction
    is aborted", until the notebook restarts."""
    return int(one_row(self.relation.count("*"))[0])


def _describe(self: DataFrame, *cols: str) -> DataFrame:
    """count, mean, stddev, min and max of each column, as text, as Spark's describe() shows them."""
    names = _known(self, list(_flat(cols))) or [c for c, t in _types(self) if _NUMERIC.fullmatch(t) or t.upper() == "VARCHAR"]
    return _stats(self, names, ("count", "mean", "stddev", "min", "max"))


_SUMMARY = ("count", "mean", "stddev", "min", "25%", "50%", "75%", "max")
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)%")  # used with fullmatch, so "25%\n" is refused as in Spark


def _summary(self: DataFrame, *statistics: str) -> DataFrame:
    """Spark's summary(): the statistics it names (default count, mean, stddev, min, quartiles, max) of every
    number and string column. It takes statistics, not columns; select the columns first."""
    stats = tuple(_flat(statistics)) or _SUMMARY
    for stat in stats:
        pct = _PERCENT.fullmatch(str(stat))
        if not (stat in ("count", "mean", "stddev", "min", "max", "count_distinct", "approx_count_distinct")
                or (pct and float(pct.group(1)) <= 100)):
            raise ValueError(f"{stat} is not a recognised statistic. Use count, mean, stddev, min, max, "
                             "count_distinct, approx_count_distinct or a percentile such as 75%.")
    names = [c for c, t in _types(self) if _NUMERIC.fullmatch(t) or t.upper() == "VARCHAR"]
    return _stats(self, names, stats)


# Spark's stddev: the running (Welford) update its aggregate makes row by row, which can differ from DuckDB's
# stddev_samp in the last digits. It folds a list of the column's values, so it is used only up to this many
# rows: fewer than one DuckDB row group (122,880), which one thread reads in order, so the order is the
# rows' own; above it, stddev_samp answers as fast as before (Spark's own last digit then depends on its
# partitions anyway).
_WELFORD_ROWS = 100_000
_WELFORD = ("lambda kf_m, kf_v: {'n': kf_m.n + 1, 'avg': kf_m.avg + (kf_v.avg - kf_m.avg) / (kf_m.n + 1), "
            "'m2': kf_m.m2 + (kf_v.avg - kf_m.avg) * ((kf_v.avg - kf_m.avg) - (kf_v.avg - kf_m.avg) / (kf_m.n + 1))}")


def _list_stddev(values: str) -> str:
    """DuckDB SQL for Spark's stddev of a DOUBLE[] in row order: NULL for fewer than two values."""
    moments = (f"LIST_REDUCE(LIST_TRANSFORM(LIST_FILTER({values}, lambda kf_v: kf_v IS NOT NULL), "
               f"lambda kf_v: {{'n': 1::DOUBLE, 'avg': kf_v, 'm2': 0::DOUBLE}}), {_WELFORD}, "
               "{'n': 0::DOUBLE, 'avg': 0::DOUBLE, 'm2': 0::DOUBLE})")
    return f"SQRT({moments}.m2 / NULLIF(GREATEST({moments}.n - 1, 0), 0))"


def _stats(self: DataFrame, names: list[str], stats: Any) -> DataFrame:
    types_ = dict(_types(self))
    welford = "stddev" in stats and int(one_row(self.relation.aggregate("count(*)"))[0]) <= _WELFORD_ROWS
    rows = []
    for stat in stats:
        parts = []
        for c in names:
            q = _col_sql(c)
            numeric = bool(_NUMERIC.fullmatch(types_[c]))
            # Spark takes the mean and stddev of text as numbers (NULL where it isn't one)
            x = f"CAST({q} AS DOUBLE)" if numeric else f"TRY_CAST({q} AS DOUBLE)"
            if pct := _PERCENT.fullmatch(stat):  # Spark's approximate percentile is an actual value, as quantile_disc
                sql = f"quantile_disc({q}, {float(pct.group(1)) / 100})" if numeric else "max(NULL)"
            else:
                sql = {"count": f"count({q})", "mean": f"avg({x})", "stddev": f"list({x})" if welford else f"stddev_samp({x})",
                       "min": f"min({q})", "max": f"max({q})", "count_distinct": f"count(DISTINCT {q})",
                       "approx_count_distinct": f"approx_count_distinct({q})"}[stat]
            parts.append(f"{sql} AS {q}")
        row = self.relation.aggregate(f"'{stat}' AS summary, {', '.join(parts)}")
        quoted = [_col_sql(c) for c in names]
        if stat == "stddev" and welford:
            row = row.project(", ".join(["summary", *(f"{_list_stddev(q)} AS {q}" for q in quoted)]))
        # each value as Spark writes it as text (a double as Java writes it)
        rows.append(row.project(", ".join(
            ["summary", *(f"CAST({spark_builtins_sql.java_value_text(q)} AS VARCHAR) AS {q}" for q in quoted)])))
    out = rows[0]
    for row in rows[1:]:
        out = out.union(row)
    return _frame(self, out)


# A column reference as DuckDB writes it: names, each plain or double-quoted, joined by dots.
_REF_PART = r'(?:"(?:[^"]|"")*"|[^."()\s]+)'
_REFERENCE = re.compile(rf"^{_REF_PART}(?:\.{_REF_PART})*$")
_PART = re.compile(r'"((?:[^"]|"")*)"|([^."]+)')


def _ref_parts(column: Column) -> list[str] | None:
    """The names in ``column`` when it is a plain column reference (``col("x")``, ``df.x``,
    ``col("t.x")``), else None."""
    text = str(column.expr)
    if not _REFERENCE.match(text):
        return None
    return [m.group(1).replace('""', '"') if m.group(1) is not None else m.group(2) for m in _PART.finditer(text)]


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _drop_cols(fn: Any) -> Any:  # noqa: ARG001 - DuckDB's drop is replaced; kept for the wrapper's shape
    """``df.drop`` as Spark 3.5's: checked against Apache Spark 3.5.3.

    - A name drops every column called that, whatever its case, and is a whole name: ``drop("a.b.c")``
      drops the column named ``a.b.c``; a name that isn't there is skipped.
    - A column drops that column: after ``df.join(df2, ...)``, ``drop(df2.name)`` drops df2's name and
      keeps df's. ``col("name")`` that two columns answer to is Spark's AMBIGUOUS_REFERENCE error, and
      a column the frame doesn't have, or an expression that isn't a column, is skipped. After a join on
      names (``df.join(df2, "k")``), ``drop(df.k)`` and ``drop(df2.k)`` both drop the one merged key.
    - Once the frame was selected or changed after the join, this PC no longer knows which DataFrame
      a column came from, so ``drop(df2.name)`` drops the one column called name, as before; with
      two columns of that name it is refused by name rather than guessing. (Spark would also keep a
      column of that name that came from another DataFrame; this PC drops it.)

    Dropping every column is refused: Spark keeps a frame with no columns, which DuckDB can't hold."""
    def drop(self: DataFrame, *cols: Any) -> DataFrame:
        from duckdb.experimental.spark.errors import AnalysisException
        names = [c.lower() for c in self.columns]
        excluded: list[str] = []
        left = list(self.columns)
        for c in cols:
            if isinstance(c, str):
                if c.lower() in names:
                    excluded.append(_ident(c))
                    left = [x for x in left if x.lower() != c.lower()]
                continue
            if not isinstance(c, Column):
                raise TypeError(f"drop() takes column names or Columns, not {type(c).__name__}.")
            parts = _ref_parts(c)
            if parts is None:
                continue  # an expression, not a column: Spark leaves the frame as it is
            whole = ".".join(parts)
            if len(whole) > 1 and whole[0] == whole[-1] == "`":  # col("`a.b`"): the column named a.b
                parts = [whole[1:-1]]
            name = parts[-1]
            matches = names.count(name.lower())
            if not matches:
                continue
            ref = ".".join(_ident(p) for p in parts)
            if len(parts) > 1 and matches == 1:
                # one column of that name: after df.join(df2, "k"), df.k and df2.k both name the one merged
                # key, as in Spark (DuckDB's EXCLUDE (df.k) would drop it and bring back df2's hidden k)
                parts = [name]
            if len(parts) > 1:
                try:
                    self.relation.project(f"* EXCLUDE ({ref})")
                except duckdb.BinderException:  # the Column's DataFrame isn't one this frame was joined from
                    parts = [name]
                    if matches > 1:
                        raise NotImplementedError(
                            f"drop() of another DataFrame's column {name}: this frame has {matches} columns named "
                            f"{name} and this PC can't tell which one that Column is (they were selected or renamed "
                            "after the join). Drop it before the select, or rename one side first.") from None
            if len(parts) == 1:
                if matches > 1:
                    raise AnalysisException(message=f"[AMBIGUOUS_REFERENCE] Reference `{name}` is ambiguous, could "
                                                    f"be: [{', '.join(f'`{x}`' for x in self.columns if x.lower() == name.lower())}].")
                excluded.append(_ident(name))
                left = [x for x in left if x.lower() != name.lower()]
                continue
            kept = self.relation.project(f"* EXCLUDE ({ref})").columns
            excluded.append(ref)
            removed = list(self.columns)
            for x in kept:
                removed.remove(x)
            for x in removed:
                left.remove(x)
        if not excluded:
            return self
        if self.columns and not left:
            raise ValueError(f"drop would leave no columns ({', '.join(self.columns)}). Spark keeps an empty "
                             "frame here, but this PC's engine can't hold one; keep at least one column.")
        return DataFrame(self.relation.project(f"* EXCLUDE ({', '.join(dict.fromkeys(excluded))})"), self.session)
    drop.__doc__ = DataFrame.drop.__doc__
    return drop


def _with_column_renamed(fn: Any) -> Any:
    """Spark: "a no-op if the schema doesn't contain the given column name"."""
    def rename(self: DataFrame, existing: str, new: str) -> DataFrame:
        if existing.lower() not in (c.lower() for c in self.columns):
            return self
        return fn(self, existing, new)
    rename.__doc__ = fn.__doc__
    return rename


def _drop_duplicates(fn: Any) -> Any:
    """An unknown column in ``subset`` is Spark's error, not DuckDB's binder error."""
    def dedupe(self: DataFrame, subset: Any = None) -> DataFrame:
        known = _known(self, subset) if subset else subset
        return _zero_signed_keys(fn(self, known), list(known) if known else self.columns)
    dedupe.__doc__ = fn.__doc__
    return dedupe


def _sample(self: DataFrame, withReplacement: Any = None, fraction: float | None = None,  # noqa: N803
            seed: int | None = None) -> DataFrame:
    if withReplacement is not None and not isinstance(withReplacement, bool):  # sample(0.1) and sample(0.1, 42)
        withReplacement, fraction, seed = None, withReplacement, cast("int | None", fraction)  # noqa: N806
    if withReplacement:
        raise NotImplementedError("sample(withReplacement=True) isn't supported on this PC. Leave it out to sample without replacement.")
    if fraction is None:
        raise TypeError("sample() needs a fraction, like df.sample(0.1).")
    if not 0.0 <= float(fraction) <= 1.0:  # Spark refuses this too: the fraction is a probability per row
        raise ValueError(f"Sampling fraction ({fraction}) must be on interval [0, 1] without replacement.")
    keep = float(fraction)
    if seed is None:
        return _frame(self, self.relation.filter(f"random() < {keep!r}"))
    # A seed picks the same rows each time: each row's place, hashed with the seed, against the fraction.
    cols = ", ".join(_col_sql(c) for c in self.columns)
    numbered = self.relation.project(f"*, row_number() OVER () AS {_SAMPLE_ROW}")
    picked = numbered.filter(f"hash({_SAMPLE_ROW}, {int(seed)}) % 1000000 < {int(keep * 1000000)}")
    return _frame(self, picked.project(cols))


_KEEP_ROW = "__fd_keep"


def _row_filter(fn: Any) -> Any:
    """DataFrame.filter and where, also on a row's place (a seeded rand, monotonically_increasing_id),
    which this PC numbers with a window: DuckDB refuses one in WHERE, so it's worked out first."""
    def filter(self: DataFrame, condition: Any) -> DataFrame:  # noqa: A001 - PySpark's name
        from .spark_struct_fields import refuse_unresolved
        refuse_unresolved([condition])
        condition = _typed_columns(self, [condition], generators=False)[0]
        if isinstance(condition, Column):  # text compared with a number as Spark compares them (WR-254)
            from .spark_text_compare import spark_text_comparison_columns
            compared = spark_text_comparison_columns([str(condition.expr)], _types(self))[0]
            if compared is not None:
                condition = Column(duckdb.SQLExpression(compared[0]))
        if isinstance(condition, Column) and "row_number() OVER ()" in str(condition.expr):
            cols = ", ".join(_col_sql(c) for c in self.columns)
            numbered = self.relation.project(f"*, ({condition.expr}) AS {_KEEP_ROW}")
            return _frame(self, numbered.filter(_KEEP_ROW).project(cols))
        return cast(DataFrame, fn(self, condition))
    filter.__doc__ = fn.__doc__
    return filter


def _subtract(self: DataFrame, other: DataFrame) -> DataFrame:
    return self.distinct().exceptAll(other)


def _unpivot(self: DataFrame, ids: Any, values: Any, variableColumnName: str, valueColumnName: str) -> DataFrame:  # noqa: N803
    ids = [ids] if isinstance(ids, (str, Column)) else list(ids)
    # values=None is every column that isn't an id, as in Spark; an empty list names none, which Spark refuses.
    values = [values] if isinstance(values, (str, Column)) else list(
        [c for c in self.columns if c not in ids] if values is None else values)
    if not values:
        raise ValueError("[UNPIVOT_REQUIRES_VALUE_COLUMNS] At least one value column needs to be specified for "
                         "UNPIVOT, all columns specified as ids.")
    # One projection per value column, stacked, then put back in row order (each row's values together),
    # as Spark's DataFrame.unpivot returns them. Unlike SQL's UNPIVOT, it keeps a null value.
    id_cols = ", ".join(_col_sql(c) for c in ids)
    numbered = self.relation.project(f"*, row_number() OVER () AS {_SAMPLE_ROW}")
    parts = [numbered.project(f"{id_cols + ', ' if ids else ''}{_duck_lit(_name_of(v))} AS {_col_sql(variableColumnName)}, "
                              f"{_col_sql(v)} AS {_col_sql(valueColumnName)}, {_SAMPLE_ROW}, {i} AS {_SAMPLE_ROW}_col")
             for i, v in enumerate(values)]
    out = parts[0]
    for part in parts[1:]:
        out = out.union(part)
    out = out.order(f"{_SAMPLE_ROW}, {_SAMPLE_ROW}_col")
    keep = [c for c in (*map(_name_of, ids), variableColumnName, valueColumnName)]
    return _frame(self, out.project(", ".join(_col_sql(c) for c in keep)))


def _keys_first(df: DataFrame, keys: list[str]) -> DataFrame:
    """A join on column names puts the keys first, in ``on``'s order, then the rest of the left's columns,
    then the right's, as Spark does; DuckDB keeps the left's order. So the left goes in keys first (under
    its own alias, so ``df.col`` still finds its columns). A key missing or named twice is left for the
    join to report, and a left with a repeated name is left as it is."""
    cols = df.columns
    lower = [c.lower() for c in cols]
    if len(set(lower)) != len(lower) or any(lower.count(k.lower()) != 1 for k in keys):
        return df
    front = list(dict.fromkeys(lower.index(k.lower()) for k in keys))
    order = front + [i for i in range(len(cols)) if i not in front]
    if order == list(range(len(cols))):
        return df
    rel = df.relation.project(", ".join(_col_sql(cols[i]) for i in order)).set_alias(df.relation.alias)
    return DataFrame(rel, df.session)


# DuckDB's own name for a frame (not one given with df.alias), which can't be part of another name
_OWN_ALIAS = re.compile(r"(?:unnamed_relation|arrow_object)_[0-9a-f]+")


def _same_self(fn: Any) -> Any:
    """A join of a DataFrame with itself: DuckDB needs the two sides named apart. A join with no
    condition pairs every row with every row, as in Spark (``df.join(df2)``, any ``how``), and
    ``how="cross"`` is an inner join: DuckDB knows neither."""
    def join(self: DataFrame, other: DataFrame, *args: Any, **kwargs: Any) -> DataFrame:
        if other.relation.alias == self.relation.alias:
            other = DataFrame(other.relation.set_alias(f"fd_right_{next(_ids)}"), other.session)
        if fn.__name__ == "join":
            names = ("on", "how")
            given = dict(zip(names, args, strict=False))
            given.update({k: kwargs.pop(k) for k in names if k in kwargs})
            if isinstance(given.get("how"), str) and given["how"].lower() == "cross":
                given["how"] = "inner"
            if given.get("on") is None and given.get("how") is None:
                given["how"] = "inner"  # DuckDB's join needs a condition; with a how it joins on true
            on, how = given.get("on"), given.get("how")
            keys = [on] if isinstance(on, str) else on if isinstance(on, list) and all(isinstance(k, str) for k in on) else []
            if keys:  # a semi or anti join too: the left's keys, then the rest of its columns
                self = _keys_first(self, keys)
                if _OWN_ALIAS.fullmatch(other.relation.alias) and other.relation.alias in self.relation.sql_query():
                    # The right is a frame the left was already joined from (b, after a.join(b.select('id', 'k'),
                    # 'id')): DuckDB 1.5's semi or anti join then dropped the left's columns from it (k), and a later
                    # join of the same frame stopped on its name found twice. Joined on names, the right is named
                    # apart (WR-1311).
                    other = DataFrame(other.relation.set_alias(f"fd_right_{next(_ids)}"), other.session)
            return fn(self, other, on, how, *args[2:], **kwargs)
        return fn(self, other, *args, **kwargs)
    join.__doc__ = fn.__doc__
    return join


def _same(self: DataFrame, *_args: Any, **_kwargs: Any) -> DataFrame:
    """repartition, coalesce, persist...: how Spark spreads the work; one PC has nothing to spread."""
    return self


# ---- pivot

class PivotedData:
    """``df.groupBy(...).pivot(column, values)`` then an aggregate: one column per value, each the
    aggregate over that value's rows (``sum(x) FILTER (WHERE column IS NOT DISTINCT FROM value)``), NULL for a
    value with no rows."""

    def __init__(self, grouped: GroupedData, column: str, values: list[Any] | None):
        self._grouped, self._column, self._values = grouped, column, values

    def agg(self, *exprs: Column) -> DataFrame:
        df = self._grouped._df
        if len(exprs) == 1 and isinstance(exprs[0], dict):
            exprs = tuple(_dict_agg(df, exprs[0]))
        values = self._values
        if values is None:  # Spark finds them, sorted, NULL first and named null (WR-1057)
            found = [r[0] for r in df.select(self._column).distinct().collect()]
            values = ([None] if None in found else []) + sorted(v for v in found if v is not None)
        # A value with no rows gives NULL, count too, as Spark pivots the grouped results when every aggregate
        # gives an atomic value; beside one that gives an array (collect_list), it counts with IF(...), so 0 stays
        # (WR-1158).
        empty_null = all(_atomic_result(df, e) for e in exprs)
        cols = []
        for v in values:
            # NULL matches NULL, as in Spark's pivot (WR-1057)
            where = f"FILTER (WHERE {_col_sql(self._column)} IS NOT DISTINCT FROM {exp.convert(v).sql('duckdb')})"
            label = "null" if v is None else str(v)
            for e in exprs:
                name = label if len(exprs) == 1 else f"{label}_{vars(e).get('_fd_name') or e.expr.get_name()}"
                cell = _pivot_cell(str(e.expr), where)
                if empty_null:
                    cell = f"CASE WHEN count(*) {where} = 0 THEN NULL ELSE {cell} END"
                cols.append(_sql(cell).alias(name))
        return self._grouped.agg(*cols) if self._grouped._grouping._cols else _agg(df, *cols)

    def _simple(self, fn: str, *cols: str) -> DataFrame:
        return self.agg(*[_sql(f"{fn}({_col_sql(c)})").alias(f"{fn}({c})") for c in cols])

    def sum(self, *cols: str) -> DataFrame:
        return self._simple("sum", *cols)

    def avg(self, *cols: str) -> DataFrame:
        return self._simple("avg", *cols)

    mean = avg

    def min(self, *cols: str) -> DataFrame:
        return self._simple("min", *cols)

    def max(self, *cols: str) -> DataFrame:
        return self._simple("max", *cols)

    def count(self) -> DataFrame:
        return self.agg(_sql("count(*)").alias("count"))


def _pivot_cell(agg: str, where: str) -> str:
    """The aggregate ``agg`` (DuckDB SQL) over one pivot value's rows: ``agg FILTER (WHERE ...)``. An aggregate
    that has a FILTER of its own (collect_list is COALESCE(array_agg(v) FILTER (WHERE v IS NOT NULL), [])) keeps
    it, ANDed with the pivot value's, where FILTER after it was a parser error."""
    if "FILTER" not in agg.upper():
        return f"{agg} {where}"
    tree = sql_dialects.parse_one(agg, read="duckdb")
    value = sql_dialects.parse_one(f"count(*) {where}", read="duckdb").find(exp.Filter)
    assert value is not None
    condition = value.expression.this
    for node in list(tree.find_all(exp.IgnoreNulls)):
        if isinstance(node.this, exp.AnyValue):  # sqlglot reads DuckDB's any_value so; it ignores NULLs anyway
            node.replace(node.this)
    for node in list(tree.find_all(exp.Filter)):
        node.expression.set("this", exp.and_(node.expression.this, condition.copy()))
    for node in list(tree.find_all(exp.AggFunc)):
        if not isinstance(node.parent, exp.Filter):
            node.replace(exp.Filter(this=node.copy(), expression=exp.Where(this=condition.copy())))
    return spark_sql.duckdb_sql(tree)


def _atomic_result(df: DataFrame, e: Column) -> bool:
    """Whether the aggregate ``e`` gives a single value (not an array, map or struct). Spark pivots those after
    aggregating, so a cell with no rows is NULL (count's too); collect_list's empty cell stays []."""
    try:  # binding an aggregate runs nothing
        kind = str(df.relation.aggregate(str(e.expr)).types[0])
    except duckdb.Error:
        return True
    return not (kind.endswith("]") or kind.startswith(("MAP(", "STRUCT(", "UNION(")))


def _pivot(self: GroupedData, pivot_col: str, values: list[Any] | None = None) -> PivotedData:
    return PivotedData(self, pivot_col, values)


# ---- spark.conf


# ---- install

window_module = types.ModuleType("pyspark.sql.window")
window_module.Window = Window  # type: ignore[attr-defined]
window_module.WindowSpec = WindowSpec  # type: ignore[attr-defined]


def sql_names(spark_sql: Any) -> None:
    """The names ``from pyspark.sql import ...`` gives in Spark that DuckDB's pyspark.sql lacks: Row
    (DuckDB keeps it in types), Column and GroupedData, and Window."""
    from duckdb.experimental.spark.sql import column, group
    from duckdb.experimental.spark.sql import types as spark_types
    spark_sql.Row = spark_types.Row
    spark_sql.Column = column.Column
    spark_sql.GroupedData = group.GroupedData
    spark_sql.Window = Window


def spark_type_name(dt: Any) -> str:
    """``dt`` as Spark's ``DataType.simpleString()`` writes it, which is what ``DataFrame.dtypes`` shows:
    int, timestamp, timestamp_ntz. DuckDB 1.x's Spark API says integer and timestamptz, and DuckDB 2.0
    says what Spark does, so the engine answers the same on both (#1341)."""
    from duckdb.experimental.spark.sql import types as T
    if isinstance(dt, T.ArrayType):
        return f"array<{spark_type_name(dt.elementType)}>"
    if isinstance(dt, T.MapType):
        return f"map<{spark_type_name(dt.keyType)},{spark_type_name(dt.valueType)}>"
    if isinstance(dt, T.StructType):
        return "struct<" + ",".join(f"{f.name}:{spark_type_name(f.dataType)}" for f in dt.fields) + ">"
    if isinstance(dt, T.IntegerType):
        return "int"
    if isinstance(dt, T.TimestampNTZType):
        return "timestamp_ntz"
    if isinstance(dt, T.TimestampType):
        return "timestamp"
    return str(dt.simpleString())


def _tree_type_name(dt: Any) -> str:
    """``dt`` as Spark's printSchema names it (its typeName): long, integer, short, byte, and a nested
    type by its kind alone, as its parts follow on their own lines."""
    from duckdb.experimental.spark.sql import types as T
    for kind, name in ((T.ArrayType, "array"), (T.MapType, "map"), (T.StructType, "struct"), (T.LongType, "long"),
                       (T.IntegerType, "integer"), (T.ShortType, "short"), (T.ByteType, "byte")):
        if isinstance(dt, kind):
            return name
    return spark_type_name(dt)


_SCHEMA_ESCAPES = str.maketrans({"\n": "\\n", "\r": "\\r", "\t": "\\t", "\f": "\\f", "\b": "\\b",
                                  "\v": "\\v", "\a": "\\a"})


def _tree_lines(dt: Any, prefix: str, depth: int, out: list[str]) -> None:
    """Spark's buildFormattedString: the parts of a nested type, each a level further in."""
    from duckdb.experimental.spark.sql import types as T
    if depth <= 0:
        return
    inner = prefix + "    |"
    if isinstance(dt, T.StructType):
        for f in dt.fields:
            out.append(f"{prefix}-- {f.name.translate(_SCHEMA_ESCAPES)}: {_tree_type_name(f.dataType)} "
                       f"(nullable = {str(bool(f.nullable)).lower()})")
            _tree_lines(f.dataType, inner, depth - 1, out)
    elif isinstance(dt, T.ArrayType):
        out.append(f"{prefix}-- element: {_tree_type_name(dt.elementType)} "
                   f"(containsNull = {str(bool(dt.containsNull)).lower()})")
        _tree_lines(dt.elementType, inner, depth - 1, out)
    elif isinstance(dt, T.MapType):
        out.append(f"{prefix}-- key: {_tree_type_name(dt.keyType)}")
        _tree_lines(dt.keyType, inner, depth - 1, out)
        out.append(f"{prefix}-- value: {_tree_type_name(dt.valueType)} "
                   f"(valueContainsNull = {str(bool(dt.valueContainsNull)).lower()})")
        _tree_lines(dt.valueType, inner, depth - 1, out)


def tree_string(schema: Any, level: int | None = None) -> str:
    """Spark's StructType.treeString: root, then each field and its nested parts down to ``level``
    levels (all of them when level is None, 0 or less), each line ending in a newline."""
    out = ["root"]
    _tree_lines(schema, " |", level if level and level > 0 else sys.maxsize, out)
    return "\n".join(out) + "\n"


def _print_schema(self: DataFrame, level: int | None = None) -> None:
    """``df.printSchema()`` as Spark prints it: Spark's type names (long, not bigint) and nested types
    one part per line (every level when ``level`` is None, 0 or less, as in Spark)."""
    print(tree_string(self.schema, level))


def _dtypes(self: DataFrame) -> list[tuple[str, str]]:
    return [(f.name, spark_type_name(f.dataType)) for f in self.schema.fields]


def _struct_rows(value: Any, dt: Any) -> Any:
    """A struct value as Spark's collect() gives it: a Row, also inside arrays and maps. DuckDB 1.x's
    Spark API gives a dict; DuckDB 2.0's gives a Row (#1341)."""
    from duckdb.experimental.spark.sql import types as T
    from duckdb.experimental.spark.sql.types import Row
    if value is None:
        return None
    if isinstance(dt, T.StructType):
        if not isinstance(value, dict):
            return value
        row = tuple.__new__(Row, [_struct_rows(value.get(f.name), f.dataType) for f in dt.fields])
        row.__fields__ = [f.name for f in dt.fields]
        return row
    if isinstance(dt, T.ArrayType) and isinstance(value, list):
        return [_struct_rows(v, dt.elementType) for v in value]
    if isinstance(dt, T.MapType) and isinstance(value, dict):
        return {k: _struct_rows(v, dt.valueType) for k, v in value.items()}
    return value


def _has_struct(dt: Any) -> bool:
    from duckdb.experimental.spark.sql import types as T
    if isinstance(dt, T.StructType):
        return True
    if isinstance(dt, T.ArrayType):
        return _has_struct(dt.elementType)
    if isinstance(dt, T.MapType):
        return _has_struct(dt.valueType)
    return False


# DataFrame.show as Spark 3.5 prints it (Dataset.showString): +---+ borders, cells as Spark casts them to
# text for display (NULL, true, [1, 2], {a -> 1}, 1.0E20), right-aligned unless truncate is off, East
# Asian wide characters two columns wide. DuckDB's own show draws its box table instead.
_WIDE = re.compile("[ᄀ-ᅟ⺀-꓏가-힣豈-﫿︐-︙︰-﹯"
                   "＀-｠￠-￦]")
_ESCAPES = str.maketrans({"\n": "\\n", "\r": "\\r", "\t": "\\t", "\f": "\\f", "\b": "\\b", "\x0b": "\\v",
                          "\x07": "\\a"})


def _java_len(text: str) -> int:
    """``text.length()`` in Java: UTF-16 units, so a character past U+FFFF (an emoji) counts two."""
    return len(text) + sum(ord(c) > 0xFFFF for c in text)


def _java_prefix(text: str, units: int) -> str:
    """``text.substring(0, units)`` in Java. A cut through a character past U+FFFF leaves half of it (a lone
    surrogate), which reaches Python as "?" when the JVM encodes it, so that half is "?": one unit, and the
    column stays as wide as Spark's."""
    out, used = [], 0
    for c in text:
        used += 2 if ord(c) > 0xFFFF else 1
        if used > units:
            if used - units == 1 and ord(c) > 0xFFFF:
                out.append("?")
            break
        out.append(c)
    return "".join(out)


def _half_width(text: str) -> int:
    return _java_len(text) + len(_WIDE.findall(text))


def _java_double(value: float, digits: str | None = None) -> str:
    """``value`` as Java's Double.toString writes it: 1.0, 1.0E20, 1.0E-4, NaN, Infinity. ``digits`` are
    the significant digits to write (a float's shortest), else the shortest that read back as the double."""
    import decimal
    if value != value:
        return "NaN"
    if value in (float("inf"), float("-inf")):
        return "Infinity" if value > 0 else "-Infinity"
    sign = "-" if str(value).startswith("-") else ""
    if value == 0:
        return f"{sign}0.0"
    number = decimal.Decimal(digits or repr(abs(value)))
    figures = "".join(map(str, number.as_tuple().digits)).lstrip("0").rstrip("0") or "0"
    power = number.adjusted()
    if -3 <= power < 7:
        if power >= 0:
            whole, frac = figures[:power + 1].ljust(power + 1, "0"), figures[power + 1:]
        else:
            whole, frac = "0", "0" * (-power - 1) + figures
        return f"{sign}{whole}.{frac or '0'}"
    return f"{sign}{figures[0]}.{figures[1:] or '0'}E{power}"


def _java_float(value: float) -> str:
    """A FloatType value as Java's Float.toString writes it: the shortest digits that read back as the
    same 32-bit float, not the double DuckDB hands Python."""
    import struct
    if value != value or value in (float("inf"), float("-inf")) or value == 0:
        return _java_double(value)
    single = struct.unpack("f", struct.pack("f", value))[0]
    for places in range(0, 9):
        text = f"{abs(single):.{places}e}"
        try:
            same = struct.unpack("f", struct.pack("f", float(text)))[0] == abs(single)
        except OverflowError:  # silent-ok: rounded past the largest float, so more digits are needed
            same = False
        if same:
            return _java_double(value, text)
    return _java_double(value)


def _interval(value: Any) -> str:
    """A day-time interval as Spark displays one: INTERVAL '1 02:03:04.5' DAY TO SECOND."""
    micros = value.days * 86_400_000_000 + value.seconds * 1_000_000 + value.microseconds
    sign, micros = ("-", -micros) if micros < 0 else ("", micros)
    days, rest = divmod(micros, 86_400_000_000)
    hours, rest = divmod(rest, 3_600_000_000)
    minutes, rest = divmod(rest, 60_000_000)
    seconds, fraction = divmod(rest, 1_000_000)
    text = f"{sign}{days} {hours:02d}:{minutes:02d}:{seconds:02d}"
    if fraction:
        text += f".{fraction:06d}".rstrip("0")
    return f"INTERVAL '{text}' DAY TO SECOND"


def _pretty(value: Any, data_type: Any) -> str:
    """One value as Spark's show writes it (ToPrettyString)."""
    import datetime
    import decimal
    from duckdb.experimental.spark.sql import types as T
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(data_type, T.FloatType) and isinstance(value, float):
        return _java_float(value)
    if isinstance(value, float):
        return _java_double(value)
    if isinstance(value, decimal.Decimal):
        return format(value, "f")
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "[" + " ".join(f"{b:02X}" for b in bytes(value)) + "]"
    if isinstance(value, datetime.datetime):
        text = value.replace(tzinfo=None).isoformat(sep=" ")  # a TIMESTAMPTZ is already in the session's zone
        return text.rstrip("0") if "." in text else text
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, datetime.timedelta):
        return _interval(value)
    if isinstance(data_type, T.MapType) and isinstance(value, dict):
        return "{" + ", ".join(f"{_pretty(k, data_type.keyType)} -> {_pretty(v, data_type.valueType)}"
                               for k, v in value.items()) + "}"
    if isinstance(data_type, T.StructType):
        values = list(value.values()) if isinstance(value, dict) else list(value)
        return "{" + ", ".join(_pretty(v, f.dataType) for v, f in zip(values, data_type.fields, strict=False)) + "}"
    if isinstance(value, (list, tuple)):
        element = getattr(data_type, "elementType", None)
        return "[" + ", ".join(_pretty(v, element) for v in value) + "]"
    return str(value)


def show_string(df: DataFrame, n: int = 20, truncate: bool | int = True, vertical: bool = False) -> str:
    """What ``df.show(n, truncate, vertical)`` prints in Spark 3.5."""
    if not isinstance(n, int) or isinstance(n, bool):
        raise TypeError(f"Argument `n` should be an int, got {type(n).__name__}.")
    if not isinstance(vertical, bool):
        raise TypeError(f"Argument `vertical` should be a bool, got {type(vertical).__name__}.")
    # PySpark 3.5: truncate=True is 20, anything else goes through int(), so "5" and 5.9 are 5.
    try:
        width = 20 if truncate is True else int(truncate)
    except ValueError:
        raise TypeError(f"Argument `truncate` should be a bool, got {type(truncate).__name__}.") from None
    n = max(n, 0)
    fields = df.schema.fields
    taken = df.limit(n + 1).collect()
    more = len(taken) > n

    def cell(value: Any, data_type: Any) -> str:
        text = _pretty(value, data_type).translate(_ESCAPES)
        if width > 0 and _java_len(text) > width:
            text = _java_prefix(text, width) if width < 4 else _java_prefix(text, width - 3) + "..."
        return text

    rows = [[f.name.translate(_ESCAPES) for f in fields]] + [[cell(v, f.dataType) for v, f in zip(r, fields, strict=True)] for r in taken[:n]]
    out: list[str] = []
    if not vertical:
        widths = [max(3, *(_half_width(r[i]) for r in rows)) for i in range(len(fields))]

        def line(row: list[str]) -> str:
            pad = [w - _half_width(c) + len(c) for c, w in zip(row, widths, strict=True)]
            return "|" + "|".join(c.rjust(p) if width > 0 else c.ljust(p) for c, p in zip(row, pad, strict=True)) + "|"
        sep = "+" + "+".join("-" * w for w in widths) + "+"
        out += [sep, line(rows[0]), sep, *(line(r) for r in rows[1:]), sep]
    else:
        names, data = rows[0], rows[1:]
        name_width = max([3, *(_half_width(c) for c in names)])
        data_width = max([3, *(_half_width(c) for r in data for c in r)])
        for i, row in enumerate(data):
            out.append(f"-RECORD {i}".ljust(name_width + data_width + 5, "-"))
            out += [f" {name.ljust(name_width - _half_width(name) + len(name))} | "
                    f"{c.ljust(data_width - _half_width(c) + len(c))} " for name, c in zip(names, row, strict=True)]
    if vertical and not rows[1:]:
        out.append("(0 rows)")
    elif more:
        out.append(f"only showing top {n} {'row' if n == 1 else 'rows'}")
    return "\n".join(out) + "\n"


def _show(self: DataFrame, n: int = 20, truncate: bool | int = True, vertical: bool = False) -> None:
    print(show_string(self, n, truncate, vertical))


def _collect_structs_as_rows(collect: Any) -> Any:
    def collect_rows(self: DataFrame) -> list[Any]:
        rows = collect(self)
        fields = self.schema.fields
        if not any(_has_struct(f.dataType) for f in fields):
            return rows
        out = []
        for r in rows:
            row = tuple.__new__(type(r), [_struct_rows(v, f.dataType) for v, f in zip(r, fields, strict=True)])
            row.__fields__ = list(r.__fields__)
            out.append(row)
        return out
    return collect_rows


_TIME_TYPE_NAMES = ("date", "timestamp")
# Spark's "timestamp" is TimestampType, a moment in time: the same DuckDB type as cast(TimestampType())
# and Spark SQL's CAST AS TIMESTAMP, not DuckDB's own "timestamp" (without a time zone).
_TIME_TARGETS = {"date": "DATE", "timestamp": "TIMESTAMPTZ"}


def _time_cast(original: Any) -> Any:
    """Column.cast to a date or timestamp as Spark's with ANSI off: a value that isn't one gives NULL
    (EA-015), where DuckDB's cast stops the query. The column keeps the name DuckDB's cast gives it."""
    from duckdb.experimental.spark.sql.types import DateType, TimestampNTZType, TimestampType

    def cast(self: Column, dataType: Any) -> Column:  # noqa: N803 - PySpark's name
        plain = original(self, dataType)
        if isinstance(dataType, str):
            if dataType.strip().lower() not in _TIME_TYPE_NAMES:
                return plain
            target = _TIME_TARGETS[dataType.strip().lower()]
        elif isinstance(dataType, (DateType, TimestampType, TimestampNTZType)):
            target = str(dataType.duckdb_type)
        else:
            return plain
        # Only text, a date or a timestamp can fail to be one: those give NULL. Anything else (a number)
        # keeps DuckDB's own cast, so it is never NULL without a word.
        value = _col_sql(self)
        # 'infinity' text is NULL in Spark, where DuckDB's cast reads it as its own infinity (WR-1315)
        return _sql(f"(LIST_TRANSFORM([{value}], lambda kf_t: CASE WHEN typeof(kf_t) = 'VARCHAR' AND "
                    f"lower(trim(CAST(kf_t AS VARCHAR))) IN ({spark_sql._INFINITY_WORDS}) THEN NULL "
                    f"WHEN typeof(kf_t) = 'VARCHAR' OR typeof(kf_t) "
                    f"IN ({spark_sql._TIME_TYPES}) THEN TRY_CAST(kf_t AS {target}) ELSE CAST(kf_t AS {target}) END))[1]"
                    ).alias(plain.expr.get_name())
    return cast


_DATE_UNITS = {"DAY", "DAYS", "WEEK", "WEEKS", "MONTH", "MONTHS", "YEAR", "YEARS"}
_TIME_UNITS = {"HOUR", "HOURS", "MINUTE", "MINUTES", "SECOND", "SECONDS", "MILLISECOND", "MILLISECONDS",
               "MICROSECOND", "MICROSECONDS"}


def _interval_result(value: Any) -> str | None:
    """For F.expr's INTERVAL n <unit> (one unit): "date" when a date plus it is a date in Spark (days, weeks, months,
    years), "time" when it is a timestamp; None for anything else."""
    read = vars(value).get("_fd_spark") if isinstance(value, Column) else None
    return _interval_unit_result(read) if isinstance(read, exp.Expression) else None


def _date_interval(name: str) -> Any:
    """Column + or - F.expr("INTERVAL n DAY") (or months, years, hours...), noted so a select types it as Spark
    does when the column is a date: a date plus days stays a date (WR-1314)."""
    original = getattr(Column, name)

    def arithmetic(self: Column, other: Any) -> Column:
        out = original(self, other)
        sign = "minus" if name == "__sub__" else "plus"
        if name in ("__add__", "__sub__") and (result := _interval_result(other)):
            return _typed(f"date_interval_{sign}_{result}", out, self, other)
        if name in ("__add__", "__radd__") and isinstance(other, Column) and (result := _interval_result(self)):
            return _typed(f"date_interval_plus_{result}", out, other, self)
        return cast(Column, out)
    arithmetic.__doc__ = original.__doc__
    return arithmetic


def _spark_divide(reverse: bool) -> Any:
    """Column division as Spark's (ANSI off): dividing by zero gives NULL (EA-012); DuckDB gives inf,
    -inf or NaN. Spark's ``/`` is a double division, as DuckDB's is."""
    from duckdb.experimental.spark.sql.column import _get_expr

    def divide(self: Column, other: Any) -> Column:
        left, right = (_get_expr(other), self.expr) if reverse else (self.expr, _get_expr(other))
        return Column(left / duckdb.FunctionExpression("nullif", right, duckdb.ConstantExpression(0)))
    return divide


# Column.cast to a whole-number type truncates as Spark does (EA-003); DuckDB's cast rounds.
_INT_CAST_NAMES = {"tinyint": ("TINYINT", "TINYINT"), "byte": ("TINYINT", "TINYINT"),
                   "smallint": ("SMALLINT", "SMALLINT"), "short": ("SMALLINT", "SMALLINT"),
                   "int": ("INTEGER", "INT"), "integer": ("INTEGER", "INT"),
                   "bigint": ("BIGINT", "BIGINT"), "long": ("BIGINT", "BIGINT")}
_INT_CAST_TYPES = {"ByteType": "tinyint", "ShortType": "smallint", "IntegerType": "int", "LongType": "bigint",
                   "DoubleType": "double", "FloatType": "float"}
# Column.cast to a double or float reads text as Java's Double.parseDouble does ('1.5d' is 1.5; sql.spark_double_cast)
_DOUBLE_CAST_NAMES = {"double": "DOUBLE", "float": "FLOAT"}


# Read on the stripped text, with possessive runs: blanks can't be split between two runs (linear time)
_DECIMAL_CAST_NAME = re.compile(r"(?:decimal|dec|numeric)\s*+(?:\(\s*+(\d++)\s*+(?:,\s*+(\d++)\s*+)?\))?", re.I)


def _decimal_cast_target(data_type: Any) -> tuple[int, int] | None:
    """(precision, scale) when Column.cast's type is a decimal: "decimal", "decimal(p)", "decimal(p, s)" or a
    DecimalType (decimal(10, 0) when not given, as in Spark)."""
    if isinstance(data_type, str):
        found = _DECIMAL_CAST_NAME.fullmatch(data_type.strip())
        if found is None:
            return None
        precision, scale = int(found.group(1) or 10), int(found.group(2) or 0)
    elif type(data_type).__name__ == "DecimalType":
        precision, scale = int(data_type.precision), int(data_type.scale)
    else:
        return None
    return (precision, scale) if 0 < precision <= 38 and scale <= precision else None


def _plainly_a_number(sql: str) -> bool:
    """Whether DuckDB SQL ``sql`` is a number written in the query (0.285, CAST(0.285 AS DOUBLE)): its cast to a
    double stays DuckDB's plain cast, which the DataFrame pass that rounds a double as Spark does can still read
    (text is read as Java reads it only where it may be text)."""
    try:
        node = sql_dialects.parse_one(sql, read="duckdb")
    except Exception:  # noqa: BLE001  # silent-ok: anything that doesn't parse may be text, so it is read as text
        return False
    while isinstance(node, (exp.Paren, exp.Cast)) and not (isinstance(node, exp.Cast) and node.to.is_type(
            exp.DataType.Type.VARCHAR, exp.DataType.Type.TEXT)):
        node = node.this
    return isinstance(node, (exp.Literal, exp.Neg)) and not (isinstance(node, exp.Literal) and node.is_string) and (
        not isinstance(node, exp.Neg) or (isinstance(node.this, exp.Literal) and not node.this.is_string))


def _int_cast(original: Any) -> Any:
    def cast(self: Column, dataType: Any) -> Column:
        name = dataType.strip().lower() if isinstance(dataType, str) else _INT_CAST_TYPES.get(type(dataType).__name__)
        target = _INT_CAST_NAMES.get(name or "")
        if isinstance(dataType, str) and name == "timestamp":
            stamp: str | None = _TIME_TARGETS["timestamp"]
        elif type(dataType).__name__ in ("TimestampType", "TimestampNTZType"):
            stamp = str(dataType.duckdb_type)
        else:
            stamp = None
        # a number cast to a FLOAT is read too: a DOUBLE past its range is Infinity (WR-931; DuckDB's cast stopped)
        double = _DOUBLE_CAST_NAMES.get(name or "") if name == "float" or not _plainly_a_number(_col_sql(self)) else None
        decimal = _decimal_cast_target(dataType)
        # text is trimmed before it is read as a boolean, as Spark does (' true' is true; WR-975)
        boolean = name == "boolean" if isinstance(dataType, str) else type(dataType).__name__ == "BooleanType"
        if target is None and stamp is None and double is None and decimal is None and not boolean:
            return original(self, dataType)
        named = original(self, dataType).expr.get_name()   # the name DuckDB's own cast would give the column
        if double is not None:
            cast_sql = spark_sql.spark_double_cast("kf_cast", double, "legacy", float_from_double=double == "FLOAT")
            return _sql(f"(LIST_TRANSFORM([{_col_sql(self)}], lambda kf_cast: {cast_sql}))[1]").alias(named)
        # A number cast to a timestamp is its seconds since 1970 (EA-014), as spark_timestamp_cast writes it.
        if boolean:
            cast_sql = spark_sql.spark_boolean_cast("kf_cast", "legacy")
        elif decimal is not None:  # text with an exponent read exactly (WR-158)
            cast_sql = spark_sql.spark_decimal_cast("kf_cast", decimal[0], decimal[1], "legacy")
        elif stamp is not None:
            cast_sql = spark_sql.spark_timestamp_cast("kf_cast", stamp, "legacy")
        else:
            duck_type, spark_type = target  # type: ignore[misc]  # not None here: one of the two is set
            cast_sql = spark_sql.spark_integer_cast("kf_cast", duck_type, spark_type, "legacy")
        return _sql(f"(LIST_TRANSFORM([{_col_sql(self)}], lambda kf_cast: {cast_sql}))[1]").alias(named)
    return cast


def _text_cast(original: Any) -> Any:
    """Column.cast("string") as Spark writes it (sql.spark_text_cast): a timestamp with no '+00' after
    it, a double or float as Java writes it ('1.0E20', not '1e+20'). The column keeps the name DuckDB's
    cast gives it."""
    def cast(self: Column, dataType: Any) -> Column:  # noqa: N803 - PySpark's name
        name = dataType.strip().lower() if isinstance(dataType, str) else type(dataType).__name__
        if name not in ("string", "StringType"):
            return original(self, dataType)
        named = original(self, dataType).expr.get_name()
        # The value is bound once (spark_text_cast names it many times), so casts inside casts stay small
        text = spark_sql.spark_text_cast("kf_text")
        return _sql(f"(LIST_TRANSFORM([{_col_sql(self)}], lambda kf_text: {text}))[1]").alias(named)
    return cast


def _constant(value: Any) -> duckdb.Expression:
    """DuckDB's ConstantExpression, with NaN and the infinities kept: DuckDB 1.5 reads a float NaN given to
    ConstantExpression as NULL (its nan_as_null for imported data), so lit(float("nan")) and col == nan
    were NULL where Spark has NaN, true or false."""
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return duckdb.SQLExpression(f"CAST('{value!r}' AS DOUBLE)")
    return duckdb.ConstantExpression(value)


def _install_java_regex() -> None:
    """Java's regular expressions where a pattern is given as a string (spark_strings): F.regexp_replace,
    F.regexp_extract, F.split and Column.rlike; Column.like with Spark's default escape (\\)."""
    from .spark_strings import java_regex_function
    own = hasattr(F, "_java_replacement")  # DuckDB 2.0's regexp_replace reads Java's $1 itself
    vars(F).update(regexp_replace=java_regex_function("regexp_replace", F.regexp_replace, 1, replacement_at=2,
                                                      own_replacement=own),
                   regexp_extract=java_regex_function("regexp_extract", F.regexp_extract, 1, group_at=2),
                   split=java_regex_function("split", F.split, 1))
    setattr(Column, "rlike", java_regex_function("rlike", Column.rlike, 1))  # noqa: B010 - mypy: a method
    like, ilike = Column.like, Column.ilike

    def escaped(fn: Any, op: str) -> Any:
        def method(self: Column, other: Any) -> Column:
            if isinstance(other, str) and "\\" in other:
                return _sql(f"({_col_sql(self)} {op} {_text(other)} ESCAPE '\\')")
            return cast(Column, fn(self, other))
        method.__doc__ = fn.__doc__
        return method
    setattr(Column, "like", escaped(like, "LIKE"))  # noqa: B010 - mypy: a method
    setattr(Column, "ilike", escaped(ilike, "ILIKE"))  # noqa: B010
    for name in ("length", "octet_length", "bit_length", "instr", "locate", "levenshtein"):
        if hasattr(F, name) and not getattr(getattr(F, name), "_fd_named", False):  # spark_functions_more's: an int
            setattr(F, name, _int_result(getattr(F, name)))


# F functions whose DuckDB 1.x versions answer differently from Spark (WR-1151): negative() of a negative gives a
# negative, sqrt of a negative stops, array_agg keeps NULLs, char of a negative or a double stops, skewness of two
# rows is NULL, sign and the date parts have the wrong type, try_to_timestamp of a DATE doesn't bind. DuckDB 2.0's
# own are right. On 1.x the first group runs as the Spark SQL call, which gets each one right. array_agg and
# skewness are this module's own (WR-1060), which also run over a window, on every DuckDB.
_DUCKDB1_CALLS = ("negative", "sqrt", "sign", "signum", "try_to_timestamp", "to_timestamp_ltz")
_DUCKDB1_INTS = ("year", "quarter", "month", "day", "dayofmonth", "dayofweek", "dayofyear", "weekday", "weekofyear",
                 "hour", "minute", "second", "unix_date")


def _install_duckdb1_calls() -> None:
    if duckdb_major() >= 2:
        return
    for name in _DUCKDB1_CALLS:
        if hasattr(F, name):
            setattr(F, name, _as_spark_call(name, getattr(F, name)))
    for name in _DUCKDB1_INTS:
        if hasattr(F, name):
            setattr(F, name, _int_result(getattr(F, name)))
    F.char = _char


def _as_spark_call(name: str, fn: Any) -> Any:
    """F.<name> of one column as the Spark SQL call; any other form of the call is DuckDB's, as before."""
    @functools.wraps(fn)
    def call(*args: Any, **kwargs: Any) -> Column:
        if not kwargs and (len(args) == 1 or len(args) == 2 and args[1] is None):
            return _call(f"{name}({{0}})", args[0])
        return cast(Column, fn(*args, **kwargs))
    return call


def _char(col: Any) -> Column:
    """Spark's char(n): the character n mod 256 of the whole number n (a fraction is dropped), '' for a negative."""
    whole = f"CAST(trunc(CAST({_arg(col)} AS DOUBLE)) AS BIGINT)" if not isinstance(col, int) else str(col)
    return _sql(f"(LIST_TRANSFORM([{whole}], lambda kf_ch: CASE WHEN kf_ch < 0 THEN '' "
                f"ELSE chr(CAST(kf_ch % 256 AS INTEGER)) END))[1]")

def _int_result(fn: Any) -> Any:
    """F.<fn> as an int, as Spark gives it (DuckDB's is a bigint)."""
    @functools.wraps(fn)
    def call(*args: Any, **kwargs: Any) -> Column:
        return _sql(f"CAST({_col_sql(fn(*args, **kwargs))} AS INTEGER)")
    return call


def install() -> None:
    """Add the calls above to DuckDB's Spark API (once per process)."""
    if getattr(DataFrame, "_fd_compat", False):
        return
    from duckdb.experimental.spark.sql import column as column_module
    for module in (column_module, F):
        vars(module)["ConstantExpression"] = _constant  # lit(x) and col == x build their constants with it
    from duckdb.experimental.spark.sql import type_utils, types as T
    spark_aggregates.wide_ints_as_long(type_utils._sqltype_to_spark_class, T.LongType)
    from . import spark_functions_more
    for name, fn in spark_functions_more.functions().items():  # PySpark's functions DuckDB's API lacks (WR-1051)
        if not hasattr(F, name) and name not in FUNCTIONS:
            setattr(F, name, fn)
    for name, fn in spark_functions_more.higher_order(F.array_sort).items():  # over a Python lambda (WR-1053)
        setattr(F, name, fn)
    for name, fn in FUNCTIONS.items():
        if name in ("count", "substring", "concat", "initcap", "first", "last", "slice", "add_months",
                    "months_between", "element_at", "to_date", "to_timestamp", "ln", "log2", "pow", "factorial",
                    "ceil", "ceiling", "floor",
                    "split", "rand", "isnan", "printf", "collect_list", "collect_set", "approx_count_distinct",
                    "array_contains", "array_position", "flatten", "reverse", "sequence", "cardinality", "median",
                    "skewness", "corr", "array_agg",
                    ) or not hasattr(F, name):
            setattr(F, name, fn)
    vars(F).update(expr=expr)  # Spark SQL, translated (DuckDB's own expr takes DuckDB SQL)
    Column.alias = _alias_marked(Column.alias)  # type: ignore[method-assign]
    Column.over = _over  # type: ignore[attr-defined]
    Column.getItem = _get_item  # type: ignore[attr-defined]
    Column.between = _between  # type: ignore[attr-defined]
    Column.substr = _substr  # type: ignore[attr-defined]
    Column.bitwiseAND = _bitwise("&")  # type: ignore[attr-defined]
    Column.bitwiseOR = _bitwise("|")  # type: ignore[attr-defined]
    Column.bitwiseXOR = _bitwise("^")  # type: ignore[attr-defined]
    Column.eqNullSafe = _eq_null_safe  # type: ignore[attr-defined]
    # Spark's other names for alias and cast, calling whatever alias and cast are by then
    Column.name = lambda self, *names, **kw: self.alias(*names, **kw)  # type: ignore[attr-defined]
    Column.astype = lambda self, dataType: self.cast(dataType)  # type: ignore[attr-defined]
    Column.getField = _get_field  # type: ignore[attr-defined]
    from .spark_struct_fields import drop_fields, with_field
    Column.withField = with_field  # type: ignore[attr-defined]
    Column.dropFields = drop_fields  # type: ignore[attr-defined]
    Column.__getitem__ = _getitem(Column.__getitem__)  # type: ignore[method-assign]
    for name in ("__add__", "__sub__", "__radd__"):
        setattr(Column, name, _date_interval(name))
    Column.__truediv__ = Column.__div__ = _spark_divide(False)
    Column.__rtruediv__ = Column.__rdiv__ = _spark_divide(True)
    # Each wraps the other: a whole-number target goes to _int_cast, a date or timestamp to _time_cast.
    Column.cast = _time_cast(Column.cast)  # type: ignore[method-assign]
    Column.cast = _int_cast(Column.cast)  # type: ignore[method-assign]
    Column.cast = _text_cast(Column.cast)  # type: ignore[method-assign]
    for name in _ORDERS:
        setattr(Column, name, _ordered(name, getattr(Column, name)))
        # F.desc(x) sorts the raw expression, so the order set above was lost (WR-1055)
        setattr(F, name, _ordered_function(name, getattr(F, name)))
    for name, at in _TEXT_ARGS.items():
        if hasattr(F, name):
            setattr(F, name, _text_argument(name, at, getattr(F, name)))
    _install_duckdb1_calls()
    _install_java_regex()
    F.lit = _double_lit(F.lit)
    _install_spark_names()  # after every other Column patch, so it names what they give
    DataFrame.agg = _agg  # type: ignore[attr-defined]
    DataFrame.show = _show  # type: ignore[method-assign,assignment]
    DataFrame.cube = _grouping_sets("cube")  # type: ignore[attr-defined]
    DataFrame.rollup = _grouping_sets("rollup")  # type: ignore[attr-defined]
    vars(F).update(grouping=_grouping, grouping_id=_grouping_id)
    DataFrame.dtypes = property(_dtypes)  # type: ignore[assignment,method-assign]
    DataFrame.printSchema = _print_schema  # type: ignore[method-assign]
    from duckdb.experimental.spark.sql import types as T
    for kind in (T.IntegerType, T.TimestampType, T.TimestampNTZType, T.ArrayType, T.MapType, T.StructType):
        kind.simpleString = spark_type_name  # type: ignore[method-assign,assignment]  # int and timestamp, as DuckDB 2.0 and Spark say
    DataFrame.collect = _collect_structs_as_rows(DataFrame.collect)  # type: ignore[method-assign]
    DataFrame.select = _global_select(_decimal_select(DataFrame.select))  # type: ignore[method-assign]
    DataFrame.withColumn = _decimal_with_column(DataFrame.withColumn)  # type: ignore[method-assign]
    DataFrame.withColumns = _decimal_with_columns(DataFrame.withColumns)  # type: ignore[method-assign]
    DataFrame.selectExpr = _select_expr  # type: ignore[attr-defined]
    DataFrame.fillna = _fillna  # type: ignore[attr-defined]
    DataFrame.dropna = _dropna  # type: ignore[attr-defined]
    DataFrame.replace = _replace  # type: ignore[attr-defined]
    DataFrame.na = property(DataFrameNaFunctions)  # type: ignore[attr-defined]
    DataFrame.describe = _describe  # type: ignore[attr-defined]
    DataFrame.count = _df_count  # type: ignore[method-assign]
    DataFrame.summary = _summary  # type: ignore[attr-defined]
    DataFrame.drop = _drop_cols(DataFrame.drop)  # type: ignore[method-assign]
    DataFrame.withColumnRenamed = _with_column_renamed(DataFrame.withColumnRenamed)  # type: ignore[method-assign]
    DataFrame.dropDuplicates = DataFrame.drop_duplicates = _drop_duplicates(DataFrame.dropDuplicates)  # type: ignore[method-assign]
    DataFrame.sample = _sample  # type: ignore[attr-defined]
    DataFrame.subtract = _subtract  # type: ignore[attr-defined]
    DataFrame.filter = DataFrame.where = _row_filter(DataFrame.filter)  # type: ignore[method-assign]
    DataFrame.unpivot = DataFrame.melt = _unpivot  # type: ignore[attr-defined]
    DataFrame.join = _same_self(DataFrame.join)  # type: ignore[method-assign]
    DataFrame.crossJoin = _same_self(DataFrame.crossJoin)  # type: ignore[method-assign]
    DataFrame.select = _star_select(DataFrame.select)  # type: ignore[method-assign]  # under _naming, below
    for name in ("repartition", "repartitionByRange", "coalesce", "persist", "unpersist", "checkpoint",
                 "localCheckpoint", "hint"):
        if not hasattr(DataFrame, name):
            setattr(DataFrame, name, _same)
    GroupedData.pivot = _pivot  # type: ignore[attr-defined]
    GroupedData.agg = _grouped_agg(GroupedData.agg)  # type: ignore[method-assign]
    # count and the like: DuckDB 2's run through GroupedData._agg, DuckDB 1.5's through group._api_internal
    if hasattr(GroupedData, "_agg"):
        GroupedData._agg = _keys_given_back(GroupedData._agg)
    else:
        from duckdb.experimental.spark.sql import group as group_module
        group_module._api_internal = _keys_given_back(group_module._api_internal)
    DataFrame.distinct = _distinct(DataFrame.distinct)  # type: ignore[method-assign]
    DataFrame.select = _naming(DataFrame.select)  # type: ignore[method-assign]
    DataFrame.agg = _naming(DataFrame.agg)  # type: ignore[attr-defined]
    GroupedData.agg = _naming(GroupedData.agg)  # type: ignore[method-assign]
    for name in ("max", "min", "sum", "avg", "mean"):
        setattr(GroupedData, name, _numeric_aggregate(name))
    # spark.conf is spark_api.LocalRuntimeConfig, set on each session (spark_local).
    for owner, names in ((DataFrame, ("groupBy", "groupby", "orderBy", "sort", "agg")), (GroupedData, ("agg",))):
        for name in names:
            if hasattr(owner, name):
                setattr(owner, name, _refusing_struct_edits(getattr(owner, name)))
    for name, fn in spark_functions_more.replacing().items():  # DuckDB 1.5's own answered wrong (WR-1310)
        setattr(F, name, fn)
    # written as Spark writes it, by its argument's type (WR-1316)
    F.to_json = _typed_to_json(F.to_json)  # type: ignore[attr-defined]
    DataFrame._fd_compat = True  # type: ignore[attr-defined]
