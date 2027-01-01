"""Spark's aggregate results on DuckDB (WR-108): what an aggregate in Spark SQL or the DataFrame API
gives in Fabric, where DuckDB's own aggregate answers differently.

- collect_list, collect_set and array_agg give an empty array, not NULL, when no row has a value
  (no rows, or only NULLs), as aggregates and over a window.
- count(a, b, ...) counts the rows where none of them is NULL.
- GROUP BY a, b WITH ROLLUP (or WITH CUBE) is GROUP BY ROLLUP(a, b).
- approx_count_distinct(x, rsd) runs DuckDB's estimate; rsd doesn't change it (docs/sql-compatibility.md).
- percentile, median and percentile_cont give a double (an array of doubles for an array of
  percentages), from the values read as doubles, as Spark does; percentile_approx and percentile_disc keep the column's type, as
  Databricks documents (percentile_disc(0.5) of ints is 6).
- percentile and percentile_approx of an empty array of percentages, array(), give NULL, as Spark 3.5.3 and 4.0.1
  do, as aggregates and over a window; DuckDB's quantile gave an empty array (WR-199).
- grouping() is a tinyint, count_if() and regr_count() a bigint, 0 (not NULL) where no row counts.
- max_by(x, y) and min_by(x, y) give x from the row with the largest (smallest) y even when that x is
  NULL, as aggregates and over a window; DuckDB's arg_max and arg_min skip a row whose x is NULL. Rows
  whose y is NULL are skipped in both. A third argument (DuckDB's count, which gives an array) is refused, as
  Spark stops on it ([WRONG_NUM_ARGS]).

DuckDB's sum of an int or bigint is a 128-bit integer, which Spark doesn't have; spark_local's writes
store it as a bigint, and typeof and the schema name it bigint.
"""
from __future__ import annotations

from typing import Any

from sqlglot import exp

from . import spark_sql_names

# The aggregates whose empty answer is an empty array in Spark.
_ARRAYS = (exp.ArrayAgg, exp.ArrayUniqueAgg)


def _outer(node: exp.Expr) -> exp.Expr:
    """The whole call: an aggregate with its FILTER and OVER."""
    while isinstance(node.parent, (exp.Filter, exp.Window)) and node.parent.this is node:
        node = node.parent
    return node


IMPLICIT = "kf_implicit_cast"  # a cast written here for Spark's result type, not one in the query: sql reads it plainly


def _cast(node: exp.Expr, to: str) -> None:
    outer = _outer(node)
    if isinstance(outer.parent, exp.Cast) and outer.parent.this is outer:
        return  # already cast once
    hold = exp.Null()
    outer.replace(hold)
    written = exp.Cast(this=outer, to=exp.DataType.build(to))
    written.meta[IMPLICIT] = True
    hold.replace(written)


def _no_percentages(node: exp.Expr) -> None:
    """percentile(x, array()) or percentile_approx(x, array()) as Spark answers it: NULL, for every group and over a
    window (WR-199). The call keeps its place and its array type; FILTER (WHERE FALSE) leaves it no rows, and DuckDB's
    quantile of no rows is NULL, where of rows it was an empty array."""
    parent = node.parent
    if isinstance(parent, exp.Filter) and parent.this is node:  # the user's own FILTER: NULL whatever it keeps
        parent.set("expression", exp.Where(this=exp.false()))
        return
    hold = exp.Null()
    node.replace(hold)
    hold.replace(exp.Filter(this=node, expression=exp.Where(this=exp.false())))


def _counted(node: exp.Expr) -> None:
    """count_if or regr_count as Spark counts: 0 where no row counts (no rows, or none where the condition is true,
    or only NULL pairs), as an aggregate and over a window. DuckDB gives NULL there (WR-923). COALESCE of the BIGINT
    _cast then writes and the literal 0 is a BIGINT too."""
    outer = _outer(node)
    parent = outer.parent
    if isinstance(parent, exp.Coalesce) and parent.this is outer and _zero_only(parent):
        # written once already (F.count_if writes coalesce(count_if(x), 0) itself), or the user's own with the same
        # answer; any other fallback, coalesce(count_if(x), 7), is the user's and needs the 0 (WR-930)
        return
    hold = exp.Null()
    outer.replace(hold)
    hold.replace(exp.Coalesce(this=outer, expressions=[exp.Literal.number(0)]))


