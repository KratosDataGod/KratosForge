"""Local T-SQL query shapes a Fabric Warehouse stops on and DuckDB ran (WR-739), each with SQL Server's error.

A warehouse compiles T-SQL as SQL Server does, so it refuses these before anything runs, where DuckDB ran them and
gave rows:

- ``ORDER BY`` in a derived table, subquery, CTE or view, without ``TOP`` or ``OFFSET``: Msg 1033. DuckDB sorted
  rows that a warehouse never promises to keep in that order.
- ``SELECT DISTINCT ... ORDER BY`` a column that isn't in the select list: Msg 145. DuckDB sorted by it.
- A derived table or CTE column with no name, such as ``(SELECT COUNT(*) FROM t) AS s``: Msg 8155, and in a view
  Msg 4511. DuckDB named it ``count_star()``.
- Two columns of one name in a derived table or CTE: Msg 8156, and in a view Msg 4506. DuckDB renamed one.

Each is raised in SQL Server's words, and tsql_errors gives it its number and severity. Only what's certain from
the statement alone is checked: a select list with ``*`` isn't, because its column names come from the tables.
"""

from __future__ import annotations

from sqlglot import exp

ORDER_IN_SUBQUERY = ("The ORDER BY clause is invalid in views, inline functions, derived tables, subqueries, and common "
                     "table expressions, unless TOP, OFFSET or FOR XML is also specified.")
DISTINCT_ORDER = "ORDER BY items must appear in the select list if SELECT DISTINCT is specified."


def check(tree: exp.Expression) -> None:
    """Raises SQL Server's error for the first of the shapes above in ``tree``."""
    view = tree if isinstance(tree, exp.Create) and (tree.args.get("kind") or "").upper() == "VIEW" else None
    if view is not None and isinstance(view.expression, exp.Query):
        _ordered(view.expression)
        _named(view.expression, None, view.this)
    for node in tree.find_all(exp.Subquery, exp.CTE):
        query = node.this
        if not isinstance(query, exp.Query):
            continue
        _ordered(query)
        if isinstance(node, exp.CTE) or isinstance(node.parent, (exp.From, exp.Join)):
            _named(query, node.args.get("alias"), None)
    for select in tree.find_all(exp.Select):
        _distinct_order(select)


def _ordered(query: exp.Query) -> None:
    if query.args.get("order") is not None and query.args.get("limit") is None and query.args.get("offset") is None:
        raise ValueError(ORDER_IN_SUBQUERY)


def _output(query: exp.Query) -> list[str | None] | None:
    """The names of ``query``'s columns, None for one with no name; None when a ``*`` leaves them to the tables."""
    while isinstance(query, exp.SetOperation):  # a UNION's columns are named by its first query
        query = query.this
    if not isinstance(query, exp.Select):
        return None
    names: list[str | None] = []
    for column in query.expressions:
        if isinstance(column, exp.Star) or isinstance(column, exp.Column) and isinstance(column.this, exp.Star):
            return None
        if isinstance(column, exp.Alias):
            names.append(column.alias)
        elif isinstance(column, exp.Column):
            names.append(column.name)
        else:
            names.append(None)
    return names


def _named(query: exp.Query, alias: exp.TableAlias | None, view: exp.Expression | None) -> None:
    """8155 or 4511 for a column with no name, and 8156 or 4506 for a name twice, unless a column list names them."""
    if alias is not None and alias.columns or alias is None and view is None:
        return  # named by a column list; a derived table with no alias is a syntax error first
    names = _output(query)
    if names is None:
        return
    if view is not None:
        view_name = view.this.name if isinstance(view, exp.Schema) else view.name
        if isinstance(view, exp.Schema) and view.expressions:
            return
    where = alias.name if alias is not None else ""
    for number, name in enumerate(names, 1):
        if name is None:
            if view is not None:
                raise ValueError(f"Create View or Function failed because no column name was specified for column "
                                 f"{number}.")
            raise ValueError(f"No column name was specified for column {number} of '{where}'.")
    seen: set[str] = set()
    for name in names:
        assert name is not None
        if name.lower() in seen:
            if view is not None:
                raise ValueError(f"Column names in each view or function must be unique. Column name '{name}' in view "
                                 f"or function '{view_name}' is specified more than once.")
            raise ValueError(f"The column '{name}' was specified multiple times for '{where}'.")
        seen.add(name.lower())


def _distinct_order(select: exp.Select) -> None:
    """145 for a column in ``ORDER BY`` that a ``SELECT DISTINCT`` doesn't select. Only a plain column is checked: an
    expression may match one in the list in a form that's hard to compare, and is left as it runs."""
    order = select.args.get("order")
    if not select.args.get("distinct") or order is None:
        return
    names = _output(select)
    if names is None:
        return
    selected = {n.lower() for n in names if n is not None}
    # ORDER BY a matches the select list's a AS x too: SQL Server sorts by that expression, so it runs
    selected |= {e.this.name.lower() for e in select.expressions if isinstance(e, exp.Alias)
                 and isinstance(e.this, exp.Column) and not isinstance(e.this.this, exp.Star)}
    for ordered in order.expressions:
        key = ordered.this if isinstance(ordered, exp.Ordered) else ordered
        if isinstance(key, exp.Column) and not isinstance(key.this, exp.Star) and key.name.lower() not in selected:
            raise ValueError(DISTINCT_ORDER)
