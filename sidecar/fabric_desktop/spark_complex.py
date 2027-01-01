"""Spark's answers for arrays, maps and generators on this PC (WR-109), where DuckDB's own differ.

Written into every Spark SQL statement (sql.spark_fixes, so spark.sql, %%sql and the DuckDB engine's
Databricks SQL share it):

- array_contains is NULL when the value isn't found and the array holds a NULL, or either is NULL.
- array_position is 0 when the value isn't found, and a bigint.
- flatten is NULL when one of the inner arrays is NULL.
- map_concat stops with Spark's message when two maps share a key (spark.sql.mapKeyDedupPolicy is
  EXCEPTION by default).
- size and cardinality are -1 for NULL (spark.sql.legacy.sizeOfNull, true with ANSI off), NULL in Databricks SQL
  (ANSI on), and an int.
- LATERAL VIEW OUTER explode (and posexplode) of an empty or NULL array keeps the row, with NULLs.

Some answers depend on whether a column is an array or a map, which only the bound tables tell. Once
spark.sql has bound them (spark_local), ``spark_complex_types`` types the statement and gives a map
argument its own form: size and cardinality count its keys, explode gives ``key`` and ``value``
columns (in the select list and in LATERAL VIEW), reverse of an array reverses it, and sequence of
whole numbers counts down when stop is below start, and to_json writes its argument as Spark does
(spark_json; WR-118). A statement whose types can't be worked out keeps
the array forms; what still differs is listed in docs/sql-compatibility.md ("Arrays, maps and structs
on this PC"). A to_json whose argument can't be typed is refused by name, not written as DuckDB does.
"""
from __future__ import annotations

import contextvars
import logging
from typing import Any, Callable, cast

import sqlglot
from sqlglot import exp

from . import spark_coercion, spark_json, spark_sql_names, sql_dialects

log = logging.getLogger(__name__)

_KEY = "kf_complex"
_ARG = "kf_complex_arg"
_ID = "kf_complex_id"
TYPED = "kf_complex_typed"  # a rewrite whose type is known, though sqlglot can't work it out from its SQL
_MAP_KEYS = ("map_concat found a key in more than one of its maps, so nothing ran: Spark stops on it too "
             "([DUPLICATED_MAP_KEY]), since spark.sql.mapKeyDedupPolicy is EXCEPTION by default. Remove the "
             "repeated keys, or run it in Fabric with the policy set to LAST_WIN.")


def _sql(node: exp.Expr) -> str:
    from .sql import duckdb_sql
    return duckdb_sql(node.copy())


def _parse(text: str) -> exp.Expr:
    return sql_dialects.parse_one(text, read="duckdb")


def _put(node: exp.Expr, text: str | exp.Expr) -> exp.Expr:
    new = _parse(text) if isinstance(text, str) else text
    new.meta.update({k: v for k, v in node.meta.items() if k.startswith("kf_order")})  # spark_ordering's marks
    if node.meta.get(_ARG):  # a text cast's argument stays one: CAST(map_concat(m, m2) AS STRING) (WR-392)
        new.meta[_ARG] = True
    if node.meta.get(OUTER_ARG):  # and an outer generator's: explode_outer(map_concat(m, m2)) (WR-397)
        new.meta[OUTER_ARG] = True
    node.replace(new)
    return new


def _mark(node: exp.Expr, kind: str, arg: exp.Expr) -> None:
    """``node`` is fixed by its argument's type, ``arg`` (a node inside ``node``, typed in place)."""
    node.meta[_KEY] = kind
    arg.meta[_ARG] = True


# Functions whose value changes each time they're read: an argument holding one is read once.
_VOLATILE = (exp.Rand, exp.Randn, exp.Uuid)


def _once(template: str, **parts: exp.Expr) -> str:
    """``template`` with each ``{name}`` filled in by its part's SQL. A part may be written more than once,
    so when one holds a function such as rand() or shuffle(), whose value changes each time it is read,
    the parts are read once, through a one-element list, and the template reads them from there."""
    if not any(part.find(*_VOLATILE) for part in parts.values()):
        return template.format(**{name: _sql(part) for name, part in parts.items()})
    fields = ", ".join(f"'kf_{name}': {_sql(part)}" for name, part in parts.items())
    body = template.format(**{name: f"kf_once.kf_{name}" for name in parts})
    return f"(LIST_TRANSFORM([{{{fields}}}], kf_once -> {body}))[1]"


def _once_arg(new: exp.Expr, name: str = "a") -> exp.Expr | None:
    """The part named ``name`` that _once read once, when ``new`` is _once's wrapper; None when _once
    wrote the template directly (a struct of the query's own is never taken for it)."""
    transform = new.this.this if isinstance(new, exp.Bracket) and isinstance(new.this, exp.Paren) else None
    if not isinstance(transform, exp.Transform) or not isinstance(transform.this, exp.Array):
        return None
    row = transform.this.expressions[0] if transform.this.expressions else None
    for field in row.expressions if isinstance(row, exp.Struct) else []:
        if isinstance(field, exp.PropertyEQ) and field.name == f"kf_{name}":
            return field.expression
    return None


def _placed(template: str, *, read_once: bool = False, **parts: exp.Expr) -> exp.Expr:
    """_once's SQL as a tree, with each part's node put in its place rather than its text: an outer call
    written after an inner one keeps the inner one's tree, marks and all (and reads no deeper text than the
    template's). ``read_once``: read the parts once, through a one-element list, also when none is volatile."""
    if read_once or any(part.find(*_VOLATILE) for part in parts.values()):
        fields = ", ".join(f"'kf_{name}': kf_part_{name}" for name in parts)
        body = template.format(**{name: f"kf_once.kf_{name}" for name in parts})
        text = f"(LIST_TRANSFORM([{{{fields}}}], kf_once -> {body}))[1]"
    else:
        text = template.format(**{name: f"kf_part_{name}" for name in parts})
    tree = _parse(text)
    placed: set[str] = set()
    for column in list(tree.find_all(exp.Column)):
        if not column.table and column.name.startswith("kf_part_"):
            name = column.name[len("kf_part_"):]
            # the part itself goes in its first place, a copy in any other: copying it at every level of a nest
            # copied the whole inner tree each time, and the time grew with the square of the depth
            column.replace(parts[name].copy() if name in placed else parts[name])
            placed.add(name)
    return tree


_SIZED = "kf_complex_sized"  # a size spark_complex wrote: a size around it reads it once (WR-370)


def _size_tree(arg: exp.Expr, is_map: bool | None, ansi: bool = False) -> exp.Expr:
    """size(arg) as a tree, arg's own node in place. A size inside it (size(map('x', size(m)))) is read once, so
    nesting grows the SQL linearly. ``is_map`` None: array_size, NULL for NULL as in Spark. Size of NULL is -1 with
    ANSI off (spark.sql.legacy.sizeOfNull), NULL with it on, as in Databricks SQL (``ansi``, WR-372)."""
    count = "CARDINALITY({a})" if is_map else "ARRAY_LENGTH({a})"
    empty = "NULL" if is_map is None or ansi else "-1"
    # a size, or a call this module writes later (size(sequence(5, 1))), is read once: a second copy of the call
    # isn't one it fixes (WR-382)
    nested = any(n.meta.get(_SIZED) or n.meta.get(_WRITTEN) for n in arg.walk())
    new = _placed(f"CASE WHEN {{a}} IS NULL THEN {empty} ELSE CAST({count} AS INT) END", read_once=nested, a=arg)
    new.meta[_SIZED] = True
    return new


_CALLS = (exp.ArrayContains, exp.ArrayPosition, exp.Flatten, exp.ArraySize, exp.Reverse, exp.GenerateSeries,
          exp.Explode, exp.Lateral, exp.Anonymous, exp.JSONFormat)
_WRITTEN = "kf_complex_written"
_OR_DUCKDB = "to_json_or_duckdb"  # a _complex_types kind: to_json as Spark writes it, else DuckDB's (WR-973)
_ANSI = "kf_complex_ansi"  # Databricks SQL (ANSI on): size of NULL is NULL (WR-372)
_POS, _OUTER = "kf_complex_pos", "kf_complex_outer"
# spark_builtins_sql's explode_outer and posexplode_outer templates tag what they write (the kind) and its
# argument, so a map's form replaces them once the argument's type is known (WR-369)
OUTER_GENERATOR, OUTER_ARG = "kf_outer_generator", "kf_outer_generator_arg"


def mark_calls(statement: exp.Expression) -> exp.Expression:
    """Mark the calls the query itself makes, before other rewrites write their own (an arrays_zip's
    sizes, array_repeat's range), so spark_complex_results fixes only these."""
    for node in statement.find_all(*_CALLS):
        node.meta[_WRITTEN] = True
    for node in statement.find_all(exp.Bracket):  # a[i] as written: Spark's index from 0 (WR-356)
        if not node.args.get("offset") and len(node.expressions) == 1 and not isinstance(node.expressions[0], exp.Slice):
            node.meta[_INDEX] = True
        elif node.args.get("offset") == 1 and not node.args.get("safe") and len(node.expressions) == 1:
            node.meta[_INDEX] = node.meta[_ELEMENT] = True  # element_at(a, i): Databricks' bounds (WR-377)
    return statement


_SEARCHED = "kf_complex_searched"  # an array_contains or array_position spark_complex_results wrote


def _innermost_first(statement: exp.Expr, *kinds: type) -> list[Any]:
    """The nodes of these kinds in ``statement``, each one inside another before it."""
    def depth(node: exp.Expr) -> int:
        count = 0
        while node.parent is not None:
            node, count = node.parent, count + 1
        return count
    return sorted(statement.find_all(*kinds), key=depth, reverse=True)


def _mine(nodes: Any) -> list[Any]:
    return [n for n in nodes if n.meta.pop(_WRITTEN, False)]


