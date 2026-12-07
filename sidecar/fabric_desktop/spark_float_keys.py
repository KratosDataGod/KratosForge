"""-0.0 as 0.0 in a grouping or DISTINCT key, as Spark gives it (WR-173).

Spark normalizes a float or double grouping, DISTINCT, join or window partition key before it compares
(NormalizeFloatingNumbers), so -0.0 and 0.0 are one key and the key it gives back is 0.0. DuckDB already
puts them in one group, but gives back whichever it met first or keeps: -0.0, shown and written as text
as '-0.0'. Only the key a query gives back can show it, so each float or double column given back by a
GROUP BY select as one of its keys, or by a SELECT DISTINCT or a UNION, INTERSECT or EXCEPT that drops
duplicates, is written ``k + CAST(0 AS <its type>)``,
which is 0.0 for -0.0 and leaves every other value (NaN and NULL too) as it is. Join and window keys
only compare, as DuckDB already does, so they are left as they are.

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
        copy = qualify(statement.copy(), schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        by_mark = {n.meta[_KEY]: n for n in copy.walk() if _KEY in n.meta}
    except Exception as exc:  # noqa: BLE001 - a fix of a key's sign only: an untyped statement runs as it was; logged
        log.info("Spark float keys not normalized: %s: %s", type(exc).__name__, exc)
        return statement
    finally:
        for projection in given:
            projection.meta.pop(_KEY, None)
    for mark, projection in enumerate(given):
        typed = by_mark.get(mark)
        kind = typed.type if typed is not None else None
        if kind is None or not kind.is_type(*_FLOATS):
            continue
        value = projection.this if isinstance(projection, exp.Alias) else projection
        name = projection.alias_or_name
        zero = exp.Cast(this=exp.Literal.number(0), to=exp.DataType.build(kind.this))
        normalized = exp.Add(this=value.copy(), expression=zero)
        if isinstance(projection, exp.Alias):
            projection.set("this", normalized)
        else:
            projection.replace(exp.alias_(normalized, exp.to_identifier(name, quoted=True)))
    return statement
