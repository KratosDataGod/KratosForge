"""Spark's window functions on this PC (WR-111), where DuckDB's own answers differ.

- row_number, rank, dense_rank and ntile give an int, as Spark does (DuckDB gives a bigint).
- A ranking function (those four, percent_rank and cume_dist) and lag and lead need an ORDER BY in
  their window. Spark stops without one; DuckDB numbers the rows in whatever order it reads them, so
  the statement is refused here too.
- lag and lead take no frame, and a ranking function takes only its own one (ROWS BETWEEN UNBOUNDED
  PRECEDING AND CURRENT ROW; RANGE for cume_dist). Spark stops on any other; DuckDB ignores it.
- A RANGE frame between two INTERVALs of different units (INTERVAL 1 DAY PRECEDING AND INTERVAL 2 HOUR
  FOLLOWING) is refused, as Spark types them apart and stops; DuckDB ran it. A unit is read as Spark reads
  it: HOURS is HOUR, a WEEK is 7 DAY and a MILLISECOND a SECOND, so those pairs run.
- A RANGE frame given as an INTERVAL in days or less (RANGE BETWEEN INTERVAL 1 DAY PRECEDING AND CURRENT
  ROW) needs a timestamp to order by. Spark stops on a date ([DATATYPE_MISMATCH.RANGE_FRAME_INVALID_TYPE]), where
  DuckDB counted the days, so a date is refused here too, once the query reads a row (DuckDB knows the
  order's type only when it binds the query).
- An aggregate with a FILTER clause over a window (sum(x) FILTER (WHERE x > 1) OVER (...)) is refused, as Spark
  3.5.3 and 4.0.1 stop on it ("Window aggregate function with filter predicate is not supported yet"); DuckDB
  ran it (WR-1050). The FILTERs this engine writes itself come later and aren't checked.

The rest already answers as Spark does: NULLs first in an ascending window order, ties in rank,
dense_rank and percent_rank, lag and lead's defaults, the default frames (RANGE up to the current
row with an ORDER BY, the whole partition without one) and ntile's uneven groups. A window named in
a WINDOW clause is checked with the order and frame its definition gives (WR-925). Expected values are
Spark 3.5's (CheckAnalysis, ResolveWindowFrame and ResolveWindowOrder); none of it was run on a Fabric cluster: UNVERIFIED live.
"""
from __future__ import annotations

import functools
import re
from decimal import Decimal
from typing import cast

import duckdb
import sqlglot
from sqlglot import exp

from . import spark_sql_names

# Spark's IntegerType ranking functions (RowNumberLike, RankLike, NTile).
_INTS = (exp.RowNumber, exp.Rank, exp.DenseRank, exp.Ntile)
_RANKING = (*_INTS, exp.PercentRank, exp.CumeDist)
_SHIFTS = (exp.Lag, exp.Lead)
_NAMES = {exp.RowNumber: "row_number", exp.Rank: "rank", exp.DenseRank: "dense_rank", exp.Ntile: "ntile",
          exp.PercentRank: "percent_rank", exp.CumeDist: "cume_dist", exp.Lag: "lag", exp.Lead: "lead"}

UNORDERED = ("{name} needs an ORDER BY in its window, so nothing ran: Spark stops on it too (\"Window function "
             "... requires window to be ordered\"). Add an ORDER BY to its OVER clause.")
FRAMED_SHIFT = ("{name} can't be given a window frame, so nothing ran: Spark stops on it too (\"Cannot specify "
                "window frame for {name} function\"). Remove the ROWS or RANGE clause from its OVER clause.")
FRAMED_RANK = ("{name} works over {frame} only, so nothing ran: Spark stops on any other frame too (\"Window "
               "Frame ... must match the required frame\"). Remove the ROWS or RANGE clause from its OVER clause.")


WHOLE_PARTITION_ONLY = ("{name}() works over a whole partition only, so nothing ran. Spark stops on an ORDER BY or a "
                        "window frame for it too ([INVALID_WINDOW_SPEC_FOR_AGGREGATION_FUNC]). Use only PARTITION BY "
                        "in its OVER clause.")
FILTERED_WINDOW = ("{name}() has a FILTER clause over a window, so nothing ran. Spark stops on it too (\"Window aggregate "
                   "function with filter predicate is not supported yet\"). Move the condition inside the aggregate, "
                   "such as sum(CASE WHEN x > 1 THEN x END) OVER (...), or keep the FILTER and drop the OVER clause.")