def spark_complex_results(statement: exp.Expression, ansi: bool = False) -> exp.Expression:
    """``statement`` with the fixes in the module docstring that don't need its types; ``ansi`` for Databricks SQL."""
    holder = exp.Tuple(expressions=[statement])  # so the statement itself can be replaced, as in spark_expr
    # array_contains and array_position innermost first: each is written from its arguments' text, so an outer one
    # written first held an inner one as DuckDB's, and array_position(array(0), array_position(a, 9)) read the
    # inner one's NULL for "not found" where Spark gives 0 (WR-374)
    # An inner one already written is read once by the outer one, so nesting grows the SQL linearly.
    for node in _mine(_innermost_first(statement, exp.ArrayContains, exp.ArrayPosition)):
        # an inner search, or a call written later (array_position(sequence(5, 1), 4)), is read once (WR-382)
        nested = any(n.meta.get(_SEARCHED) or n.meta.get(_WRITTEN) for part in (node.this, node.expression)
                     for n in part.walk())
        if isinstance(node, exp.ArrayContains):
            new = _put(node, _placed("CASE WHEN {a} IS NULL OR {v} IS NULL THEN NULL WHEN LIST_CONTAINS({a}, {v}) "
                                     "THEN TRUE WHEN LIST_COUNT({a}) < ARRAY_LENGTH({a}) THEN NULL ELSE FALSE END",
                                     read_once=nested, a=node.this, v=node.expression))
            spark_coercion.carry(node, new, "ARRAY_CONTAINS")
        else:
            new = _put(node, _placed("CASE WHEN {a} IS NULL OR {v} IS NULL THEN NULL "
                                     "ELSE CAST(COALESCE(LIST_POSITION({a}, {v}), 0) AS BIGINT) END",
                                     read_once=nested, a=node.this, v=node.expression))
            spark_coercion.carry(node, new, "LIST_POSITION")
        new.meta[_SEARCHED] = True
    for node in _mine(list(statement.find_all(exp.Flatten))):
        # placed, and read once when it holds a call written later (flatten(array(sequence(0, -3))), or an inner
        # flatten): a copy of that call isn't one the later fix reaches (WR-382)
        later = any(n.meta.get(_WRITTEN) or isinstance(n, exp.Flatten) for n in node.this.walk())
        _put(node, _placed("CASE WHEN {a} IS NULL OR LIST_COUNT({a}) < ARRAY_LENGTH({a}) THEN NULL ELSE FLATTEN({a}) END",
                           read_once=later, a=node.this))
    for node in _mine(list(statement.find_all(exp.Anonymous))):
        if node.name.upper() == "MAP_CONCAT" and len(node.expressions) >= 2:
            maps = {f"m{i}": m for i, m in enumerate(node.expressions)}
            joined = f"MAP_CONCAT({', '.join('{' + m + '}' for m in maps)})"
            nulls = " OR ".join(f"{{{m}}} IS NULL" for m in maps)
            keys = " + ".join(f"ARRAY_LENGTH(MAP_KEYS({{{m}}}))" for m in maps)
            stop = exp.Literal.string(_MAP_KEYS).sql("duckdb").replace("{", "{{").replace("}", "}}")
            # placed, not rebuilt from text, and read once when a map holds a call written later (map('q', size(m))):
            # a copy of that call isn't one the later fix reaches (WR-387)
            later = any(n.meta.get(_WRITTEN) for m in maps.values() for n in m.walk())
            _put(node, _placed(f"CASE WHEN {nulls} THEN NULL WHEN ARRAY_LENGTH(MAP_KEYS({joined})) < {keys} "
                               f"THEN ERROR({stop}) ELSE {joined} END", read_once=later, **maps))
    # inner first, each put in the outer one as its tree: size(map('x', size(m))) keeps its inner size's mark (WR-370)
    for node in _mine(reversed(list(statement.find_all(exp.ArraySize)))):
        if node.meta.get(spark_sql_names._NAME) == "array_size":  # NULL for NULL, and arrays only, as in Spark
            _put(node, _size_tree(node.this, None))
            continue
        literal_map = isinstance(node.this, (exp.Map, exp.VarMap, exp.MapFromEntries))
        new = _put(node, _size_tree(node.this, literal_map, ansi))
        new.meta[_ANSI] = ansi
        _mark(new, "size", _once_arg(new) or cast(exp.Is, new.find(exp.Is)).this)
    for node in _mine(list(statement.find_all(exp.Reverse))):
        _mark(node, "reverse", node.this)
    for node in _mine(list(statement.find_all(exp.GenerateSeries))):
        _mark(node, "sequence", node.args["start"])
        node.args["end"].meta[_ARG] = True  # its type too: the wider of the two is the elements' (WR-375)
    for lateral in _mine(list(statement.find_all(exp.Lateral))):
        call = lateral.this
        # exp.Inline: stack, json_tuple and inline, as spark_builtins_sql writes them after LATERAL VIEW
        if isinstance(call, (exp.Explode, exp.Posexplode, exp.Inline)) and not isinstance(call, exp.ExplodeOuter):
            lateral.meta[_KEY] = "lateral"
            lateral.meta["kf_complex_source"] = call.this.copy()
            lateral.meta[_POS] = isinstance(call, exp.Posexplode)
            # LATERAL VIEW OUTER posexplode(array) is written as a LEFT JOIN (sql.py's KfDuckDB, WR-1301): its
            # array stays as it is, so an empty or NULL one gives a row whose position is NULL too
            outer_rows = lateral.args.get("outer") and not isinstance(call, exp.Posexplode)
            if outer_rows:
                # placed, read once when it holds a call written later (array(size(m)), WR-387)
                later = any(n.meta.get(_WRITTEN) for n in call.this.walk())
                call.set("this", _placed("CASE WHEN {a} IS NULL OR ARRAY_LENGTH({a}) = 0 THEN [NULL] ELSE {a} END",
                                         read_once=later or bool(call.this.find(*_VOLATILE)), a=call.this))
            source = (_once_arg(call.this) or call.this.find(exp.Is).this) if outer_rows else call.this
            source.meta[_ARG] = True
    for node in _mine(list(statement.find_all(exp.Explode))):
        if not isinstance(node.parent, exp.Lateral) and type(node) in (exp.Explode, exp.Posexplode):
            node.meta[_POS] = type(node) is exp.Posexplode
            _mark(node, "explode", node.this)
    for node in [n for n in statement.walk() if n.meta.get(OUTER_GENERATOR)]:  # explode_outer, posexplode_outer
        kind = node.meta.pop(OUTER_GENERATOR)
        arg = next((a for a in node.walk() if a.meta.pop(OUTER_ARG, False)), None)
        if arg is not None:
            node.meta.update({_POS: kind == "posexplode", _OUTER: True, "kf_complex_source": arg.copy()})
            _mark(node, "explode", arg)
    for node in _mine(list(statement.find_all(exp.JSONFormat))):
        spark_json.options_of(node)  # an option this PC doesn't read is refused before anything is typed
        _mark(node, "to_json", node.this)
    statement = cast(exp.Expression, holder.expressions[0])
    statement.pop()
    for node in statement.walk():
        node.meta.pop(_WRITTEN, None)
    return statement


def spark_complex_types(statement: exp.Expr, conn: Any, kinds: tuple[str, ...] | None = None) -> exp.Expr:
    """``statement`` with the map forms and typed fixes in the module docstring (see _complex_types), then each
    reverse of an array written as LIST_REVERSE (_reverse_arrays) when ``kinds`` has "reverse"."""
    # Databricks SQL (ANSI) types arithmetic in lambdas as Spark does with ANSI on (_value_type, WR-976)
    token = _ANSI_TYPES.set(kinds is not None and "ansi_index" in kinds)
    try:
        statement = _complex_types(statement, conn, kinds)
        if kinds is None or "reverse" in kinds:
            statement = _reverse_arrays(statement, conn)
        return _lambda_fields(_having_aliases(_index_offsets(statement, conn,
                                                             ansi=kinds is not None and "ansi_index" in kinds)))
    finally:
        _ANSI_TYPES.reset(token)


_ANSI_TYPES: contextvars.ContextVar[bool] = contextvars.ContextVar("kf_complex_ansi_types", default=False)


def _having_aliases(statement: exp.Expr) -> exp.Expr:
    """HAVING r, where r names an aggregate in the select list, as that aggregate (WR-1306). DuckDB 2.0 refuses an
    alias whose expression may raise an error there ("the expression has side effects"), as Databricks SQL's
    checked arithmetic does, and Spark reads HAVING r as the select list's r. A name the query groups by is a
    column, and stays one."""
    for select in list(statement.find_all(exp.Select)):
        having = select.args.get("having")
        if having is None:
            continue
        aliases = {p.alias.lower(): p.this for p in select.expressions
                   if isinstance(p, exp.Alias) and p.this.find(exp.AggFunc) is not None}
        group = select.args.get("group")
        grouped = {c.name.lower() for c in group.find_all(exp.Column)} if group is not None else set()
        for column in list(having.find_all(exp.Column)):
            name = column.name.lower()
            if column.table or name not in aliases or name in grouped or column.find_ancestor(exp.Select) is not select:
                continue
            column.replace(exp.paren(aliases[name].copy()))
    return statement


def _read_fields(lam: exp.Lambda, names: set[str]) -> None:
    """Each r.l in ``lam``'s body, where r is one of ``names``, as STRUCT_EXTRACT(r, 'l')."""
    for node in list(lam.this.find_all(exp.Column, exp.Dot)):
        field = _lambda_field(node)
        if field is None or field[0].lower() not in names or node.parent is None:
            continue
        root = node.find(exp.Identifier) if isinstance(node, exp.Dot) else (
            node.args.get("catalog") or node.args.get("db") or node.args.get("table"))
        value: exp.Expr = exp.column(exp.to_identifier(field[0], quoted=bool(root and root.args.get("quoted"))))
        for name in field[1]:
            value = exp.Anonymous(this="STRUCT_EXTRACT", expressions=[value, exp.Literal.string(name)])
        value.type = node.type
        node.replace(value)


def own_lambda_fields_in_having(statement: exp.Expr) -> exp.Expr:
    """In a query with a HAVING, each r.l the rewrites' own kf_ lambdas read, as STRUCT_EXTRACT(r, 'l') (WR-1306).
    There DuckDB binds r.l as a table's column, so a HAVING over a decimal's avg, count_if or Databricks SQL's
    checked division stopped with "column a must appear in the GROUP BY clause". Run last (sql.duckdb_sql), after
    every rewrite has written its lambdas."""
    for select in list(statement.find_all(exp.Select)):
        if select.args.get("having") is None:
            continue
        for lam in list(select.find_all(exp.Lambda)):
            names = {v.name.lower() for v in lam.expressions if v.name.lower().startswith("kf_")}
            if names and lam.find_ancestor(exp.Select) is select:
                _read_fields(lam, names)
    return statement


def _lambda_fields(statement: exp.Expr) -> exp.Expr:
    """WR-364: r.l, where r is a lambda's argument, as STRUCT_EXTRACT(r, 'l'), and a struct literal's bare n as
    COALESCE(n). DuckDB binds n.l, and n as a struct's field ({'i': n}, which Databricks' index check writes), to a
    table's column n before the lambda's n, so transform(sa, n -> n.l) over a table with a column n stopped with a
    binder error and transform(a, n -> a[n]) read the column; Spark reads the lambda's n. DuckDB reads a lambda's
    argument first inside STRUCT_EXTRACT and in any other expression. Run after the index
    pass, which reads r.l's type, and each new node keeps the type of the one it replaces, so a bracket on it
    keeps its offset. The rewrites' own kf_ arguments never meet a column of that name (they are refused)."""
    for lam in list(statement.find_all(exp.Lambda)):
        names = {v.name.lower() for v in lam.expressions if not v.name.lower().startswith("kf_")}
        if not names:
            continue
        _read_fields(lam, names)
        for struct in list(lam.this.find_all(exp.Struct)):  # {'i': n}: DuckDB reads a struct's bare n from the column
            for field in struct.expressions:
                bare = field.expression if isinstance(field, exp.PropertyEQ) else None
                if isinstance(bare, (exp.Column, exp.Identifier)) and not (isinstance(bare, exp.Column) and bare.table) \
                        and bare.name.lower() in names:
                    held = exp.Coalesce(this=bare.copy())  # read as an expression, it is the lambda's n
                    held.type = bare.type
                    bare.replace(held)
    return statement


