"""WR-1111: CAST and CONVERT to and from binary(n) and varbinary(n) give T-SQL's answers on the local engine.

DuckDB's BLOB takes no length and no style, so every ``CAST(x AS VARBINARY(n))`` stopped with DuckDB's binder error,
``CONVERT(VARCHAR, b, 1)`` with a STRFTIME error, and a binary value cast to an int with "Unimplemented type for cast".
Microsoft Learn's pages say what T-SQL does (cast-and-convert-transact-sql, "Binary styles";
binary-and-varbinary-transact-sql, "Convert binary and varbinary data"):

- Text to binary is its bytes (a warehouse's varchar is UTF-8), cut on the right to n bytes; binary(n) pads with
  zero bytes on the right. Binary to binary is cut and padded the same way.
- Style 1 reads text such as ``'0x4E616D65'`` as hex, and style 2 the same text without ``0x``. An odd number of
  digits, or a character that isn't a hex digit, is an error.
- Binary to text with style 1 writes ``0x`` and two upper-case hex digits a byte, style 2 the digits alone; style 0
  (the default) writes each byte as one character. The text is then cut to its length as any text is.
- An int, smallint, tinyint or bigint is its 4, 2, 1 or 8 bytes, most significant first, padded or cut on the left;
  a binary value cast back to one of them reads its last 4, 2, 1 or 8 bytes. A tinyint has no sign.
- With no length, a CAST or CONVERT to binary or varbinary is 30 bytes long.

Not carried, and refused by name: a decimal, float or date to or from binary (Learn says those bytes can change
between versions), N'' text to binary (T-SQL gives its UTF-16 bytes), and a value whose type couldn't be told.
Each value is read once, so nesting grows the SQL linearly.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlglot import exp

T = exp.DataType.Type
BINARIES = {T.VARBINARY, T.BINARY, T.BLOB}
INT_BYTES = {T.TINYINT: 1, T.UTINYINT: 1, T.SMALLINT: 2, T.INT: 4, T.BIGINT: 8}
_BIT_BYTES = {T.BIT: 1, T.BOOLEAN: 1}  # a bit is one byte: CAST(1 AS bit) as binary(1) is 0x01
_UNSIGNED = {T.TINYINT, T.UTINYINT}  # T-SQL's tinyint is 0 to 255
_TSQL_INT = {T.TINYINT: "tinyint", T.UTINYINT: "tinyint", T.SMALLINT: "smallint", T.INT: "int", T.BIGINT: "bigint"}
STYLES = ("0", "1", "2")
BAD_HEX = "Error converting data type varchar to varbinary."
_NOT_YET = "This T-SQL can't be run on the local engine: "
_DEFAULT_BYTES = 30

Once = Callable[[list[Any], Callable[..., Any]], Any]  # tsql._once


def is_binary(kind: exp.DataType | None) -> bool:
    return kind is not None and kind.this in BINARIES


def width(to: exp.DataType) -> int | None:
    """n of binary(n) or varbinary(n); None for varbinary(MAX); 30 with no length."""
    if not to.expressions:
        return _DEFAULT_BYTES
    size = to.expressions[0].this
    if isinstance(size, exp.Literal) and not size.is_string:
        return int(size.name)
    return None


def _name(to: exp.DataType) -> str:
    return to.sql(dialect="tsql").lower()


def _style_refused(style: str, direction: str) -> ValueError:
    return ValueError(f"{_NOT_YET}CONVERT style {style} {direction}. T-SQL takes only styles 0, 1 and 2 there and "
                      "stops with an error for any other. Use 0, 1 or 2.")


def binary_text(value: exp.Expr, style: str) -> exp.Expr | None:
    """Binary written as text with CONVERT's style: 1 is 0x and hex, 2 hex alone. None for style 0, which is a plain
    cast (each byte one character)."""
    if style == "0":
        return None
    if style not in STYLES:
        raise _style_refused(style, "from binary to text isn't a binary style")
    digits = exp.func("HEX", value)  # DuckDB writes a BLOB's hex upper case, as T-SQL does
    return digits if style == "2" else exp.DPipe(this=exp.Literal.string("0x"), expression=digits, safe=False)


NOT_UTF8 = (f"{_NOT_YET}converting binary that isn't UTF-8 text, such as a lone byte past 127, to varchar isn't "
            "carried yet. A warehouse's varchar is UTF-8, and T-SQL's reference doesn't say what it gives for such "
            "bytes. The statement stopped at that value. Convert the binary with style 1 or 2 to see its hex digits.")


def decoded(value: exp.Expr, once: Once) -> exp.Expr:
    """Binary as text, each byte as T-SQL's UTF-8 varchar holds it (style 0): 0xC3A9 is 'é' and 0x4100 is 'A' and
    CHAR(0). DuckDB's cast of a BLOB to text wrote '\\xC3\\xA9'. Bytes that aren't UTF-8 stop by name."""
    def build(v: exp.Expr) -> exp.Expr:
        text = exp.Anonymous(this="DECODE", expressions=[v.copy()])
        bad = exp.and_(exp.Is(this=exp.Try(this=text.copy()), expression=exp.Null()),
                       exp.Not(this=exp.Is(this=v.copy(), expression=exp.Null())))
        stop = exp.Cast(this=exp.func("ERROR", exp.Literal.string(NOT_UTF8)), to=exp.DataType.build("VARCHAR"))
        return exp.Case(ifs=[exp.If(this=bad, true=stop)], default=text)
    return once([value], build)


def to_binary(node: exp.Cast, source: exp.DataType | None, style: str | None, once: Once) -> exp.Expr:
    """The rewrite of ``node``, a CAST or CONVERT to binary(n) or varbinary(n), for a value of type ``source``."""
    to = node.args["to"]
    value = node.this
    safe = isinstance(node, exp.TryCast) or bool(node.args.get("safe"))
    n = width(to)
    fixed = to.this == T.BINARY
    if isinstance(value, exp.Null) or (source is not None and source.this == T.NULL):
        return exp.Cast(this=exp.Null(), to=exp.DataType.build("BLOB"))
    if style is not None and style not in STYLES:
        raise _style_refused(style, f"to {_name(to)} isn't a binary style")
    if any(isinstance(n_, exp.National) or n_.meta.get("kf_national") for n_ in value.walk()):
        raise ValueError(f"{_NOT_YET}N'' text converted to {_name(to)} isn't carried yet, because T-SQL gives its "
                         "UTF-16 bytes, two or more a character. Write the text without N to convert its UTF-8 bytes.")
    if source is not None and (source.this in INT_BYTES or source.this in _BIT_BYTES):
        k = INT_BYTES.get(source.this) or _BIT_BYTES[source.this]
        digits = _last_bytes(exp.func("HEX", exp.cast(value, "BIGINT")), k)  # DuckDB's HEX of -1 is 16 F's
        if n is not None and (fixed or n < k):
            # binary(n) is padded on the left, and either is cut on the left (binary-and-varbinary-transact-sql:
            # 123456 as binary(2) is 0xe240); varbinary(n) keeps the int's own bytes when they fit
            digits = _last_bytes(digits, n)
        return exp.func("UNHEX", digits)
    if is_binary(source):
        return exp.func("UNHEX", _fitted(exp.func("HEX", value), n, fixed))
    if source is None or source.this not in exp.DataType.TEXT_TYPES:
        kind = "a value whose type couldn't be told" if source is None or source.this == T.UNKNOWN \
            else "a decimal or float" if source.this in exp.DataType.REAL_TYPES \
            else f"a {source.sql(dialect='tsql').lower()}"  # 1.5 is a numeric in T-SQL, typed DOUBLE here
        raise ValueError(f"{_NOT_YET}converting {kind} to {_name(to)} isn't carried yet. Learn says the bytes of a "
                         "decimal, float or date can change between versions. Convert text, binary or an int type "
                         "instead.")
    if style in (None, "0"):
        return exp.func("UNHEX", _fitted(exp.func("HEX", exp.Anonymous(this="ENCODE", expressions=[value])), n, fixed))

    def read(text: exp.Expr) -> exp.Expr:
        pattern = "0x([0-9A-Fa-f]{2})*" if style == "1" else "([0-9A-Fa-f]{2})*"
        good = exp.func("REGEXP_FULL_MATCH", text.copy(), exp.Literal.string(pattern))
        digits = exp.func("SUBSTRING", text.copy(), exp.Literal.number(3)) if style == "1" else text.copy()
        stop: exp.Expr = exp.Cast(this=exp.Null(), to=exp.DataType.build("BLOB")) if safe else \
            exp.Cast(this=exp.func("ERROR", exp.Literal.string(BAD_HEX)), to=exp.DataType.build("BLOB"))
        return exp.Case(ifs=[exp.If(this=exp.Is(this=text.copy(), expression=exp.Null()),
                                    true=exp.Cast(this=exp.Null(), to=exp.DataType.build("BLOB"))),
                             exp.If(this=good, true=exp.func("UNHEX", _fitted(digits, n, fixed)))], default=stop)

    return once([value], read)


def _last_bytes(digits: exp.Expr, k: int) -> exp.Expr:
    """The last k bytes of hex digits, with zero bytes in front of fewer. Not LPAD, which cuts a longer text on the
    right."""
    zeros = exp.Literal.string("0" * (2 * k))
    return exp.func("RIGHT", exp.DPipe(this=zeros, expression=digits, safe=False), exp.Literal.number(2 * k))


def _fitted(digits: exp.Expr, n: int | None, fixed: bool) -> exp.Expr:
    """Hex digits cut on the right to n bytes, and for binary(n) padded with zero bytes to n."""
    if n is None:
        return digits
    cut = exp.func("LEFT", digits, exp.Literal.number(2 * n))
    return exp.func("RPAD", cut, exp.Literal.number(2 * n), exp.Literal.string("0")) if fixed else cut


def from_binary(node: exp.Cast, once: Once) -> exp.Expr:
    """A binary value cast to an int type: its last k bytes, most significant first, signed (a tinyint isn't)."""
    to = node.args["to"]
    k = INT_BYTES[to.this]

    def read(value: exp.Expr) -> exp.Expr:
        digits = _last_bytes(exp.func("HEX", value.copy()), k)
        whole = exp.cast(exp.cast(exp.DPipe(this=exp.Literal.string("0x"), expression=digits, safe=False),
                                  exp.DataType.build("UBIGINT", dialect="duckdb")), "HUGEINT")
        if to.this in _UNSIGNED:
            return exp.cast(whole, to.copy())
        top = exp.Literal.number(2 ** (8 * k - 1))
        signed = exp.Case(ifs=[exp.If(this=exp.GTE(this=whole.copy(), expression=top),
                                      true=exp.Sub(this=whole.copy(), expression=exp.Literal.number(2 ** (8 * k))))],
                          default=whole.copy())
        return exp.cast(signed, to.copy())

    return once([node.this], read)


def refuse_from_binary(to: exp.DataType) -> ValueError:
    return ValueError(f"{_NOT_YET}converting binary to {_name(to)} isn't carried yet. Learn says the bytes of a "
                      "decimal, float or date can change between versions. Convert the binary to text or an int type "
                      "instead.")