# Spark's aggregates that take no ORDER BY or frame in a window (WR-198); percentile and percentile_approx do
_WHOLE_PARTITION = {exp.Median: "median", exp.PercentileCont: "percentile_cont", exp.PercentileDisc: "percentile_disc"}


WHOLE_FRAME = "ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING"


def whole_partition_refusal(name: str, ordered: bool, frame: str | None) -> str | None:
    """Why Spark stops on the aggregate ``name`` (lowercase) over a window with an ORDER BY or a frame (its text,
    upper case, or None), or None. Spark's CheckAnalysis lets an unordered window name its own default frame,
    ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING (Fourth); RANGE or any other frame is refused."""
    if name in _WHOLE_PARTITION.values() and (ordered or (frame is not None and frame != WHOLE_FRAME)):
        return WHOLE_PARTITION_ONLY.format(name=name)
    return None


def required_frame(name: str) -> str:
    """The one frame Spark lets the ranking function ``name`` have."""
    return f"{'RANGE' if name == 'cume_dist' else 'ROWS'} BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW"


def refusal(name: str, ordered: bool, frame: str | None) -> str | None:
    """Why Spark stops on the window function ``name`` (lowercase) with or without an ORDER BY and with
    ``frame`` (its text, upper case, or None for none), or None when it runs."""
    if name not in _NAMES.values():
        return None
    if not ordered:
        return UNORDERED.format(name=name)
    if frame is None:
        return None
    if name in ("lag", "lead"):
        return FRAMED_SHIFT.format(name=name)
    if frame != required_frame(name):
        return FRAMED_RANK.format(name=name, frame=required_frame(name))
    return None


def _frame(spec: exp.Expression | None) -> str | None:
    if spec is None:
        return None
    parts = []
    for which in ("start", "end"):
        value, side = spec.args.get(which), spec.args.get(f"{which}_side")
        text = str(value.name if isinstance(value, exp.Expression) else value or "").upper()
        parts.append("CURRENT ROW" if text == "CURRENT ROW" else f"{text} {str(side or '').upper()}".strip())
    return f"{str(spec.args.get('kind') or 'ROWS').upper()} BETWEEN {parts[0]} AND {parts[1]}"


_MINE = "kf_spark_window"


FRAME_UNITS = ("A RANGE frame's two bounds, {start} and {end}, are intervals of two types, so nothing ran. Spark "
               "stops on it too ([DATATYPE_MISMATCH.SPECIFIED_WINDOW_FRAME_DIFF_TYPES]). Give both bounds in one "
               "unit, such as INTERVAL 26 HOUR PRECEDING AND INTERVAL 2 HOUR FOLLOWING.")


# Spark's interval types by their fields: a WEEK is 7 DAY, a MILLISECOND or MICROSECOND a SECOND, and a
# plural (HOURS) is its unit.
_UNIT_FIELDS = {"WEEK": "DAY", "MILLISECOND": "SECOND", "MICROSECOND": "SECOND"}
_DAY_TIME = ("DAY", "HOUR", "MINUTE", "SECOND")


def _field(unit: object) -> str | None:
    if not isinstance(unit, exp.Expression):
        return None
    name = unit.name.upper()
    name = name[:-1] if name.endswith("S") else name
    name = _UNIT_FIELDS.get(name, name)
    return name if name in ("YEAR", "MONTH", *_DAY_TIME) else None


def _interval_unit(bound: object) -> tuple[str, str] | None:
    """The fields Spark types an INTERVAL bound by, (DAY, DAY) for INTERVAL 1 WEEK and (YEAR, MONTH) for
    INTERVAL '1-2' YEAR TO MONTH, or None for a bound that isn't one or whose unit isn't read here."""
    if not isinstance(bound, exp.Interval):
        return None
    unit = bound.unit
    if isinstance(unit, exp.IntervalSpan):
        start, end = _field(unit.this), _field(unit.expression)
    else:
        start = end = _field(unit)
    return (start, end) if start is not None and end is not None else None


def _check_frame_units(window: exp.Expression) -> None:
    """Spark types INTERVAL 1 DAY and INTERVAL 2 HOUR apart, and stops on a frame between them; DuckDB ran it."""
    spec = window.args.get("spec")
    if not isinstance(spec, exp.WindowSpec):
        return
    start, end = spec.args.get("start"), spec.args.get("end")
    units = (_interval_unit(start), _interval_unit(end))
    if None not in units and units[0] != units[1]:
        raise ValueError(FRAME_UNITS.format(start=cast(exp.Expression, start).sql("spark"),
                                            end=cast(exp.Expression, end).sql("spark")))


