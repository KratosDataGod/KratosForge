"""pyspark.sql.functions that DuckDB's Spark API doesn't have, written as the Spark SQL call each one is (WR-1051, WR-1052;
higher-order functions over a Python lambda, WR-1053).

PySpark 3.5 and 4.0 build each of these as one call of a Spark SQL function of the same (or a listed) name over its
arguments. Here the call goes through the same Spark SQL translation a ``spark.sql`` cell gets (spark_compat._call),
so the DataFrame function answers as the SQL function does on this PC, and where the SQL function is refused on this
PC (xpath, reflect) the DataFrame function stops with the same reason instead of AttributeError.

Arguments follow PySpark's signatures: a column slot takes a Column or a column name; a slot PySpark also takes a
number in (pmod's divisor, overlay's pos) takes a Python number as a literal; a literal slot (map_contains_key's value,
decode's charset) takes a Python value. An optional argument left as None is left out of the call, as PySpark does.
Each column is named as Spark 3.5.3 and 4.0.1 name it (spark_compat._function_named; _NAMES below where Spark's
name isn't the function's).
"""
from __future__ import annotations

import inspect
import re
import secrets
from collections.abc import Callable
from typing import Any

from duckdb.experimental.spark.sql.column import Column

# Kinds of argument: "c" a Column or a column name; "n" that, or a Python number (a literal); "l" a Python value
# (a literal) or a Column; "*c" any number of Columns or names.
_Param = tuple[str, str, bool | str]  # name, kind, optional (None leaves it out; _NULLABLE: no default)
_NULLABLE = "nullable"  # a parameter PySpark takes first and allows None in (convert_timezone's sourceTz)

_C, _N, _L, _MANY = "c", "n", "l", "*c"
_IGNORE = "ignore"  # nth_value's ignoreNulls: False, the default, only (WR-1054)
_ZERO = "zero"  # make_dt_interval's parts: a column, a number, or None for 0, as PySpark gives lit(0)
_IGNORE_NULLS = ("{fn}(..., ignoreNulls=True) doesn't run on this PC yet, so nothing ran. Write it as "
                 "F.expr(\"{fn}(col, n) IGNORE NULLS\").over(window).")
# PySpark's own values for arguments left out before one that is given, as it fills them: F.mask("s",
# digitChar=F.lit("D")) is mask(s, 'X', 'x', 'D', NULL), not mask(s, 'D')
_FILLED: dict[str, dict[str, str | None]] = {
    "mask": {"upperChar": "X", "lowerChar": "x", "digitChar": "n", "otherChar": None}}
_SCHEMA, _OPTIONS = "schema", "options"  # a DataType, DDL text or a Column (WR-1052); a dict of reader options


def _p(name: str, kind: str = _C, optional: bool | str = False) -> _Param:
    return (name, kind, optional)