def _complex_types(statement: exp.Expr, conn: Any, kinds: tuple[str, ...] | None = None) -> exp.Expr:
    """``statement`` with the map forms and typed fixes in the module docstring. Its tables must be bound
    to the connection's views already. When its types can't be worked out it is returned as it was, but
    a to_json in it is refused (spark_json.Refused). ``kinds``: only those fixes (the others' marks stay).
    "to_json_or_duckdb" (Databricks SQL, WR-973) writes to_json as Spark does where it can, and keeps DuckDB's
    to_json, as before, where the type can't be worked out or holds a VARIANT; a type spark_json doesn't write (an
    interval) is refused by name, as in Spark SQL."""
    from .spark_ordering import spark_orderings
    statement = spark_orderings(statement, conn)  # Spark's comparisons and order of arrays, structs and maps
    fallback = kinds is not None and _OR_DUCKDB in kinds
    marked = [n for n in statement.walk() if _KEY in n.meta and (
        kinds is None or n.meta[_KEY] in kinds or (fallback and n.meta[_KEY] == "to_json"))]
    if not marked:
        return statement
    to_json = [n for n in marked if n.meta[_KEY] == "to_json"]
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify

    from .spark_decimals import _schema
    args = [n for n in statement.walk() if n.meta.get(_ARG)]
    for i, arg in enumerate(args):
        arg.meta[_ID] = i
    # a map a rewrite built, under a size, generator or text cast (CAST(map_concat(m, m2) AS STRING), WR-392)
    map_args = {a.meta[_ID] for n in marked if n.meta[_KEY] in ("size", "explode", "lateral", "text")
                for a in n.walk() if _ID in a.meta}
    def worked_out(keep: Any, alike: bool = False, overwrite: bool = False) -> dict[int, Any]:
        copy = statement.copy()
        for n in copy.walk():
            # a struct's field names keep their case: Spark's lowercase-insensitive names are compared so, but
            # typeof and to_json write them as given (named_struct('A', 9) is {"A":9}, R8C-S5)
            if isinstance(n, exp.Identifier) and isinstance(n.parent, (exp.PropertyEQ, exp.ColumnDef)) \
                    and n.parent.this is n and (isinstance(n.parent.parent, exp.Struct)
                                                or n.parent.find_ancestor(exp.DataType) is not None):
                n.meta["case_sensitive"] = True
        copy = qualify(copy, schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        for n in copy.walk():  # only the types rewrites gave (``keep``) are kept; the rest are worked out here
            if not keep(n):
                n.type = None
                if (literal := _decimal_literal_type(n)) is not None:
                    n.type = literal  # sqlglot types 1.50 as a double; Spark's is decimal(3,2) (WR-1216)
        stand_ins = []
        for n in [n for n in copy.find_all(exp.Cast) if n.meta.get(_KEY) == "bool_cast"]:
            # sqlglot doesn't type inside a cast (nor inside any typed node): its argument is typed on its own, and
            # the cast then takes its target type for what reads it, such as a text cast of it (WR-977)
            stand_in = exp.paren(n.this)
            stand_in.meta.update({k: v for k, v in n.meta.items() if k in (_ID, _ARG)})
            stand_ins.append((stand_in, n.args["to"]))
            n.replace(stand_in)
        annotate_types(copy, schema=schema, dialect="spark", overwrite_types=overwrite)
        for stand_in, to in stand_ins:
            stand_in.type = to.copy()
        seen: dict[int, Any] = {}
        for n in list(copy.find_all(exp.Reverse)):  # sqlglot types reverse as text; of an array it is that array
            typed = _value_type(n, seen)  # (WR-348), reverse(reverse(a)) too (WR-354)
            if typed is not None and typed.is_type(exp.DataType.Type.ARRAY):
                n.type = typed
        found = {n.meta[_ID]: n.type for n in copy.walk() if _ID in n.meta}
        for n in copy.walk():  # a map a rewrite built (map_filter, map_concat, ...): sqlglot can't type it (WR-370)
            if n.meta.get(_ID) in map_args and (n.type is None or any(  # array(map_concat(...)): ARRAY<UNKNOWN>
                    t.is_type(exp.DataType.Type.UNKNOWN) for t in n.type.find_all(exp.DataType))):
                typed = _value_type(n, seen)
                # a map (its keys or values may be untyped: each is then cast to text by what it holds), or an
                # array or struct of maps, all typed: array(map_concat(m, m2)) cast to STRING (WR-392)
                if typed is not None and (typed.is_type(exp.DataType.Type.MAP) or typed.is_type(*_COMPLEX) and not any(
                        t.is_type(exp.DataType.Type.UNKNOWN) for t in typed.find_all(exp.DataType))):
                    found[n.meta[_ID]] = typed
        if alike:  # a column written in several places (sql.spark_text_cast) is typed in some: any of them will do
            typed = {n.sql(): n.type for n in copy.find_all(exp.Column) if n.type is not None
                     and not n.is_type(exp.DataType.Type.UNKNOWN)}
            found.update({n.meta[_ID]: typed.get(n.sql()) for n in copy.walk()
                          if _ID in n.meta and found[n.meta[_ID]] is None and isinstance(n, exp.Column)})
        return found

    try:
        schema = _schema(conn)
        types = worked_out(lambda n: n.meta.get(TYPED))
        untyped = [n for n in marked if n.meta[_KEY] in ("size", "explode", "lateral") and any(
            types.get(a.meta[_ID]) is None for a in n.walk() if a.meta.get(_ARG) and _ID in a.meta)]
        if any(n.meta[_KEY] == "text" for n in marked):
            # A text cast keeps its type (STRING) for what reads it, which leaves what it casts untyped: sqlglot
            # doesn't type inside a typed node. Its argument's type is worked out with the types rewrites gave
            # let go everywhere but inside an argument.
            texts = worked_out(_in_arg, alike=True)
            for node in (n for n in marked if n.meta[_KEY] == "text"):
                for i in (a.meta[_ID] for a in node.walk() if a.meta.get(_ARG) and _ID in a.meta):
                    # the text pass's type where the first left a part unknown: transform_values(m, (k, v) -> v) of
                    # a map of arrays was MAP<UNKNOWN, UNKNOWN>, so its arrays were DuckDB's text, [1, NULL] (WR-974)
                    if types.get(i) is None or _unknowns(types[i]) > _unknowns(texts.get(i)):
                        types[i] = texts.get(i) or types.get(i)
        if untyped:
            # a map form inside a cast (Spark's overflow-checked size(m) * 2): sqlglot doesn't type inside a cast,
            # whose type is its target's, so its map is typed with every type worked out afresh (WR-370)
            fresh = worked_out(lambda n: False, overwrite=True)
            for node in untyped:
                for i in (a.meta[_ID] for a in node.walk() if a.meta.get(_ARG) and _ID in a.meta):
                    if types.get(i) is None and fresh.get(i) is not None and fresh[i].is_type(exp.DataType.Type.MAP):
                        types[i] = fresh[i]
    except Exception as exc:  # noqa: BLE001 - a type fix only: untyped statements keep the array forms; logged
        log.info("Spark map forms not applied: %s: %s", type(exc).__name__, exc)
        if to_json and not fallback:
            raise spark_json.refused(spark_json.UNTYPED, spark_json.UNTYPED_STEP) from None
        return _unmark(statement)
    # to_json is written last, innermost first, from its argument as the other fixes leave it
    json_types = [(n, types.get(n.this.meta.get(_ID, -1))) for n in to_json]
    # every size first, innermost first: an outer size (size(map('x', size(m)))) is written from its argument's text,
    # where an inner one not yet written would keep the array form (WR-370), and so are explode and sequence, which
    # left a size of a map inside them as ARRAY_LENGTH (explode(map('x', size(m))), sequence(1, size(m)), WR-387)
    marked = ([n for n in reversed(marked) if n.meta.get(_KEY) == "size"]
              + [n for n in marked if n.meta.get(_KEY) != "size"])
    bool_args = [(n, n.this) for n in marked if n.meta.get(_BOOL_MODE) is not None]  # before any is written
    for node in marked:
        if any(node is n for n in to_json):
            node.meta.pop(_KEY)
            continue
        kind = node.meta.pop(_KEY)
        source = node.meta.pop("kf_complex_source", None)
        plain = bool(node.meta.pop(_PLAIN, False))
        # a shift's own argument, not the shift itself when it is in turn another fix's argument (typeof)
        # never the node itself: a shift or sequence that is in turn typeof's argument (its start, WR-375), or a size
        # that is a sequence's stop (sequence(1, size(m)), WR-387)
        found = next((a for a in node.walk() if a.meta.get(_ARG) and not (kind in ("int_shift", "sequence", "size", "bool_cast")
                                                                            and a is node)), None)
        if kind == "reverse":
            continue  # written by _reverse_arrays, innermost first, once every other fix is in
        if kind == "text" and _sized_first(node):
            continue  # CAST(size(m) AS STRING): the count is text as DuckDB writes it, never the map (WR-388)
        if found is None:
            continue
        arg = found
        dtype = _arg_type(arg, types)
        if kind == "bool_cast" and isinstance(arg, (exp.RegexpSplit, exp.Split)):
            dtype = exp.DataType.build("ARRAY<VARCHAR>")  # split's text guard leaves it untyped; it is text (WR-977)
        elif kind == "bool_cast" and dtype is None:
            # a copy a rewrite made (Databricks' size names its value twice) may sit inside a cast sqlglot doesn't
            # type inside: the same SQL typed elsewhere will do (WR-977)
            dtype = next((t for n, a in bool_args if n is not node and a.sql() == arg.sql()
                          and (t := _arg_type(a, types)) is not None), None)
        if kind == "typeof" and _int_shift_type(arg, types) is not None:
            node.replace(exp.Literal.string("int"))  # a shift of an int is an int, though its SQL is a long
            continue
        end_type = None
        if kind == "sequence":
            dtype = _sequence_end_type(arg, types)  # an element of an inner sequence has its type (WR-382)
            end_type = _sequence_end_type(node.args["end"], types)
            # a NULL start or stop is typed as the other end, so the sequence is NULL of that type (WR-389)
            null_start, null_end = _null_typed(dtype, arg), _null_typed(end_type, node.args["end"])
            dtype, end_type = (end_type if null_start else dtype), (dtype if null_end else end_type)
        if dtype is None or dtype.is_type(exp.DataType.Type.UNKNOWN, exp.DataType.Type.NULL):
            continue
        is_map = dtype.is_type(exp.DataType.Type.MAP)
        # a generator reads its map as it is now, with the sizes inside it written (explode(map('x', size(m))), WR-387)
        value = arg if kind in ("lateral", "explode") else source if source is not None else arg
        if kind == "size" and is_map:
            node.replace(_size_tree(value, True, bool(node.meta.get(_ANSI))))
        elif kind == "sequence":
            _sequence(node, dtype, end_type)
        elif kind == "explode" and is_map:
            _explode_map(node, value)
        elif kind == "lateral" and is_map:
            _lateral_map(node, value)
        elif kind == "int_shift" and dtype.is_type(*_INT_SHIFTED):
            # spark_builtins_sql._int_when_int: the int path's value, typed as the int Spark gives
            new = exp.Cast(to=exp.DataType.build("INT"))
            new.meta[TYPED] = True
            new.type = exp.DataType.build("INT")
            node.replace(new)
            new.set("this", node)  # the node itself, not a copy: shifts inside it, still to fix, stay in the statement
        elif kind == "typeof" and (name := spark_json.type_name(dtype)) is not None:
            node.replace(exp.Literal.string(name))
        elif kind == "text" and dtype.is_type(*_COMPLEX):
            _complex_text(node, value, dtype, plain)
        elif kind == "bool_cast":
            _boolean_cast(node, value, dtype)
    for node, json_type in reversed(json_types):
        if not fallback:
            _to_json(node, json_type)
        elif json_type is not None and not json_type.is_type(exp.DataType.Type.UNKNOWN, exp.DataType.Type.NULL) \
                and not any(t.is_type(exp.DataType.Type.JSON) for t in json_type.find_all(exp.DataType)):
            _to_json(node, json_type)  # a type Spark writes in its own way (an interval) is refused, as in Spark SQL
    return _unmark(statement)


def _sized_first(node: exp.Expr) -> bool:
    """Whether a size this module wrote comes before any marked argument in ``node`` (a text cast): then what is
    cast is that count, or arithmetic on it, though the map inside the size is marked too (WR-388)."""
    for n in node.walk():
        if n is not node and n.meta.get(_SIZED):
            return True
        if n.meta.get(_ARG):
            return False
    return False


_INT_SHIFTED = (exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT, exp.DataType.Type.INT)


_REVERSE = "kf_complex_reverse"


def _reverse_arrays(statement: exp.Expr, conn: Any) -> exp.Expr:
    """WR-348: each reverse of an array as LIST_REVERSE, as DuckDB's REVERSE takes text only. Every reverse left in
    the statement once the other fixes are in is read, innermost first (so reverse(reverse(a)) and one a rewrite
    wrote out again, as size's and array_distinct's do, are each read on their own), as an array by the type the
    session's tables give its argument, or else by its argument's shape (_array_shaped). Anything else stays text."""
    reverses = [n for n in statement.find_all(exp.Reverse) if n.parent is not None]
    if not reverses:
        return statement
    for i, node in enumerate(reverses):
        node.meta[_REVERSE] = i
    types: dict[int, Any] = {}
    try:
        from sqlglot.optimizer.annotate_types import annotate_types
        from sqlglot.optimizer.qualify import qualify

        from .spark_decimals import _schema
        schema = _schema(conn)
        copy = statement.copy()
        for n in copy.walk():
            # a struct's field names keep their case: Spark's lowercase-insensitive names are compared so, but
            # typeof and to_json write them as given (named_struct('A', 9) is {"A":9}, R8C-S5)
            if isinstance(n, exp.Identifier) and isinstance(n.parent, (exp.PropertyEQ, exp.ColumnDef)) \
                    and n.parent.this is n and (isinstance(n.parent.parent, exp.Struct)
                                                or n.parent.find_ancestor(exp.DataType) is not None):
                n.meta["case_sensitive"] = True
        copy = qualify(copy, schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        seen: dict[int, Any] = {}
        types = {n.meta[_REVERSE]: _value_type(n.this, seen) for n in copy.find_all(exp.Reverse) if _REVERSE in n.meta}
    except Exception as exc:  # noqa: BLE001  # silent-ok: an untyped reverse is read by its shape only; logged
        log.info("reverse not typed: %s: %s", type(exc).__name__, exc)
    for node in sorted(reverses, key=lambda n: -sum(1 for _ in _ancestors(n))):  # innermost first
        dtype = types.get(node.meta.pop(_REVERSE))
        if (dtype is not None and dtype.is_type(exp.DataType.Type.ARRAY)) or _array_shaped(node.this):
            node.replace(exp.Anonymous(this="LIST_REVERSE", expressions=[node.this]))
        elif dtype is not None and dtype.is_type(exp.DataType.Type.DECIMAL, exp.DataType.Type.DOUBLE,
                                                 exp.DataType.Type.FLOAT):
            # the text Spark writes for the number, reversed: '8-E1' for a decimal 1E-8, where DuckDB reversed
            # '0.00000001'; the number is read once
            from .spark_builtins_sql import _java_text  # it imports this module's callers
            texted = _parse(f"REVERSE((LIST_TRANSFORM([kf_rev_arg], lambda kf_rev: {_java_text('kf_rev')}))[1])")
            node.replace(texted)
            next(c for c in texted.find_all(exp.Column) if c.name == "kf_rev_arg").replace(node.this)
    return statement


_INDEX = "kf_complex_index"
_ELEMENT = "kf_complex_element"  # an _INDEX bracket that is element_at's (from 1, and from the end below 0)


def _index_offsets(statement: exp.Expr, conn: Any, ansi: bool = False) -> exp.Expr:
    """WR-356: a[i] as the query wrote it, where Spark counts from 0 and DuckDB from 1. sqlglot adds DuckDB's 1 only
    to an index it types as a whole number on a base it types as an array or can't type, so a[n] of a column n
    read the element before (a[0] was NULL) and m[0] of a map column read key 1. Each is typed here from the
    session's tables, as the reverse fix is (_value_type): an array's whole-number index is given its type, so the
    1 is added, and a map is given its type, so its key is left as written. Anything else is left to sqlglot."""
    brackets = [n for n in statement.find_all(exp.Bracket) if n.meta.pop(_INDEX, False)]
    if not brackets:
        return statement
    for i, node in enumerate(brackets):
        node.meta[_INDEX] = i
    found: dict[int, tuple[Any, Any]] = {}
    try:
        from sqlglot.optimizer.annotate_types import annotate_types
        from sqlglot.optimizer.qualify import qualify

        from .spark_decimals import _schema
        schema = _schema(conn)
        copy = statement.copy()
        for n in copy.walk():
            # a struct's field names keep their case: Spark's lowercase-insensitive names are compared so, but
            # typeof and to_json write them as given (named_struct('A', 9) is {"A":9}, R8C-S5)
            if isinstance(n, exp.Identifier) and isinstance(n.parent, (exp.PropertyEQ, exp.ColumnDef)) \
                    and n.parent.this is n and (isinstance(n.parent.parent, exp.Struct)
                                                or n.parent.find_ancestor(exp.DataType) is not None):
                n.meta["case_sensitive"] = True
        copy = qualify(copy, schema=schema, dialect="spark", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="spark")
        seen: dict[int, Any] = {}
        for n in copy.find_all(exp.Bracket):
            if _INDEX in n.meta:
                base = _value_type(n.this, seen)
                if not _is_array(base) and _array_shaped(n.this):  # reverse(a), split(s, ','): rewritten already
                    base = exp.DataType.build("ARRAY<UNKNOWN>")
                elif (base is None or base.is_type(exp.DataType.Type.UNKNOWN)) and _map_shaped(n.this):
                    # map_filter(map_from_arrays(...)) whose parts sqlglot can't type: still a map, so a key, never
                    # an index sqlglot would add 1 to (WR-383)
                    base = exp.DataType.build("MAP<UNKNOWN, UNKNOWN>")
                found[n.meta[_INDEX]] = (base, n.expressions[0].type)
    except Exception as exc:  # noqa: BLE001  # silent-ok: an untyped index is left as sqlglot writes it; logged
        log.info("index not typed: %s: %s", type(exc).__name__, exc)
    for node in reversed(brackets):  # an inner bracket first, so a rewrite of it is what the outer one types
        if isinstance(node.this, (exp.Binary, exp.Concat)):  # concat(a, b)[n] is written a || b[n] (WR-363)
            node.set("this", exp.Paren(this=node.this))
        base, index = found.get(node.meta.pop(_INDEX), (None, None))
        if node.meta.pop(_ELEMENT, False):
            if ansi and _is_array(base):
                node.replace(_ansi_element(node.this, node.expressions[0]))
            continue
        if base is None:
            continue
        if base.is_type(exp.DataType.Type.MAP):
            node.this.type = base  # a key, never an index: sqlglot adds nothing to it
        elif _is_array(base) and (index is None or index.is_type(exp.DataType.Type.UNKNOWN)
                                  or index.is_type(*exp.DataType.INTEGER_TYPES)):
            if ansi:
                node.replace(_ansi_index(node.this, node.expressions[0]))
                continue
            node.this.type = base
            typed = index if index is not None and index.is_type(*exp.DataType.INTEGER_TYPES) else exp.DataType.build("INT")
            node.expressions[0].type = typed
            if not _whole_literal(node.expressions[0]):  # Spark's NULL for a negative index, never one from the end
                kept = exp.func("NULLIF", exp.func("GREATEST", node.expressions[0].copy(), exp.Literal.number(-1)),
                                exp.Literal.number(-1))
                kept.type = typed
                node.set("expressions", [kept])
    return statement


_ANSI_INDEX = "kf_ix"


def _whole_literal(index: exp.Expr) -> bool:
    """``index`` is a whole number of 0 or more written in the query, which DuckDB reads as Spark does."""
    return isinstance(index, exp.Literal) and not index.is_string and index.this.isdigit()


def _ansi_index(base: exp.Expr, index: exp.Expr) -> exp.Expr:
    """WR-360: Databricks SQL's a[i] (ANSI on): an index below 0 or past the end stops with INVALID_ARRAY_INDEX, where
    DuckDB reads from the end or gives NULL. The array and the index are each read once, through one lambda, so a
    chain a[i][j][k] grows linearly; a NULL array or index is NULL, as in Databricks. DuckDB reads kf_ix in the body
    as the lambda's own variable even where a column has that name, and a lambda variable of the person's named kf_...
    is refused before this (sql._no_reserved_names' kind), so the name can't be taken for another."""
    template = sqlglot.parse_one(
        f"(LIST_TRANSFORM([{{'a': kf_ix_base, 'i': kf_ix_index}}], {_ANSI_INDEX} -> CASE "
        f"WHEN struct_extract({_ANSI_INDEX}, 'i') < 0 OR struct_extract({_ANSI_INDEX}, 'i') >= "
        f"LEN(struct_extract({_ANSI_INDEX}, 'a')) THEN ERROR('[INVALID_ARRAY_INDEX] The index ' || "
        f"struct_extract({_ANSI_INDEX}, 'i') || ' is out of bounds. The array has ' || "
        f"LEN(struct_extract({_ANSI_INDEX}, 'a')) || ' elements. Use the SQL function `get()` to tolerate accessing "
        "element at invalid index and return NULL instead. If necessary set ansi_mode to false to bypass this error.') "
        f"ELSE struct_extract({_ANSI_INDEX}, 'a')[struct_extract({_ANSI_INDEX}, 'i') + 1] END))[1]", read="duckdb")
    for name, value in (("kf_ix_base", base), ("kf_ix_index", index)):
        next(c for c in template.find_all(exp.Column) if c.name == name).replace(value)
    return template


def _ansi_element(base: exp.Expr, index: exp.Expr) -> exp.Expr:
    """WR-377: Databricks SQL's element_at(a, i) (ANSI on): an index past either end stops with
    INVALID_ARRAY_INDEX_IN_ELEMENT_AT, in Databricks' words, where DuckDB gave NULL; try_element_at still gives NULL.
    Read once through one lambda, as _ansi_index is. No ABS: the smallest BIGINT has none (WR-378)."""
    template = sqlglot.parse_one(
        f"(LIST_TRANSFORM([{{'a': kf_ix_base, 'i': kf_ix_index}}], {_ANSI_INDEX} -> CASE "
        f"WHEN struct_extract({_ANSI_INDEX}, 'i') > LEN(struct_extract({_ANSI_INDEX}, 'a')) "
        f"OR struct_extract({_ANSI_INDEX}, 'i') < -LEN(struct_extract({_ANSI_INDEX}, 'a')) "
        f"THEN ERROR('[INVALID_ARRAY_INDEX_IN_ELEMENT_AT] The index ' || struct_extract({_ANSI_INDEX}, 'i') || "
        f"' is out of bounds. The array has ' || LEN(struct_extract({_ANSI_INDEX}, 'a')) || ' elements. Use "
        "`try_element_at` to tolerate accessing element at invalid index and return NULL instead. If necessary set "
        "ansi_mode to false to bypass this error.') "
        f"ELSE struct_extract({_ANSI_INDEX}, 'a')[struct_extract({_ANSI_INDEX}, 'i')] END))[1]", read="duckdb")
    for name, value in (("kf_ix_base", base), ("kf_ix_index", index)):
        next(c for c in template.find_all(exp.Column) if c.name == name).replace(value)
    return template


def _value_type(node: exp.Expr, seen: dict[int, Any]) -> Any:
    """``node``'s type, where sqlglot's is text or unknown for what is an array: a || b (concat) when either side is
    one, a reverse of one, an element of one (reverse(aa)[0]) or a map's value, transform's and filter's results, and a lambda's variable over one (x in
    transform(aa, x -> reverse(x)), WR-355). WR-363 adds struct fields (r.l, r.s.l, ma[n].l) and the maps and
    entry lists the map rewrites build. ``seen`` holds what is already worked out, so each node is read once."""
    from .spark_text_compare import _guarded  # a part of concat read through sql.concat_part's guard
    while isinstance(node, exp.Paren):
        node = node.this
    node = _guarded(node)
    key = id(node)
    if key not in seen:
        seen[key] = node.type
        typed = None
        if isinstance(node, (exp.DPipe, exp.Concat, exp.ArrayConcat)):
            parts = (node.args.get("this"), node.args.get("expression"), *node.expressions)
            typed = next((t for t in (_value_type(p, seen) for p in parts if p is not None) if _is_array(t)), None)
        elif isinstance(node, exp.Reverse):
            typed = _value_type(node.this, seen)
        elif isinstance(node, exp.Array) and node.expressions:  # array(x) of a lambda's x: sqlglot can't type x
            element = _value_type(node.expressions[0], seen)
            for other in node.expressions[1:]:  # each element, as Spark widens them: array(DATE, TIMESTAMP) is an
                known = _value_type(other, seen)  # array<timestamp>, not the first element's DATE (WR-980)
                if element is None or isinstance(other, exp.Null) or known is None \
                        or known.is_type(exp.DataType.Type.UNKNOWN):
                    continue
                element = _wider(element, known, arithmetic=False)
            typed = exp.DataType.build("ARRAY", expressions=[element]) \
                if element is not None and not element.is_type(exp.DataType.Type.UNKNOWN) else None
        elif isinstance(node, exp.Bracket) and len(node.expressions) == 1:
            held = _value_type(node.this, seen)
            typed = held.expressions[1] if held is not None and held.is_type(exp.DataType.Type.MAP) \
                and len(held.expressions) == 2 else _element_type(held)
        elif node.meta.get("kf_sorted_values") and isinstance(node.this, exp.Expr) \
                and isinstance(node.this.this, exp.Expr):  # spark_ordering.SORTED: Spark's order of the values
            typed = _value_type(node.this.this.this, seen)  # LIST_TRANSFORM(LIST_SORT(LIST_TRANSFORM(arg, ...)))
        elif isinstance(node, exp.Transform) and isinstance(node.args.get("expression"), exp.Lambda):
            body = node.args["expression"].this  # transform(aa, x -> x): an array of what its lambda gives (WR-361)
            element = _value_type(body, seen)
            typed = exp.DataType.build("ARRAY", expressions=[element]) \
                if element is not None and not element.is_type(exp.DataType.Type.UNKNOWN) else None
        elif isinstance(node, _SAME_ARRAY):  # filter(aa, ...), array_sort(aa): an array of aa's elements (WR-361)
            typed = _value_type(node.this, seen)
        elif isinstance(node, tuple(_GROWN_ARRAY)):  # array_append(v, 9), slice(v, 1, 2): still v's type when nothing widens (WR-976)
            held = _value_type(node.this, seen)
            element = _element_type(held) if not _decimal_literal(node) else None
            others = [_value_type(a, seen) for k, a in node.args.items()  # a NULL element takes the array's type
                      if k in _GROWN_ARRAY[node.__class__] and not isinstance(a, exp.Null)]
            others = [_element_type(o) if isinstance(node, _TWO_ARRAYS) else o for o in others]
            for other in others:  # the wider element, as Spark widens: array_append(ints, 9.5D) is an array<double>
                element = _wider(element, other, arithmetic=False)
            typed = exp.DataType.build("ARRAY", expressions=[element]) if element is not None else None
        elif isinstance(node, (exp.Add, exp.Sub, exp.Mul)) and not _decimal_literal(node):
            # x + 1 in a lambda: whole numbers, floats and doubles (WR-976)
            typed = _wider(_value_type(node.this, seen), _value_type(node.expression, seen), arithmetic=True)
        elif isinstance(node, exp.Div) and not _decimal_literal(node):  # Spark's / of these is a double (WR-976)
            sides = [_value_type(node.this, seen), _value_type(node.expression, seen)]
            typed = exp.DataType.build("DOUBLE") if all(t is not None and t.is_type(*_SAME_ARITHMETIC)
                                                         for t in sides) else None
        elif isinstance(node, exp.Anonymous) and str(node.this).upper() in _SAME_ARRAY_CALLS and node.expressions:
            typed = _value_type(node.expressions[0], seen)  # the same, as the rewrites before write them
        elif isinstance(node, (exp.Case, exp.Coalesce)):  # array_distinct's CASE: the first branch that is an array
            values = [*(i.args.get("true") for i in node.args.get("ifs") or []), node.args.get("default")] \
                if isinstance(node, exp.Case) else [node.this, *node.expressions]
            typed = next((t for t in (_value_type(v, seen) for v in values if v is not None)
                          if _is_array(t) or t is not None and t.is_type(exp.DataType.Type.MAP)), None)  # map_zip_with
            # Databricks' x / 2 (its DIVIDE_BY_ZERO CASE): the one type of the branches that don't stop (WR-976)
            branches = [_value_type(v, seen) for v in values
                        if v is not None and not isinstance(v, exp.Null) and not _stops(v)]
            branch_types: set[str] = {t.sql() for t in branches if t is not None}
            if typed is None and isinstance(node, exp.Case) and len(branch_types) == 1 and None not in branches:
                typed = exp.DataType.build(branch_types.pop())
        elif _is_reduce_element(node):
            typed = _reduce_element(node, seen)
        elif (reduce_ := _reduce_of_accumulator(node)) is not None:
            typed = _reduce_start(reduce_, seen)
        elif (field := _lambda_field(node)) is not None:  # r.l, r.s.l: fields of a lambda's struct (WR-363)
            variable, names = field
            host = _lambda_host(node, variable)
            typed = None if host is None else _element_type(_value_type(host, seen))
            for name in names:
                typed = _field_type(typed, name)
        elif isinstance(node, exp.Dot) and isinstance(node.expression, exp.Identifier):  # ma[n].l, filter(...)[0].l
            typed = _field_type(_value_type(node.this, seen), node.expression.name)
        elif isinstance(node, exp.Anonymous) and str(node.this).upper() in ("MAP_ENTRIES", "MAP_VALUES") \
                and len(node.expressions) == 1:  # map lambdas' rewrites and map_values (WR-363)
            typed = _map_entries_type(_value_type(node.expressions[0], seen), str(node.this).upper())
        elif isinstance(node, exp.MapCat) or isinstance(node, exp.Anonymous) and str(node.this).upper() == "MAP_CONCAT":
            maps = [node.this, node.args.get("expression")] if isinstance(node, exp.MapCat) else node.expressions
            typed = next((t for t in (_value_type(p, seen) for p in maps if p is not None)
                          if t is not None and t.is_type(exp.DataType.Type.MAP)), None)
        elif isinstance(node, exp.Struct) and node.expressions \
                and all(isinstance(f, exp.PropertyEQ) for f in node.expressions):  # transform_values' {key, value}
            kinds = [_value_type(f.expression, seen) or exp.DataType.build("UNKNOWN") for f in node.expressions]
            typed = exp.DataType(this=exp.DataType.Type.STRUCT, nested=True, expressions=[  # a field may be UNKNOWN
                exp.ColumnDef(this=exp.to_identifier(f.name), kind=k.copy()) for f, k in zip(node.expressions, kinds, strict=True)])
        elif isinstance(node, exp.MapKeys):  # map_zip_with's keys (WR-363)
            held = _value_type(node.this, seen)
            typed = exp.DataType.build("ARRAY", expressions=[held.expressions[0].copy()]) if held is not None \
                and held.is_type(exp.DataType.Type.MAP) and len(held.expressions) == 2 else None
        elif isinstance(node, exp.MapFromEntries):  # the map that map_filter's and transform_values' rewrites give
            typed = _map_entries_type(_value_type(node.this, seen), "MAP_FROM_ENTRIES")
        elif isinstance(node, exp.Identifier) or isinstance(node, exp.Column) and not node.table:
            host = _lambda_host(node)
            typed = None if host is None else _element_type(_value_type(host, seen))
        if typed is not None and not typed.is_type(exp.DataType.Type.UNKNOWN):  # r.l's key: INT (WR-363)
            seen[key] = typed
    return seen[key]


_SAME_ARRAY = (exp.ArrayFilter, exp.ArraySort, exp.ArrayDistinct, exp.ArrayCompact,
               *(c for c in (getattr(exp, "SortArray", None),) if c is not None))


# Arrays of the first array's elements when the other argument named here is of that type: an element (for
# array_append, array_prepend, array_insert, array_remove) or an array (array_except); slice's
# other arguments are positions.
_GROWN_ARRAY: dict[type, tuple[str, ...]] = {
    exp.ArrayAppend: ("expression",), exp.ArrayPrepend: ("expression",), exp.ArrayInsert: ("expression",),
    exp.ArrayRemove: ("expression",), exp.ArrayExcept: ("expression",),
    exp.ArraySlice: ()}
_TWO_ARRAYS = (exp.ArrayExcept,)
# narrowest first: Spark's +, - and * give the wider of two of these
_SAME_ARITHMETIC = (exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT, exp.DataType.Type.INT,
                    exp.DataType.Type.BIGINT, exp.DataType.Type.FLOAT, exp.DataType.Type.DOUBLE)


_WHOLE_ARITHMETIC = _SAME_ARITHMETIC[:4]


def _wider(left: Any, right: Any, arithmetic: bool) -> Any:
    """The type Spark gives two values of ``left`` and ``right`` (an array function's elements, or with
    ``arithmetic`` the two sides of +, - or *): the same text type, or the wider of two whole numbers, floats and
    doubles; None for any other pair. With ANSI on (Databricks SQL) Spark's arithmetic makes a float with a whole
    number a double, which DuckDB doesn't, so that pair is None; its array functions keep the float."""
    if left is None or right is None:
        return None
    if left.is_type(*_TEXT_TYPES) and right.is_type(*_TEXT_TYPES) and not arithmetic:
        return exp.DataType.build("VARCHAR")
    if not arithmetic and _is_array(left) and _is_array(right):  # array(array(DATE), array(TIMESTAMP)) (WR-980)
        inner = _wider(_element_type(left), _element_type(right), arithmetic=False)
        return exp.DataType.build("ARRAY", expressions=[inner]) if inner is not None else None
    if not arithmetic and left.is_type(*_DATETIMES) and right.is_type(*_DATETIMES) and left != right:
        # Spark's tightest type: a date with a timestamp is that timestamp; a timestamp with a timestamp_ntz is a
        # timestamp (WR-980)
        kinds = {left.this, right.this}
        zoned = kinds & {exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.TIMESTAMPLTZ}
        return exp.DataType.build("TIMESTAMPTZ" if zoned else "TIMESTAMP")
    if left == right and not left.is_type(*_SAME_ARITHMETIC):
        return None if arithmetic else left.copy()
    if not (left.is_type(*_SAME_ARITHMETIC) and right.is_type(*_SAME_ARITHMETIC)):
        return None
    if arithmetic and _ANSI_TYPES.get() and {left.this, right.this} & {exp.DataType.Type.FLOAT} \
            and (left.is_type(*_WHOLE_ARITHMETIC) or right.is_type(*_WHOLE_ARITHMETIC)):
        return None  # Spark adds them as doubles, where DuckDB adds floats: its value isn't Spark's, so it isn't typed
    return max(left, right, key=lambda t: _SAME_ARITHMETIC.index(t.this)).copy()


_TEXT_TYPES = (exp.DataType.Type.VARCHAR, exp.DataType.Type.TEXT)
_DATETIMES = (exp.DataType.Type.DATE, exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPTZ,
              exp.DataType.Type.TIMESTAMPLTZ, exp.DataType.Type.TIMESTAMPNTZ)


def _decimal_literal(node: exp.Expr) -> bool:
    """Whether a direct argument of ``node`` is a number written with a point and no exponent (1.5): a decimal in
    Spark, which sqlglot types as a double, so nothing here is typed from it."""
    return any(isinstance(a, exp.Literal) and not a.is_string and "." in a.this and "e" not in a.this.lower()
               for a in (n.unnest() for n in node.iter_expressions()))


def _stops(node: exp.Expr) -> bool:
    return isinstance(node, exp.Anonymous) and str(node.this).upper() == "ERROR"


_SAME_ARRAY_CALLS = ("LIST_SORT", "LIST_REVERSE_SORT", "ARRAY_SORT", "ARRAY_REVERSE_SORT", "LIST_DISTINCT",
                     "LIST_REVERSE", "LIST_FILTER")


def _unknowns(dtype: Any) -> float:
    """How many parts of ``dtype`` are UNKNOWN; no type at all counts as more than any."""
    if dtype is None:
        return float("inf")
    return sum(1 for t in dtype.find_all(exp.DataType) if t.is_type(exp.DataType.Type.UNKNOWN))


def _is_array(dtype: Any) -> bool:
    return dtype is not None and dtype.is_type(exp.DataType.Type.ARRAY)


def _element_type(dtype: Any) -> Any:
    return dtype.expressions[0] if _is_array(dtype) and dtype.expressions else None


def _lambda_host(column: exp.Expr, name: str | None = None) -> exp.Expr | None:
    """The array whose elements a lambda variable named as ``column`` stands for: transform(a, x -> ...)'s a for x
    (and filter's and exists'), aggregate(a, s, (acc, x) -> ...)'s a for x; None for any other name."""
    wanted = (name if name is not None else column.name).lower()  # name: r of r.l, a field of a lambda's struct
    for node in _ancestors(column):
        if not isinstance(node, exp.Lambda):
            continue
        names = [v.name.lower() for v in node.expressions]
        if wanted not in names:
            continue
        host, place = node.parent, names.index(wanted)
        if isinstance(host, exp.Reduce):
            return host.this if node is host.args.get("merge") and place == 1 else None
        if isinstance(host, (exp.Transform, exp.ArrayFilter, exp.Exists)) and place == 0 \
                and node is host.args.get("expression"):
            return host.this
        return None  # named by a lambda this doesn't read: it hides any column of that name
    return None


def _lambda_field(node: exp.Expr) -> tuple[str, tuple[str, ...]] | None:
    """(r, (l,)) for r.l and (r, (s, l)) for r.s.l, read as a column with table (and db) r or as struct fields of
    r; None for anything else. Whether r is a lambda's variable is _lambda_host's to say."""
    if isinstance(node, exp.Column) and node.table:
        parts = [p.name for p in (node.args.get("catalog"), node.args.get("db"), node.args.get("table")) if p]
        return parts[0], (*parts[1:], node.name)
    if isinstance(node, exp.Dot) and isinstance(node.this, (exp.Identifier, exp.Column)) \
            and not (isinstance(node.this, exp.Column) and node.this.table) and isinstance(node.expression, exp.Identifier):
        return node.this.name, (node.expression.name,)
    return None


def _map_entries_type(held: Any, name: str) -> Any:
    """MAP_ENTRIES of a MAP<K, V>: an ARRAY<STRUCT<key K, value V>>; MAP_VALUES of one: an ARRAY<V>;
    MAP_FROM_ENTRIES of an ARRAY<STRUCT<key K, value V>>: the MAP<K, V>."""
    if name in ("MAP_ENTRIES", "MAP_VALUES"):
        if held is None or not held.is_type(exp.DataType.Type.MAP) or len(held.expressions) != 2:
            return None
        if name == "MAP_VALUES":
            return exp.DataType.build("ARRAY", expressions=[held.expressions[1].copy()])
        fields = [exp.ColumnDef(this=exp.to_identifier(f), kind=k.copy())
                  for f, k in zip(("key", "value"), held.expressions, strict=True)]
        return exp.DataType.build("ARRAY", expressions=[exp.DataType(this=exp.DataType.Type.STRUCT, expressions=fields,
                                                                     nested=True)])
    key, value = _field_type(_element_type(held), "key"), _field_type(_element_type(held), "value")
    return None if key is None or value is None else \
        exp.DataType(this=exp.DataType.Type.MAP, expressions=[key.copy(), value.copy()], nested=True)


def _field_type(struct: Any, name: str) -> Any:
    """The type of field ``name`` of a STRUCT type, None if it isn't one or has no such field."""
    if struct is None or not struct.is_type(exp.DataType.Type.STRUCT):
        return None
    for field in struct.expressions:
        if isinstance(field, exp.ColumnDef) and field.name.lower() == name.lower():
            return field.args.get("kind")
    return None


def _is_reduce_element(node: exp.Expr) -> bool:
    """kf_b.x, as a column or a struct field (sqlglot reads it either way)."""
    if isinstance(node, exp.Column):
        return node.table.lower() == "kf_b" and node.name.lower() == "x"
    return isinstance(node, exp.Dot) and isinstance(node.this, (exp.Identifier, exp.Column)) \
        and node.this.name.lower() == "kf_b" and node.expression.name.lower() == "x"


def _reduce_element(column: exp.Expr, seen: dict[int, Any]) -> Any:
    """kf_b.x, an element as sql._REDUCE_FINISH hands it to aggregate's merge: LIST_REDUCE(LIST_CONCAT([start],
    LIST_TRANSFORM(kf_arr, kf_e -> {'s': NULL, 'x': kf_e})), (kf_a, kf_b) -> ...), with kf_arr the array. Typed as
    an element of that array, so reverse(x) in the merge is an array's reverse (sql reads the array once, WR-350)."""
    for node in _ancestors(column):
        if isinstance(node, exp.Lambda) and [v.name.lower() for v in node.expressions] == ["kf_a", "kf_b"]:
            reduce_ = node.parent
            listed = reduce_.expressions[0] if isinstance(reduce_, exp.Anonymous) and reduce_.expressions else None
            each = next((t for t in listed.find_all(exp.Transform)
                         if isinstance(t.args.get("expression"), exp.Lambda)
                         and [v.name.lower() for v in t.args["expression"].expressions] == ["kf_e"]), None) \
                if listed is not None else None
            return None if each is None else _element_type(_value_type(each.this, seen))
    return None


def _reduce_of_accumulator(node: exp.Expr) -> exp.Expr | None:
    """The LIST_REDUCE whose accumulator ``node`` is, as sql._REDUCE_FINISH writes it: LIST_REDUCE(...).s (what
    finish reads, WR-362) or kf_a.s (what merge reads); None for anything else."""
    if not isinstance(node, (exp.Dot, exp.Column)):
        return None
    if isinstance(node, exp.Dot):
        held, field = node.this, node.expression.name.lower()
        if field == "s" and isinstance(held, exp.Anonymous) and str(held.this).upper() == "LIST_REDUCE":
            return held
        if not (field == "s" and isinstance(held, (exp.Identifier, exp.Column)) and held.name.lower() == "kf_a"):
            return None
    elif not (node.table.lower() == "kf_a" and node.name.lower() == "s"):
        return None
    for up in _ancestors(node):
        if isinstance(up, exp.Lambda) and [v.name.lower() for v in up.expressions] == ["kf_a", "kf_b"]:
            return up.parent if isinstance(up.parent, exp.Anonymous) else None
    return None


def _reduce_start(reduce_: exp.Expr, seen: dict[int, Any]) -> Any:
    """The type of a LIST_REDUCE's start value, {'s': start, 'x': NULL} in sql._REDUCE_FINISH: Databricks and Spark
    keep the accumulator in that type (merge returning another type is refused), so it is the accumulator's."""
    listed = reduce_.expressions[0] if isinstance(reduce_, exp.Anonymous) and reduce_.expressions else None
    first = None if listed is None else listed.find(exp.Struct)
    start = next((p.expression for p in (first.expressions if first is not None else [])
                  if isinstance(p, exp.PropertyEQ) and p.this.name.lower() == "s"), None)
    return None if start is None else _value_type(start, seen)


def _ancestors(node: exp.Expr) -> Any:
    while node.parent is not None:
        node = node.parent
        yield node


# what always gives an array, as the rewrites before write it (LIST_TRANSFORM, STR_SPLIT_REGEX, ...), for a reverse
# whose argument sqlglot can't type (WR-348): DuckDB's REVERSE takes text only, and LIST_REVERSE lists only
_ARRAY_SHAPED = (exp.Array, exp.Transform, exp.ArrayFilter, exp.RegexpSplit, exp.Split, exp.MapKeys, exp.ArraySlice,
                 exp.ArrayConcat, exp.Flatten, exp.ArrayAgg, exp.GenerateSeries, exp.ArrayDistinct, exp.ArrayAppend,
                 exp.ArrayPrepend, exp.ArrayCompact, exp.RegexpExtractAll, exp.ArraySort,
                 *(c for c in (getattr(exp, "SortArray", None),) if c is not None))
_ARRAY_CALLS = ("MAP_VALUES", "LIST_REVERSE", "LIST_ZIP", "LIST_VALUE", "STRING_SPLIT", "STRING_SPLIT_REGEX", "LIST_SORT",
                "LIST_REVERSE_SORT", "ARRAY_SORT", "ARRAY_REVERSE_SORT", "LIST_DISTINCT", "LIST_INTERSECT")


_MAP_SHAPED = (exp.Map, exp.VarMap, exp.MapFromEntries, exp.ToMap)
_MAP_CALLS = ("MAP_CONCAT", "MAP_FROM_ENTRIES", "MAP_FILTER", "MAP_ZIP_WITH", "TRANSFORM_KEYS", "TRANSFORM_VALUES")


def _map_shaped(node: exp.Expr) -> bool:
    """Whether ``node`` always gives a map (or NULL): a map built by a call, as rewrites leave it (WR-383)."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, _MAP_SHAPED):
        return True
    if isinstance(node, exp.Cast):
        return node.to.is_type(exp.DataType.Type.MAP)
    return isinstance(node, exp.Anonymous) and node.name.upper() in _MAP_CALLS


def _array_shaped(node: exp.Expr) -> bool:
    """Whether ``node`` always gives an array (or NULL): one of _ARRAY_SHAPED, a cast to an array, or a CASE,
    COALESCE or bracket whose every value does."""
    from .spark_text_compare import _guarded  # a part of concat read through sql.concat_part's guard
    while isinstance(node, exp.Paren):
        node = node.this
    node = _guarded(node)
    if isinstance(node, _ARRAY_SHAPED):
        return True
    if isinstance(node, exp.Cast):
        return node.to.is_type(exp.DataType.Type.ARRAY)
    if isinstance(node, exp.Anonymous):
        return node.name.upper() in _ARRAY_CALLS
    if isinstance(node, exp.Case):
        values = [i.args.get("true") for i in node.args.get("ifs") or []] + [node.args.get("default")]
        known = [v for v in values if v is not None and not isinstance(v, exp.Null)
                 and not (isinstance(v, exp.Anonymous) and v.name.upper() == "ERROR")]
        return bool(known) and all(_array_shaped(v) for v in known)
    if isinstance(node, exp.Coalesce):
        return all(_array_shaped(v) for v in [node.this, *node.expressions])
    if isinstance(node, (exp.DPipe, exp.Concat)):  # concat: of arrays when any part is one
        return any(_array_shaped(part) for part in (node.args.get("this"), node.args.get("expression"),
                                                     *node.expressions) if part is not None)
    if isinstance(node, exp.Bracket):  # (LIST_TRANSFORM([...], kf_once -> <array>))[1]: a value read once
        inner = node.this
        while isinstance(inner, exp.Paren):
            inner = inner.this
        return (isinstance(inner, exp.Transform) and isinstance(inner.expression, exp.Lambda)
                and _array_shaped(inner.expression.this))
    return False


_WHOLE = (exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT, exp.DataType.Type.INT, exp.DataType.Type.BIGINT)
_DATES = (exp.DataType.Type.DATE, exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPTZ,
          exp.DataType.Type.TIMESTAMPLTZ, exp.DataType.Type.TIMESTAMPNTZ)


def _sequence(node: exp.Expr, start: Any, end: Any) -> None:
    """Spark's sequence: without a step it counts down when start is past stop, by 1 or by a day (DuckDB's
    generate_series counts up only, and takes no dates); its elements are the wider of start's and stop's types
    (tinyint to bigint, a date, or a timestamp); a date or timestamp step is added to start once per element
    (start + i * step, so 2024-01-31 by a month reaches 2024-03-31, where DuckDB's series adds it to the last
    value and gives 2024-03-29) (WR-375). Left as DuckDB's when either type isn't known or is another type."""
    if end is None or end.is_type(exp.DataType.Type.UNKNOWN, exp.DataType.Type.NULL):
        return
    parts = {"s": node.args["start"], "e": node.args["end"]}
    step = node.args.get("step")
    if step is not None:
        parts["b"] = step
    if start.is_type(*_WHOLE) and end.is_type(*_WHOLE):
        whole = max((start.this, end.this), key=_WHOLE.index).value
        if step is None:
            by = "CASE WHEN {s} <= {e} THEN 1 ELSE -1 END"
            # placed, not rebuilt from text: a sequence inside start or stop keeps its node, and is written in
            # turn (WR-382)
            node.replace(_placed(f"CAST(GENERATE_SERIES({{s}}, {{e}}, {by}) AS {whole}[])",
                                 read_once=_nested_sequence(parts), **parts))
            return
        # a step that can't reach stop stops, as Spark's does; start = stop is [start] by any step (WR-381)
        node.replace(_placed(
            f"CASE WHEN {{s}} = {{e}} THEN CAST([{{s}}] AS {whole}[]) "
            f"WHEN ({{s}} < {{e}} AND {{b}} <= 0) OR ({{s}} > {{e}} AND {{b}} >= 0) THEN {_illegal_steps('{s}', '{e}', '{b}')} "
            f"ELSE CAST(GENERATE_SERIES({{s}}, {{e}}, {{b}}) AS {whole}[]) END", read_once=True, **parts))
        return
    if not (start.is_type(*_DATES) and end.is_type(*_DATES)):
        return
    if start.is_type(exp.DataType.Type.DATE) and end.is_type(exp.DataType.Type.DATE):
        kind = "DATE"
    elif any(t.is_type(exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.TIMESTAMPLTZ) for t in (start, end)):
        kind = "TIMESTAMPTZ"
    else:
        kind = "TIMESTAMP"
    point = "TIMESTAMPTZ" if kind == "TIMESTAMPTZ" else "TIMESTAMP"
    by = "{b}" if step is not None else "CASE WHEN {s} <= {e} THEN INTERVAL 1 DAY ELSE -INTERVAL 1 DAY END"
    if step is not None:  # a step that can't reach stop stops, as Spark's does (WR-381)
        stuck = (f"({{s}} < {{e}} AND CAST({{s}} AS {point}) + {{b}} <= CAST({{s}} AS {point})) OR "
                 f"({{s}} > {{e}} AND CAST({{s}} AS {point}) + {{b}} >= CAST({{s}} AS {point}))")
    # DuckDB's series has at least as many values as Spark's (a month added again and again can only fall back a
    # day at a month's end), so its length bounds i; each value past stop is dropped
    values = (f"LIST_TRANSFORM(RANGE(LEN(GENERATE_SERIES(CAST({{s}} AS {point}), CAST({{e}} AS {point}), {by}))), "
              f"kf_i -> CAST(CAST({{s}} AS {point}) + {by} * kf_i AS {kind}))")
    kept = f"LIST_FILTER({values}, kf_v -> CASE WHEN {{s}} <= {{e}} THEN kf_v <= {{e}} ELSE kf_v >= {{e}} END)"
    # start, stop and step are read once, outside the lambdas: a column named kf_i or kf_v isn't shadowed
    refused = ""
    if step is not None:
        if kind == "DATE":  # Spark takes a date step of whole days (or months) only, and not 0 (WR-382)
            moved = "CAST({s} AS TIMESTAMP) + {b}"
            refused += (f"WHEN {moved} = CAST({{s}} AS TIMESTAMP) OR CAST({moved} AS TIME) <> TIME '00:00:00' "
                        f"THEN ERROR('{_DATE_STEP}') ")
        # start = stop is [start] by any other step, as Spark's (WR-382)
        refused += (f"WHEN {{s}} = {{e}} THEN [CAST({{s}} AS {kind})] "
                    f"WHEN {stuck} THEN {_illegal_steps('{s}', '{e}', '{b}')} ")
    node.replace(_placed(f"CASE WHEN {{s}} IS NULL OR {{e}} IS NULL THEN NULL {refused}ELSE {kept} END", read_once=True,
                         **parts))


_DATE_STEP = ("sequence step must be an interval day to second of day granularity if start and end values are "
              "dates")


def _illegal_steps(start: str, stop: str, step: str) -> str:
    """Spark's own words for a sequence step that can't reach stop (WR-381)."""
    return (f"ERROR('requirement failed: Illegal sequence boundaries: ' || CAST({start} AS VARCHAR) || ' to ' || "
            f"CAST({stop} AS VARCHAR) || ' by ' || CAST({step} AS VARCHAR))")


def _null_typed(kind: Any, value: exp.Expr) -> bool:
    """Whether ``value`` is a bare NULL (typed NULL, or not typed at all)."""
    return isinstance(value.unnest(), exp.Null) or (kind is not None and kind.is_type(exp.DataType.Type.NULL))


def _nested_sequence(parts: dict[str, exp.Expr]) -> bool:
    """A sequence inside start, stop or step: the outer one reads its parts once, so nesting grows linearly."""
    return any(part.find(exp.GenerateSeries) is not None for part in parts.values())


def _sequence_end_type(arg: exp.Expr, types: dict[int, Any]) -> Any:
    """A sequence's start or stop type: its own, or, for an element of an inner sequence (element_at(sequence(k,
    1), 1), sequence(...)[0]), the inner one's element type, the wider of its start's and stop's (WR-382); for a
    cast a rewrite wrote as a CASE (CAST(s AS DATE), to_date(s) in Spark SQL), the type its casts give (WR-389); for
    a try_cast, its target's (WR-391)."""
    own = _arg_type(arg, types)
    if own is not None and not own.is_type(exp.DataType.Type.UNKNOWN, exp.DataType.Type.NULL):
        return own
    inner = arg.unnest()
    if isinstance(inner, (exp.Cast, exp.TryCast)) and inner.to.is_type(*_DATES, *_WHOLE):
        return inner.to  # a try_cast sqlglot leaves untyped (Databricks' try_to_date(s), WR-391): its target's type
    if isinstance(inner, exp.Case):  # a cast a rewrite wrote as a CASE (Spark's text to DATE, to_date): its casts' type
        casts = {v.to.sql() : v.to for v in [*(i.args.get("true") for i in inner.args.get("ifs") or []),
                                              inner.args.get("default")] if isinstance(v, (exp.Cast, exp.TryCast))}
        kinds = list(casts.values())
        return kinds[0] if len(kinds) == 1 and kinds[0].is_type(*_DATES, *_WHOLE) else own
    if not (isinstance(inner, exp.Bracket) and isinstance(inner.this.unnest(), exp.GenerateSeries)):
        return own
    series = inner.this.unnest()
    start = _sequence_end_type(series.args["start"], types)
    end = _sequence_end_type(series.args["end"], types)
    if start is None or end is None:
        return own
    if start.is_type(*_WHOLE) and end.is_type(*_WHOLE):
        return max((start, end), key=lambda t: _WHOLE.index(t.this))
    if start.is_type(*_DATES) and end.is_type(*_DATES):
        return start if start.is_type(exp.DataType.Type.DATE) and end.is_type(exp.DataType.Type.DATE) else (
            end if start.is_type(exp.DataType.Type.DATE) else start)
    return own