FRAME_BOUND = ("A window frame can't start at UNBOUNDED FOLLOWING or end at UNBOUNDED PRECEDING, so nothing ran. "
               "Spark stops on it too ([DATATYPE_MISMATCH.SPECIFIED_WINDOW_FRAME_INVALID_BOUND]). Write the frame "
               "from its earlier bound to its later one, such as ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW.")
FRAME_ORDER = ("This window frame starts at {start} and ends at {end}, which comes before it, so nothing ran. Spark "
               "stops on it too ([DATATYPE_MISMATCH.SPECIFIED_WINDOW_FRAME_WRONG_COMPARISON]). Write the earlier "
               "bound first, as in {unit} BETWEEN {end} AND {start}.")


def _offset(bound: object, side: object) -> Decimal | None:
    """A frame bound written as a number, n PRECEDING as -n and n FOLLOWING as n; None for another bound. Decimal
    bounds count too: RANGE BETWEEN 0.5 PRECEDING AND 1.5 PRECEDING is the wrong way round (WR-379)."""
    if not (isinstance(bound, exp.Literal) and not bound.is_string):
        return None
    text = str(bound.this)
    if not re.fullmatch(r"\d+(\.\d*)?|\.\d+", text):
        return None
    value = Decimal(text)
    return -value if str(side).upper() == "PRECEDING" else value


def _interval_offset(bound: object, side: object) -> tuple[str, Decimal] | None:
    """A frame bound written as INTERVAL n UNIT, as (UNIT, -n) PRECEDING or (UNIT, n) FOLLOWING; None for another
    bound. Only bounds in the same unit, singular or plural, are compared: Spark refuses mixed units by another name
    (WR-379)."""
    if not isinstance(bound, exp.Interval) or not isinstance(bound.args.get("unit"), exp.Var):
        return None
    amount = bound.this
    if not isinstance(amount, exp.Literal) or not re.fullmatch(r"\d+(\.\d*)?|\.\d+", str(amount.this)):
        return None
    value = Decimal(str(amount.this))
    unit = bound.args["unit"].name.upper()
    unit = unit[:-1] if unit.endswith("S") else unit  # 2 HOURS is 2 HOUR to Spark
    return unit, -value if str(side).upper() == "PRECEDING" else value


def _check_frame_order(window: exp.Expression) -> None:
    """WR-376: Spark stops on a frame whose bounds are the wrong way round (UNBOUNDED FOLLOWING first, UNBOUNDED
    PRECEDING last, or 2 PRECEDING AND 3 PRECEDING), which DuckDB answered as empty; and it reads CURRENT ROW AND
    1 PRECEDING, or 1 FOLLOWING AND CURRENT ROW, as an empty frame, which DuckDB refused with a parser error. That
    CURRENT ROW is written as 0 PRECEDING (or 0 FOLLOWING), which DuckDB reads as Spark does."""
    spec = window.args.get("spec")
    if not isinstance(spec, exp.WindowSpec):
        return
    start, end = spec.args.get("start"), spec.args.get("end")
    start_side, end_side = str(spec.args.get("start_side") or "").upper(), str(spec.args.get("end_side") or "").upper()
    if (start == "UNBOUNDED" and start_side == "FOLLOWING") or (end == "UNBOUNDED" and end_side == "PRECEDING"):
        raise ValueError(FRAME_BOUND)
    first, last = _offset(start, start_side), _offset(end, end_side)
    early, late = _interval_offset(start, start_side), _interval_offset(end, end_side)
    reversed_intervals = early is not None and late is not None and early[0] == late[0] and early[1] > late[1]
    if (first is not None and last is not None and first > last) or reversed_intervals:
        written = cast(exp.Expression, spec).sql("spark")
        bounds = written[written.upper().index("BETWEEN") + len("BETWEEN"):].split(" AND ")
        if len(bounds) == 2:
            unit = str(spec.args.get("kind") or "ROWS").upper()
            raise ValueError(FRAME_ORDER.format(start=bounds[0].strip().upper(), end=bounds[1].strip().upper(),
                                                unit=unit))
    if first == 0 and start_side == "FOLLOWING":  # 0 FOLLOWING AND 0 PRECEDING is the current row; DuckDB refused it
        spec.set("start_side", "PRECEDING")
    if last == 0 and end_side == "PRECEDING":
        spec.set("end_side", "FOLLOWING")
    if start == "CURRENT ROW" and last is not None and last < 0:
        spec.set("start", exp.Literal.number(0))
        spec.set("start_side", "PRECEDING")
    elif end == "CURRENT ROW" and first is not None and first > 0:
        spec.set("end", exp.Literal.number(0))
        spec.set("end_side", "FOLLOWING")


