"""WR-743: ``DATE_BUCKET(datepart, number, date [, origin])`` on the local engine, as Microsoft Learn's page gives it.

The start of the bucket of ``number`` dateparts that holds ``date``, counted from ``origin`` (1900-01-01 00:00, a
Monday, when it's left out), with ``date``'s own type: Learn's examples give ``2020-04-13`` for ``WEEK, 1`` of
``2020-04-15 21:22:11`` and ``1999-12-08`` for ``DAY, 365`` of ``2000-01-01 01:01:01.111``. It runs as DuckDB's
``time_bucket`` with that origin. Every datepart Learn lists runs, by name or abbreviation (dayofyear and weekday are
day); ``number`` has to be a positive int (0 or less is T-SQL's error 9834), and a NULL argument gives NULL.

Refused by name, where Learn's page doesn't settle the answer or the local engine has no form of it: a ``date``
before its origin; month, quarter and year buckets from an origin that isn't the first of a month at midnight; a
``time`` or ``datetimeoffset`` date; an hour, minute, second or millisecond bucket of a ``date``. Text for ``date`` is
T-SQL's own error, and text for ``origin`` is refused with the cast to write. Each argument is read once.
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlglot import exp

from . import tsql_types

_NOT_YET = "This T-SQL can't be run on the local engine: "
_BOUND = "__kf_bucket"
_PARTS = {  # T-SQL's names and abbreviations: (DuckDB's interval function, its count per one datepart)
    **dict.fromkeys(("DAY", "DD", "D", "DAYOFYEAR", "DY", "Y", "WEEKDAY", "DW", "W"), ("TO_DAYS", 1)),
    **dict.fromkeys(("WEEK", "WK", "WW"), ("TO_DAYS", 7)),
    **dict.fromkeys(("MONTH", "MM", "M"), ("TO_MONTHS", 1)),
    **dict.fromkeys(("QUARTER", "QQ", "Q"), ("TO_MONTHS", 3)),
    **dict.fromkeys(("YEAR", "YY", "YYYY"), ("TO_MONTHS", 12)),
    **dict.fromkeys(("HOUR", "HH"), ("TO_HOURS", 1)),
    **dict.fromkeys(("MINUTE", "MI", "N"), ("TO_MINUTES", 1)),
    **dict.fromkeys(("SECOND", "SS", "S"), ("TO_SECONDS", 1)),
    **dict.fromkeys(("MILLISECOND", "MS"), ("TO_MILLISECONDS", 1)),
}
_TIME = (_NOT_YET + "DATE_BUCKET of a time or datetimeoffset value isn't mapped yet. Bucket a datetime2 "
         "(CAST(x AS datetime2)) and take its time.")
_UNKNOWN = (_NOT_YET + "DATE_BUCKET of a date, time or datetimeoffset value whose type the query doesn't show. "
            "Cast it, as CAST(x AS date) or CAST(x AS datetime2).")
_WIDTH = "Invalid bucket width value passed to DATE_BUCKET function. Only positive values are allowed."
_BEFORE = (_NOT_YET + "DATE_BUCKET of a date before its origin isn't mapped, because Microsoft Learn's page doesn't "
           "say which bucket that is. Give an origin on or before the earliest date (DATE_BUCKET(..., date, CAST('1753-01-01' AS datetime2))), "
           "or run it in a Fabric Warehouse.")
_MONTH_ORIGIN = (_NOT_YET + "DATE_BUCKET by month, quarter or year from an origin that isn't the first of a month at "
                 "midnight isn't mapped, because Microsoft Learn's page doesn't say where those buckets start. Use such an origin, or run it "
                 "in a Fabric Warehouse.")
T = exp.DataType.Type


def _error(message: str) -> exp.Expression:
    return exp.Anonymous(this="ERROR", expressions=[exp.Literal.string(message)])


def _column_kind(date: exp.Expression, column_types: Mapping[str, set[str]]) -> tuple[exp.DataType | None, bool]:
    """A column's type, from the tables the query reads: (``date`` for a DATE column, else None; whether the type is
    known). A time or time zone column is refused here, as when it's written."""
    if not isinstance(date, exp.Column):
        return None, False
    found = column_types.get(date.name.lower(), set())
    if len(found) != 1:  # not a column of a table we know, or one name with two types
        return None, False
    kind = next(iter(found))
    if kind == "DATE":
        return exp.DataType.build("DATE"), True
    if kind.startswith("TIMESTAMP") and "TIME ZONE" not in kind and kind != "TIMESTAMPTZ":
        return None, True
    raise ValueError(_TIME)


