"""Edit rows in the SQL page's result grid, on a Fabric warehouse (editor parity S35, Preview).

A result can be edited only when the query that made it reads one base table of a Data warehouse with
plain column references (``editable``): no joins, grouping, DISTINCT, set operations, CTEs, subqueries
or expressions, so each grid column is one column of that table, resolved from the parsed query (an
alias never makes a write land on another column). A SQL analytics endpoint is read-only, and a
lakehouse table is never changed from the SQL page.

The page sends what changed, by the row's position in the result, never SQL. ``build`` writes the
statements from the parsed table, the person's key columns and the result's own values as the
warehouse returned them, read from the run's snapshot on this PC:

- Every value is a typed literal built as a sqlglot node: text as N'...' with quotes doubled, dates
  and times as CAST(N'...' AS DATE/DATETIME2(6)/TIME(6)), numbers checked as numbers. Names are
  bracket-quoted, ] doubled. Cell text is never pasted into SQL.
- An UPDATE matches its row by the key columns and by the old values of the columns it changes; a
  DELETE by the key and every column the grid read. A NULL old value matches with IS NULL. Values
  that can't be matched exactly as read (float and real, binary, times with a seventh digit or an
  offset the result didn't keep) are left out of the match, and the review says which.
- The run is a warehouse change (warehouse.py): checked, confirmed and run in one transaction, with
  each statement required to change exactly one row (``expect_one``), or nothing is kept.
"""

from __future__ import annotations

import datetime as dt
import decimal
import math
import re
from dataclasses import dataclass
from typing import Any

import pyarrow as pa
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

MAX_CHANGES = 200  # changed, deleted and added rows in one save
MAX_TEXT = 1_000_000  # characters in one new value

_NOT_PLAIN = (exp.Join, exp.Subquery, exp.Union, exp.Intersect, exp.Except, exp.Window, exp.AggFunc,
              exp.Group, exp.Having, exp.Distinct, exp.With, exp.Lateral, exp.Pivot, exp.Into)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?")
_INT = re.compile(r"[+-]?\d+")
_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")


@dataclass
class Source:
    """The one base table a result reads, and each result column's base column (None: not one)."""
    schema: str
    table: str
    columns: list[str | None]


def editable(query: str, names: list[str]) -> tuple[Source | None, str]:
    """The table a warehouse query's result can be edited in, or why it can't. ``names`` are the
    result's column names, in order."""
    try:
        parsed = sqlglot.parse(query, read="tsql")
    except (ParseError, sqlglot.errors.TokenError):
        return None, "The query couldn't be read, so its rows can't be traced back to a table."
    parsed = [p for p in parsed if p is not None]
    if len(parsed) != 1 or not isinstance(parsed[0], exp.Select):
        return None, "Edit rows needs a result from one SELECT."
    select = parsed[0]
    if any(select.find(kind) is not None for kind in _NOT_PLAIN):
        return None, "Edit rows needs a result from one table, with no joins, grouping, DISTINCT or subqueries."
    source = select.args.get("from_") or select.args.get("from")
    table = source.this if isinstance(source, exp.From) else None
    if not isinstance(table, exp.Table) or not table.name or table.args.get("catalog") is not None:
        return None, "Edit rows needs a result from one table of this warehouse."
    if table.name.startswith("#") or table.this.args.get("temporary") or table.this.args.get("global_") or table.this.args.get("global") or (table.db or "").lower() in ("sys", "information_schema", "queryinsights"):
        return None, "Only a table of your own can be edited, not a system view or a temp table."
    alias = table.alias_or_name.lower()
    columns: list[str | None] = []
    projections = select.expressions
    if len(projections) == 1 and isinstance(projections[0], exp.Star):
        columns = list(names)
    else:
        for p in projections:
            inner = p.this if isinstance(p, exp.Alias) else p
            if not isinstance(inner, exp.Column) or isinstance(inner.this, exp.Star):
                return None, "Edit rows needs every column of the result to be a column of the table, not an expression or *."
            if inner.table and inner.table.lower() not in (alias, table.name.lower()):
                return None, "Edit rows needs every column to come from the table the query reads."
            columns.append(inner.name)
    if len(columns) != len(names):
        return None, "The result's columns don't match the query, so its rows can't be traced back to the table."
    seen = [c.lower() for c in columns if c]
    if len(seen) != len(set(seen)):
        return None, "Edit rows needs each column of the table once in the result."
    return Source(table.db or "dbo", table.name, columns), ""


def _name(text: str) -> exp.Identifier:
    return exp.to_identifier(text, quoted=True)


def _column(text: str) -> exp.Column:
    return exp.Column(this=_name(text))