def _zero_only(coalesce: exp.Coalesce) -> bool:
    """Whether ``coalesce``'s only fallback is the number 0."""
    rest = coalesce.expressions
    return len(rest) == 1 and isinstance(rest[0], exp.Literal) and not rest[0].is_string and rest[0].this == "0"


AS_DOUBLE = "kf_spark_as_double"
VARIANT_STOP = "kf_variant_stop"  # databricks_builtins_sql's stop on a VARIANT around a median's value (WR-358)


def _as_double(value: exp.Expr | None) -> None:
    """``value`` read as a double, as Spark's Percentile reads each value before it interpolates (WR-172): DuckDB's
    quantile of a decimal interpolates in the decimal's scale, so median(1, 2) of a DECIMAL(10,0) was 1, not 1.5.
    median(DISTINCT x): each value inside the DISTINCT (WR-366: the cast around DISTINCT x was a parser error)."""
    if isinstance(value, exp.Distinct):
        for each in list(value.expressions):
            _as_double(each)
        return
    if isinstance(value, exp.Expr) and not (isinstance(value, exp.Cast) and value.to.is_type("double")):
        hold = exp.Null()
        value.replace(hold)
        cast = exp.Cast(this=value, to=exp.DataType.build("DOUBLE"))
        cast.meta[AS_DOUBLE] = True  # this rewrite's cast, not the query's (databricks_builtins_sql, WR-358)
        cast.meta[IMPLICIT] = True
        hold.replace(cast)


def _quantile_is_array(node: exp.Expr) -> bool:
    return isinstance(node.args.get("quantile"), exp.Array)


def _is_list(node: exp.Expr | None) -> bool:
    """A list literal, as DuckDB writes one back: [a, b], or main.list_value(a, b)."""
    node = node.expression if isinstance(node, exp.Dot) and node.this.name.lower() == "main" else node
    return isinstance(node, exp.Array) or (isinstance(node, exp.Anonymous) and node.name.lower() == "list_value")


def _whole_call(node: exp.Expr) -> exp.Expr:
    """A percentile_cont with its WITHIN GROUP; any other quantile call itself. F.percentile writes DuckDB's
    quantile_cont(x, p), which sqlglot reads as a PercentileCont with no WITHIN GROUP (WR-188)."""
    if isinstance(node, exp.PercentileCont) and isinstance(node.parent, exp.WithinGroup):
        return node.parent
    return node


_BY_COUNT = ("{name}() takes two arguments in Spark, and this call gives it a third (a count), so nothing ran. Spark "
             "stops on it too ([WRONG_NUM_ARGS]), where DuckDB gave an array of that many values. Use "
             "{name}(x, y) for one value, or collect the values with a window and row_number().")


_PERCENT_RANGE = ("{name}() takes a percentage from 0.0 to 1.0, and this call gives it {value}, so nothing ran. Spark "
                  "stops on it too ([DATATYPE_MISMATCH.VALUE_OUT_OF_RANGE]). Give a percentage from 0.0 to 1.0, such as "
                  "0.5 for the median.")
_PERCENT_NULL = ("{name}()'s percentage is NULL, so nothing ran. Spark stops on it too "
                 "([DATATYPE_MISMATCH.UNEXPECTED_NULL]). Give a percentage from 0.0 to 1.0.")
_PERCENT_COLUMN = ("{name}()'s percentage reads a column ({value}), so nothing ran. Spark stops on it too "
                   "([DATATYPE_MISMATCH.NON_FOLDABLE_INPUT]) because the percentage must be a constant. Give a number from "
                   "0.0 to 1.0, or an array of them.")
_PERCENT_NAMES = {exp.ApproxQuantile: "percentile_approx", exp.Quantile: "percentile",
                  exp.PercentileCont: "percentile_cont", exp.PercentileDisc: "percentile_disc"}