# Spark SQL function name, then PySpark's parameters. Checked against PySpark 4.0.1's signatures.
SPECS: dict[str, tuple[str, list[_Param]]] = {
    # maps and structs
    "create_map": ("map", [_p("cols", _MANY)]),
    "named_struct": ("named_struct", [_p("cols", _MANY)]),
    "map_keys": ("map_keys", [_p("col")]),
    "map_values": ("map_values", [_p("col")]),
    "map_entries": ("map_entries", [_p("col")]),
    "map_from_arrays": ("map_from_arrays", [_p("col1"), _p("col2")]),
    "map_from_entries": ("map_from_entries", [_p("col")]),
    "map_contains_key": ("map_contains_key", [_p("col"), _p("value", _L)]),
    "str_to_map": ("str_to_map", [_p("text"), _p("pairDelim", _C, True), _p("keyValueDelim", _C, True)]),
    "array_except": ("array_except", [_p("col1"), _p("col2")]),
    "typeof": ("typeof", [_p("col")]),
    # dates and times
    "make_date": ("make_date", [_p("year"), _p("month"), _p("day")]),
    "make_timestamp_ntz": ("make_timestamp_ntz", [_p("years"), _p("months"), _p("days"), _p("hours"), _p("mins"),
                                                   _p("secs")]),
    "date_from_unix_date": ("date_from_unix_date", [_p("days")]),
    "dateadd": ("dateadd", [_p("start"), _p("days", _N)]),
    "to_unix_timestamp": ("to_unix_timestamp", [_p("timestamp"), _p("format", _C, True)]),
    "current_timezone": ("current_timezone", []),
    # try_ arithmetic and conversions
    "try_add": ("try_add", [_p("left"), _p("right")]),
    "try_subtract": ("try_subtract", [_p("left"), _p("right")]),
    "try_multiply": ("try_multiply", [_p("left"), _p("right")]),
    "try_divide": ("try_divide", [_p("left"), _p("right")]),
    "try_sum": ("try_sum", [_p("col")]),
    "try_avg": ("try_avg", [_p("col")]),
    "try_element_at": ("try_element_at", [_p("col"), _p("extraction")]),
    "try_to_number": ("try_to_number", [_p("col"), _p("format")]),
    "to_number": ("to_number", [_p("col"), _p("format")]),
    "to_char": ("to_char", [_p("col"), _p("format")]),
    "to_varchar": ("to_varchar", [_p("col"), _p("format")]),
    # JSON and CSV text (WR-1052)
    "from_json": ("from_json", [_p("col"), _p("schema", _SCHEMA), _p("options", _OPTIONS, True)]),
    "schema_of_json": ("schema_of_json", [_p("json", _L), _p("options", _OPTIONS, True)]),
    "from_csv": ("from_csv", [_p("col"), _p("schema", _SCHEMA), _p("options", _OPTIONS, True)]),
    "schema_of_csv": ("schema_of_csv", [_p("csv", _L), _p("options", _OPTIONS, True)]),
    # text
    "position": ("position", [_p("substr"), _p("str"), _p("start", _C, True)]),
    "replace": ("replace", [_p("src"), _p("search"), _p("replace", _C, True)]),
    "overlay": ("overlay", [_p("src"), _p("replace"), _p("pos", _N), _p("len", _N, True)]),
    "regexp_instr": ("regexp_instr", [_p("str"), _p("regexp"), _p("idx", _L, True)]),
    "elt": ("elt", [_p("inputs", _MANY)]),
    "url_encode": ("url_encode", [_p("str")]),
    "url_decode": ("url_decode", [_p("str")]),
    "sha": ("sha", [_p("col")]),
    "decode": ("decode", [_p("col"), _p("charset", _L)]),
    "soundex": ("soundex", [_p("col")]),
    "rlike": ("rlike", [_p("str"), _p("regexp")]),
    "parse_url": ("parse_url", [_p("url"), _p("partToExtract"), _p("key", _C, True)]),
    "json_array_length": ("json_array_length", [_p("col")]),
    "json_object_keys": ("json_object_keys", [_p("col")]),
    # numbers and bits
    "pmod": ("pmod", [_p("dividend", _N), _p("divisor", _N)]),
    "hypot": ("hypot", [_p("col1", _N), _p("col2", _N)]),
    "acosh": ("acosh", [_p("col")]), "asinh": ("asinh", [_p("col")]), "atanh": ("atanh", [_p("col")]),
    "cosh": ("cosh", [_p("col")]), "sinh": ("sinh", [_p("col")]), "tanh": ("tanh", [_p("col")]),
    "sec": ("sec", [_p("col")]), "csc": ("csc", [_p("col")]),
    "expm1": ("expm1", [_p("col")]), "rint": ("rint", [_p("col")]),
    "toDegrees": ("degrees", [_p("col")]), "toRadians": ("radians", [_p("col")]),
    "negate": ("negative", [_p("col")]),
    "bitwise_not": ("~", [_p("col")]), "bitwiseNOT": ("~", [_p("col")]),
    "bit_count": ("bit_count", [_p("col")]),
    "bit_get": ("bit_get", [_p("col"), _p("pos")]), "getbit": ("getbit", [_p("col"), _p("pos")]),
    "bit_length": ("bit_length", [_p("col")]),
    "width_bucket": ("width_bucket", [_p("v"), _p("min"), _p("max"), _p("numBucket", _N)]),
    "approx_percentile": ("approx_percentile", [_p("col"), _p("percentage", _L), _p("accuracy", _L, True)]),
    # aggregates
    "regr_count": ("regr_count", [_p("y"), _p("x")]), "regr_r2": ("regr_r2", [_p("y"), _p("x")]),
    "regr_avgx": ("regr_avgx", [_p("y"), _p("x")]), "regr_avgy": ("regr_avgy", [_p("y"), _p("x")]),
    "regr_sxx": ("regr_sxx", [_p("y"), _p("x")]), "regr_syy": ("regr_syy", [_p("y"), _p("x")]),
    "regr_sxy": ("regr_sxy", [_p("y"), _p("x")]),
    "regr_slope": ("regr_slope", [_p("y"), _p("x")]), "regr_intercept": ("regr_intercept", [_p("y"), _p("x")]),
    # WR-1054 candidates
    "timestamp_seconds": ("timestamp_seconds", [_p("col")]),
    "timestamp_millis": ("timestamp_millis", [_p("col")]),
    "timestamp_micros": ("timestamp_micros", [_p("col")]),
    "make_timestamp": ("make_timestamp", [_p("years"), _p("months"), _p("days"), _p("hours"), _p("mins"), _p("secs"), _p("timezone", _C, True)]),
    "make_timestamp_ltz": ("make_timestamp_ltz", [_p("years"), _p("months"), _p("days"), _p("hours"), _p("mins"), _p("secs"), _p("timezone", _C, True)]),
    "make_dt_interval": ("make_dt_interval", [_p("days", _ZERO, True), _p("hours", _ZERO, True), _p("mins", _ZERO, True),
                                              _p("secs", _ZERO, True)]),
    "nth_value": ("nth_value", [_p("col"), _p("offset", _L), _p("ignoreNulls", _IGNORE, True)]),
    "first_value": ("first_value", [_p("col"), _p("ignoreNulls", _L, True)]),
    "last_value": ("last_value", [_p("col"), _p("ignoreNulls", _L, True)]),
    "mask": ("mask", [_p("col"), _p("upperChar", _C, True), _p("lowerChar", _C, True), _p("digitChar", _C, True), _p("otherChar", _C, True)]),
    "make_ym_interval": ("make_ym_interval", [_p("years", _ZERO, True), _p("months", _ZERO, True)]),
    "sentences": ("sentences", [_p("string"), _p("language", _C, True), _p("country", _C, True)]),
    "convert_timezone": ("convert_timezone", [_p("sourceTz", _C, _NULLABLE), _p("targetTz"), _p("sourceTs")]),
    "to_binary": ("to_binary", [_p("col"), _p("format", _C, True)]),
    "try_to_binary": ("try_to_binary", [_p("col"), _p("format", _C, True)]),
    "try_mod": ("try_mod", [_p("left"), _p("right")]),
    "dayname": ("dayname", [_p("col")]),
    "monthname": ("monthname", [_p("col")]),
    "nullifzero": ("nullifzero", [_p("col")]),
    "current_database": ("current_database", []), "current_schema": ("current_schema", []),
    "current_catalog": ("current_catalog", []), "current_user": ("current_user", []),
    "user": ("user", []), "session_user": ("session_user", []), "localtimestamp": ("localtimestamp", []),
    "try_url_decode": ("try_url_decode", [_p("str")]),
    "try_parse_url": ("try_parse_url", [_p("url"), _p("partToExtract"), _p("key", _C, True)]),
    "timestamp_add": ("timestampadd", [_p("unit", _L), _p("quantity"), _p("ts")]),
    "timestamp_diff": ("timestampdiff", [_p("unit", _L), _p("start"), _p("end")]),
    "string_agg": ("string_agg", [_p("col"), _p("delimiter", _C, True)]),
    "listagg": ("listagg", [_p("col"), _p("delimiter", _C, True)]),
    # refused on this PC as in SQL (the SQL refusal says why)
    "xpath": ("xpath", [_p("xml"), _p("path")]), "xpath_string": ("xpath_string", [_p("xml"), _p("path")]),
    "xpath_boolean": ("xpath_boolean", [_p("xml"), _p("path")]),
    "xpath_double": ("xpath_double", [_p("xml"), _p("path")]),
    "xpath_number": ("xpath_number", [_p("xml"), _p("path")]),
    "xpath_float": ("xpath_float", [_p("xml"), _p("path")]),
    "xpath_int": ("xpath_int", [_p("xml"), _p("path")]), "xpath_long": ("xpath_long", [_p("xml"), _p("path")]),
    "xpath_short": ("xpath_short", [_p("xml"), _p("path")]),
    "reflect": ("reflect", [_p("cols", _MANY)]), "java_method": ("java_method", [_p("cols", _MANY)]),
}

