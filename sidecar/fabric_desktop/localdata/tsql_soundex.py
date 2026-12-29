"""WR-742: ``SOUNDEX`` on the local engine, the four-character code Microsoft Learn's page describes, and a reasoned
refusal of ``DIFFERENCE``.

``SOUNDEX(text)`` is the text's first letter in upper case and three digits for the letters after it, by the Soundex
Indexing System Learn's page points to (National Archives): B F P V are 1, C G J K Q S X Z 2, D T 3, L 4, M N 5 and R 6;
A E I O U Y are left out but keep two letters of one code apart, H and W are left out and don't; letters of one code
side by side, the first letter included, count once; zeros fill the code to four characters. ``Smith`` and ``Smythe``
are ``S530``, ``Blotchet-Halls`` ``B432``, ``Green`` ``G650`` (Learn's examples). NULL is NULL.

The code is certain while the text is letters A to Z: trailing spaces are left out, and anything after the letters
that make the code's three digits doesn't change it. Text that starts with something else, or has something else
(a space, a hyphen, an accented letter, a digit) before the code is full, stops with a message naming SOUNDEX, since
Learn's page doesn't say what T-SQL does with those characters.

``DIFFERENCE`` stays refused: both pages give its 0 to 4 scale and examples but not how two codes are scored, and a
guess could give a warehouse's answer for the examples and another for other names.
"""

from __future__ import annotations

from sqlglot import exp

_NOT_YET = "This T-SQL can't be run on the local engine: "
_VAR = "__kf_soundex"
_UNSURE = (_NOT_YET + "SOUNDEX here takes only text of letters A to Z, because Microsoft Learn's page doesn't say what T-SQL gives "
           "for empty text, or for text with a space, a digit, a hyphen or an accented letter before the code is "
           "full. Run it in a Fabric Warehouse, or take those characters out first (REPLACE or TRANSLATE).")
DIFFERENCE = (_NOT_YET + "DIFFERENCE isn't mapped yet, because Microsoft Learn gives its 0 to 4 scale but not how it scores "
              "two SOUNDEX codes, so a local answer could differ from a warehouse's. Compare SOUNDEX(a) = SOUNDEX(b) "
              "here, or run it in a Fabric Warehouse.")
_FROM = "BFPVCGJKQSXZDTLMNRAEIOUYHW"  # pragma: allowlist secret (the alphabet in Soundex code order)
_TO = "111122222222334556......"  # vowels and Y are '.', which keeps two letters of one code apart; H and W go


def soundex(value: exp.Expression) -> exp.Expression:
    """``SOUNDEX(value)`` as DuckDB SQL, with the value read once."""
    x = exp.column(_VAR)
    text = exp.func("RTRIM", exp.Upper(this=exp.Cast(this=x.copy(), to=exp.DataType.build("VARCHAR"))))
    letters = exp.Anonymous(this="REGEXP_EXTRACT", expressions=[text.copy(), exp.Literal.string("^[A-Z]*")])
    codes: exp.Expression = exp.Anonymous(this="TRANSLATE", expressions=[
        letters.copy(), exp.Literal.string(_FROM), exp.Literal.string(_TO)])
    for digit in "123456":  # letters of one code side by side count once
        codes = exp.Anonymous(this="REGEXP_REPLACE", expressions=[
            codes, exp.Literal.string(f"{digit}+"), exp.Literal.string(digit), exp.Literal.string("g")])
    # The first letter is written as itself, so its own code (or vowel mark) goes; H and W have none to drop
    after_first = exp.Case(ifs=[exp.If(this=exp.func("REGEXP_MATCHES", letters.copy(), exp.Literal.string("^[HW]")),
                                       true=codes.copy())],
                           default=exp.Substring(this=codes.copy(), start=exp.Literal.number(2)))
    digits = exp.Anonymous(this="REPLACE", expressions=[after_first, exp.Literal.string("."), exp.Literal.string("")])
    code = exp.DPipe(this=exp.Left(this=letters.copy(), expression=exp.Literal.number(1)), expression=exp.Anonymous(
        this="RPAD", expressions=[exp.Left(this=digits.copy(), expression=exp.Literal.number(3)),
                                  exp.Literal.number(3), exp.Literal.string("0")]), safe=True)
    certain = exp.and_(exp.NEQ(this=letters.copy(), expression=exp.Literal.string("")), exp.or_(
        exp.EQ(this=letters.copy(), expression=text.copy()),
        exp.GTE(this=exp.Length(this=digits.copy()), expression=exp.Literal.number(3))))
    body = exp.Case(ifs=[exp.If(this=exp.Is(this=x.copy(), expression=exp.Null()), true=exp.Null()),
                         exp.If(this=certain, true=code)],
                    default=exp.Cast(this=exp.func("ERROR", exp.Literal.string(_UNSURE)),
                                     to=exp.DataType.build("VARCHAR")))
    return exp.Bracket(this=exp.func("LIST_TRANSFORM", exp.Array(expressions=[value.copy()]), exp.Lambda(
        this=body, expressions=[exp.to_identifier(_VAR)])), expressions=[exp.Literal.number(1)], offset=1)