def _constant(node: exp.Expr) -> list[float | None] | None:
    """The percentages a constant gives, None for NULL; None when ``node`` isn't a constant read here."""
    while isinstance(node, (exp.Paren, exp.Cast, exp.TryCast)):
        node = node.this
    if isinstance(node, exp.Null):
        return [None]
    if isinstance(node, exp.Literal):
        try:
            return [float(node.this)]
        except ValueError:
            return None
    if isinstance(node, exp.Neg):
        inner = _constant(node.this)
        return [None if v is None else -v for v in inner] if inner is not None and len(inner) == 1 else None
    if isinstance(node, exp.Array):
        values = [_constant(e) for e in node.expressions]
        return None if any(v is None or len(v) != 1 for v in values) else [v[0] for v in values if v is not None]
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        left, right = _constant(node.this), _constant(node.expression)
        if left is None or right is None or len(left) != 1 or len(right) != 1:
            return None
        a, b = left[0], right[0]
        if a is None or b is None:
            return [None]
        if isinstance(node, exp.Div):
            return [None] if b == 0 else [a / b]
        return [a + b if isinstance(node, exp.Add) else a - b if isinstance(node, exp.Sub) else a * b]
    return None


def check_percentages(statement: exp.Expression) -> None:
    """Refuse (ValueError) a percentile, percentile_approx, percentile_cont or percentile_disc whose percentage
    Spark stops on: outside 0.0 to 1.0, NULL, or read from a column (WR-371). DuckDB took a negative percentage
    as one from the top (percentile(n, -0.1) answered), and stopped on the others with its own binder error."""
    for node in statement.find_all(exp.Quantile, exp.PercentileCont, exp.PercentileDisc):
        if isinstance(node, (exp.PercentileCont, exp.PercentileDisc)):
            if not isinstance(node.parent, exp.WithinGroup):
                continue  # F.percentile's quantile_cont(x, p), whose percentage spark_compat checks
            percentage = node.this
        else:
            percentage = node.args.get("quantile")
        if not isinstance(percentage, exp.Expr):
            continue
        name = str(node.meta.get("fd_spark_name") or _PERCENT_NAMES[type(node)]).lower()  # spark_sql_names._NAME
        if percentage.find(exp.Column):
            raise ValueError(_PERCENT_COLUMN.format(name=name, value=percentage.sql("spark")))
        values = _constant(percentage)
        if values is None:
            continue  # not a constant read here: DuckDB reads it as before
        if None in values:
            raise ValueError(_PERCENT_NULL.format(name=name))
        outside = next((v for v in values if v is not None and not 0.0 <= v <= 1.0), None)
        if outside is not None:
            raise ValueError(_PERCENT_RANGE.format(name=name, value=outside))


def spark_aggregate_results(statement: exp.Expression) -> exp.Expression:
    """``statement`` with Spark's answers for the aggregates listed in the module docstring."""
    check_percentages(statement)
    for select in statement.find_all(exp.Select):
        group = select.args.get("group")
        if group is None:
            continue
        for kind in ("rollup", "cube"):
            # WITH ROLLUP: a ROLLUP of no expressions after the GROUP BY list (sqlglot's reading).
            marks = group.args.get(kind) or []
            if len(marks) == 1 and not marks[0].expressions and group.expressions:
                columns = [e.pop() for e in list(group.expressions)]
                group.set("expressions", [])
                group.set(kind, [(exp.Rollup if kind == "rollup" else exp.Cube)(expressions=columns)])
    for count in list(statement.find_all(exp.Count)):
        extra = count.expressions
        if extra and not isinstance(count.this, exp.Distinct):
            every = [count.this, *extra]
            condition = exp.and_(*[exp.Not(this=exp.Is(this=e.copy(), expression=exp.Null())) for e in every])
            count.set("expressions", [])
            count.set("this", exp.Case(ifs=[exp.If(this=condition, true=exp.Literal.number(1))]))
    for approx in list(statement.find_all(exp.ApproxDistinct)):
        approx.set("accuracy", None)
    node: exp.Expr
    for node in list(statement.find_all(*_ARRAYS)):
        outer = _outer(node)
        if isinstance(outer.parent, exp.Coalesce) and outer.parent.this is outer:
            continue
        hold = exp.Null()
        outer.replace(hold)
        hold.replace(exp.Coalesce(this=outer, expressions=[exp.Array(expressions=[])]))
    for node in list(statement.find_all(exp.Quantile)):  # ApproxQuantile is a Quantile too
        percentages = node.args.get("quantile")
        if isinstance(percentages, exp.Array) and not percentages.expressions:
            _no_percentages(node)
    for node in list(statement.find_all(exp.Quantile, exp.Median, exp.PercentileCont)):
        if isinstance(node, exp.ApproxQuantile):
            continue  # percentile_approx: a value from the column, in its type
        if isinstance(node, exp.PercentileCont):
            target: exp.Expr = node.parent if isinstance(node.parent, exp.WithinGroup) else node
            _cast(target, "DOUBLE")
            order = target.args.get("expression") if isinstance(target, exp.WithinGroup) else None
            for ordered in order.expressions if isinstance(order, exp.Order) else []:
                _as_double(ordered.this)
        else:
            _cast(node, "DOUBLE[]" if _quantile_is_array(node) else "DOUBLE")
            _as_double(node.this)
    for node in list(statement.find_all(exp.ArgMax, exp.ArgMin)):
        if node.args.get("count") is not None:
            name = "max_by" if isinstance(node, exp.ArgMax) else "min_by"
            raise ValueError(_BY_COUNT.format(name=name))
    for node in list(statement.find_all(exp.Grouping)):
        _cast(node, "TINYINT")
    for node in list(statement.find_all(exp.CountIf, exp.RegrCount)):
        _counted(node)
        _cast(node, "BIGINT")
    return statement