def checked_frame(frame: str) -> str:
    """The DataFrame API's frame (WindowSpec.rowsBetween / rangeBetween, as ROWS BETWEEN ... AND ...) checked as
    _check_frame_order checks SQL's (WR-927, WR-928): refused (ValueError) when its bounds are the wrong way round,
    and CURRENT ROW AND 1 PRECEDING written so DuckDB reads it as the empty frame Spark does. Returns the frame."""
    tree = sqlglot.parse_one(f"SELECT sum(kf_frame) OVER ({frame})", read="duckdb")
    window = tree.find(exp.Window)
    if window is None or not isinstance(window.args.get("spec"), exp.WindowSpec):
        return frame
    _check_frame_order(window)
    return cast(exp.Expression, window.args["spec"]).sql("duckdb", unsupported_level=sqlglot.ErrorLevel.RAISE)


DISTINCT_WINDOW = ("{call} can't take DISTINCT inside a window (OVER), so nothing ran. Spark stops on it too "
                   "([DISTINCT_WINDOW_FUNCTION_UNSUPPORTED]). Work out the DISTINCT value in a subquery grouped by "
                   "the window's PARTITION BY columns and join it back, or for a count use "
                   "size(collect_set(...) OVER (...)).")


def check_distinct(window: exp.Expression) -> None:
    """Spark stops on any aggregate with DISTINCT used as a window, count(DISTINCT n) OVER () and the like
    (WR-368); DuckDB answered it. The DataFrame API's F.countDistinct(...).over(w) is checked here too."""
    func = window.this
    while isinstance(func, (exp.Filter, exp.IgnoreNulls, exp.RespectNulls)):
        func = func.this
    if isinstance(func, exp.Expression) and any(isinstance(arg, exp.Distinct) for arg in func.iter_expressions()):
        raise ValueError(DISTINCT_WINDOW.format(call=f"{func.sql('spark').split('(')[0].lower()}()"))


AGGREGATE_INSIDE = ("{expr} has an aggregate inside it, but only an aggregate or window function called on its own "
                    "can take a window (.over), so nothing ran. Spark stops on it too ([MISSING_GROUP_BY]). Put "
                    ".over(w) on the aggregate and the rest around it, such as F.expr(\"sum(x)\").over(w) + 1, and name "
                    "the result with .alias(...) after .over(w).")
NOT_WINDOWED = ("{expr} isn't an aggregate or a window function, so it can't take a window (.over) and nothing ran. "
                "Spark stops on it too ([UNSUPPORTED_EXPR_FOR_WINDOW]). Drop .over(w), or put it on an aggregate such "
                "as F.max(...) instead.")
_WINDOWED = (exp.AggFunc, exp.RowNumber)  # sqlglot's other window functions (rank, lag, ...) are AggFuncs
_PASSED = (exp.Paren, exp.Filter, exp.IgnoreNulls, exp.RespectNulls, exp.WithinGroup)


def check_over(column: exp.Expression, spark: bool, shown: str | None = None) -> bool:
    """Refuse (ValueError) what Spark refuses before ``.over(w)``: a column that isn't one aggregate or window
    function call (WR-934; DuckDB stopped with a parser error), or DISTINCT in the call. ``spark`` says
    ``column`` is F.expr's Spark SQL as read; otherwise it is a DataFrame column's DuckDB SQL, where only a
    top that isn't a function call is checked (an engine wrapper such as COALESCE(list(...), []) is a call,
    and over_wrapped places OVER inside it). ``shown`` is the text the notebook wrote, for the message.
    True when the top is one aggregate or window function sqlglot knows."""
    top = column
    while isinstance(top, _PASSED):
        top = top.this
    # a call Spark may window; an unknown name is left to run, as is any(x) (sqlglot reads it as ANY (...))
    if isinstance(top, (*_WINDOWED, exp.Anonymous, exp.Any)):
        if spark:
            check_distinct(exp.Window(this=top))
        return isinstance(top, _WINDOWED)
    if not spark and isinstance(top, exp.Func):  # F.skewness's own CASE wrapper looks like F.abs(F.sum(x)) here
        return False
    shown = shown or column.sql("spark" if spark else "duckdb")
    if any(True for _ in top.find_all(*_WINDOWED)):
        raise ValueError(AGGREGATE_INSIDE.format(expr=shown))
    if not any(True for _ in top.find_all(exp.Anonymous)):  # an unknown call inside could be an aggregate
        raise ValueError(NOT_WINDOWED.format(expr=shown))
    return False


