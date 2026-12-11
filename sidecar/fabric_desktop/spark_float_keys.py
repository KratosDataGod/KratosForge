"""-0.0 as 0.0 in a grouping or DISTINCT key, as Spark gives it (WR-173).

Spark normalizes a float or double grouping, DISTINCT, join or window partition key before it compares
(NormalizeFloatingNumbers), so -0.0 and 0.0 are one key and the key it gives back is 0.0. DuckDB already
puts them in one group, but gives back whichever it met first or keeps: -0.0, shown and written as text
as '-0.0'. Only the key a query gives back can show it, so each float or double column given back by a
GROUP BY select as one of its keys, or by a SELECT DISTINCT or a UNION, INTERSECT or EXCEPT that drops
duplicates, is written ``k + CAST(0 AS <its type>)``,
which is 0.0 for -0.0 and leaves every other value (NaN and NULL too) as it is. Spark normalizes the
floats inside a struct or array key too (WR-180), so such a key is rebuilt the same way, field by field
and element by element: ``transform(k, x -> ...)`` for an array, and ``if(k IS NULL, NULL,
named_struct(...))`` for a struct, so a NULL struct stays NULL. A map can't be a Spark key. Join and
window keys only compare, as DuckDB already does, so they are left as they are.

Typed against the connection's tables; a statement sqlglot can't type is left as it is.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlglot import exp
from sqlglot.optimizer.annotate_types import annotate_types
from sqlglot.optimizer.qualify import qualify
from sqlglot.schema import MappingSchema

log = logging.getLogger(__name__)

_KEY = "kf_float_key"
_FLOATS = (exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT)


def _in_distinct_set(select: exp.Select) -> bool:
    """Whether ``select``'s rows go through a UNION, INTERSECT or EXCEPT that drops duplicates, which
    Spark runs as an aggregate on every column (so it normalizes them too)."""
    node: exp.Expr | None = select.parent
    while isinstance(node, (exp.SetOperation, exp.Subquery, exp.Paren)):
        if isinstance(node, exp.SetOperation) and node.args.get("distinct"):
            return True
        node = node.parent
    return False


def _given_keys(select: exp.Select) -> list[exp.Expr]:
    """The columns ``select`` gives back that are its GROUP BY keys, or all of them for SELECT DISTINCT
    or a branch of a UNION, INTERSECT or EXCEPT that drops duplicates."""
    projections = [p for p in select.expressions if not isinstance(p, exp.Star)]
    if select.args.get("distinct") is not None or _in_distinct_set(select):
        return projections
    group = select.args.get("group")
    if group is None:
        return []
    sets = (exp.Rollup, exp.Cube, exp.GroupingSets)
    parts = [*group.expressions, *(p for kind in ("rollup", "cube", "grouping_sets") for p in group.args.get(kind) or [])]
    # a ROLLUP, CUBE or GROUPING SETS gives back each of its keys too (and NULL for its totals)
    listed = [k for part in parts for k in ([*part.find_all(exp.Column)] if isinstance(part, sets) else [part])]
    keys = {k.sql() for k in listed if not isinstance(k, exp.Literal)}
    # a column is the same key written bare or qualified (GROUP BY t.f gives back f): by name, and by
    # its table where both name one
    columns = [(k.name.lower(), k.table.lower()) for k in listed if isinstance(k, exp.Column)]
    ordinals = {int(k.name) for k in group.expressions if isinstance(k, exp.Literal) and k.is_int}
    out = []
    for n, projection in enumerate(projections, 1):
        value = projection.this if isinstance(projection, exp.Alias) else projection
        same_column = isinstance(value, exp.Column) and any(
            name == value.name.lower() and (not table or not value.table or table == value.table.lower())
            for name, table in columns)
        if n in ordinals or value.sql() in keys or projection.alias_or_name in keys or same_column:
            out.append(projection)
    return out


def _structs_as_written(schema: MappingSchema, tables: set[str]) -> dict[str, exp.DataType]:
    """Each struct type in the columns of ``tables`` (lower-case names) in ``schema``, nested ones too, by its
    text in lower case: MappingSchema reads a DuckDB type in lower case, and a key rebuilt with named_struct
    gives back the field names it was given, so they're taken from here (WR-180). Only the tables the
    statement reads: every struct in the catalog took 10 s with a 4096-field view anywhere in it (#3834)."""
    out: dict[str, exp.DataType] = {}
    for table, columns in schema.mapping.items():
        if table not in tables:
            continue
        for written in (columns.values() if isinstance(columns, dict) else ()):
            if not isinstance(written, str) or "STRUCT" not in written.upper():
                continue
            try:
                kind = exp.DataType.from_str(written, dialect=schema.dialect)
            except Exception:  # noqa: BLE001 - a type sqlglot can't read: its fields keep the lower case names; logged
                log.info("Spark float keys: a struct type couldn't be read, so its field names stay lower case")
                continue
            for node in kind.find_all(exp.DataType):
                if node.is_type(exp.DataType.Type.STRUCT):
                    out.setdefault(node.sql().lower(), node)
    return out


# Each array level is rebuilt through a lambda, and so is a computed struct key (once, at the top). DuckDB's
# binding time doubles with each nested lambda (DOUBLE[]^17 took 2 s, 1.5.6 and 2.0 alike), so a key that
# would need more lambdas than this inside one another is left as it is (logged).
_MAX_LAMBDAS = 6


def _array_levels(kind: exp.DataType) -> int:
    """The most arrays nested inside one another anywhere in ``kind``, through structs too."""
    inner = max((_array_levels(t) for t in kind.expressions if isinstance(t, exp.DataType)), default=0)
    fields = max((_array_levels(f.args["kind"]) for f in kind.expressions
                  if isinstance(f, exp.ColumnDef) and isinstance(f.args.get("kind"), exp.DataType)), default=0)
    return max(inner, fields) + (1 if kind.is_type(exp.DataType.Type.ARRAY) else 0)


def _bound(value: exp.Expr, kind: exp.DataType) -> bool:
    """Whether _normalized binds ``value``, a key of type ``kind``, through a lambda at the top."""
    return kind.is_type(exp.DataType.Type.STRUCT) and not isinstance(value, (exp.Column, exp.Identifier, exp.Dot,
                                                                             exp.Bracket))


def _too_deep(value: exp.Expr, kind: exp.DataType) -> bool:
    if _array_levels(kind) + _bound(value, kind) <= _MAX_LAMBDAS:
        return False
    log.info("Spark float keys: a key that needs more than %d nested lambdas keeps its -0.0", _MAX_LAMBDAS)
    return True


def _normalized(value: exp.Expr, kind: exp.DataType, written: dict[str, exp.DataType], depth: int = 0) -> exp.Expr | None:
    """``value`` (of type ``kind``) with every float or double in it, a nested one too, written so -0.0
    is 0.0, or None when there's none in it. A struct's fields keep their names as ``written``."""
    if kind.is_type(*_FLOATS):
        return exp.Add(this=value, expression=exp.Cast(this=exp.Literal.number(0), to=exp.DataType.build(kind.this)))
    if kind.is_type(exp.DataType.Type.ARRAY) and kind.expressions:
        var = exp.to_identifier(f"kf_key_{depth}")
        body = _normalized(var.copy(), kind.expressions[0], written, depth + 1)
        return None if body is None else exp.Transform(this=value, expression=exp.Lambda(this=body, expressions=[var]))
    if kind.is_type(exp.DataType.Type.STRUCT) and kind.expressions:
        # A computed key (not a column, at the top) is bound once as kf_key_0, through a lambda over [value],
        # so it is worked out once and not once per field. Inner levels are plain lookups: a lambda per level
        # made DuckDB 2's binding double with each level of nesting.
        bind = depth == 0 and _bound(value, kind)
        struct_value: exp.Expr = exp.to_identifier(f"kf_key_{depth}") if bind else value
        fields, changed = [], False
        names = [f.name for f in kind.expressions]
        as_written = written.get(kind.sql().lower())
        if as_written is not None and [f.name.lower() for f in as_written.expressions] == [n.lower() for n in names]:
            names = [f.name for f in as_written.expressions]
        for name, field in zip(names, kind.expressions, strict=True):
            if not isinstance(field, exp.ColumnDef) or not isinstance(field.args.get("kind"), exp.DataType):
                return None  # an unnamed or untyped field: left as it is
            got = exp.Bracket(this=struct_value.copy(), expressions=[exp.Literal.string(name)])
            done = _normalized(got, field.args["kind"], written, depth + 1)
            changed = changed or done is not None
            fields.append(exp.PropertyEQ(this=exp.to_identifier(name, quoted=True), expression=done or got))
        if not changed:
            return None
        body = exp.If(this=exp.Is(this=struct_value.copy(), expression=exp.Null()), true=exp.Null(),
                      false=exp.Struct(expressions=fields))
        if not bind:
            return body
        bound = exp.Transform(this=exp.Array(expressions=[value]), expression=exp.Lambda(this=body, expressions=[struct_value]))
        # list_extract by name: a bracket's index is shifted when sqlglot moves it between 0- and 1-based dialects
        return exp.Anonymous(this="list_extract", expressions=[bound, exp.Literal.number(1)])
    return None


def normalized_sql(column: str, duckdb_type: str) -> str | None:
    """DuckDB SQL for the column named ``column``, of DuckDB type ``duckdb_type``, with the floats and doubles in
    it, nested ones too, written so -0.0 is 0.0, or None when there's none: for the DataFrame API's keys."""
    try:
        kind = exp.DataType.from_str(duckdb_type, dialect="duckdb")
    except Exception:  # noqa: BLE001 - a type sqlglot can't read: the key is left as it is; logged
        log.info("Spark float keys: a key's type couldn't be read, so its -0.0 is left as it is")
        return None
    key = exp.column(exp.to_identifier(column, quoted=True))
    if _too_deep(key, kind):
        return None
    normalized = _normalized(key, kind, {})
    if normalized is None:
        return None
    from .sql import duckdb_sql  # its dialect writes a lambda the way this DuckDB reads it (LAMBDA x: on 2.x)
    return duckdb_sql(normalized)


def spark_float_keys(statement: exp.Expr, conn: Any, schema: MappingSchema | None = None) -> exp.Expr:
    """``statement`` with each float or double key it gives back written so -0.0 is 0.0 (the module docstring)."""
    given = [p for select in statement.find_all(exp.Select) for p in _given_keys(select)
             if isinstance(p, exp.Column) or (isinstance(p, exp.Alias) and isinstance(p.this, exp.Expr))]
    if not given:
        return statement
    try:
        if schema is None:
            from .spark_decimals import _schema
            schema = _schema(conn)
        for mark, projection in enumerate(given):
            projection.meta[_KEY] = mark
        copy = statement.copy()
        for node in [n for n in copy.walk() if _KEY in n.meta and isinstance(n, exp.Column)]:
            # qualify rewrites a struct field's column (s.a) as a new Dot node, so the mark goes on an alias
            alias = exp.alias_(node.copy(), exp.to_identifier(node.alias_or_name, quoted=True))
            alias.meta[_KEY] = node.meta.pop(_KEY)
            node.replace(alias)
        copy = qualify(copy, schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        by_mark = {n.meta[_KEY]: n for n in copy.walk() if _KEY in n.meta}
    except Exception as exc:  # noqa: BLE001 - a fix of a key's sign only: an untyped statement runs as it was; logged
        log.info("Spark float keys not normalized: %s: %s", type(exc).__name__, exc)
        return statement
    finally:
        for projection in given:
            projection.meta.pop(_KEY, None)
    written: dict[str, exp.DataType] | None = None
    for mark, projection in enumerate(given):
        typed = by_mark.get(mark)
        kind = typed.type if typed is not None else None
        value = projection.this if isinstance(projection, exp.Alias) else projection
        if kind is not None and written is None and any(t.is_type(exp.DataType.Type.STRUCT) for t in kind.find_all(exp.DataType)):
            written = _structs_as_written(schema, {t.name.lower() for t in statement.find_all(exp.Table)})
        normalized = None if kind is None or _too_deep(value, kind) else _normalized(value.copy(), kind, written or {})
        if normalized is None:
            continue
        name = projection.alias_or_name
        if isinstance(projection, exp.Alias):
            projection.set("this", normalized)
        else:
            projection.replace(exp.alias_(normalized, exp.to_identifier(name, quoted=True)))
    return statement