def _arg_type(arg: exp.Expr, types: dict[int, Any]) -> Any:
    """``arg``'s type: the one a fix already gave it (a shift of an int cast to INT, written before the shift
    around it), else the one worked out before any fix."""
    parent = arg.parent
    if isinstance(parent, exp.Cast) and parent.meta.get(TYPED) and parent.this is arg and parent.type is not None:
        return parent.type
    return _int_shift_type(arg, types) or types.get(arg.meta.get(_ID, -1))


def _decimal_literal_type(node: exp.Expr) -> exp.DataType | None:
    """DECIMAL(p,s) for a number literal with a point and no exponent (1.50 is decimal(3,2) in Spark, as in
    DuckDB), else None. sqlglot types it as a double, so typeof(named_struct('a', 1.5)) said struct<a:double>
    and CAST(named_struct('a', 1.50) AS STRING) wrote {1.5}, where Spark writes {1.50} (WR-1216)."""
    if not isinstance(node, exp.Literal) or node.is_string:
        return None
    text = node.name
    if "." not in text or not text.replace(".", "", 1).isdigit():
        return None
    whole, frac = text.split(".")
    scale = len(frac)
    precision = max(len(whole.lstrip("0")) + scale, 1)
    if precision > 38:
        return None
    return exp.DataType.build(f"DECIMAL({precision}, {scale})")