# Functions DuckDB's Spark API has but answers wrong on DuckDB 1.5 (the version this app ships), written the same way
# so they answer as the Spark SQL function does on this PC (WR-1310): negative of a negative number stayed negative,
# date_diff took its dates the wrong way round, concat_ws wrote an array's text, array_distinct/array_min/array_join/
# array_intersect dropped or mishandled NULL elements, array_union sorted and levenshtein counted bytes. DuckDB 2.0's own versions of most are right; these replace both.
REPLACING: dict[str, tuple[str, list[_Param]]] = {
    "negative": ("negative", [_p("col")]),
    "date_diff": ("date_diff", [_p("end"), _p("start")]),
    "datediff": ("datediff", [_p("end"), _p("start")]),
    "concat_ws": ("concat_ws", [_p("sep", _L), _p("cols", _MANY)]),
    "array_distinct": ("array_distinct", [_p("col")]),
    "array_min": ("array_min", [_p("col")]),
    "array_max": ("array_max", [_p("col")]),
    "array_join": ("array_join", [_p("col"), _p("delimiter", _L), _p("null_replacement", _L, True)]),
    "array_intersect": ("array_intersect", [_p("col1"), _p("col2")]),
    "array_union": ("array_union", [_p("col1"), _p("col2")]),
    "levenshtein": ("levenshtein", [_p("left"), _p("right"), _p("threshold", _L, True)]),
}

