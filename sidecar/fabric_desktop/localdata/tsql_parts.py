"""WR-740: ``DATETIME2FROMPARTS`` and ``SMALLDATETIMEFROMPARTS`` on the local engine, as T-SQL builds them.

Both run in a Fabric Warehouse and its SQL analytics endpoint (Microsoft Learn lists both there). Each part is
checked as T-SQL checks it: a part that isn't valid (month 13, 30 February, hour 24, second 60, fractions too
many for the precision) stops the query with T-SQL's words, where DuckDB would carry hour 24 into the next day.
A NULL part gives NULL. ``DATETIME2FROMPARTS``'s precision has to be a whole number from 0 to 7 written in the
query, as T-SQL needs; with precision 7 the fractions are hundreds of nanoseconds, and times here keep
microseconds, so 7 runs only with fractions written in the query that end in 0. ``SMALLDATETIMEFROMPARTS``
builds a time from 1900-01-01 to 2079-06-06 23:59, smalldatetime's range.

The result is a cast to the T-SQL type, ``datetime2(precision)`` or ``smalldatetime``, so the passes that read
types (CONVERT to text, DATEADD, comparisons) take it as T-SQL does.
"""

from __future__ import annotations

from collections.abc import Callable

from sqlglot import exp

from . import tsql_clock, tsql_datebucket, tsql_grouping, tsql_isdate, tsql_math, tsql_soundex, tsql_uniques

_NOT_YET = "This T-SQL can't be run on the local engine: "
_ARGUMENTS = {"DATETIME2FROMPARTS": 8, "SMALLDATETIMEFROMPARTS": 5}


def _invalid(kind: str) -> exp.Expression:
    return exp.Anonymous(this="error", expressions=[exp.Literal.string(
        f"Cannot construct data type {kind}, some of the arguments have values which are not valid.")])


def _outside(value: exp.Expression, low: int | exp.Expression, high: int | exp.Expression) -> exp.Condition:
    low_node = exp.Literal.number(low) if isinstance(low, int) else low
    high_node = exp.Literal.number(high) if isinstance(high, int) else high
    return exp.or_(exp.LT(this=value.copy(), expression=low_node), exp.GT(this=value.copy(), expression=high_node))


def _date_parts(year: exp.Expression, month: exp.Expression, day: exp.Expression, first_year: int) -> exp.Condition:
    """True when year, month and day aren't a date T-SQL has (year from first_year to 9999)."""
    last_day = exp.Anonymous(this="DAY", expressions=[exp.Anonymous(this="LAST_DAY", expressions=[
        exp.Anonymous(this="MAKE_DATE", expressions=[year.copy(), month.copy(), exp.Literal.number(1)])])])
    # The day's check reads MAKE_DATE only once year and month are known good (CASE stops at the first true WHEN).
    return exp.Case(ifs=[exp.If(this=exp.or_(_outside(year, first_year, 9999), _outside(month, 1, 12)),
                                true=exp.true())],
                    default=_outside(day, 1, last_day))


_BOUND = "__kf_parts"  # the lambda's name for the parts, each read once