def _int_shift_type(value: exp.Expr, types: dict[int, Any]) -> exp.DataType | None:
    """INT when ``value`` is a shift of a tinyint, smallint or int not yet cast to one (an "int_shift" mark
    written after the typeof around it), else None."""
    while isinstance(value, exp.Paren) and value.meta.get(_KEY) != "int_shift":
        value = value.this
    if value.meta.get(_KEY) != "int_shift":
        return None
    arg = next((a for a in value.walk() if a is not value and a.meta.get(_ARG)), None)
    dtype = _arg_type(arg, types) if arg is not None else None  # a shift of a shift of an int is an int too
    return exp.DataType.build("INT") if dtype is not None and dtype.is_type(*_INT_SHIFTED) else None


def _to_json(node: exp.Expr, dtype: exp.DataType | None) -> None:
    """to_json ``node`` as Spark writes its argument of type ``dtype`` (spark_json)."""
    if dtype is None or dtype.is_type(exp.DataType.Type.UNKNOWN, exp.DataType.Type.NULL):
        raise spark_json.refused(spark_json.UNTYPED, spark_json.UNTYPED_STEP)
    options = spark_json.options_of(node)
    value = node.this
    if isinstance(value, exp.Column):
        node.replace(_parse(spark_json.to_json_sql(_sql(value), dtype, options)))
        return
    # The argument is written many times over, so it is read once, through a one-element list. It goes in
    # as it is, not as SQL text read again: DuckDB's -> (json_extract) inside it would read as a lambda.
    body = spark_json.to_json_sql("kf_once.kf_a", dtype, options)
    new = _parse(f"(LIST_TRANSFORM([{{'kf_a': kf_json_value}}], kf_once -> {body}))[1]")
    slot = next(c for c in new.find_all(exp.Column) if c.name == "kf_json_value")
    value.pop()
    slot.replace(value)
    node.replace(new)