def check_windows(statement: exp.Expression) -> exp.Expression:
    """Refuse (ValueError) a window Spark stops on, and mark the query's own windows, before other
    rewrites write theirs (monotonically_increasing_id's row_number() OVER ())."""
    for window in statement.find_all(exp.Window):
        _check_frame_units(window)
        _check_frame_order(window)
        check_distinct(window)
        func = window.this
        if isinstance(func, exp.Filter) and not window.meta.get("kf_own_window"):
            raise ValueError(filtered_window(func.this))
        inner = func.this if isinstance(func, (exp.IgnoreNulls, exp.RespectNulls, exp.WithinGroup)) else func
        whole = _WHOLE_PARTITION.get(type(inner)) if isinstance(inner, exp.AggFunc) else None
        if whole is not None and not window.meta.get("kf_own_window"):
            _check_whole_partition(window, whole)
            continue
        if not isinstance(inner, (*_RANKING, *_SHIFTS)) or window.meta.get("kf_own_window"):
            continue
        window.meta[_MINE] = True
        resolved = _resolved(window)
        if resolved is None:
            continue  # a name no WINDOW clause defines: DuckDB stops on it
        order, spec = resolved
        why = refusal(_NAMES[type(inner)], order is not None and bool(order.expressions), _frame(spec))
        if why:
            raise ValueError(why)
    return statement


def filtered_window(call: exp.Expr) -> str:
    """The refusal of ``call`` FILTER (...) OVER (...) (WR-1050), named as Spark names the aggregate."""
    while isinstance(call, (exp.IgnoreNulls, exp.RespectNulls, exp.Filter)):
        call = call.this
    name = call.meta.get("fd_spark_name") or (call.sql_name() if isinstance(call, exp.Func) else call.sql("spark"))
    return FILTERED_WINDOW.format(name=str(name).lower())


def _check_whole_partition(window: exp.Window, name: str) -> None:
    """Refuse median, percentile_cont and percentile_disc over a window with an ORDER BY or a frame (WR-198)."""
    resolved = _resolved(window)
    if resolved is None:
        return  # a name no WINDOW clause defines: DuckDB stops on it
    order, spec = resolved
    if why := whole_partition_refusal(name, order is not None and bool(order.expressions), _frame(spec)):
        raise ValueError(why)


_MOST_NAMED = 32  # links of a chain of named windows (w3 AS (w2 ...), w2 AS (w1 ...)) followed


def _resolved(window: exp.Window) -> tuple[exp.Expression | None, exp.Expression | None] | None:
    """The ORDER BY and frame ``window`` runs with: its own, or for OVER w (or OVER (w ...)) the nearest in the
    chain of named windows from its query's WINDOW clause (WR-925: a frame on lag that came from a WINDOW clause
    ran, where the same frame in OVER (...) was refused). None for a name no WINDOW clause defines."""
    order, spec, name = window.args.get("order"), window.args.get("spec"), window.args.get("alias")
    select = window.find_ancestor(exp.Select)
    defined = select.args.get("windows") or [] if select is not None else []
    named = {d.this.name.lower(): d for d in defined if isinstance(d.this, exp.Identifier)}
    for _ in range(_MOST_NAMED):
        if name is None:
            break
        definition = named.get(name.name.lower())
        if definition is None:
            return None
        order = order if order is not None else definition.args.get("order")
        spec = spec if spec is not None else definition.args.get("spec")
        name = definition.args.get("alias")
    return order, spec


RANGE_DATE = ("A RANGE frame given as an INTERVAL in days, hours, minutes or seconds can't order by a date, so "
              "nothing ran. Spark stops on it too ([DATATYPE_MISMATCH.RANGE_FRAME_INVALID_TYPE]). Order by a timestamp, such as CAST(d AS TIMESTAMP), "
              "or give the frame in days, such as RANGE BETWEEN 1 PRECEDING AND CURRENT ROW.")


