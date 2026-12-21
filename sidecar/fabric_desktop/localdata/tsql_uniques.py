"""WR-749: ``APPROX_COUNT_DISTINCT`` and ``NEWID`` on the local engine keep T-SQL's promises.

``APPROX_COUNT_DISTINCT``: Microsoft Learn's page promises "up to a 2% error rate within a 97% probability", and the
answer is a ``bigint``. DuckDB's estimate was 3.6% under for 100,000 distinct values, so the local engine counts
exactly, as ``COUNT(DISTINCT x)`` (within any error rate), which also takes ``'a'`` and ``'a '`` as one value, as
T-SQL's comparison of text does. It is slower than an estimate on a very large table.

``NEWID``: a ``uniqueidentifier`` written as text is upper case in T-SQL (Learn's NEWID example A prints
``6F9619FF-8B86-D011-B42D-00C04FC964FF``); DuckDB writes a UUID in lower case. A CAST or CONVERT to text of
``NEWID()``, of a value cast to ``uniqueidentifier``, or of a column whose tables give it only that type, is made
upper case.
"""

from __future__ import annotations

from sqlglot import exp

from . import tsql_types

_NOT_YET = "This T-SQL can't be run on the local engine: "
_SHAPE = ("APPROX_COUNT_DISTINCT {what} isn't carried, because its Microsoft Learn page takes one expression and "
          "nothing more (APPROX_COUNT_DISTINCT ( expression )). Nothing ran. {instead}")
_TEXT = {exp.DataType.Type.VARCHAR, exp.DataType.Type.NVARCHAR, exp.DataType.Type.CHAR, exp.DataType.Type.NCHAR,
         exp.DataType.Type.TEXT}


def rewrite(tree: exp.Expression, column_types: dict[str, set[str]]) -> None:
    """Each ``APPROX_COUNT_DISTINCT`` as an exact count, and each ``uniqueidentifier`` written as text in upper case."""
    for approx in list(tree.find_all(exp.ApproxDistinct)):
        if isinstance(approx.parent, exp.Window) and approx.parent.this is approx:
            raise ValueError(_NOT_YET + _SHAPE.format(what="with OVER", instead=(
                "Count in a subquery grouped by the partition and join it back, or use COUNT(DISTINCT x) in a GROUP "
                "BY.")))
        if isinstance(approx.this, exp.Distinct):
            raise ValueError(_NOT_YET + _SHAPE.format(what="with DISTINCT", instead=(
                "Leave DISTINCT out, because APPROX_COUNT_DISTINCT(x) already counts distinct values.")))
        counted = exp.Count(this=exp.Distinct(expressions=[approx.this.copy()]))
        approx.replace(exp.Cast(this=counted, to=exp.DataType.build("BIGINT")))
    for node in list(tree.find_all(exp.Cast, exp.TryCast, exp.Convert)):
        kind, value = (node.this, node.expression) if isinstance(node, exp.Convert) else (node.args.get("to"), node.this)
        if (isinstance(kind, exp.DataType) and kind.this in _TEXT and isinstance(value, exp.Expression)
                and _is_guid(value, column_types)):
            node.replace(exp.Upper(this=node.copy()))


def _is_guid(value: exp.Expression, column_types: dict[str, set[str]]) -> bool:
    """True when ``value`` is a ``uniqueidentifier``: NEWID(), a cast to one as written, or a column whose tables give
    it only that type."""
    while isinstance(value, exp.Paren):
        value = value.this
    if isinstance(value, exp.Uuid):
        return True
    kind = tsql_types.written_type(value)
    if kind is not None:
        return kind.this == exp.DataType.Type.UUID
    if isinstance(value, exp.Column):
        kinds = column_types.get(value.name.lower(), set())
        return bool(kinds) and kinds <= {"UUID", "UNIQUEIDENTIFIER"}
    return False