def null_keeping_by(statement: exp.Expression) -> exp.Expression:
    """max_by and min_by keep the value of the row with the largest (smallest) key even when that value is NULL, as
    Spark does; DuckDB's arg_max skips it. Written after the Databricks checks, which look for max_by and min_by
    by their sqlglot node (a VARIANT key is refused there)."""
    for node in list(statement.find_all(exp.ArgMax, exp.ArgMin)):
        if node.expression is not None:
            name = "ARG_MAX_NULL" if isinstance(node, exp.ArgMax) else "ARG_MIN_NULL"
            node.replace(exp.Anonymous(this=name, expressions=[node.this, node.expression]))
    return statement


def empty_array(sql: str) -> str:
    """DuckDB SQL for a collect_list or collect_set that gives [] where DuckDB gives NULL."""
    return f"COALESCE({sql}, [])"


def wide_ints_as_long(type_map: dict[str, Any], long_type: Any) -> None:
    """The DataFrame schema's name for DuckDB's 128-bit integer: Spark's long (see the module docstring)."""
    type_map["hugeint"] = long_type


# median, percentile and percentile_cont of an interval (WR-178). Spark's Percentile takes an ANSI interval and
# gives one of the same kind: a year-month interval's months, or a day-time interval's microseconds, are read as
# doubles, interpolated, and cut toward zero (toInt, toLong). DuckDB's quantile_cont takes no INTERVAL, and its
# INTERVAL holds months, days and microseconds together, where Spark's is one kind or the other.
_MONTHS = "CAST(datepart('year', fj_arg0) * 12 + datepart('month', fj_arg0) AS DOUBLE)"
_MICROS = ("(CAST(datepart('day', fj_arg0) AS DOUBLE) * 86400000000 + CAST(datepart('hour', fj_arg0) AS DOUBLE) * "
           "3600000000 + CAST(datepart('minute', fj_arg0) AS DOUBLE) * 60000000 + datepart('microseconds', fj_arg0))")
_DAY_US = 86400000000
MIXED_INTERVALS = ("{name} of intervals that mix months with days or time is refused here: Spark's intervals are "
                   "either year-month or day-time, and its {name} takes one kind. Use intervals of one kind.")
# Each rewritten quantile reads its FILTER, OVER and argument 4 times, so one inside another's grows 4x a level:
# a quantile of an interval with more than this many inside one another is refused (WR-191).
MAX_NESTED_QUANTILES = 2
NESTED_INTERVALS = ("{name} of an interval with more than {max} interval quantiles inside one another (in a FILTER, "
                    "OVER or argument) is refused here. Work the inner ones out in a subquery or a CTE first.")
_DEPTH = "kf_interval_quantile_depth"


def _quantile_argument(node: exp.Expr) -> exp.Expr | None:
    """The column a median, percentile or percentile_cont reads, inside the cast to DOUBLE _as_double put on it."""
    if isinstance(node, exp.PercentileCont) and isinstance(node.parent, exp.WithinGroup):
        order = node.parent.args.get("expression")
        ordered = order.expressions if isinstance(order, exp.Order) else []
        value = ordered[0].this if len(ordered) == 1 else None
    elif isinstance(node, exp.Anonymous):
        value = node.expressions[0] if node.expressions else None
    else:
        value = node.this
    if isinstance(value, exp.Distinct) and len(value.expressions) == 1:  # median(DISTINCT i) (WR-366)
        value = value.expressions[0]
    return _inside_double(value)


