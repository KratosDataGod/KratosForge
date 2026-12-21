"""WR-1032: ``HASHBYTES`` gives T-SQL's bytes on the local engine.

Microsoft Learn's HASHBYTES page (read 2026-12-20) lists Warehouse in Microsoft Fabric: the answer is ``varbinary``,
16 bytes for MD5, 20 for SHA and SHA1, 32 for SHA2_256 and 64 for SHA2_512, and the input is a character or binary
string. The bytes hashed are the input's own: a ``varchar`` as a warehouse holds it (UTF-8), and ``N''`` text as
UTF-16 (the page's example hashes an ``nvarchar`` 'This is a test.' to 0x741238C0...). DuckDB's md5, sha1 and sha256
give hex text of the UTF-8 bytes, so the hex is turned back into bytes with unhex.

- ``N''`` text written in the query is hashed here, as UTF-16, and written as its bytes.
- ``N''`` text worked out as the query runs is refused by name, because DuckDB's text is UTF-8: an input that holds
  N'' text, NCHAR() or a CAST or CONVERT to NVARCHAR or NCHAR, and a column in a query that has any of them (the column
  may come from it through VALUES, a CTE or a subquery). An input cast to VARCHAR or CHAR is a warehouse's UTF-8 text.
- A number, date, time or uniqueidentifier is refused with T-SQL's words, as T-SQL refuses it.
- ``HASHBYTES(...) + 0x00`` joins the bytes, as T-SQL's + joins varbinary.
- SHA2_512, MD2 and MD4, which DuckDB has no function for, and an algorithm that isn't written in the query, are
  refused by name.
"""

from __future__ import annotations

import hashlib

from sqlglot import exp
from sqlglot.dialects.tsql import TSQL

from . import tsql_format, tsql_types

_NOT_YET = "This T-SQL can't be run on the local engine: "
_DUCKDB = {"MD5": "md5", "SHA1": "sha1", "SHA2_256": "sha256"}
_PYTHON = {"MD5": "md5", "SHA1": "sha1", "SHA2_256": "sha256"}
_NATIONAL = {exp.DataType.Type.NVARCHAR, exp.DataType.Type.NCHAR}
_NUMBERS = exp.DataType.NUMERIC_TYPES | {exp.DataType.Type.BIT}
_TSQL_NAMES = {exp.DataType.Type.DOUBLE: "float", exp.DataType.Type.FLOAT: "real"}
_OTHER_ALGORITHM = ("HASHBYTES runs here with 'MD5', 'SHA', 'SHA1' or 'SHA2_256' written in the query. SHA2_512, MD2 "
                    "and MD4 have no function on the local engine, and an algorithm worked out as the query runs isn't "
                    "read. Nothing ran. Run it in a Fabric Warehouse.")
_NATIONAL_IN_QUERY = ("HASHBYTES of a column isn't mapped yet in a query that also has nvarchar text, such as N'' text "
                      "or FORMAT. If the column comes from that text (VALUES, a CTE or a subquery), T-SQL hashes its "
                      "UTF-16 bytes, and the local engine's text is UTF-8. Nothing ran. CAST the value to VARCHAR first, "
                      "or write the text without N.")
_DATES = {exp.DataType.Type.DATE: "date", exp.DataType.Type.DATETIME2: "datetime2", exp.DataType.Type.DATETIME: "datetime",
          exp.DataType.Type.TIME: "time", exp.DataType.Type.SMALLDATETIME: "smalldatetime",
          exp.DataType.Type.TIMESTAMPTZ: "datetimeoffset", exp.DataType.Type.UUID: "uniqueidentifier"}
_NATIONAL_AT_RUN = ("HASHBYTES of nvarchar text worked out as the query runs isn't mapped yet. That's N'' text, a CAST "
                    "to NVARCHAR, or a function T-SQL gives nvarchar, such as FORMAT, DATENAME, QUOTENAME or JSON_VALUE. "
                    "T-SQL hashes its UTF-16 bytes, and the local engine's text is UTF-8. Nothing ran. CAST the value to "
                    "VARCHAR first, as a warehouse table's text column is, or write the N'' text in the query.")


