"""WR-746: ``GROUPING`` and ``GROUPING_ID`` on the local engine have T-SQL's types.

Microsoft Learn gives ``GROUPING``'s return type as ``tinyint`` and ``GROUPING_ID``'s as ``int`` (both pages list
Warehouse in Microsoft Fabric). DuckDB gives both as a ``bigint``, so a table made with ``SELECT ... INTO`` had
bigint columns, and ``GROUPING(g) + CAST(255 AS tinyint)`` didn't stop with tinyint's overflow as T-SQL does.
Each call is cast to its T-SQL type, so the passes that read types take it as T-SQL does.
"""

from __future__ import annotations

from sqlglot import exp

_TYPES = {exp.Grouping: "TINYINT", exp.GroupingId: "INT"}


def rewrite(tree: exp.Expression) -> None:
    """Each ``GROUPING`` and ``GROUPING_ID`` call in ``tree`` as a cast to its T-SQL type."""
    for node in list(tree.find_all(exp.Grouping, exp.GroupingId)):  # listed before any is replaced
        node.replace(exp.Cast(this=node.copy(), to=exp.DataType.build(_TYPES[type(node)], dialect="tsql")))