# the cast's lambda variable, as parsed and as DuckDB writes back what sql.duckdb_sql wrote (WR-385)
_CAST_PARAMS = (["kf_cast"], ["=cast"])


def _inside_double(value: exp.Expr | None) -> exp.Expr | None:
    """``value`` inside the cast to DOUBLE _as_double put on it, as sql.parse wrote it (a CAST, or
    LIST_TRANSFORM([value], kf_cast -> ...)[1]), and inside Databricks' stop on a VARIANT there (an INTERVAL is
    never one, so the interval rewrite reads the value itself). The encodings below are doubles already."""
    return _past_stop(_inside_double_cast(_past_stop(value)))


def _past_stop(value: exp.Expr | None) -> exp.Expr | None:
    """The value inside a Databricks VARIANT stop (VARIANT_STOP), else ``value``: around the cast (median(DISTINCT
    i)'s, WR-366) or inside it (WR-358)."""
    if isinstance(value, exp.Case) and value.meta.get(VARIANT_STOP) and value.args.get("default") is not None:
        return value.args["default"]
    return value


def _inside_double_cast(value: exp.Expr | None) -> exp.Expr | None:
    """_inside_double without the VARIANT stop."""
    if isinstance(value, exp.Cast) and value.to.is_type("double"):
        return value.this
    paren = value.this if isinstance(value, exp.Bracket) else None
    call = paren.this if isinstance(paren, exp.Paren) else None
    if isinstance(call, exp.Anonymous) and call.name.upper() == "LIST_TRANSFORM" and len(call.expressions) == 2:
        items, lam = call.expressions
        if (isinstance(items, exp.Array) and len(items.expressions) == 1 and isinstance(lam, exp.Lambda)
                and [p.name for p in lam.expressions] in _CAST_PARAMS):
            return items.expressions[0]
    return _inside_list_cast(value)


def _inside_list_cast(value: exp.Expr | None) -> exp.Expr | None:
    """``value`` inside the cast to DOUBLE F.median puts on its column (WR-192), as DuckDB writes the column back:
    list_transform(main.list_value(value), (lambda kf_cast: ...))[1] (DuckDB 1.5), or
    (LIST_TRANSFORM([(value)], LAMBDA kf_cast : ...))[1] (DuckDB 2), read by sqlglot as a Transform."""
    transform = value.this if isinstance(value, exp.Bracket) else None
    transform = transform.this if isinstance(transform, exp.Paren) else transform
    if not isinstance(transform, exp.Transform):
        return value
    items, lam = transform.this, transform.expression
    lam = lam.this if isinstance(lam, exp.Paren) else lam
    if not (isinstance(lam, exp.Lambda) and [p.name for p in lam.expressions] in _CAST_PARAMS):
        return value
    items = items.expression if isinstance(items, exp.Dot) and items.this.name.lower() == "main" else items
    if isinstance(items, exp.Array) or (isinstance(items, exp.Anonymous) and items.name.lower() == "list_value"):
        if len(items.expressions) == 1:
            item = items.expressions[0]
            return item.this if isinstance(item, exp.Paren) else item
    return value


def _quantile_calls(statement: exp.Expr) -> list[exp.Expr]:
    """median, percentile and percentile_cont calls, as sql.parse writes them (not percentile_approx)."""
    return [n for n in statement.walk()
            if (isinstance(n, (exp.Median, exp.Quantile, exp.PercentileCont)) and not isinstance(n, exp.ApproxQuantile))
            or (isinstance(n, exp.Anonymous) and n.name.upper() == "QUANTILE_CONT")]


def _double_wrapper(top: exp.Expr) -> tuple[exp.Expr, bool]:
    """The cast to DOUBLE (or DOUBLE[]) spark_aggregate_results put around ``top``, as sql.parse wrote it (a CAST, or
    LIST_TRANSFORM([top], kf_cast -> ...)[1]), and whether it is an array's; ``top`` itself when there is none."""
    parent = top.parent
    if isinstance(parent, exp.Cast) and parent.this is top:
        return parent, parent.to.is_type("array")
    call = parent.parent if isinstance(parent, exp.Array) else None
    paren = call.parent if isinstance(call, exp.Anonymous) and call.name.upper() == "LIST_TRANSFORM" else None
    bracket = paren.parent if isinstance(paren, exp.Paren) else None
    if isinstance(bracket, exp.Bracket) and bracket.this is paren:
        return bracket, False
    return _list_double_wrapper(top), False