def _algorithm(node: exp.Expr) -> str | None:
    """The T-SQL algorithm a node sqlglot read from HASHBYTES stands for, or None for one this module doesn't carry."""
    if isinstance(node, exp.MD5):
        return "MD5"
    if isinstance(node, exp.SHA):
        return "SHA1"
    if isinstance(node, exp.SHA2):
        length = node.args.get("length")
        return "SHA2_256" if isinstance(length, exp.Literal) and length.name == "256" else None
    return None


_MARK = "kf_hashbytes"


def is_hash(value: exp.Expression) -> bool:
    """Whether ``value``, under parentheses, is a HASHBYTES this module wrote: bytes, which DATALENGTH counts as
    they are."""
    while isinstance(value, exp.Paren):
        value = value.this
    return bool(value.meta.get(_MARK))


_CALLED = "kf_hashbytes_call"
_NOT_TSQL = ("{name} isn't a T-SQL function, so a warehouse stops on it. Nothing ran. HASHBYTES('MD5', x), "
             "HASHBYTES('SHA1', x) and HASHBYTES('SHA2_256', x) give the hash as bytes.")


def build(args: list[exp.Expression]) -> exp.Expression:
    """HASHBYTES as sqlglot reads it (MD5, SHA or SHA2 by the algorithm written), marked as read from HASHBYTES: sqlglot
    reads MD5(x), SHA1(x) and SHA2(x, n), which T-SQL hasn't got, as the same nodes."""
    node: exp.Expression = TSQL.Parser.FUNCTIONS["HASHBYTES"](args)
    node.meta[_CALLED] = True
    return node


def rewrite(tree: exp.Expression) -> None:
    """Each HASHBYTES of MD5, SHA, SHA1 or SHA2_256 as T-SQL's bytes; any other HASHBYTES refused by name. sqlglot
    reads HASHBYTES as MD5, SHA or SHA2 by the algorithm written, and leaves the rest (MD2, MD4, an algorithm from a
    column) as a call by name."""
    if any(isinstance(n, exp.Anonymous) and n.name.upper() == "HASHBYTES" for n in tree.find_all(exp.Anonymous)):
        raise ValueError(_NOT_YET + _OTHER_ALGORITHM)
    calls = list(tree.find_all(exp.MD5, exp.SHA, exp.SHA2))
    folded = {id(_unparen(c.this)) for c in calls if isinstance(_unparen(c.this), exp.National)}
    national_elsewhere = any(id(n) not in folded for n in _national_sources(tree))
    for node in reversed(calls):  # deepest first
        if not node.meta.get(_CALLED):
            raise ValueError(_NOT_YET + _NOT_TSQL.format(name=_name(node)))
        algorithm = _algorithm(node)
        if algorithm is None:
            raise ValueError(_NOT_YET + _OTHER_ALGORITHM)
        hashed = _hashed(algorithm, node.this, national_elsewhere)
        hashed.meta[_MARK] = True
        node.replace(hashed)
    _joined_bytes(tree)


def _unparen(value: exp.Expression) -> exp.Expression:
    while isinstance(value, exp.Paren):
        value = value.this
    return value


NVARCHAR = "kf_nvarchar"  # meta on a node T-SQL types nvarchar that sqlglot builds as another kind (DATENAME)
# Functions Learn types nvarchar: NCHAR, QUOTENAME (nvarchar(258)), STRING_ESCAPE, JSON_ARRAY and JSON_OBJECT
# (nvarchar(max)); FORMAT, JSON_VALUE and JSON_QUERY are their own nodes.
_NVARCHAR_CALLS = {"NCHAR", "QUOTENAME", "STRING_ESCAPE", "JSON_ARRAY", "JSON_OBJECT"}
_NVARCHAR_NODES = (exp.National, exp.JSONExtractScalar, exp.JSONExtract, exp.JSONObject)


