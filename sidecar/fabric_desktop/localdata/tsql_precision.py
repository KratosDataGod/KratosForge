"""WR-800: ``datetime2(n)`` and ``time(n)`` columns keep n digits of a second, as a Fabric Warehouse's do.

DuckDB has a timestamp of 0, 3 and 6 digits (TIMESTAMP_S, TIMESTAMP_MS, TIMESTAMP), which round as T-SQL rounds,
and a TIME of 6. A ``datetime2(1)``, ``(2)``, ``(4)`` or ``(5)`` column, and a ``time(n)`` column below 6 (WR-809
added time(0) and time(3)), kept
the digits it was given: '00:00:00.123456' written to a ``datetime2(4)`` column stayed .123456, where a warehouse
keeps .1235 (data-types/datetime2-transact-sql: a value converted to datetime2(n) is rounded to n digits).

- ``CREATE TABLE`` gives each such column a CHECK that stops a value with more digits than n, in words that say
  how to round it. The check also records n, which the engine reads back as ``DATETIME2(n)`` or ``TIME(n)``.
- ``INSERT`` (VALUES, or a SELECT with its columns listed), ``UPDATE ... SET`` and a ``MERGE``'s UPDATE and
  INSERT write each value for such a column as ``CAST(value AS datetime2(n))`` (or ``time(n)``), which rounds as
  T-SQL rounds (tsql_types.round_datetimes). A value written some other way (a SELECT *, a UNION) meets the
  check, so it stops by name rather than being kept with its extra digits.
- ``ALTER TABLE ... ADD`` of such a column is refused by name: DuckDB can't add a column with a CHECK.
"""

from __future__ import annotations

import re

from sqlglot import exp

T = exp.DataType.Type
_KINDS = {T.DATETIME2: "datetime2", T.TIME: "time"}
ROUNDED_DIGITS = (1, 2, 4, 5)  # 0, 3 and 6 are DuckDB's own TIMESTAMP_S, TIMESTAMP_MS and TIMESTAMP
TIME_DIGITS = (0, 1, 2, 3, 4, 5)  # WR-809: DuckDB's TIME always keeps 6
# the whole message as DuckDB keeps it inside error('...'), so a column whose name reads like the message isn't misread
_RECORDED = re.compile(r"error\"?\('The column ''(.+)'' is (datetime2|time)\(([0-5])\), which keeps (?:\3 digits|1 digit|"
                       r"no digits) of a second, and a value written to it had more\. Write it as CAST\(value AS \2\(\3\)\), which "
                       r"rounds it as a Fabric Warehouse does\.'\)", re.DOTALL)


def digits(kind: exp.DataType) -> int | None:
    """n for a datetime2(n) or time(n) whose n DuckDB has no type for; None otherwise."""
    if kind.this not in _KINDS or not kind.expressions:
        return None
    size = kind.expressions[0].this
    if not (isinstance(size, exp.Literal) and size.is_int):
        return None
    n = int(size.name)
    return n if n in (TIME_DIGITS if kind.this == T.TIME else ROUNDED_DIGITS) else None


def message(column: str, name: str, n: int) -> str:
    kept = "no digits" if n == 0 else "1 digit" if n == 1 else f"{n} digits"
    return (f"The column '{column}' is {name}({n}), which keeps {kept} of a second, and a value written to it "
            f"had more. Write it as CAST(value AS {name}({n})), which rounds it as a Fabric Warehouse does.")


def add_check(column: exp.ColumnDef) -> None:
    """The CHECK that holds ``column`` to its n digits, if it is a datetime2(n) or time(n) DuckDB can't hold so."""
    kind = column.args.get("kind")
    if not isinstance(kind, exp.DataType):
        return
    n = digits(kind)
    if n is None:
        return
    value = exp.column(column.name, quoted=column.this.quoted)
    extra = exp.NEQ(this=exp.Mod(this=exp.func("MICROSECOND", value), expression=exp.Literal.number(10 ** (6 - n))),
                    expression=exp.Literal.number(0))
    words = exp.Literal.string(message(column.name, _KINDS[kind.this], n))
    check = exp.Case(ifs=[exp.If(this=extra, true=exp.func("ERROR", words))], default=exp.true())
    column.append("constraints", exp.ColumnConstraint(kind=exp.CheckColumnConstraint(this=check)))