def _in_arg(node: exp.Expr | None) -> bool:
    """``node`` has a type a rewrite gave it, and sits inside a fix's argument (or is one)."""
    if node is None or not node.meta.get(TYPED):
        return False
    while node is not None and not node.meta.get(_ARG):
        node = node.parent
    return node is not None


_PLAIN = "kf_complex_plain"  # a "text" mark's cast writes a decimal plainly (ANSI on, or try_cast)
_COMPLEX = (exp.DataType.Type.ARRAY, exp.DataType.Type.MAP, exp.DataType.Type.STRUCT)


def mark_boolean_cast(node: exp.Expr, arg: exp.Expr, mode: str, refuse_binary: bool) -> None:
    """``node`` casts ``arg`` to an array, map or struct holding a boolean (sql.spark_nested_boolean_cast, WR-977);
    ``mode`` is sql's: "ansi", "legacy" or "try"; ``refuse_binary`` False inside try(), as sql.spark_boolean_cast."""
    _mark(node, "bool_cast", arg)
    node.meta[_BOOL_MODE] = (mode, refuse_binary)


_BOOL_MODE = "kf_bool_mode"


def _boolean_cast(node: exp.Expr, value: exp.Expr, dtype: exp.DataType) -> None:
    """The cast ``node`` of ``value`` (of ``dtype``) with each text part read as a boolean as Spark reads it,
    trimmed first. The value is read once, through a one-element list, as _complex_text reads it."""
    from .sql import (_BINARY_CASTS, BINARY_BOOLEAN, TEXT_KEY_BOOLEAN, _text_to_boolean, duckdb_sql,
                      spark_nested_boolean_cast, text_key_to_boolean)
    to = node.args["to"]
    mode, refuse_binary = node.meta.get(_BOOL_MODE, ("ansi", True))
    if _text_to_boolean(dtype, to, _BINARY_CASTS):
        raise ValueError(BINARY_BOOLEAN)  # binary inside an array, map or struct: Spark refuses it in every mode
    if mode != "ansi" and text_key_to_boolean(dtype, to):
        raise ValueError(TEXT_KEY_BOOLEAN)  # Spark SQL's CAST and try_cast; Databricks SQL's CAST (ANSI) reads them
    if not _text_to_boolean(dtype, to):
        return
    body = spark_nested_boolean_cast("kf_once.kf_a", dtype, to, mode, refuse_binary=refuse_binary)
    new = _parse(f"(LIST_TRANSFORM([{{'kf_a': kf_bool_value}}], kf_once -> CAST({body} AS {duckdb_sql(to)})))[1]")
    slot = next(c for c in new.find_all(exp.Column) if c.name == "kf_bool_value")
    value.pop()
    slot.replace(value)
    node.replace(new)