def matchable(field: pa.Field) -> bool:
    """Whether a value of this column can be matched exactly as the result holds it."""
    t = field.type
    if pa.types.is_floating(t) or pa.types.is_binary(t) or pa.types.is_large_binary(t):
        return False
    if pa.types.is_timestamp(t) or pa.types.is_time(t):
        from .frames import NOTE_KEY
        note = (field.metadata or {}).get(NOTE_KEY, b"")
        if pa.types.is_timestamp(t) and t.tz:
            return False  # a datetimeoffset, kept in UTC: its offset isn't known
        return not note  # a note says digits weren't kept (warehouse._time_note)
    return True


def editable_type(field: pa.Field) -> bool:
    """Whether a new value can be typed for this column."""
    t = field.type
    return not (pa.types.is_binary(t) or pa.types.is_large_binary(t) or pa.types.is_nested(t)
                or (pa.types.is_timestamp(t) and t.tz))


def _old(value: Any, field: pa.Field) -> exp.Expression:
    """A value as the result holds it, as a literal of its type."""
    t = field.type
    if isinstance(value, bool) or pa.types.is_boolean(t):
        return exp.Literal.number(1 if value else 0)
    if isinstance(value, int):
        return exp.Literal.number(value)
    if isinstance(value, decimal.Decimal):
        return exp.Literal.number(format(value, "f"))
    if isinstance(value, dt.datetime):
        return exp.Cast(this=exp.National(this=value.isoformat(sep=" ", timespec="microseconds")),
                        to=exp.DataType.build("DATETIME2(6)", dialect="tsql"))
    if isinstance(value, dt.date):
        return exp.Cast(this=exp.National(this=value.isoformat()), to=exp.DataType.build("DATE", dialect="tsql"))
    if isinstance(value, dt.time):
        return exp.Cast(this=exp.National(this=value.isoformat(timespec="microseconds")),
                        to=exp.DataType.build("TIME(6)", dialect="tsql"))
    return exp.National(this=str(value))


def new_value(text: Any, field: pa.Field) -> exp.Expression:
    """What a person typed for a column, as a literal of the column's type; ValueError says what's wrong."""
    name, t = field.name, field.type
    if text is None:
        return exp.Null()
    if not isinstance(text, str):
        raise ValueError(f"{name}: a value is text or null.")
    if len(text) > MAX_TEXT:
        raise ValueError(f"{name}: a value can be up to {MAX_TEXT:,} characters.")
    s = text.strip()
    if pa.types.is_boolean(t):
        if s.lower() not in ("true", "false", "1", "0"):
            raise ValueError(f"{name} takes true or false (1 or 0).")
        return exp.Literal.number(1 if s.lower() in ("true", "1") else 0)
    if pa.types.is_integer(t):
        if not _INT.fullmatch(s):
            raise ValueError(f"{name} takes a whole number, such as 42.")
        return exp.Literal.number(int(s))
    if pa.types.is_decimal(t) or pa.types.is_floating(t):
        if not _NUMBER.fullmatch(s):
            raise ValueError(f"{name} takes a number, such as 12.50.")
        if pa.types.is_decimal(t):
            d = decimal.Decimal(s)
            digits = d.as_tuple()
            scale = max(0, -int(digits.exponent)) if isinstance(digits.exponent, int) else 0
            whole = len(digits.digits) - scale + (max(0, digits.exponent) if isinstance(digits.exponent, int) else 0)
            if scale > t.scale or whole > t.precision - t.scale:
                raise ValueError(f"{name} holds up to {t.precision - t.scale} digits before the point and {t.scale} after it.")
            return exp.Literal.number(format(d, "f"))
        number = float(s)
        largest = 3.4028234663852886e38 if t.bit_width == 32 else 1.7976931348623157e308
        if not math.isfinite(number) or abs(number) > largest:
            kind = "real" if t.bit_width == 32 else "float"
            raise ValueError(f"{name} takes a {kind} number between -{largest:.7g} and {largest:.7g}.")
        return exp.Literal.number(repr(number))
    if pa.types.is_date(t):
        try:
            if not _DATE.fullmatch(s):
                raise ValueError
            dt.date.fromisoformat(s)
        except ValueError:
            raise ValueError(f"{name} takes a date written as 2026-12-31.") from None
        return exp.Cast(this=exp.National(this=s), to=exp.DataType.build("DATE", dialect="tsql"))
    if pa.types.is_timestamp(t):
        try:
            when = dt.datetime.fromisoformat(s)
            if when.tzinfo is not None:
                raise ValueError
        except ValueError:
            raise ValueError(f"{name} takes a date and time written as 2026-12-31 14:30:00.") from None
        return exp.Cast(this=exp.National(this=when.isoformat(sep=" ", timespec="microseconds")),
                        to=exp.DataType.build("DATETIME2(6)", dialect="tsql"))
    if pa.types.is_time(t):
        if not _TIME.fullmatch(s):
            raise ValueError(f"{name} takes a time written as 14:30:00.")
        return exp.Cast(this=exp.National(this=s), to=exp.DataType.build("TIME(6)", dialect="tsql"))
    if not editable_type(field):
        raise ValueError(f"{name} can't be edited here.")
    return exp.National(this=text)  # text as typed, with its spaces