def _interval_range(window: exp.Expression) -> bool:
    """Whether ``window`` is a RANGE frame with a bound in days or less (INTERVAL 1 DAY, INTERVAL '2' HOURS);
    Spark takes one in years or months (INTERVAL 1 MONTH) with a date."""
    spec = window.args.get("spec")
    if not isinstance(spec, exp.WindowSpec) or str(spec.args.get("kind") or "").upper() != "RANGE":
        return False
    units = [_interval_unit(spec.args.get(which)) for which in ("start", "end")]
    return any(u is not None and u[1] in _DAY_TIME for u in units)


def _no_date_order(window: exp.Expression) -> None:
    """An INTERVAL RANGE window, refused (RANGE_DATE) when its order is a date. The check reads only the
    order's type, which DuckDB settles when it binds the query; it sits outside the window, since DuckDB 2.0
    takes nothing volatile, such as ERROR, in a window's ORDER BY."""
    order = window.args.get("order")
    keys = [o.this for o in order.expressions] if isinstance(order, exp.Order) else []
    if not keys:
        return
    check = sqlglot.parse_one("CASE WHEN TYPEOF(fj_key) = 'DATE' THEN ERROR(fj_why) ELSE fj_window END", read="duckdb")
    next(c for c in check.find_all(exp.Column) if c.name == "fj_why").replace(exp.Literal.string(RANGE_DATE))
    next(c for c in check.find_all(exp.Column) if c.name == "fj_key").replace(keys[0].copy())
    check.meta.update(spark_sql_names.kept(window))
    window.replace(check)
    next(c for c in check.find_all(exp.Column) if c.name == "fj_window").replace(window)


def spark_window_results(statement: exp.Expression) -> exp.Expression:
    """``statement`` with the query's own row_number, rank, dense_rank and ntile windows giving an int, and
    a date refused as the order of an INTERVAL RANGE frame."""
    for window in list(statement.find_all(exp.Window)):
        if not window.meta.pop(_MINE, False):
            continue
        func = window.this
        inner = func.this if isinstance(func, (exp.IgnoreNulls, exp.RespectNulls)) else func
        if isinstance(inner, _INTS) and window is not statement and not (
                isinstance(window.parent, exp.Cast) and window.parent.to.is_type(exp.DataType.Type.INT)):
            new = exp.Cast(to=exp.DataType.build("INT"))
            new.meta.update(spark_sql_names.kept(window))
            window.replace(new)
            new.set("this", window)
    for window in list(statement.find_all(exp.Window)):
        if _interval_range(window) and window is not statement:
            _no_date_order(window)
    return statement


# The wrappers this engine puts around an aggregate (as DuckDB 1.5 and 2.0 write them back): F.collect_set and
# F.collect_list's COALESCE(... FILTER (...), []), F.expr's cast to DOUBLE (list_transform with kf_cast, or a CAST)
# (WR-195). Spark's .over(w) applies to the aggregate, so OVER goes inside them, after the call and its FILTER.
_NAME = re.compile(r'"?([A-Za-z_][A-Za-z0-9_]*)"?\s*\(')


@functools.lru_cache(maxsize=1)
def _aggregate_names() -> frozenset[str]:
    """DuckDB's aggregate functions, by lower-case name."""
    with duckdb.connect() as conn:
        rows = conn.execute("SELECT DISTINCT lower(function_name) FROM duckdb_functions() "
                            "WHERE function_type = 'aggregate'").fetchall()
    return frozenset(r[0] for r in rows)


def is_aggregate(node: exp.Expression) -> bool:
    """Whether ``node`` is an aggregate call: sqlglot's, or one it reads as a plain call (kurtosis_pop)."""
    return isinstance(node, exp.AggFunc) or (isinstance(node, exp.Anonymous)
                                             and node.name.lower() in _aggregate_names())