# Spark's column name where it isn't the function's own name over its arguments ({args}, or {0}, {1}...).
# Spark's function name in the column's name where it isn't the one called (to_varchar is named to_char).
NAMES = {"to_varchar": "to_char", "rlike": "RLIKE"}

_NOT_COLUMN = ("{fn}()'s {arg} takes a Column or a column name, and this call gives it {value!r}, so nothing ran. Spark "
               "stops on it too ([NOT_COLUMN_OR_STR]). Wrap a value in F.lit(...).")


def _literal(value: Any) -> str:
    """``value`` as a Spark SQL literal, typed as PySpark's lit gives it (a float is a DOUBLE, not a decimal)."""
    from sqlglot import exp
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"CAST('{value!r}' AS DOUBLE)"
    if isinstance(value, (list, tuple)):  # approx_percentile's list of percentages
        return f"array({', '.join(_literal(v) for v in value)})"
    return str(exp.convert(value).sql("spark"))


# A column's place in the Spark SQL text. The SQL takes the column by a name made in the parse tree for each call
# (_spark_call); the column's name is put in by text, so this token carries a random part too.
_HOLE = "__fdc{}_" + secrets.token_hex(8) + "__"
# A Column that is only a literal, as DuckDB writes F.lit's constant: inlined into the SQL call, so a function
# that needs a literal argument (to_char's format, str_to_map's delimiters) reads it as Spark does.
_CONSTANT = re.compile(r"""'(?:[^']|'')*'|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|NULL|TRUE|FALSE""", re.I)
_DOUBLE_CONSTANT = re.compile(r"""CAST\('([^']*)' AS DOUBLE\)|\(?(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)::DOUBLE\)?|"""
                              r"""CAST\((-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?) AS "?DOUBLE"?\)""", re.I)


def _inline(value: Column) -> str | None:
    """Spark SQL for a literal-only Column (F.lit's), else None."""
    text = str(value.expr).strip()
    if m := _DOUBLE_CONSTANT.fullmatch(text):
        return f"CAST('{m.group(1) or m.group(2) or m.group(3)}' AS DOUBLE)"
    if not _CONSTANT.fullmatch(text):
        return None
    if text.startswith("'"):
        return _literal(text[1:-1].replace("''", "'"))
    return text.upper() if text.isalpha() else text


_NOT_CSV_SCHEMA = ("from_csv()'s schema takes DDL text such as 'a INT, b STRING' or a Column, and this call gives it "
                   "{value!r}, so nothing ran. PySpark stops on it too ([NOT_COLUMN_OR_STR]). Write the schema as "
                   "DDL text.")
_NOT_SCHEMA = ("{fn}()'s schema takes a DataType (such as StructType), DDL text such as 'a INT, b STRING' or a "
               "Column, and this call gives it {value!r}, so nothing ran. Spark stops on it too. Pass a StructType "
               "or DDL text.")
_NOT_OPTIONS = ("{fn}()'s options takes a dict of option names and values, and this call gives it {value!r}, so "
                "nothing ran. Spark stops on it too. Pass a dict, such as {{'sep': ';'}}.")


def _ddl(fn_name: str, data_type: Any) -> str:
    """A DataType as Spark SQL DDL, struct field names quoted (PySpark sends Spark the schema's JSON instead;
    Spark reads both the same)."""
    from duckdb.experimental.spark.sql import types as T
    if isinstance(data_type, T.StructType):
        fields = ", ".join(f"`{f.name.replace('`', '``')}`: {_ddl(fn_name, f.dataType)}" for f in data_type.fields)
        return f"STRUCT<{fields}>"
    if isinstance(data_type, T.ArrayType):
        return f"ARRAY<{_ddl(fn_name, data_type.elementType)}>"
    if isinstance(data_type, T.MapType):
        return f"MAP<{_ddl(fn_name, data_type.keyType)}, {_ddl(fn_name, data_type.valueType)}>"
    if isinstance(data_type, T.DataType):
        return str(data_type.simpleString())
    raise TypeError(_NOT_SCHEMA.format(fn=fn_name, value=data_type))


def _option_text(value: Any) -> str:
    """An option's value as PySpark sends it (pyspark.sql.functions._options_to_str: True as 'true')."""
    return str(value).lower() if isinstance(value, bool) else str(value)