def _list_double_wrapper(top: exp.Expr) -> exp.Expr:
    """The cast to DOUBLE around ``top`` as DuckDB writes it back (F.expr's text, WR-189):
    list_transform(main.list_value(top), (lambda kf_cast: ...))[1] (DuckDB 1.5), or
    (LIST_TRANSFORM([top], LAMBDA kf_cast : ...))[1] (DuckDB 2), read by sqlglot as a Transform; else ``top``."""
    items = top.parent
    if not ((isinstance(items, exp.Array) or (isinstance(items, exp.Anonymous) and items.name.lower() == "list_value"))
            and len(items.expressions) == 1 and items.expressions[0] is top):
        return top
    holder = items.parent if isinstance(items.parent, exp.Dot) and items.parent.this.name.lower() == "main" else items
    transform = holder.parent
    if not (isinstance(transform, exp.Transform) and transform.this is holder):
        return top
    lam = transform.expression.this if isinstance(transform.expression, exp.Paren) else transform.expression
    if not (isinstance(lam, exp.Lambda) and [p.name for p in lam.expressions] in _CAST_PARAMS):
        return top
    outer = transform.parent if isinstance(transform.parent, exp.Paren) else transform
    bracket = outer.parent
    if isinstance(bracket, exp.Bracket) and bracket.this is outer and _inside_list_cast(bracket) is top:
        return bracket
    return top


def interval_quantiles(statement: exp.Expr, conn: Any, schema: Any = None) -> exp.Expr:
    """``statement`` with each median, percentile and percentile_cont of an INTERVAL column worked out as Spark does
    (see above), typed against ``conn``'s tables (or ``schema``, a MappingSchema, for a DataFrame's columns). A
    statement whose types can't be worked out is left as it was.

    Innermost first, one pass at a time, each typed again (WR-191): a quantile inside another one's FILTER, argument or
    subquery is rewritten before the outer one is typed, and its result is cast to INTERVAL so the outer one reads it
    as an interval. A pass rewrites only calls with no other unrewritten call inside them, and passes go on while one
    changes something (a quantile over a subquery's quantile is typed once the inner one is an interval)."""
    root = statement
    for _ in range(len(_quantile_calls(statement)) + 1):  # each pass rewrites at least one call, or stops
        calls = [c for c in _quantile_calls(root) if not c.meta.get(_DONE)]
        leaves = [c for c in calls if not any(o is not c and _inside(o, c) for o in calls)]
        if not leaves:
            break
        root, changed = _interval_pass(root, conn, leaves, schema)
        if not changed:  # a call left unrewritten is typed again only once something inside the statement changes
            break
    for node in root.walk():
        node.meta.pop(_DONE, None)
        node.meta.pop(_DEPTH, None)
    return root


_DONE = "kf_interval_quantile_done"


def _inside(node: exp.Expr, outer: exp.Expr) -> bool:
    """Whether ``node`` sits in ``outer``'s whole call: under it, or in its FILTER, OVER or WITHIN GROUP."""
    top = _outer(_whole_call(outer))
    parent = node.parent
    while parent is not None:
        if parent is top:
            return True
        parent = parent.parent
    return False


