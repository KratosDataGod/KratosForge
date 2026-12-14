"""WR-744: date parts and the current time on the local engine, as T-SQL gives them.

All of these run in a Fabric Warehouse and its SQL analytics endpoint (Microsoft Learn lists each there).

- ``GETDATE()``, ``CURRENT_TIMESTAMP`` and ``GETUTCDATE()`` are a ``datetime``: to 1/300 of a second (.000, .003,
  .007), written with three digits (Learn's GETDATE page shows ``2007-04-30 13:10:02.047``). ``SYSDATETIME()``
  and ``SYSUTCDATETIME()`` are a ``datetime2(7)``, written with seven digits. A warehouse's clock is UTC, and the
  project runs in UTC, so the UTC forms give the same time. Each is a cast to its T-SQL type, so the passes that
  read types (CONVERT to text, DATEADD, + a number) take it as T-SQL does; before, GETUTCDATE() and
  SYSUTCDATETIME() inside another call were left unmapped.
- ``DATETIMEFROMPARTS`` builds a ``datetime``. A part that isn't valid (month 13, 30 February, hour 24, a year
  before 1753, 1000 milliseconds) stops with T-SQL's words, where DuckDB carried hour 24 into the next day; a NULL
  part gives NULL. 999 milliseconds is refused by name: a datetime rounds it into the next second, and Learn's
  page doesn't say whether DATETIMEFROMPARTS gives that or stops.
- ``YEAR``, ``MONTH`` and ``DAY`` of a ``time`` give 1900, 1 and 1 (Learn: "If date only contains a time part,
  the return value is 1900, the base year"), where DuckDB stopped with its own cast error.
"""

from __future__ import annotations

from sqlglot import exp

from . import tsql_types

_NOT_YET = "This T-SQL can't be run on the local engine: "
_DATETIME2_CLOCK = "kf_datetime2_clock"  # as tsql.py marks SYSDATETIME()
_BASE = {exp.Year: 1900, exp.Month: 1, exp.Day: 1}

MILLISECONDS_999 = (_NOT_YET + "DATETIMEFROMPARTS with 999 milliseconds isn't mapped, because a datetime rounds "
                    "it into the next second and Microsoft Learn's page doesn't say whether DATETIMEFROMPARTS gives "
                    "that or stops. Use 997, or DATETIME2FROMPARTS for the exact time.")


def _clock(datetime2: bool) -> exp.Expression:
    kind = "DATETIME2" if datetime2 else "DATETIME"  # datetime2 is (7); DuckDB keeps it a TIMESTAMP
    return exp.Cast(this=exp.CurrentTimestamp(), to=exp.DataType.build(kind, dialect="tsql"))


def clocks(tree: exp.Expression) -> None:
    """Each current-time call in ``tree`` as a cast to its T-SQL type. The calls are listed before any is replaced,
    so a new cast's own clock isn't read again; ``GETUTCDATE(1)`` and ``dbo.GETUTCDATE()`` were refused before this
    pass (Msg 174, and a user-defined function)."""
    for node in list(tree.find_all(exp.CurrentTimestamp, exp.Anonymous)):
        if isinstance(node, exp.CurrentTimestamp):
            datetime2 = bool(node.meta.get(_DATETIME2_CLOCK))
            name = "SYSDATETIME()" if datetime2 else "GETDATE()"
        elif node.name.upper() in ("GETUTCDATE", "SYSUTCDATETIME"):
            datetime2 = node.name.upper() == "SYSUTCDATETIME"
            name = f"{node.name.upper()}()"
        else:
            continue
        clock: exp.Expr = _clock(datetime2)
        if isinstance(node.parent, exp.Select) and node.arg_key == "expressions":
            # A column of its own keeps the call's name, not the cast's whole rounding as DuckDB writes it
            clock = exp.alias_(clock, name, quoted=True)
        node.replace(clock)


def _is_time(value: exp.Expression, column_types: dict[str, set[str]]) -> bool:
    """True when ``value`` is a ``time``: cast to one as written, or a column whose tables give it only TIME."""
    while isinstance(value, exp.Paren):
        value = value.this
    kind = tsql_types.written_type(value)
    if kind is not None:
        return kind.this == exp.DataType.Type.TIME
    if isinstance(value, exp.Column):
        kinds = column_types.get(value.name.lower(), set())
        return bool(kinds) and all(k.startswith("TIME") and not k.startswith("TIMESTAMP") for k in kinds)
    return False


def date_parts(tree: exp.Expression, column_types: dict[str, set[str]]) -> None:
    """``YEAR``, ``MONTH`` and ``DAY`` of a time: T-SQL's base date, 1900-01-01, or NULL for NULL. The value is
    read once."""
    for node in list(tree.find_all(exp.Year, exp.Month, exp.Day)):
        value = node.this
        if isinstance(value, exp.TsOrDsToDate):
            value = value.this
        if not _is_time(value, column_types):
            continue
        node.replace(exp.Case(ifs=[exp.If(this=exp.Is(this=value.copy(), expression=exp.Null()), true=exp.Null())],
                              default=exp.Literal.number(_BASE[type(node)])))