def _options(fn_name: str, options: Any) -> str:
    if not isinstance(options, dict):
        raise TypeError(_NOT_OPTIONS.format(fn=fn_name, value=options))
    pairs = [_literal(str(k)) + ", " + _literal(_option_text(v)) for k, v in options.items()]
    return f"map({', '.join(pairs)})"


_INLINED_DOUBLE = re.compile(r"CAST\('([^']*)' AS DOUBLE\)")


def _as_shown(part: str) -> str:
    """An argument's SQL as Spark shows it in the column's name: an inlined F.lit double by its digits."""
    from . import spark_compat
    if m := _INLINED_DOUBLE.fullmatch(part):
        return spark_compat._java_double(float(m.group(1)))
    return part


# A column that can't be read once (it holds a window, aggregate or subquery) goes in at each place the translation
# reads it, so nesting such calls multiplies their size: past this many characters the call stops by name.
_PASTED_CAP = 100_000
_TOO_NESTED = ("F.{fn}: a window or aggregate argument nested this deeply is read too many times to translate on "
               "this PC, so nothing ran. Add the inner column first with withColumn, then pass its name.")


def _spark_call(text: str, cols: list[Any], shown_text: str | None = None, eager: bool = True,
                kept: frozenset[int] = frozenset(), fn_name: str | None = None) -> Column:
    """``text`` (Spark SQL with a hole, _HOLE, for each of ``cols``) as spark.sql reads it, named as Spark names
    ``shown_text`` (the same call with a double written as its digits).

    Each hole column of the parsed call is renamed, in the parse tree, to a quoted name with a random part made for
    this call, so the translated SQL has that name only where a column goes: never inside a literal, since no
    literal of the call can hold a name made after it. A column the translation reads more than once is read once,
    as (LIST_TRANSFORM([column], LAMBDA kf_once0 : call))[1], as the Spark SQL translation binds an argument
    (spark_builtins_sql._with_args), so nesting these functions grows the SQL linearly. Not when the call holds an
    aggregate, window or subquery (which can't go in a lambda; the column then goes in at each place, and a call
    whose SQL passes _PASTED_CAP that way stops by name), nor for a column that may stop the query when ``eager`` is
    False (elt and the try_ functions, which may skip an argument or catch its error), nor for one in ``kept`` (a
    lambda's body, which reads the lambda's variables, WR-1053)."""
    from sqlglot import exp

    from . import spark_builtins_sql, spark_compat
    from . import sql as spark_sql
    read = spark_compat._parse(text)
    select = spark_sql.spark_legacy_times(spark_sql.spark_fixes(spark_sql.spark_legacy_casts(exp.select(read.copy()))))
    item = select.expressions[0]
    call = item.this if isinstance(item, exp.Alias) else item
    holes = {_HOLE.format(i): i for i in range(len(cols))}
    nonce = secrets.token_hex(8)
    for column in list(call.find_all(exp.Column)):
        if not column.table and column.name in holes:
            column.replace(exp.column(exp.to_identifier(f"fj_{nonce}_{holes[column.name]}", quoted=True)))
    duck = spark_sql.duckdb_sql(call)
    # Guards below are defensive: no probe so far gives a wrong answer without them, only larger or failing SQL.
    in_lambda = call.find(*spark_builtins_sql._NOT_IN_LAMBDA) is None
    for i, col in enumerate(cols):
        place = f'"fj_{nonce}_{i}"'
        column = f"({spark_compat._col_sql(col)})"
        if duck.count(place) > 1 and in_lambda and i not in kept and _bindable(column, eager):
            duck = duck.replace(place, f"kf_once{i}")
            duck = f"(LIST_TRANSFORM([{column}], LAMBDA kf_once{i} : {duck}))[1]"
        else:
            repeats = duck.count(place) > 1
            duck = duck.replace(place, column)
            if repeats and len(duck) > _PASTED_CAP:
                raise NotImplementedError(_TOO_NESTED.format(fn=fn_name or text.split("(", 1)[0]))
    shown = spark_compat._parse(shown_text) if shown_text is not None else read.copy()
    for literal in list(shown.find_all(exp.Literal)):
        if literal.is_string and literal is not shown:
            literal.replace(exp.Var(this=literal.this))  # Spark's name drops a string literal's quotes
    name = spark_compat.spark_sql_names.column_name(shown) or spark_sql.spark_name(shown)
    for hole, i in holes.items():
        name = name.replace(hole, spark_compat._spark_text(cols[i]))  # a name only: never read as SQL
    return spark_compat._named(spark_compat._sql(duck), name)