def refuse_added(column: exp.ColumnDef) -> None:
    kind = column.args.get("kind")
    if isinstance(kind, exp.DataType) and digits(kind) is not None:
        name = "time" if kind.is_type(exp.DataType.Type.TIME) else "datetime2"
        raise ValueError("This T-SQL can't be run on the local engine: ALTER TABLE ... ADD of a "
                         f"{kind.sql(dialect='tsql').lower()} column ({column.name}) isn't mapped yet, because the "
                         "local engine can't hold an added column to that many digits of a second. Declare the "
                         f"column in CREATE TABLE, or use {name}(6), {name}(3) or {name}(0).")


def recorded(expression: str) -> tuple[str, str] | None:
    """(column, "DATETIME2(n)" or "TIME(n)") from the text of a CHECK ``add_check`` made, as DuckDB keeps it."""
    found = _RECORDED.search(expression)
    if found is None:
        return None
    return found.group(1).replace("''", "'"), f"{found.group(2).upper()}({found.group(3)})"


def _table_kinds(table: exp.Table, columns: dict[str, dict[str, dict[str, str]]] | None) -> dict[str, str] | None:
    schema, name = (table.db or "dbo").lower(), table.name.lower()
    for s, tables in (columns or {}).items():
        if s.lower() == schema:
            for t, found in tables.items():
                if t.lower() == name:
                    return {c.lower(): k for c, k in found.items()}
    return None


def _target(kinds: dict[str, str], name: str) -> exp.DataType | None:
    kind = kinds.get(name.lower())
    if kind is None or not re.fullmatch(r"DATETIME2\([1245]\)|TIME\([0-5]\)", kind):
        return None
    return exp.DataType.build(kind, dialect="tsql")


# The digits of a second a table column keeps, from the type the engine reports for it: a recorded datetime2(n) or
# time(n), or DuckDB's own (a warehouse table's datetime2 and time keep at most 6 digits, and it has no datetime).
_HELD = {"TIMESTAMP_S": ("DATETIME2", 0), "TIMESTAMP_MS": ("DATETIME2", 3), "TIMESTAMP": ("DATETIME2", 6),
         "TIME": ("TIME", 6)}
_RECORDED_KIND = re.compile(r"(DATETIME2|TIME)\(([0-6])\)")
# a date or time written as text with 7 digits of a second, T-SQL's most: the head, the digits, and what follows
_PAST_SEVEN = re.compile(r".*[0-9]:[0-9]{2}:[0-9]{2}\.[0-9]{8,}\s*", re.DOTALL)
_LONG_FRACTION = re.compile(r"(?P<head>.*[0-9]:[0-9]{2}:[0-9]{2})\.(?P<digits>[0-9]{7})(?P<tail>\s*)", re.DOTALL)


def _held_digits(kinds: dict[str, str], name: str) -> tuple[str, int] | None:
    kind = kinds.get(name.lower())
    if kind is None:
        return None
    if found := _RECORDED_KIND.fullmatch(kind):
        return found.group(1), int(found.group(2))
    return _HELD.get(kind)


def _long_text_rounded(value: exp.Expression, held: tuple[str, int] | None) -> exp.Expression:
    """A text value with 7 digits of a second (T-SQL's most; more is its Msg 241, as here), written to a datetime2(n) or time(n) column, rounded to n as
    T-SQL rounds the text (data-types/datetime2-transact-sql): '2024-03-10 12:30:05.1234567' is .123457 in a
    datetime2(6), and '23:59:59.9999996' is the next second. DuckDB read only the first 6 digits, so the rest was
    cut, not rounded. A value that carries into the next second is that second, with DATEADD."""
    if held is None or not (isinstance(value, exp.Literal) and value.is_string):
        return value
    name, n = held
    if _PAST_SEVEN.fullmatch(value.this):  # T-SQL's Msg 241, as tsql_types gives a CAST of such text
        return exp.Cast(this=value.copy(), to=exp.DataType.build(f"{name}({n})", dialect="tsql"))
    found = _LONG_FRACTION.fullmatch(value.this)
    if found is None:
        return value
    digits = found["digits"]
    kept = int(digits[:n] or "0") + (1 if digits[n] >= "5" else 0)
    if kept < 10 ** n:
        text = found["head"] + (f".{kept:0{n}d}" if n else "")
        return exp.Literal.string(text)
    whole = exp.Cast(this=exp.Literal.string(found["head"]), to=exp.DataType.build(f"{name}({n})", dialect="tsql"))
    return exp.DateAdd(this=whole, expression=exp.Literal.number(1), unit=exp.var("SECOND"))


def _rounded(value: exp.Expression, kind: exp.DataType) -> exp.Expression:
    if isinstance(value, exp.Null) or isinstance(value, exp.Column) and value.name.upper() == "DEFAULT" \
            and not value.this.quoted or isinstance(value, exp.Var) and value.name.upper() == "DEFAULT":
        return value  # sqlglot reads VALUES (DEFAULT) as a Var, and SET c = DEFAULT as a Column
    return exp.Cast(this=value, to=kind.copy())