def _close(text: str, open_at: int) -> int:
    """The index just past the bracket that closes the one at ``open_at``, skipping quoted text; -1 if none."""
    depth, i, n = 0, open_at, len(text)
    while i < n:
        ch = text[i]
        if ch in "'\"":
            end = text.find(ch, i + 1)
            while end != -1 and text[end + 1:end + 2] == ch:  # a doubled quote inside the literal
                end = text.find(ch, end + 2)
            if end == -1:
                return -1
            i = end + 1
            continue
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def _first_aggregate(text: str, start: int = 0) -> tuple[int, int] | None:
    """(start, end) of the first aggregate call in ``text`` from ``start``, with its FILTER (...) if it has one."""
    names = _aggregate_names()
    for m in _NAME.finditer(text, start):
        if m.group(1).lower() not in names or (m.start() > 0 and (text[m.start() - 1].isalnum()
                                                                  or text[m.start() - 1] in "_.")):
            continue
        end = _close(text, m.end() - 1)
        if end == -1:
            return None
        rest = re.match(r"\s*FILTER\s*\(", text[end:], re.I)
        if rest:
            filtered = _close(text, end + rest.end() - 1)
            if filtered == -1:
                return None
            end = filtered
        return m.start(), end
    return None


def over_each(text: str, window: str) -> str | None:
    """``text`` with ``OVER (window)`` on each aggregate call in it, for this engine's own rewrite of one Spark
    aggregate into several (F.skewness's CASE over count, var_pop and skewness), or None if it has none (WR-1060)."""
    out, at = [], 0
    while (span := _first_aggregate(text, at)) is not None:
        out.append(f"{text[at:span[1]]} OVER ({window})")
        at = span[1]
    return "".join(out) + text[at:] if out else None


def over_wrapped(text: str, window: str, one_call: bool = False) -> str | None:
    """``text`` with ``OVER (window)`` put on the aggregate inside one of this engine's wrappers (_ours),
    or None when ``text`` isn't one: a bare aggregate takes OVER at its end, and anything else is left as it was.
    ``one_call`` says the notebook wrote one aggregate call (F.expr's Spark SQL, checked by check_over), so
    any wrapper around the only aggregate in ``text`` is this engine's, such as F.expr("count_if(x)")'s
    cast to BIGINT (WR-934)."""
    span = _first_aggregate(text)
    if span is None:
        return None
    start, end = span
    if end == len(text) or _first_aggregate(text, end) or not (
            one_call or _ours(text[:start], text[start:end], text[end:])):
        return None
    return f"{text[:end]} OVER ({window}){text[end:]}"


def _ours(prefix: str, call: str, suffix: str) -> bool:
    """Whether ``call`` sits in one of this engine's wrappers, whole: F.collect_set / F.collect_list's
    COALESCE(list(...) FILTER (...), []), F.count_if's CAST(COALESCE(count_if(...), 0) AS BIGINT), F.expr's kf_cast lambda, or its CAST to DOUBLE[]. A wrapper the notebook
    wrote itself (F.coalesce(F.sum(x), 0), .cast("string")) isn't one: Spark refuses those over a window
    (MISSING_GROUP_BY), so they keep the old text, which DuckDB refuses too."""
    # sql._own_lambda_names writes our kf_cast lambda as "=cast" (WR-385): both spellings are ours
    head, tail = prefix.lower(), suffix.lower().replace('"=cast"', "kf_cast")
    if head == "cast(coalesce(":  # F.count_if's 0 for no rows (WR-926: OVER went after the CAST, a parser error)
        return re.match(r'"?count_if"?\s*\(', call, re.I) is not None and tail == ", 0) as bigint)"
    if head == "coalesce(":
        return (_COLLECTED.match(call) is not None and re.search(r"\bfilter\s*\(", call, re.I) is not None
                and tail in (", main.list_value())", ", [])"))
    quantile = _QUANTILE.match(call) is not None
    if head == "list_transform(main.list_value(":
        return quantile and tail.startswith("), (lambda kf_cast:") and tail.endswith(_DOUBLE_TAILS)
    if head == "(list_transform([":
        return quantile and tail.startswith("], lambda kf_cast :") and tail.endswith(_DOUBLE_TAILS)
    if head == "cast(":
        return quantile and tail in (' as "double"[])', " as double[])")
    return False


# F.expr's cast to DOUBLE is put only on a quantile (median, percentile, percentile_cont), and ends in a plain CAST;
# a cast the notebook wrote has the same lambda but ends in TRY_CAST or another type (Fifth, WR-195)
_QUANTILE = re.compile(r'"?(?:median|quantile_cont|quantile)"?\s*\(', re.I)
_DOUBLE_TAILS = ('else cast(kf_cast as "double") end))[1]', "else cast(kf_cast as double) end))[1]")


_COLLECTED = re.compile(r'"?(?:list|array_agg)"?\s*\(', re.I)