def _bindable(column: str, eager: bool) -> bool:
    """Whether a column's SQL can be read once outside the call: it holds no aggregate, window or subquery (which
    can't go in a lambda), and, for a call that may skip or catch its arguments (not ``eager``), builds no error.
    A column too deeply nested for sqlglot to read is one these functions made, read once already."""
    import sqlglot
    from sqlglot import exp

    from . import spark_builtins_sql, spark_compat
    try:
        tree = sqlglot.parse_one(spark_compat._readable(column), read="duckdb")
    except RecursionError:
        return eager
    except sqlglot.errors.ParseError:
        return False
    return (isinstance(tree, exp.Expression) and tree.find(*spark_builtins_sql._NOT_IN_LAMBDA) is None
            and (eager or not spark_builtins_sql._raises(tree)))


def _text(sql_name: str, parts: list[str]) -> str:
    return f"~{parts[0]}" if sql_name == "~" else f"{sql_name}({', '.join(parts)})"


def _shown(value: Any) -> str:
    """``value`` as Spark shows a literal in a column's name: a double by its digits (a list as array(...))."""
    if isinstance(value, (list, tuple)):
        return f"array({', '.join(_shown(v) for v in value)})"
    return repr(value) if isinstance(value, float) else _literal(value)


def _make(fn_name: str, sql_name: str, params: list[_Param]) -> Callable[..., Column]:
    def call(*args: Any, **kwargs: Any) -> Column:
        bound = signature.bind(*args, **kwargs)
        parts: list[str] = []
        shown: list[str] = []  # the same, with a double as its digits, for the column's name
        cols: list[Any] = []

        def hole(value: Any) -> str:
            if isinstance(value, Column) and (inlined := _inline(value)) is not None:
                return inlined
            cols.append(value)
            return _HOLE.format(len(cols) - 1)

        for name, kind, optional in params:
            value = bound.arguments.get(name)
            if kind == _MANY:
                values = list(value or ())
                if len(values) == 1 and isinstance(values[0], (list, tuple)):  # create_map([a, b])
                    values = list(values[0])
                for item in values:
                    if not isinstance(item, (Column, str)):
                        raise TypeError(_NOT_COLUMN.format(fn=fn_name, arg=name, value=item))
                    parts.append(hole(item))
                    shown.append(_as_shown(parts[-1]))
                continue
            if kind == _ZERO and value is None:
                value = 0  # PySpark gives lit(0) for an argument left out
            if value is None and name in _FILLED.get(fn_name, {}):
                parts.append(_literal(_FILLED[fn_name][name]))
                shown.append(_shown(_FILLED[fn_name][name]))
                continue
            if value is None and optional:
                continue
            if kind == _IGNORE:
                if not isinstance(value, bool):
                    raise TypeError(f"{fn_name}()'s {name} takes True or False, not {value!r}.")
                if value:
                    raise NotImplementedError(_IGNORE_NULLS.format(fn=fn_name))
                continue
            if kind == _OPTIONS:
                parts.append(_options(fn_name, value))
                shown.append(parts[-1])
                continue
            if kind == _SCHEMA and fn_name == "from_csv" and not isinstance(value, (Column, str)):
                raise TypeError(_NOT_CSV_SCHEMA.format(value=value))  # PySpark's from_csv takes no DataType
            if kind == _SCHEMA and not isinstance(value, Column):
                parts.append(_literal(value if isinstance(value, str) else _ddl(fn_name, value)))
                shown.append(parts[-1])
                continue
            if isinstance(value, Column) or (kind in (_C, _N, _ZERO) and isinstance(value, str)):
                parts.append(hole(value))
                shown.append(_as_shown(parts[-1]))
            elif kind == _C:
                raise TypeError(_NOT_COLUMN.format(fn=fn_name, arg=name, value=value))
            else:
                parts.append(_literal(value))
                shown.append(_shown(value))
        out = _spark_call(_text(sql_name, parts), cols, _text(sql_name, shown),
                          eager=not (sql_name == "elt" or sql_name.startswith("try_")), fn_name=fn_name)
        if fn_name in NAMES and (named := str(vars(out).get("_fd_name", ""))).startswith(f"{sql_name}("):
            out._fd_name = NAMES[fn_name] + named[len(sql_name):]  # type: ignore[attr-defined]
        return out

    signature = inspect.Signature([
        inspect.Parameter(name, inspect.Parameter.VAR_POSITIONAL) if kind == _MANY else
        inspect.Parameter(name, inspect.Parameter.POSITIONAL_OR_KEYWORD,
                          default=None if optional is True else inspect.Parameter.empty)
        for name, kind, optional in params])
    call.__name__ = fn_name
    call.__qualname__ = fn_name
    call.__signature__ = signature  # type: ignore[attr-defined]
    call._fd_named = True  # type: ignore[attr-defined]  # named here, as spark.sql names the call
    call.__doc__ = f"Spark's {fn_name}(), run as the Spark SQL function {sql_name}() runs on this PC (WR-1051)."
    return call