def _interval_pass(root: exp.Expr, conn: Any, calls: list[exp.Expr], schema: Any = None) -> tuple[exp.Expr, bool]:
    """``root`` with those of ``calls`` that read an INTERVAL rewritten, and whether any was."""
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify

    from .spark_decimals import _schema
    arguments = {id(c): _quantile_argument(c) for c in calls}
    for i, call in enumerate(calls):
        if arguments[id(call)] is not None:
            arguments[id(call)].meta[_INTERVAL_KEY] = i  # type: ignore[union-attr]
    try:
        schema = schema if schema is not None else _schema(conn)
        copy = qualify(root.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        kinds = {n.meta[_INTERVAL_KEY]: n.type for n in copy.walk() if _INTERVAL_KEY in n.meta}
    except Exception as exc:  # noqa: BLE001 - a type fix only: the statement runs as it was (DuckDB's error); logged
        import logging
        logging.getLogger(__name__).info("Spark interval percentiles not applied: %s: %s", type(exc).__name__, exc)
        kinds = {}
    finally:
        for argument in arguments.values():
            if argument is not None:
                argument.meta.pop(_INTERVAL_KEY, None)
    changed = False
    for i, call in enumerate(calls):
        kind = kinds.get(i)
        if not (isinstance(kind, exp.DataType) and kind.is_type(exp.DataType.Type.INTERVAL)):
            continue
        call.meta[_DONE] = True
        replaced = _interval_quantile(call, arguments[id(call)])  # type: ignore[arg-type]
        changed = True
        if replaced is not None and replaced[0] is root:
            root = replaced[1]
    return root, changed


_INTERVAL_KEY = "kf_interval_quantile"


def _interval_quantile(call: exp.Expr, argument: exp.Expr) -> tuple[exp.Expr, exp.Expr] | None:
    from .spark_decimals import _with_args
    aggregate = _whole_call(call)
    top = _outer(aggregate)
    wrapper, many = _double_wrapper(top)
    bare = isinstance(call, exp.PercentileCont) and aggregate is call  # F.percentile's quantile_cont(x, p)
    many = many or (bare and _is_list(call.expression))  # its list of percentages gives a list

    def inner(copy: exp.Expr) -> exp.Expr:
        """The aggregate inside a copy of ``top``, under its FILTER and OVER."""
        while isinstance(copy, (exp.Filter, exp.Window)) and copy is not aggregate:
            copy = copy.this
        return copy

    def over(encoding: str) -> exp.Expr:
        """``top`` reading ``encoding`` of the argument in its place (not in its FILTER or OVER clause)."""
        copy = top.copy()
        target = inner(copy) if top is not aggregate else copy
        for node in list(target.walk()):
            if node == argument and node is not target:
                node.replace(_with_args(encoding, [argument.copy()]))
        return copy

    def flag(encoding: str) -> exp.Expr:
        """bool_or(encoding <> 0) with ``top``'s FILTER and OVER."""
        test = exp.func("BOOL_OR", exp.NEQ(this=_with_args(encoding, [argument.copy()]), expression=exp.Literal.number(0)))
        if top is aggregate:
            return test
        copy = top.copy()
        inner(copy).replace(test)
        return copy

    name = "median" if isinstance(call, exp.Median) else "percentile_cont" if isinstance(call, exp.PercentileCont) \
        and not bare else "percentile"
    depth = 1 + max((n.meta.get(_DEPTH, 0) for n in top.walk()), default=0)
    if depth > MAX_NESTED_QUANTILES:  # refused, reading its FILTER and OVER once: linear however deep it goes
        refusal = NESTED_INTERVALS.format(name=name, max=MAX_NESTED_QUANTILES)
        test = exp.func("MAX", exp.func("ERROR", exp.Literal.string(refusal)))
        refused: exp.Expr = test
        if top is not aggregate:
            refused = top.copy()
            inner(refused).replace(test)
        return _typed(wrapper, refused, many, depth)
    stop = "ERROR(" + exp.Literal.string(MIXED_INTERVALS.format(name=name)).sql("duckdb") + ")"
    months = "to_months(CAST(trunc({v}) AS INTEGER))"
    micros = (f"(to_days(CAST(CAST(trunc({{v}}) AS BIGINT) // {_DAY_US} AS INTEGER)) + "
              f"to_microseconds(CAST(trunc({{v}}) AS BIGINT) % {_DAY_US}))")
    if many:
        as_months = f"list_transform(fj_arg0, kf_iq -> {months.format(v='kf_iq')})"
        as_micros = f"list_transform(fj_arg1, kf_iq -> {micros.format(v='kf_iq')})"
    else:
        as_months, as_micros = months.format(v="fj_arg0"), micros.format(v="fj_arg1")
    text = f"CASE WHEN fj_arg2 AND fj_arg3 THEN {stop} WHEN fj_arg2 THEN {as_months} ELSE {as_micros} END"
    replacement = exp.paren(_with_args(text, [over(_MONTHS), over(_MICROS), flag(_MONTHS), flag(_MICROS)]))
    return _typed(wrapper, replacement, many, depth)


def _typed(wrapper: exp.Expr, replacement: exp.Expr, many: bool, depth: int) -> tuple[exp.Expr, exp.Expr] | None:
    """``wrapper`` replaced by ``replacement``, which holds ``depth`` interval quantiles inside one another."""
    for node in replacement.walk():  # its own calls read doubles: never rewritten again
        node.meta[_DONE] = True
    if not many:  # typed INTERVAL, so a quantile around it reads an interval (an array's elements are left as they are)
        replacement = exp.cast(replacement, exp.DataType.build("INTERVAL"))
    replacement.meta[_DEPTH] = depth
    if wrapper.parent is None:
        return wrapper, replacement
    wrapper.replace(replacement)
    return None


# ---- PIVOT (WR-1158)

_NOT_ATOMIC = ("collect_list", "collect_set", "array_agg")


def name_pivot_aggregates(statement: exp.Expression) -> exp.Expression:
    """Each aggregate of a PIVOT with more than one, without AS, named as Spark names it (x_count(a), x_sum(a));
    the AS of a PIVOT's only aggregate left out, as Spark names those columns by the value alone (x, not x_c).

    sqlglot writes such a PIVOT for DuckDB with its first aggregate's name on every value ('x' AS "x_count(a)"),
    and DuckDB adds each aggregate's own name after it (x_count(a)_sum(a)). Run before the rewrites, which
    change the calls Spark's names are read from."""
    for pivot in list(statement.find_all(exp.Pivot)):
        aggregates = pivot.expressions
        if pivot.args.get("unpivot"):
            continue
        if len(aggregates) == 1:
            if isinstance(aggregates[0], exp.Alias):  # one aggregate: Spark names each column by its value only
                aggregates[0].replace(aggregates[0].this.copy())
            continue
        for aggregate in [a for a in aggregates if not isinstance(a, exp.Alias)]:
            name = spark_sql_names.column_name(aggregate)
            if name:
                aggregate.replace(exp.alias_(aggregate.copy(), name, quoted=True))
    return statement


def _not_atomic(aggregate: exp.Expr) -> bool:
    return bool(aggregate.find(*_ARRAYS)) or any(
        isinstance(node, exp.Anonymous) and node.name.lower() in _NOT_ATOMIC for node in aggregate.find_all(exp.Anonymous))


def _non_null(arguments: list[exp.Expr]) -> exp.Expr:
    checks = [exp.Not(this=exp.Is(this=a.copy(), expression=exp.Null())) for a in arguments
              if not isinstance(a, (exp.Star, exp.Literal))]  # count(*) and count(1) count every row
    return exp.and_(*checks) if checks else exp.true()


def _empty_cell_null(count: exp.Expr) -> exp.Expr | None:
    """A count in a PIVOT, as one aggregate that is NULL when the cell has no rows: Spark's PIVOT gives NULL
    there, DuckDB's count 0. A cell with rows and only NULL values still counts 0, as in Spark."""
    if isinstance(count, exp.CountIf):
        condition: exp.Expr = count.this.copy()
    elif isinstance(count.this, exp.Distinct):
        values = count.this.expressions
        if len(values) != 1:
            return None
        # LIST of no rows is NULL; LIST_UNIQUE counts the distinct values that aren't NULL
        return exp.cast(exp.Anonymous(this="LIST_UNIQUE", expressions=[
            exp.Anonymous(this="LIST", expressions=[values[0].copy()])]), "BIGINT")
    else:
        condition = _non_null([count.this, *count.expressions])
    one = exp.Case(ifs=[exp.If(this=condition, true=exp.Literal.number(1))], default=exp.Literal.number(0))
    return exp.cast(exp.Sum(this=one), "BIGINT")  # SUM of no rows is NULL


def spark_pivot_counts(statement: exp.Expression) -> exp.Expression:
    """count, count(DISTINCT x) and count_if in a PIVOT give NULL for a pivot value with no rows, as Spark's
    does when every aggregate gives an atomic value (it pivots the grouped results, PivotFirst). Beside an
    aggregate that gives an array (collect_list), Spark counts each value's rows with IF(...), so 0 stays."""
    for pivot in list(statement.find_all(exp.Pivot)):
        if pivot.args.get("unpivot") or any(_not_atomic(a) for a in pivot.expressions):
            continue
        for aggregate in pivot.expressions:
            call = aggregate.this if isinstance(aggregate, exp.Alias) else aggregate
            if isinstance(call, (exp.Count, exp.CountIf)) and (new := _empty_cell_null(call)) is not None:
                call.replace(new)
    return statement