def _built(kind: exp.DataType, args: list[exp.Expression],
           build: Callable[[list[exp.Expression]], tuple[exp.Condition, exp.Expression]]) -> exp.Expression:
    """NULL when any part is NULL, T-SQL's error when a part isn't valid, else the value, cast to ``kind``.

    Each part is cast to int, as T-SQL takes it, and read once, bound in a struct as LIST_TRANSFORM([STRUCT_PACK(a := ...)],
    __kf_parts -> ...)[1], and ``build(parts)`` gets __kf_parts.a and so on to copy freely: so nested calls grow the
    SQL by their own size, not by a multiple of it."""
    names = "abcdefgh"[:len(args)]
    pack = exp.Anonymous(this="STRUCT_PACK", expressions=[
        exp.PropertyEQ(this=exp.to_identifier(n), expression=exp.Cast(this=a.copy(), to=exp.DataType.build("INT")))
        for n, a in zip(names, args, strict=True)])
    parts: list[exp.Expression] = [exp.column(n, table=_BOUND) for n in names]
    invalid, value = build(parts)
    is_null = exp.or_(*(exp.Is(this=part.copy(), expression=exp.Null()) for part in parts))
    body = exp.Case(ifs=[exp.If(this=is_null, true=exp.Null()),
                         exp.If(this=invalid, true=_invalid(_TYPE_NAMES[kind.this]))], default=value)
    bound = exp.Bracket(this=exp.func("LIST_TRANSFORM", exp.Array(expressions=[pack]), exp.Lambda(
        this=body, expressions=[exp.to_identifier(_BOUND)])), expressions=[exp.Literal.number(1)], offset=1)
    # One cast on top, so the passes that read a value's type (CONVERT to text) find it
    return exp.Cast(this=bound, to=kind)


_TYPE_NAMES = {exp.DataType.Type.DATETIME2: "datetime2", exp.DataType.Type.SMALLDATETIME: "smalldatetime",
               exp.DataType.Type.DATETIME: "datetime"}


def _datetime2(args: list[exp.Expression]) -> exp.Expression:
    fractions, precision = args[6], args[7]
    if not (isinstance(precision, exp.Literal) and not precision.is_string and precision.name.isdigit()
            and int(precision.name) <= 7):
        raise ValueError("DATETIME2FROMPARTS's precision has to be a whole number from 0 to 7 written in the query, "
                         "so nothing ran (T-SQL stops on it too).")
    places = int(precision.name)
    written = isinstance(fractions, exp.Literal) and not fractions.is_string and fractions.name.isdigit()
    if places == 7 and not (written and int(fractions.name) % 10 == 0):
        raise ValueError(_NOT_YET + "DATETIME2FROMPARTS with precision 7 needs fractions written in the query that "
                         "end in 0: times here keep microseconds. A Fabric Warehouse keeps datetime2 to 6 digits, so "
                         "precision 6 gives the same value there.")
    def build(parts: list[exp.Expression]) -> tuple[exp.Condition, exp.Expression]:
        year, month, day, hour, minute, seconds, fraction = parts
        micros: exp.Expression = (exp.Div(this=fraction.copy(), expression=exp.Literal.number(10)) if places == 7 else
                                  exp.Mul(this=fraction.copy(), expression=exp.Literal.number(10 ** (6 - places))))
        invalid = exp.or_(_date_parts(year, month, day, 1), _outside(hour, 0, 23), _outside(minute, 0, 59),
                          _outside(seconds, 0, 59), _outside(fraction, 0, 10 ** places - 1))
        stamp = exp.Add(this=exp.Anonymous(this="MAKE_TIMESTAMP", expressions=[
            year.copy(), month.copy(), day.copy(), hour.copy(), minute.copy(), seconds.copy()]),
            expression=exp.Anonymous(this="TO_MICROSECONDS", expressions=[
                exp.Cast(this=micros, to=exp.DataType.build("BIGINT"))]))
        return invalid, stamp
    return _built(exp.DataType.build(f"DATETIME2({places})", dialect="tsql"), args[:7], build)


def _smalldatetime(args: list[exp.Expression]) -> exp.Expression:
    def build(parts: list[exp.Expression]) -> tuple[exp.Condition, exp.Expression]:
        year, month, day, hour, minute = parts
        stamp = exp.Anonymous(this="MAKE_TIMESTAMP", expressions=[
            year.copy(), month.copy(), day.copy(), hour.copy(), minute.copy(), exp.Literal.number(0)])
        # smalldatetime ends at 2079-06-06 23:59: a later day that year and month is past it
        past_end = exp.and_(exp.EQ(this=year.copy(), expression=exp.Literal.number(2079)), exp.or_(
            exp.GT(this=month.copy(), expression=exp.Literal.number(6)),
            exp.and_(exp.EQ(this=month.copy(), expression=exp.Literal.number(6)),
                     exp.GT(this=day.copy(), expression=exp.Literal.number(6)))))
        invalid = exp.or_(_date_parts(year, month, day, 1900),
                          exp.GT(this=year.copy(), expression=exp.Literal.number(2079)),
                          past_end, _outside(hour, 0, 23), _outside(minute, 0, 59))
        return invalid, stamp
    return _built(exp.DataType.build("SMALLDATETIME", dialect="tsql"), args, build)