def functions() -> dict[str, Callable[..., Column]]:
    """Each function in SPECS, by its PySpark name."""
    return {name: _make(name, sql_name, params) for name, (sql_name, params) in SPECS.items()}


def replacing() -> dict[str, Callable[..., Column]]:
    """Each function in REPLACING, by its PySpark name."""
    return {name: _make(name, sql_name, params) for name, (sql_name, params) in REPLACING.items()}


def higher_order(array_sort: Callable[..., Column]) -> dict[str, Callable[..., Column]]:
    """Each function in HIGHER_ORDER, by its PySpark name. These replace DuckDB's own F.transform, which raises
    NotImplementedError, and its array_sort, which stops on a comparator (``array_sort``: the one without)."""
    from . import spark_compat
    out = {name: _make_higher_order(name) for name in HIGHER_ORDER}
    compared = out["array_sort"]
    plain = array_sort if getattr(array_sort, "_fd_named", False) else spark_compat._function_named("array_sort", array_sort)

    def sort(col: Any, comparator: Any = None) -> Column:
        return plain(col) if comparator is None else compared(col, comparator)

    sort.__name__ = sort.__qualname__ = "array_sort"
    sort.__doc__ = array_sort.__doc__
    sort._fd_named = True  # type: ignore[attr-defined]  # each form named as Spark names it
    out["array_sort"] = sort
    return out


# Higher-order functions over a Python lambda (WR-1053): PySpark's F.transform(col, lambda x: ...) and the rest.
# The lambda is called with a Column for each of its variables (a DuckDB lambda variable named fdl<n>_<salt>, shown in
# the column's name as Spark shows a lambda variable, namedlambdavariable()); what it gives is the body. The call
# goes through the Spark SQL translation as spark.sql's transform(col, x -> ...) does, with the body as a column.
# Name: the Spark SQL function, then (number of the lambda's arguments allowed, in order).
HIGHER_ORDER: dict[str, tuple[str, list[tuple[int, ...]]]] = {
    "transform": ("transform", [(1, 2)]),
    "filter": ("filter", [(1, 2)]),
    "exists": ("exists", [(1,)]),
    "forall": ("forall", [(1,)]),
    "aggregate": ("aggregate", [(2,), (1,)]),
    "reduce": ("reduce", [(2,), (1,)]),
    "zip_with": ("zip_with", [(2,)]),
    "transform_keys": ("transform_keys", [(2,)]),
    "transform_values": ("transform_values", [(2,)]),
    "map_filter": ("map_filter", [(2,)]),
    "map_zip_with": ("map_zip_with", [(3,)]),
    "array_sort": ("array_sort", [(2,)]),  # with a comparator; without one, the F.array_sort there was (higher_order)
}
# PySpark's parameters: the columns (and aggregate's initialValue) before the lambdas, then the lambdas.
_HOF_PARAMS = {
    "transform": (["col"], ["f"]), "filter": (["col"], ["f"]), "exists": (["col"], ["f"]),
    "forall": (["col"], ["f"]), "aggregate": (["col", "initialValue"], ["merge", "finish"]),
    "reduce": (["col", "initialValue"], ["merge", "finish"]), "zip_with": (["left", "right"], ["f"]),
    "transform_keys": (["col"], ["f"]), "transform_values": (["col"], ["f"]), "map_filter": (["col"], ["f"]),
    "map_zip_with": (["col1", "col2"], ["f"]),
    "array_sort": (["col"], ["comparator"]),
}
_LAMBDA_ARGS = ("{fn}()'s {arg} takes a function of {allowed} argument(s), and this one takes {given}, so nothing "
                "ran. Spark stops on it too.")
_NOT_A_FUNCTION = ("{fn}()'s {arg} takes a Python function, such as lambda x: x + 1, and this call gives it "
                   "{value!r}, so nothing ran.")
_NOT_A_COLUMN_BODY = ("{fn}()'s {arg} must give a Column, built from its arguments with Column methods and F "
                      "functions, and it gave {value!r}, so nothing ran. Spark stops on it too.")
_lambda_names = iter(range(1 << 62))
_LAMBDA_SALT = secrets.token_hex(4)  # so a lambda variable never shadows a user's column named like fdl0


_LAMBDA_VARARGS = ("{fn}()'s {arg} can't take *args or **kwargs, so nothing ran. PySpark stops on it too. Name each "
                   "argument, such as lambda x, i: ...")