def _national_sources(tree: exp.Expression) -> list[exp.Expr]:
    """What makes nvarchar text in ``tree``: N'' text, a CAST or CONVERT to NVARCHAR or NCHAR, and the functions T-SQL
    types nvarchar (NCHAR, QUOTENAME, STRING_ESCAPE, FORMAT, DATENAME, JSON_VALUE, JSON_QUERY, JSON_OBJECT, JSON_ARRAY)."""
    found: list[exp.Expr] = list(tree.find_all(*_NVARCHAR_NODES, tsql_format.TsqlFormat))
    found += [n for n in tree.walk() if n._meta and n._meta.get(NVARCHAR)]  # _meta: walking doesn't make one
    for node in tree.find_all(exp.Cast, exp.TryCast, exp.Convert):
        kind = node.this if isinstance(node, exp.Convert) else node.args.get("to")
        if isinstance(kind, exp.DataType) and kind.this in _NATIONAL:
            found.append(node)
    found += [n for n in tree.find_all(exp.Anonymous) if n.name.upper() in _NVARCHAR_CALLS]
    return found


def _joined_bytes(tree: exp.Expression) -> None:
    """``HASHBYTES(...) + 0x00``: T-SQL joins two varbinary values with +; DuckDB joins bytes with ||."""
    for add in reversed(list(tree.find_all(exp.Add))):
        sides = [_unparen(add.this), _unparen(add.expression)]
        if any(is_hash(side) for side in sides) and all(is_hash(side) or isinstance(side, exp.HexString)
                                                         for side in sides):
            joined = exp.DPipe(this=add.this, expression=add.expression, safe=False)
            joined.meta[_MARK] = True
            add.replace(joined)


def _name(node: exp.Expr) -> str:
    if isinstance(node, exp.MD5):
        return "MD5"
    return "SHA2" if isinstance(node, exp.SHA2) else "SHA1"


def _hashed(algorithm: str, value: exp.Expression, national_elsewhere: bool) -> exp.Expression:
    bare = value
    while isinstance(bare, exp.Paren):
        bare = bare.this
    if isinstance(bare, exp.Null):
        return exp.cast(exp.null(), "BLOB")
    if isinstance(bare, exp.National) or (isinstance(bare, exp.Literal) and bare.is_string):
        encoding = "utf-16-le" if isinstance(bare, exp.National) else "utf-8"
        digest = hashlib.new(_PYTHON[algorithm], bare.name.encode(encoding)).hexdigest().upper()
        return exp.Anonymous(this="unhex", expressions=[exp.Literal.string(digest)])
    number = bare.this if isinstance(bare, exp.Neg) else bare
    if isinstance(number, exp.Literal) and not number.is_string:  # a number written in the query, as T-SQL types it
        kind = "float" if "e" in number.name.lower() else "numeric" if "." in number.name or int(number.name) >= 2 ** 31 \
            else "int"  # 3000000000 is a numeric in T-SQL
        raise ValueError(f"Argument data type {kind} is invalid for argument 2 of hashbytes function.")
    written = tsql_types.written_type(bare)
    plain_text = written is not None and written.this in exp.DataType.TEXT_TYPES - _NATIONAL \
        and not bare.meta.get(NVARCHAR)  # DATENAME(day, d) is built as a CAST to TEXT
    if not plain_text:  # a CAST to VARCHAR or CHAR is a warehouse's UTF-8 text, whatever it was made from
        if written is not None and written.this in _NATIONAL or _national_sources(bare):
            raise ValueError(_NOT_YET + _NATIONAL_AT_RUN)
        if national_elsewhere and any(True for _ in bare.find_all(exp.Column)):
            raise ValueError(_NOT_YET + _NATIONAL_IN_QUERY)
    if written is not None and written.this in _DATES:
        raise ValueError(f"Argument data type {_DATES[written.this]} is invalid for argument 2 of hashbytes function.")
    if written is not None and written.this in _NUMBERS:
        name = _TSQL_NAMES.get(written.this, written.this.value.lower())  # T-SQL names the type without its size
        raise ValueError(f"Argument data type {name} is invalid for argument 2 of hashbytes function.")
    return exp.Anonymous(this="unhex", expressions=[exp.Anonymous(this=_DUCKDB[algorithm], expressions=[value.copy()])])