def mark_text(node: exp.Expr, arg: exp.Expr, plain: bool | None) -> None:
    """``node`` is a cast of ``arg`` to STRING (sql.spark_text_cast); ``plain``: it writes a decimal plainly."""
    _mark(node, "text", arg)
    node.meta[_PLAIN] = plain


# Types whose CAST to VARCHAR in DuckDB is Spark's CAST to STRING: text, whole numbers, booleans and dates
_AS_DUCKDB_TEXT = tuple(getattr(exp.DataType.Type, n) for n in ("VARCHAR", "TEXT", "CHAR", "NCHAR", "NVARCHAR", "TINYINT",
                        "SMALLINT", "INT", "BIGINT", "BOOLEAN", "DATE") if hasattr(exp.DataType.Type, n))


def _text_sql(v: str, dtype: exp.DataType, plain: bool | None, depth: int = 0) -> str:
    """DuckDB SQL writing ``v`` of ``dtype`` as Spark 3.5's CAST(... AS STRING) writes it (ToStringBase, with
    spark.sql.legacy.castComplexTypesToString.enabled off): an array as [a, b], a map as {k -> v}, a struct as
    {a, b} (its values only), a NULL inside one as null, and each value inside as it is cast on its own
    (sql.spark_text_cast): a decimal as Java's BigDecimal writes it. NULL for NULL."""
    from .sql import spark_text_cast
    t = dtype.this
    e = f"kf_tx{depth}"

    def inner(value: str, kind: exp.DataType) -> str:
        return f"COALESCE({_text_sql(value, kind, plain, depth + 1)}, 'null')"

    if t == exp.DataType.Type.ARRAY and len(dtype.expressions) == 1:
        body = f"'[' || ARRAY_TO_STRING(LIST_TRANSFORM({v}, lambda {e}: {inner(e, dtype.expressions[0])}), ', ') || ']'"
    elif t == exp.DataType.Type.MAP and len(dtype.expressions) == 2:
        pair = (f"{inner(f'STRUCT_EXTRACT({e}, {chr(39)}key{chr(39)})', dtype.expressions[0])} || ' -> ' || "
                f"{inner(f'STRUCT_EXTRACT({e}, {chr(39)}value{chr(39)})', dtype.expressions[1])}")
        body = f"'{{' || ARRAY_TO_STRING(LIST_TRANSFORM(MAP_ENTRIES({v}), lambda {e}: {pair}), ', ') || '}}'"
    elif t == exp.DataType.Type.STRUCT and dtype.expressions:
        kinds = [f.args.get("kind") if isinstance(f, exp.ColumnDef) else None for f in dtype.expressions]
        if not all(isinstance(k, exp.DataType) for k in kinds):
            raise spark_json.Refused("CAST of this struct to STRING can't be written here as Spark writes it, because "
                                     "a field's type couldn't be worked out, so nothing ran. Run the cell in Fabric.")
        fields = " || ', ' || ".join(inner(f"STRUCT_EXTRACT_AT({v}, {i})", cast(exp.DataType, k))
                                     for i, k in enumerate(kinds, start=1))
        body = f"'{{' || {fields} || '}}'"
    elif t in _COMPLEX:
        raise spark_json.Refused(f"CAST of a {dtype.sql('spark')} to STRING can't be written here as Spark writes "
                                 "it, so nothing ran. Run the cell in Fabric.")
    elif t in _AS_DUCKDB_TEXT:
        # a value whose text DuckDB writes as Spark does: a plain cast, not spark_text_cast's check of every type
        # it might be, which named the value some 70 times inside each level's lambda (WR-394)
        return f"CAST({v} AS VARCHAR)"
    elif t in (exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT, exp.DataType.Type.DECIMAL):
        from . import spark_builtins_sql  # it imports this module's callers
        if t == exp.DataType.Type.DECIMAL:  # as spark_text_cast writes a decimal, for its one known type
            return spark_builtins_sql.java_decimal_text(v, spark_builtins_sql._ANSI.get() if plain is None else plain)
        kind = "DOUBLE" if t == exp.DataType.Type.DOUBLE else "FLOAT"
        return spark_builtins_sql.java_double_text(f"TRY_CAST({v} AS {kind})", kind=kind)
    else:
        return spark_text_cast(v, plain=plain)
    return f"CASE WHEN {v} IS NULL THEN NULL ELSE {body} END"