def _lambda_arity(fn_name: str, arg: str, f: Any, allowed: tuple[int, ...]) -> int:
    if not callable(f):
        raise TypeError(_NOT_A_FUNCTION.format(fn=fn_name, arg=arg, value=f))
    params = list(inspect.signature(f).parameters.values())  # every one, defaults too, as PySpark counts them
    if any(p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in params):
        raise ValueError(_LAMBDA_VARARGS.format(fn=fn_name, arg=arg))
    if len(params) not in allowed:
        raise ValueError(_LAMBDA_ARGS.format(fn=fn_name, arg=arg, allowed=" or ".join(map(str, allowed)),
                                             given=len(params)))
    return len(params)


def _lambda(fn_name: str, arg: str, f: Any, allowed: tuple[int, ...], cols: list[Any]) -> tuple[str, str]:
    """``f`` as a Spark SQL lambda over a hole for its body; and as Spark names it."""
    from . import spark_compat
    names = [f"fdl{next(_lambda_names)}_{_LAMBDA_SALT}" for _ in range(_lambda_arity(fn_name, arg, f, allowed))]
    variables = []
    for i, name in enumerate(names):
        # transform's and filter's second variable is the element's 0-based position, an INT in Spark (DuckDB's
        # lambda counts from 1, as a BIGINT)
        indexed = i == 1 and fn_name in ("transform", "filter")
        variable = spark_compat._sql(f"CAST({name} - 1 AS INTEGER)" if indexed else name)
        variable._fd_name = "namedlambdavariable()"  # type: ignore[attr-defined]  # as Spark names one
        variables.append(variable)
    body = f(*variables)
    if not isinstance(body, Column):
        raise TypeError(_NOT_A_COLUMN_BODY.format(fn=fn_name, arg=arg, value=body))
    cols.append(body)
    hole = _HOLE.format(len(cols) - 1)
    params = names[0] if len(names) == 1 else f"({', '.join(names)})"
    shown = ", ".join(["{body}"] + ["namedlambdavariable()"] * len(names))
    return f"{params} -> {hole}", f"lambdafunction({shown})"


def _make_higher_order(fn_name: str) -> Callable[..., Column]:
    sql_name, lambdas = HIGHER_ORDER[fn_name]
    col_params, lambda_params = _HOF_PARAMS[fn_name]

    def call(*args: Any, **kwargs: Any) -> Column:
        from . import spark_compat
        bound = signature.bind(*args, **kwargs)
        cols: list[Any] = []
        parts: list[str] = []
        for name in col_params:
            value = bound.arguments[name]
            if not isinstance(value, (Column, str)):
                raise TypeError(_NOT_COLUMN.format(fn=fn_name, arg=name, value=value))
            cols.append(value)
            parts.append(_HOLE.format(len(cols) - 1))
        shown_lambdas = []
        bodies: list[int] = []  # the columns that are a lambda's body
        for name, allowed in zip(lambda_params, lambdas, strict=True):
            f = bound.arguments.get(name)
            if f is None:
                continue  # aggregate's finish
            text, shown = _lambda(fn_name, name, f, allowed, cols)
            bodies.append(len(cols) - 1)
            parts.append(text)
            shown_lambdas.append((cols[-1], shown))
        out = _spark_call(f"{sql_name}({', '.join(parts)})", cols, kept=frozenset(bodies))
        # Spark's name: the arguments as Spark writes them, each lambda as lambdafunction(body, variables...)
        named = [spark_compat._spark_text(bound.arguments[n]) for n in col_params]
        named += [shown.replace("{body}", spark_compat._spark_text(body)) for body, shown in shown_lambdas]
        if fn_name in ("aggregate", "reduce") and len(shown_lambdas) == 1:
            named.append("lambdafunction(namedlambdavariable(), namedlambdavariable())")  # Spark's default finish
        out._fd_name = f"{sql_name}({', '.join(named)})"  # type: ignore[attr-defined]
        return out

    signature = inspect.Signature(
        [inspect.Parameter(n, inspect.Parameter.POSITIONAL_OR_KEYWORD) for n in col_params + lambda_params[:1]]
        + [inspect.Parameter(n, inspect.Parameter.POSITIONAL_OR_KEYWORD, default=None) for n in lambda_params[1:]])
    call.__name__ = fn_name
    call.__qualname__ = fn_name
    call.__signature__ = signature  # type: ignore[attr-defined]
    call._fd_named = True  # type: ignore[attr-defined]
    call.__doc__ = f"Spark's {fn_name}() over a Python lambda, run as Spark SQL's {sql_name}() runs on this PC (WR-1053)."
    return call