def _datetime(parts_node: exp.TimestampFromParts) -> exp.Expression:
    """WR-744: DATETIMEFROMPARTS, a datetime from 1753-01-01 to 9999-12-31, its milliseconds 0 to 998 (999 is refused
    by name at run time: see tsql_clock). The cast on top rounds it to 1/300 of a second, as a datetime is."""
    args = [parts_node.args.get(k) for k in ("year", "month", "day", "hour", "min", "sec", "milli")]
    if any(a is None for a in args):
        raise ValueError("The datetimefromparts function requires 7 argument(s), so nothing ran "
                         "(T-SQL stops on it too).")

    def build(parts: list[exp.Expression]) -> tuple[exp.Condition, exp.Expression]:
        year, month, day, hour, minute, seconds, milli = parts
        invalid = exp.or_(_date_parts(year, month, day, 1753), _outside(hour, 0, 23), _outside(minute, 0, 59),
                          _outside(seconds, 0, 59), _outside(milli, 0, 999))
        stamp = exp.Add(this=exp.Anonymous(this="MAKE_TIMESTAMP", expressions=[
            year.copy(), month.copy(), day.copy(), hour.copy(), minute.copy(), seconds.copy()]),
            expression=exp.Anonymous(this="TO_MILLISECONDS", expressions=[
                exp.Cast(this=milli.copy(), to=exp.DataType.build("BIGINT"))]))
        refused = exp.Anonymous(this="error", expressions=[exp.Literal.string(tsql_clock.MILLISECONDS_999)])
        value = exp.Case(ifs=[exp.If(this=exp.EQ(this=milli.copy(), expression=exp.Literal.number(999)),
                                     true=refused)], default=stamp)
        return invalid, value
    return _built(exp.DataType.build("DATETIME", dialect="tsql"), [a for a in args if a is not None], build)


_LAMBDA_PREFIX = "__kf_"  # how the lambda names (__kf_parts, __kf_isdate, __kf_soundex, __kf_bucket) start
_NAMES = (*_ARGUMENTS, "ISDATE", "DATE_BUCKET", "DATETIMEFROMPARTS")


def _read_columns(tree: exp.Expression, columns: dict[str, dict[str, dict[str, str]]] | None) -> dict[str, set[str]]:
    """Each column of the tables ``tree`` reads (from ``columns``, as translate takes them), lower case, with the
    DuckDB types it has in those tables, upper case; a name a CTE or derived table also defines is left out."""
    read = {((t.db or "dbo").lower(), t.name.lower()) for t in tree.find_all(exp.Table)}
    found: dict[str, set[str]] = {}
    for schema, tables in (columns or {}).items():
        for table, cols in tables.items():
            if (schema.lower(), table.lower()) in read:  # only the tables this query reads
                for name, kind in cols.items():
                    found.setdefault(str(name).lower(), set()).add(str(kind).upper())
    # A name a CTE or derived table defines may have another type than the base column of that name
    inner = list(tree.find_all(exp.CTE, exp.Subquery))
    defined = {a.alias.lower() for n in inner for a in n.find_all(exp.Alias) if a.alias}
    defined |= {c.name.lower() for t in tree.find_all(exp.TableAlias) for c in t.columns}
    return {name: kinds for name, kinds in found.items() if name not in defined}


