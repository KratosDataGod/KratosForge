"""WR-741: ``ISDATE`` on the local engine with T-SQL's rules, as a Fabric Warehouse runs it (us_english, DATEFORMAT
mdy, two-digit years from 1950 to 2049).

``ISDATE(text)`` is 1 when T-SQL reads the text as a ``datetime`` and 0 when it doesn't (Microsoft Learn's ISDATE and
datetime pages): numeric dates in mdy, ymd or myd order with ``/``, ``-`` or ``.``; month names (``Apr 15 1996``,
``15 April, 96``, ``1996 APR``) where a missing day is the 1st; ISO 8601 (``2004-05-23T14:25:10.487``) and unseparated
``yyyyMMdd``; each with or without a time (``14:30``, ``14:30:20.997``, ``14:30:20:997``, ``4 PM``), or a time alone.
A date before 1753 (which only datetime2 can hold), a day the month doesn't have, more than three digits of a second
(.0000), a time past 23:59:59.998 on 9999-12-31 (it rounds past the end), and text mixing a date with other letters
(``1995-10-1a``) are 0. ``NULL`` is 0, a ``datetime`` or ``smalldatetime`` 1, and a number, bit or binary value is
refused by name (Learn's page says both 0 and that it's read as text).

Text of a shape these rules don't settle (``4/15`` with no year, a year alone, two different separators) stops the
query with a message naming ISDATE, so it never answers 0 or 1 where a warehouse might answer the other. A ``date``,
``time`` or ``datetime2`` argument is refused by name: Learn's page says both that it isn't allowed and that it gives 0.

How: each shape is a regular expression with DuckDB's strptime format for it, which checks the calendar. The argument,
and each value read from it, is bound once in a one-item list's lambda, so the SQL grows by a fixed size per call.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

from . import tsql_types

_NOT_YET = "This T-SQL can't be run on the local engine: "
_VAR = "__kf_isdate"  # the lambda's name for the text, read once
_UNSURE = ("This T-SQL can't be run on the local engine: ISDATE can't tell here whether a value is a date in a "
           "Fabric Warehouse (a shape such as a month and day without a year, a year alone, or mixed separators). "
           "Run it in a Fabric Warehouse, or test the value with TRY_CONVERT and a style.")
_DATE_TIME = "Argument data type {} is invalid for argument 1 of isdate function."
# Learn's table says a number is 0, and its argument says anything that converts to text, which makes 20080415 a date
_NUMBER = (_NOT_YET + "ISDATE of a number or other value that isn't text: Microsoft Learn's page says both that it "
           "gives 0 and that it's read as text. Convert it to text first (CONVERT(varchar(30), x)).")

_MONTHS = ("JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUNE?|JULY?|AUG(?:UST)?|SEP(?:TEMBER)?|"
           "OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?")
_M = f"(?:{_MONTHS})"
_D, _Y4, _Y2 = "[0-9]{1,2}", "[0-9]{4}", "[0-9]{2}"
# ISO 8601 with its T: the T becomes a space and the rest reads as ymd and a time
_ISO_T = "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]+)?$"
# The text: an optional date, then an optional time (with a colon, or an hour with AM or PM)
_SPLIT = "^(.*?) ?((?:[0-9]{1,2}:[0-9:.]* ?(?:AM|PM)?|[0-9]{1,2} ?(?:AM|PM)))?$"
# (shape of the date, strptime's format). Numeric dates have one separator, made / first; month names their three
# letters. A two-digit year (%y) is moved into 1950 to 2049 below, T-SQL's two digit year cutoff.
_DATES = [
    (f"^{_D}/{_D}/{_Y4}$", "%m/%d/%Y"),  # mdy, Fabric's DATEFORMAT
    (f"^{_D}/{_D}/{_Y2}$", "%m/%d/%y"),
    (f"^{_Y4}/{_D}/{_D}$", "%Y/%m/%d"),  # a four-digit year first is ymd
    (f"^{_D}/{_Y4}/{_D}$", "%m/%Y/%d"),  # and in the middle myd
    ("^[0-9]{8}$", "%Y%m%d"),
    (f"^{_M} {_D} {_Y4}$", "%b %d %Y"),  # Learn's alphabetical forms, commas left out
    (f"^{_M} {_Y4}$", "%b %Y"),
    (f"^{_M} {_D} {_Y2}$", "%b %d %y"),
    (f"^{_M} {_Y4} {_D}$", "%b %Y %d"),
    (f"^{_D} {_M} {_Y4}$", "%d %b %Y"),
    (f"^{_D} {_M} {_Y2}$", "%d %b %y"),
    (f"^{_D} {_Y4} {_M}$", "%d %Y %b"),
    (f"^{_D} {_Y2} {_M}$", "%d %y %b"),
    (f"^{_Y4} {_M}$", "%Y %b"),
    (f"^{_Y4} {_M} {_D}$", "%Y %b %d"),
    (f"^{_Y4} {_D} {_M}$", "%Y %d %b"),
]
_H12 = "(?:0?[1-9]|1[0-2])"
_TIMES = [  # (shape of the time, spaces before AM/PM left out; strptime's format)
    ("^[0-9]{1,2}:[0-9]{1,2}$", "%H:%M"),
    ("^[0-9]{1,2}:[0-9]{1,2}:[0-9]{1,2}$", "%H:%M:%S"),
    ("^[0-9]{1,2}:[0-9]{1,2}:[0-9]{1,2}[.][0-9]{0,3}$", "%H:%M:%S.%g"),
    ("^[0-9]{1,2}:[0-9]{1,2}:[0-9]{1,2}:[0-9]{3}$", "%H:%M:%S:%g"),  # a colon's fraction is milliseconds
    (f"^{_H12}(?:AM|PM)$", "%I%p"),
    (f"^{_H12}:[0-9]{{1,2}}(?:AM|PM)$", "%I:%M%p"),
    (f"^{_H12}:[0-9]{{1,2}}:[0-9]{{1,2}}(?:AM|PM)$", "%I:%M:%S%p"),
    (f"^{_H12}:[0-9]{{1,2}}:[0-9]{{1,2}}[.][0-9]{{0,3}}(?:AM|PM)$", "%I:%M:%S.%g%p"),
]


def _q(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _let(value: str, name: str, body: str) -> str:
    """``body`` with ``value`` read once as ``name`` (a one-item list's lambda), so a long value isn't copied."""
    return f"LIST_TRANSFORM([{value}], {name} -> {body})[1]"


def _body() -> str:
    t, p, v = f"{_VAR}_t", f"{_VAR}_p", f"{_VAR}_v"
    unsure = f"error({_q(_UNSURE)})"
    # the date with one separator made /, commas left out and month names cut to three letters
    seps = f"regexp_replace({p}.d, '[^/.-]', '', 'g')"
    numeric = f"(CASE WHEN {seps} IN ('//', '--', '..') THEN regexp_replace({p}.d, '[.-]', '/', 'g') ELSE {p}.d END)"
    date = f"trim(regexp_replace(replace({numeric}, ',', ' '), ' +', ' ', 'g'))"
    date = f"regexp_replace({date}, '([A-Z]{{3}})[A-Z]*', '\\1', 'g')"
    clock = f"replace({p}.tm, ' ', '')"
    dates = " ".join(
        f"WHEN regexp_full_match({p}.d2, {_q(shape)}) THEN "
        + (f"(CASE WHEN year(try_strptime({p}.d2, '{fmt}')) >= 2050 THEN try_strptime({p}.d2, '{fmt}') "
           f"- INTERVAL 100 YEAR ELSE try_strptime({p}.d2, '{fmt}') END)" if "%y" in fmt
           else f"try_strptime({p}.d2, '{fmt}')")
        for shape, fmt in _DATES)
    shape_d = " OR ".join(f"regexp_full_match({p}.d2, {_q(shape)})" for shape, _ in _DATES)
    times = " ".join(f"WHEN regexp_full_match({p}.c, {_q(shape)}) THEN try_strptime('2000-01-01 ' || {p}.c, "
                     f"'%Y-%m-%d {fmt}')" for shape, fmt in _TIMES)
    shape_t = " OR ".join(f"regexp_full_match({p}.c, {_q(shape)})" for shape, _ in _TIMES)
    values = (f"STRUCT_PACK(d := {p}.d2, c := {p}.c, known := ({p}.d2 = '' OR {shape_d}) AND ({p}.c = '' OR {shape_t}), "
              f"day := CASE WHEN {p}.d2 = '' THEN DATE '1900-01-01' ELSE CAST((CASE {dates} END) AS DATE) END, "
              f"clock := CASE WHEN {p}.c = '' THEN TIMESTAMP '2000-01-01' ELSE (CASE {times} END) END)")
    split = (f"STRUCT_PACK(d2 := {date}, c := {clock})")
    check = (f"CASE WHEN regexp_matches({v}.c, '[.][0-9]{{4,}}') THEN 0 "  # Learn: more than 3 digits of a second
             f"WHEN NOT {v}.known THEN {unsure} "
             f"WHEN {v}.day IS NULL OR {v}.clock IS NULL OR year({v}.day) < 1753 THEN 0 "
             # 23:59:59.999 rounds to the next day, past 9999-12-31 (.998 rounds down to .997)
             f"WHEN {v}.day = DATE '9999-12-31' AND {v}.clock >= TIMESTAMP '2000-01-01 23:59:59.999' THEN 0 "
             "ELSE 1 END")
    parts = f"regexp_extract({t}, {_q(_SPLIT)}, ['d', 'tm'])"
    words = f"regexp_replace({t}, '{_MONTHS}|AM|PM', '', 'g')"
    iso = f"(CASE WHEN regexp_full_match({_VAR}, {_q(_ISO_T)}) THEN replace({_VAR}, 'T', ' ') ELSE {_VAR} END)"
    return _let(iso, t, f"CASE WHEN {t} IS NULL OR {t} = '' THEN 0 "
            # a character no date or time has, or a letter that isn't a month, AM or PM: 0 (Learn: 1995-10-1a)
            f"WHEN regexp_matches({t}, '[{{}}\\t]') THEN {unsure} "  # an ODBC escape or a tab: not settled
            f"WHEN regexp_matches({t}, '[^0-9A-Z /.,:-]') THEN 0 "
            f"WHEN regexp_matches({words}, '[A-Z]') THEN 0 "
            f"WHEN NOT regexp_matches({t}, '[0-9]') THEN 0 "
            f"ELSE {_let(_let(_let(parts, p, split), p, values), v, check)} END")


@__import__("functools").cache
def _template() -> exp.Expression:
    return sqlglot.parse_one(f"SELECT {_body()}", read="duckdb").expressions[0]


def isdate(value: exp.Expression) -> exp.Expression:
    """``ISDATE(value)`` as DuckDB SQL."""
    kind = tsql_types.written_type(value)
    if kind is not None and kind.this in (exp.DataType.Type.DATETIME, exp.DataType.Type.SMALLDATETIME):
        return exp.Case(ifs=[exp.If(this=exp.Is(this=value.copy(), expression=exp.Null()), true=exp.Literal.number(0))],
                        default=exp.Literal.number(1))
    if kind is not None and kind.is_type(*exp.DataType.TEMPORAL_TYPES):
        raise ValueError(_DATE_TIME.format(kind.sql(dialect="tsql").lower()) + " Nothing ran (T-SQL stops on it too).")
    x = exp.column(f"{_VAR}_x")  # the argument, read once
    text = exp.Cast(this=x.copy(), to=exp.DataType.build("VARCHAR"))
    normal = exp.Trim(this=exp.Anonymous(this="REGEXP_REPLACE", expressions=[
        exp.Upper(this=text), exp.Literal.string(" +"), exp.Literal.string(" "), exp.Literal.string("g")]))
    kind_of = exp.func("TYPEOF", x.copy())
    body = exp.Case(ifs=[
        exp.If(this=exp.Is(this=x.copy(), expression=exp.Null()), true=exp.Literal.number(0)),
        exp.If(this=exp.EQ(this=kind_of.copy(), expression=exp.Literal.string("VARCHAR")),
               true=_bind(normal, _VAR, _template().copy())),
        exp.If(this=exp.func("REGEXP_MATCHES", kind_of.copy(), exp.Literal.string("^(DATE|TIME|TIMESTAMP)")),
               true=exp.func("ERROR", exp.Literal.string(
                   _NOT_YET + "ISDATE of a date, time or datetime2 value: Microsoft Learn's page says both that it "
                   "isn't allowed and that it gives 0. Test the text it came from instead.")))],
        default=exp.func("ERROR", exp.Literal.string(_NUMBER)))
    return _bind(value, f"{_VAR}_x", body)


def _bind(value: exp.Expression, name: str, body: exp.Expression) -> exp.Expression:
    """``body`` with ``value`` read once as ``name``: LIST_TRANSFORM([value], name -> body)[1]."""
    return exp.Bracket(this=exp.func("LIST_TRANSFORM", exp.Array(expressions=[value.copy()]), exp.Lambda(
        this=body, expressions=[exp.to_identifier(name)])), expressions=[exp.Literal.number(1)], offset=1)