def date_bucket(args: list[exp.Expression], column_types: Mapping[str, set[str]] | None = None) -> exp.Expression:
    """``DATE_BUCKET(datepart, number, date [, origin])`` as DuckDB SQL. ``column_types`` is the read tables' columns,
    lower case, with their DuckDB types, so a DATE column buckets as a date."""
    if len(args) not in (3, 4):
        raise ValueError("The date_bucket function requires 3 to 4 arguments, so nothing ran (T-SQL stops on it too).")
    part, number, date = args[0], args[1], args[2]
    origin = args[3] if len(args) == 4 else None
    name = part.name.upper() if isinstance(part, (exp.Column, exp.Var, exp.Identifier)) and not part.args.get("table") \
        else ""
    if name not in _PARTS:
        raise ValueError(f"DATE_BUCKET doesn't take '{part.sql(dialect='tsql')}' as its datepart, so nothing ran (T-SQL "
                         "stops on it too). Use day, week, month, quarter, year, hour, minute, second or millisecond.")
    unit, per = _PARTS[name]
    for value, what in ((date, "date"), (origin, "origin")):
        if isinstance(value, exp.Literal) and value.is_string:
            if what == "date":
                raise ValueError("DATE_BUCKET takes a date or time value, not text, for its date, so nothing ran "
                                 "(T-SQL stops on it too). Cast it, as CAST('2024-01-01' AS datetime2).")
            raise ValueError(_NOT_YET + "DATE_BUCKET's origin can't be text, because it has to be the date's own "
                             "type. Cast it, as CAST('2024-01-01' AS datetime2).")
    if isinstance(number, exp.Literal) and not number.is_string and number.name.isdigit() and int(number.name) == 0 \
            or isinstance(number, exp.Neg):
        raise ValueError(_WIDTH)
    kind = tsql_types.written_type(date)
    origin_kind = tsql_types.written_type(origin) if origin is not None else None
    for k in (kind, origin_kind):
        if k is not None and k.this in (T.TIME, T.TIMESTAMPTZ):  # T.TIMESTAMPTZ is datetimeoffset
            raise ValueError(_TIME)
    known = kind is not None
    if kind is None:
        kind, known = _column_kind(date, column_types or {})
    if kind is not None and origin_kind is not None and kind.this != origin_kind.this:
        raise ValueError("DATE_BUCKET's date and origin have to be of one type, so nothing ran (T-SQL stops on it too).")
    is_date = kind is not None and kind.this == T.DATE
    if is_date and unit not in ("TO_DAYS", "TO_MONTHS"):
        raise ValueError(_NOT_YET + f"DATE_BUCKET by {name.lower()} of a date value isn't mapped, because a date has no "
                         "time. Bucket a "
                         "datetime2 (CAST(x AS datetime2)) instead.")

    x = {n: exp.column(n, table=_BOUND) for n in ("n", "d", "o")}
    fields = [exp.PropertyEQ(this=exp.to_identifier("n"), expression=exp.Cast(this=number.copy(),
                                                                                to=exp.DataType.build("INT"))),
              exp.PropertyEQ(this=exp.to_identifier("d"), expression=date.copy())]
    default_origin = exp.Cast(this=exp.Literal.string("1900-01-01"), to=exp.DataType.build("DATE" if is_date else
                                                                                          "TIMESTAMP"))
    fields.append(exp.PropertyEQ(this=exp.to_identifier("o"), expression=(origin or default_origin).copy()))
    width = exp.Anonymous(this=unit, expressions=[exp.Mul(this=x["n"].copy(), expression=exp.Literal.number(per))])
    bucket = exp.Anonymous(this="TIME_BUCKET", expressions=[width, x["d"].copy(), x["o"].copy()])
    ifs = [exp.If(this=exp.or_(*(exp.Is(this=v.copy(), expression=exp.Null()) for v in x.values())), true=exp.Null()),
           exp.If(this=exp.LTE(this=x["n"].copy(), expression=exp.Literal.number(0)), true=_error(_WIDTH)),
           exp.If(this=exp.LT(this=x["d"].copy(), expression=x["o"].copy()), true=_error(_BEFORE))]
    if not known:  # an expression or column of a type not known here: a date value would get a timestamp's answer
        typeof = exp.Anonymous(this="TYPEOF", expressions=[x["d"].copy()])
        a_timestamp = exp.and_(exp.Anonymous(this="STARTS_WITH", expressions=[typeof, exp.Literal.string("TIMESTAMP")]),
                               exp.Not(this=exp.Anonymous(this="CONTAINS", expressions=[
                                   typeof.copy(), exp.Literal.string("TIME ZONE")])))
        ifs.insert(1, exp.If(this=exp.Not(this=a_timestamp), true=_error(_UNKNOWN)))  # after the NULL check
    if unit == "TO_MONTHS" and origin is not None:
        o = exp.Cast(this=x["o"].copy(), to=exp.DataType.build("TIMESTAMP"))
        ifs.append(exp.If(this=exp.NEQ(this=o, expression=exp.Anonymous(this="DATE_TRUNC", expressions=[
            exp.Literal.string("month"), o.copy()])), true=_error(_MONTH_ORIGIN)))
    body = exp.Case(ifs=ifs, default=bucket)
    pack = exp.Anonymous(this="STRUCT_PACK", expressions=fields)
    bound: exp.Expression = exp.Bracket(this=exp.func("LIST_TRANSFORM", exp.Array(expressions=[pack]), exp.Lambda(
        this=body, expressions=[exp.to_identifier(_BOUND)])), expressions=[exp.Literal.number(1)], offset=1)
    # the date's own type on top, as T-SQL returns it, so CONVERT and the datetime passes read it
    return exp.Cast(this=bound, to=kind.copy()) if kind is not None else bound