def _complex_text(node: exp.Expr, value: exp.Expr, dtype: exp.DataType, plain: bool | None) -> None:
    """The text cast ``node`` of ``value`` (an array, map or struct; WR-163, WR-165) written as Spark writes it
    (_text_sql). The value is read once, through a one-element list, as _to_json reads it."""
    body = _text_sql("kf_once.kf_a", dtype, plain)
    new = _parse(f"(LIST_TRANSFORM([{{'kf_a': kf_text_value}}], kf_once -> {body}))[1]")
    slot = next(c for c in new.find_all(exp.Column) if c.name == "kf_text_value")
    value.pop()
    slot.replace(value)
    node.replace(new)


def frame_text_casts(statement: exp.Expr, schema: Any, casts: list[tuple[exp.Expr, exp.Expr]],
                     text: Callable[[exp.Expr], bool] = lambda node: False) -> list[bool]:
    """In ``statement`` (a DataFrame's columns over a frame of ``schema``), each of ``casts`` (a Column.cast("string")
    node and its value, which spark_compat writes without the value's type) of an array, map or struct written as
    Spark writes it (_text_sql, WR-165), its type read from the frame. Which were written; a value sqlglot can't
    type is left as it is. A node ``text`` picks (a stand-in for a cast) is typed as text."""
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify
    for i, (_, value) in enumerate(casts):
        value.meta[_ARG] = i
    stand_ins = [node for node in statement.walk() if text(node)]
    for node in stand_ins:
        node.meta[_KEY] = "kf_stand_in"
    try:
        copy = statement.copy()
        for node in [n for n in copy.walk() if n.meta.get(_KEY) == "kf_stand_in"]:
            wrapper = exp.Cast(to=exp.DataType.build("VARCHAR"))
            node.replace(wrapper)
            wrapper.set("this", node)
        copy = qualify(copy, schema=schema, dialect="duckdb", validate_qualify_columns=False,
                       quote_identifiers=False, identify=False)
        annotate_types(copy, schema=schema, dialect="duckdb")
        types = {n.meta[_ARG]: n.type for n in copy.walk() if _ARG in n.meta}
    finally:
        for _, value in casts:
            value.meta.pop(_ARG, None)
        for node in stand_ins:
            node.meta.pop(_KEY, None)
    written = []
    for i, (node, value) in enumerate(casts):
        dtype = types.get(i)
        written.append(isinstance(dtype, exp.DataType) and dtype.is_type(*_COMPLEX))
        if written[-1]:
            _complex_text(node, value, cast(exp.DataType, dtype), None)
    return written


def _unmark(statement: exp.Expr) -> exp.Expr:
    for node in statement.walk():
        for key in (_KEY, _ARG, _ID, TYPED, "kf_complex_source", _PLAIN, _BOOL_MODE, _ANSI, _POS, _OUTER, OUTER_ARG, _SIZED, _SEARCHED):
            node.meta.pop(key, None)
    return statement


def _entries(value: exp.Expr, names: list[str], outer: bool) -> str:
    """A map's entries as a list of structs named ``names`` (pos, key and value, or key and value), the
    position from 0 as an int, for UNNEST(..., max_depth := 2) to make one column of each. The map is read
    once (_once), and an _outer form gives one row of NULLs for an empty or NULL map (WR-369)."""
    fields = ["CAST(kf_i - 1 AS INT)"] if len(names) == 3 else []
    fields += ["STRUCT_EXTRACT(kf_e, 'key')", "STRUCT_EXTRACT(kf_e, 'value')"]
    # the query's own names are quoted, and their braces doubled, since _once reads the text as a template
    quoted = [_quoted(n).replace("{", "{{").replace("}", "}}") for n in names]
    row = ", ".join(f"{q}: {f}" for q, f in zip(quoted, fields, strict=True))
    empty = ", ".join(f"{q}: NULL" for q in quoted)
    entries = f"LIST_TRANSFORM(MAP_ENTRIES({{a}}), (kf_e, kf_i) -> {{{{{row}}}}})"
    if outer:
        entries = f"CASE WHEN {{a}} IS NULL OR CARDINALITY({{a}}) = 0 THEN [{{{{{empty}}}}}] ELSE {entries} END"
    return _once(entries, a=value)


def _generated_names(node: exp.Expr, pos: bool) -> list[str] | None:
    """The columns explode or posexplode of a map makes: Spark's (pos, key, value), or the query's own
    (posexplode(m) AS (p, k, v)); None when the count doesn't fit."""
    names = [i.name for i in node.parent.expressions] if isinstance(node.parent, exp.Aliases) else []
    names = names or (["pos", "key", "value"] if pos else ["key", "value"])
    return names if len(names) == (3 if pos else 2) else None


def _explode_map(node: exp.Expr, value: exp.Expr) -> None:
    """explode(map) and posexplode(map) in a select list, and their _outer forms: Spark's ``key`` and
    ``value`` columns, after ``pos`` for posexplode."""
    pos, outer = bool(node.meta.pop(_POS, False)), bool(node.meta.pop(_OUTER, False))
    item = node.parent if isinstance(node.parent, (exp.Alias, exp.Aliases)) else node
    select = item.parent
    if not isinstance(select, exp.Select):
        return
    if not pos and not outer:  # explode(m), as before (WR-367): two UNNESTs, which DuckDB keeps in step
        a = _sql(value)
        pair = [_parse(f"UNNEST(MAP_KEYS({a})) AS key"), _parse(f"UNNEST(MAP_VALUES({a})) AS value")]
    else:
        names = _generated_names(node, pos)
        if names is None:
            return
        pair = [_parse(f"UNNEST({_entries(value, names, outer)}, max_depth := 2)")]
    at = select.expressions.index(item)
    select.set("expressions", select.expressions[:at] + pair + select.expressions[at + 1:])


def _quoted(name: str) -> str:
    """``name`` as a quoted DuckDB identifier, its own quotes doubled, so it stays one name."""
    return _sql(exp.to_identifier(name, quoted=True))


def _lateral_map(lateral: exp.Expr, value: exp.Expr) -> None:
    """LATERAL VIEW explode(map) t AS k, v: one row per entry, joined to its row. The map is read once,
    so its keys and values come from the same map even when it holds rand()."""
    alias = lateral.args.get("alias")
    pos = bool(lateral.meta.pop(_POS, False))
    names = [c.name for c in (alias.columns if alias is not None else [])] or (
        ["pos", "key", "value"] if pos else ["key", "value"])
    if len(names) != (3 if pos else 2):
        return
    table = alias.name if alias is not None and alias.name else "kf_lateral"
    outer = bool(lateral.args.get("outer"))
    if pos:  # LATERAL VIEW [OUTER] posexplode(map) t AS p, k, v (WR-369)
        t = _quoted(table)
        pos_join = _parse(f"SELECT 1 FROM kf_x CROSS JOIN LATERAL (SELECT UNNEST({_entries(value, names, outer)}, "
                          f"max_depth := 2)) AS {t}").args["joins"][0]
        select = lateral.parent
        if isinstance(select, exp.Select):
            lateral.pop()
            select.append("joins", pos_join)
        return
    a = "kf_map.kf_mv"
    keys = f"CASE WHEN {a} IS NULL OR CARDINALITY({a}) = 0 THEN [NULL] ELSE MAP_KEYS({a}) END" if outer else f"MAP_KEYS({a})"
    values = f"CASE WHEN {a} IS NULL OR CARDINALITY({a}) = 0 THEN [NULL] ELSE MAP_VALUES({a}) END" if outer else f"MAP_VALUES({a})"
    k, v, t = (_quoted(n) for n in (names[0], names[1], table))
    join = _parse(f"SELECT 1 FROM kf_x CROSS JOIN LATERAL (SELECT UNNEST({keys}) AS {k}, "
                  f"UNNEST({values}) AS {v} FROM (SELECT {_sql(value)} AS kf_mv) AS kf_map) AS {t}").args["joins"][0]
    select = lateral.parent
    if not isinstance(select, exp.Select):
        return
    lateral.pop()
    select.append("joins", join)
