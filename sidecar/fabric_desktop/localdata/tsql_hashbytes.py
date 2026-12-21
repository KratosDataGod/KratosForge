"""WR-1032: ``HASHBYTES`` gives T-SQL's bytes on the local engine.

Microsoft Learn's HASHBYTES page (read 2026-12-20) lists Warehouse in Microsoft Fabric: the answer is ``varbinary``,
16 bytes for MD5, 20 for SHA and SHA1, 32 for SHA2_256 and 64 for SHA2_512, and the input is a character or binary
string. The bytes hashed are the input's own: a ``varchar`` as a warehouse holds it (UTF-8), and ``N''`` text as
UTF-16 (the page's example hashes an ``nvarchar`` 'This is a test.' to 0x741238C0...). DuckDB's md5, sha1 and sha256
give hex text of the UTF-8 bytes, so the hex is turned back into bytes with unhex.

- ``N''`` text written in the query is hashed here, as UTF-16, and written as its bytes.
- ``N''`` text worked out as the query runs (a CAST or CONVERT to NVARCHAR) is refused by name: DuckDB's text is UTF-8.
- A number is refused with T-SQL's words, as T-SQL refuses it.
- SHA2_512, MD2 and MD4, which DuckDB has no function for, and an algorithm that isn't written in the query, are
  refused by name.
"""

from __future__ import annotations

import hashlib

from sqlglot import exp
from sqlglot.dialects.tsql import TSQL

from . import tsql_types

_NOT_YET = "This T-SQL can't be run on the local engine: "
_DUCKDB = {"MD5": "md5", "SHA1": "sha1", "SHA2_256": "sha256"}
_PYTHON = {"MD5": "md5", "SHA1": "sha1", "SHA2_256": "sha256"}
_NATIONAL = {exp.DataType.Type.NVARCHAR, exp.DataType.Type.NCHAR}
_NUMBERS = exp.DataType.NUMERIC_TYPES | {exp.DataType.Type.BIT}
_TSQL_NAMES = {exp.DataType.Type.DOUBLE: "float", exp.DataType.Type.FLOAT: "real"}
_OTHER_ALGORITHM = ("HASHBYTES runs here with 'MD5', 'SHA', 'SHA1' or 'SHA2_256' written in the query. SHA2_512, MD2 "
                    "and MD4 have no function on the local engine, and an algorithm worked out as the query runs isn't "
                    "read. Nothing ran. Run it in a Fabric Warehouse.")
_NATIONAL_AT_RUN = ("HASHBYTES of N'' text worked out as the query runs isn't mapped yet, because T-SQL hashes its "
                    "UTF-16 bytes and the local engine's text is UTF-8. Nothing ran. Hash a VARCHAR, as a warehouse "
                    "table's text column is, or write the N'' text in the query.")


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
    for node in reversed(list(tree.find_all(exp.MD5, exp.SHA, exp.SHA2))):  # deepest first
        if not node.meta.get(_CALLED):
            raise ValueError(_NOT_YET + _NOT_TSQL.format(name=_name(node)))
        algorithm = _algorithm(node)
        if algorithm is None:
            raise ValueError(_NOT_YET + _OTHER_ALGORITHM)
        hashed = _hashed(algorithm, node.this)
        hashed.meta[_MARK] = True
        node.replace(hashed)


def _name(node: exp.Expr) -> str:
    if isinstance(node, exp.MD5):
        return "MD5"
    return "SHA2" if isinstance(node, exp.SHA2) else "SHA1"


def _hashed(algorithm: str, value: exp.Expression) -> exp.Expression:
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
    if written is not None and written.this in _NATIONAL:
        raise ValueError(_NOT_YET + _NATIONAL_AT_RUN)
    if written is not None and written.this in _NUMBERS:
        name = _TSQL_NAMES.get(written.this, written.this.value.lower())  # T-SQL names the type without its size
        raise ValueError(f"Argument data type {name} is invalid for argument 2 of hashbytes function.")
    return exp.Anonymous(this="unhex", expressions=[exp.Anonymous(this=_DUCKDB[algorithm], expressions=[value.copy()])])