def _guard_lambda_names(tree: exp.Expression, columns: dict[str, dict[str, dict[str, str]]] | None) -> None:
    """Refuse by name when a name the query reads, or a column of a table it may read, starts like a rewrite's lambda
    name: DuckDB reads a column of that name before the lambda's own, which would change the answer."""
    if not (tree.find(exp.Soundex, exp.TimestampFromParts, *tsql_math.CHECKED)  # WR-747: the math checks bind too
            or any(c.name.upper() in _NAMES for c in tree.find_all(exp.Anonymous))):
        return
    names = {i.name.lower() for i in tree.find_all(exp.Identifier)} | set(_read_columns(tree, columns))
    clash = sorted(n for n in names if n.startswith(_LAMBDA_PREFIX))
    if clash:
        raise ValueError(_NOT_YET + f"a column named {clash[0]} next to a T-SQL date, math or SOUNDEX function, because names "
                         f"starting {_LAMBDA_PREFIX} are kept for the local engine's own use. Rename the column "
                         "(or select it AS another name in a view), or run it in a Fabric Warehouse.")


def rewrite(tree: exp.Expression, columns: dict[str, dict[str, dict[str, str]]] | None = None) -> None:
    """Each ``DATETIME2FROMPARTS``, ``SMALLDATETIMEFROMPARTS``, ``ISDATE`` (tsql_isdate) and ``SOUNDEX``
    (tsql_soundex) and ``DATE_BUCKET`` (tsql_datebucket) call in ``tree`` as DuckDB runs it, inner first;
    ``DIFFERENCE`` is refused with its reason. A call on a schema's own function (``dbo.DATETIME2FROMPARTS(...)``) is
    left alone. ``columns`` is the tables' columns, as translate takes them, for the lambda-name guard and
    DATE_BUCKET's column types."""
    _guard_lambda_names(tree, columns)
    types = _read_columns(tree, columns)
    tsql_grouping.rewrite(tree)  # WR-746: GROUPING is a tinyint, GROUPING_ID an int
    tsql_uniques.rewrite(tree, types)  # WR-749: APPROX_COUNT_DISTINCT counts exactly; a GUID as text is upper case
    tsql_clock.clocks(tree)  # WR-744: GETDATE() and the rest as their T-SQL types
    tsql_clock.date_parts(tree, types)  # WR-744: YEAR, MONTH and DAY of a time
    for parts in reversed(list(tree.find_all(exp.TimestampFromParts))):  # WR-744: DATETIMEFROMPARTS
        if parts.args.get("milli") is not None:
            parts.replace(_datetime(parts))
    for sound in reversed(list(tree.find_all(exp.Soundex))):  # WR-742: sqlglot reads SOUNDEX as its own node
        sound.replace(tsql_soundex.soundex(sound.this))
    for call in reversed(list(tree.find_all(exp.Anonymous))):
        name = call.name.upper()
        if isinstance(call.parent, exp.Dot):
            continue
        if name == "DATE_BUCKET":  # WR-743
            call.replace(tsql_datebucket.date_bucket(list(call.expressions), types))
            continue
        if name == "DIFFERENCE":  # WR-742: refused with the reason and an alternative
            raise ValueError(tsql_soundex.DIFFERENCE)
        if name == "ISDATE":  # WR-741
            if len(call.expressions) != 1:
                raise ValueError("The isdate function requires 1 argument(s), so nothing ran (T-SQL stops on it too).")
            call.replace(tsql_isdate.isdate(call.expressions[0]))
            continue
        if name not in _ARGUMENTS:
            continue
        args = list(call.expressions)
        if len(args) != _ARGUMENTS[name]:
            raise ValueError(f"The {name.lower()} function requires {_ARGUMENTS[name]} argument(s), so nothing ran "
                             "(T-SQL stops on it too).")
        call.replace(_datetime2(args) if name == "DATETIME2FROMPARTS" else _smalldatetime(args))