def _round_values(rows: list[exp.Expression], names: list[str], kinds: dict[str, str]) -> None:
    targets = [_target(kinds, n) for n in names]
    helds = [_held_digits(kinds, n) for n in names]
    if not any(targets) and not any(helds):
        return
    for row in rows:
        values = row.expressions if isinstance(row, exp.Tuple) else [row]
        if len(values) != len(targets):
            continue  # the engine refuses a count that doesn't match
        for value, kind, held in zip(list(values), targets, helds, strict=True):
            value = value.replace(_long_text_rounded(value.copy(), held)) or value
            if kind is not None:
                value.replace(_rounded(value.copy(), kind))


def _round_select(select: exp.Select, names: list[str], kinds: dict[str, str]) -> None:
    targets = [_target(kinds, n) for n in names]
    helds = [_held_digits(kinds, n) for n in names]
    projections = select.expressions
    if not any(targets) and not any(helds) or len(projections) != len(targets) or any(
            isinstance(p, exp.Star) or isinstance(p, exp.Column) and isinstance(p.this, exp.Star) for p in projections):
        return  # the column's CHECK stops what isn't rounded here
    for projection, kind, held in zip(list(projections), targets, helds, strict=True):
        value = projection.this if isinstance(projection, exp.Alias) else projection
        long = _long_text_rounded(value, held)
        if kind is None and long is value:
            continue
        alias = projection.alias_or_name if isinstance(projection, exp.Alias) or isinstance(projection, exp.Column) else None
        rounded = _rounded(long.copy(), kind) if kind is not None else long.copy()
        projection.replace(exp.alias_(rounded, alias, quoted=True) if alias else rounded)


def _insert(tree: exp.Insert, columns: dict[str, dict[str, dict[str, str]]] | None) -> None:
    schema = tree.this
    table = schema.this if isinstance(schema, exp.Schema) else schema
    if not isinstance(table, exp.Table):
        return
    kinds = _table_kinds(table, columns)
    if not kinds:
        return
    names = [i.name for i in schema.expressions] if isinstance(schema, exp.Schema) else list(kinds)
    source = tree.expression
    if isinstance(source, exp.Values):
        _round_values(list(source.expressions), names, kinds)
    elif isinstance(source, exp.Select):
        _round_select(source, names, kinds)


def _aliased(tree: exp.Update) -> exp.Table | None:
    """The table an UPDATE changes: its target, or the FROM's table that target names as an alias."""
    target = tree.this
    if not isinstance(target, exp.Table):
        return None
    source = tree.args.get("from_")
    joins = tree.args.get("joins") or []
    tables = ([source.this] if isinstance(source, exp.From) else []) + [j.this for j in joins]
    if not target.db:
        for t in tables:
            if isinstance(t, exp.Table) and t.alias and t.alias.lower() == target.name.lower():
                return t
    return target


def _round_sets(sets: list[exp.Expression], kinds: dict[str, str]) -> None:
    for item in sets:
        if isinstance(item, exp.EQ) and isinstance(item.this, exp.Column):
            item.set("expression", _long_text_rounded(item.expression, _held_digits(kinds, item.this.name)))
            kind = _target(kinds, item.this.name)
            if kind is not None:
                item.set("expression", _rounded(item.expression, kind))


def round_writes(tree: exp.Expression, columns: dict[str, dict[str, dict[str, str]]] | None) -> None:
    """Each value an INSERT, UPDATE or MERGE writes to a datetime2(n) or time(n) column, rounded to n (see above).
    Runs before tsql_types.round_datetimes, which writes the rounding of each CAST."""
    if isinstance(tree, exp.Insert):
        _insert(tree, columns)
    elif isinstance(tree, exp.Update):
        table = _aliased(tree)
        kinds = _table_kinds(table, columns) if table is not None else None
        if kinds:
            _round_sets(list(tree.expressions), kinds)
    elif isinstance(tree, exp.Merge) and isinstance(tree.this, exp.Table):
        kinds = _table_kinds(tree.this, columns)
        whens = tree.args.get("whens")
        if not kinds or whens is None:
            return
        for when in whens.expressions:
            then = when.args.get("then")
            if isinstance(then, exp.Update):
                _round_sets(list(then.expressions), kinds)
            elif isinstance(then, exp.Insert) and isinstance(then.expression, exp.Tuple):
                names = [c.name for c in then.this.expressions] if isinstance(then.this, exp.Tuple) else list(kinds)
                _round_values([then.expression], names, kinds)