def _match(column: str, value: Any, field: pa.Field) -> exp.Expression:
    col = _column(column)
    if value is None:
        return exp.Is(this=col, expression=exp.Null())
    return exp.EQ(this=col, expression=_old(value, field))


@dataclass
class Built:
    statements: list[str]
    lines: list[str]  # each change in words, for the review
    unmatched: list[str]  # columns left out of the match, with why


def _row_label(keys: list[str], row: dict[str, Any]) -> str:
    return ", ".join(f"{k} {row[k]}" for k in keys)


def build(source: Source, schema: pa.Schema, keys: list[str], changes: list[dict[str, Any]],
          rows: dict[int, dict[str, Any]]) -> Built:
    """The statements for ``changes`` ([{row, set: {column: text|None}}, {row, delete: true},
    {insert: {column: text|None}}]), with ``rows`` the result's rows they name, by position, as
    {result column name: value}. ValueError says what's wrong; nothing is built then."""
    if not isinstance(changes, list) or not changes:
        raise ValueError("There are no changes to save.")
    if len(changes) > MAX_CHANGES:
        raise ValueError(f"One save takes up to {MAX_CHANGES} changed rows, and this has {len(changes)}. "
                         f"Save the first {MAX_CHANGES}, then carry on.")
    names = schema.names
    base = {n: b for n, b in zip(names, source.columns, strict=True) if b}
    fields = {n: schema.field(i) for i, n in enumerate(names)}
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k in base for k in keys):
        raise ValueError("Choose key columns from the result's columns.")
    if len(set(keys)) != len(keys):
        raise ValueError("Pick each key column once.")
    for k in keys:
        if not matchable(fields[k]):
            raise ValueError(f"{k} can't be a key column: its values can't be matched exactly as read.")
    table = exp.Table(this=_name(source.table), db=_name(source.schema))
    statements: list[str] = []
    lines: list[str] = []
    unmatched = sorted({f"{n} ({_why(fields[n])})" for n in base if not matchable(fields[n])})
    seen: set[int] = set()
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Each change is a row to update, delete or add.")
        if "insert" in change:
            values = change["insert"]
            if not isinstance(values, dict) or not values or not all(c in base for c in values):
                raise ValueError("A new row names columns of the result.")
            cols = [c for c in names if c in values]
            insert = exp.Insert(this=exp.Schema(this=table.copy(), expressions=[_name(base[c]) for c in cols]),
                              expression=exp.Values(expressions=[exp.Tuple(expressions=[new_value(values[c], fields[c]) for c in cols])]))
            statements.append(insert.sql("tsql"))
            lines.append("Add a row: " + ", ".join(f"{c} {_shown(values[c])}" for c in cols))
            continue
        at = change.get("row")
        if not isinstance(at, int) or isinstance(at, bool) or at not in rows:
            raise ValueError("A change names a row of the result that isn't there. Run the query again.")
        if at in seen:
            raise ValueError("Each row of the result is changed once per save.")
        seen.add(at)
        row = rows[at]
        key_match = [_match(base[k], row[k], fields[k]) for k in keys]
        if change.get("delete") is True:
            rest = [_match(base[n], row[n], fields[n]) for n in names if n in base and n not in keys and matchable(fields[n])]
            delete = exp.Delete(this=table.copy(), where=exp.Where(this=exp.and_(*key_match, *rest)))
            statements.append(delete.sql("tsql"))
            lines.append(f"Delete the row with {_row_label(keys, row)}")
            continue
        sets = change.get("set")
        if not isinstance(sets, dict) or not sets or not all(c in base for c in sets):
            raise ValueError("An edited row changes columns of the result.")
        if any(c in keys for c in sets):
            raise ValueError("Key columns can't be edited because they say which row to change.")
        assignments = [exp.EQ(this=_column(base[c]), expression=new_value(v, fields[c])) for c, v in sets.items()]
        old = [_match(base[c], row[c], fields[c]) for c in sets if matchable(fields[c])]
        update = exp.Update(this=table.copy(), expressions=assignments, where=exp.Where(this=exp.and_(*key_match, *old)))
        statements.append(update.sql("tsql"))
        lines.append(f"Row with {_row_label(keys, row)}: "
                     + "; ".join(f"{c} {_shown(row[c])} → {_shown(v)}" for c, v in sets.items()))
    return Built(statements, lines, unmatched)


def _why(field: pa.Field) -> str:
    t = field.type
    if pa.types.is_floating(t):
        return "float values can't be matched exactly"
    if pa.types.is_binary(t) or pa.types.is_large_binary(t):
        return "binary"
    return "the result didn't keep every digit or the offset"


def _shown(value: Any) -> str:
    if value is None:
        return "NULL"
    text = str(value)
    return text if len(text) <= 60 else text[:57] + "..."
