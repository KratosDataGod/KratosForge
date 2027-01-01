"""WR-1033: ``JSON_MODIFY`` on the local engine, as Microsoft Learn's JSON_MODIFY page describes it.

The page (read 2026-12-27, applies to Warehouse in Microsoft Fabric) and the Fabric Data Warehouse JSON functions page
give the rules and the answers checked in tests/test_tsql_json_modify_values.py:

- ``JSON_MODIFY(expression, path, newValue)`` gives the JSON text with one property updated, inserted or deleted.
- path is ``[append] [lax | strict] $.<json path>``; lax is the default.
- Lax: a value updates the property, or adds it when its parent object exists; NULL deletes the property, and a
  missing property is left as it is. Strict: a missing property is an error, and NULL sets the value to JSON null.
- ``append`` adds the value at the end of the array the path names.
- Text is escaped as T-SQL escapes JSON text (STRING_ESCAPE's table: ``"``, ``\\``, ``/``, the named control
  characters, and ``\\u00XX`` for the rest); a value from JSON_QUERY or JSON_MODIFY is put in as JSON.

The edit is made in the text itself, so the rest of the document keeps its spacing, its numbers and its escapes as
written, as a warehouse keeps them. The local engine runs it as ``__kf_json_modify``, a Python function the engine
registers (``register``).

Refused by name, because a warehouse's answer for them isn't documented or isn't carried: a path that isn't written in
the query, a value whose type isn't written in the query (write a literal, or CAST it to VARCHAR, INT or DECIMAL), a
float or bit value (+, - and * of whole numbers are carried), appending NULL or to a property that isn't an array, a NULL or a new element at an array index,
and an insert or delete next to spaces or line breaks (a warehouse's spacing for the new member isn't documented).
"""

from __future__ import annotations

import re
from typing import Any

from sqlglot import exp

_NOT_YET = "This T-SQL can't be run on the local engine: "
NAME = "__kf_json_modify"
_PATH = re.compile(r"(?:(append)\s+)?(?:(lax|strict)\s+)?(\$.*)", re.IGNORECASE | re.DOTALL)  # on the stripped path
_STEP = re.compile(r'\.(?:"((?:[^"\\]|\\.)*)"|([A-Za-z_$][\w$]*))|\[(\d+)\]')
_TEXT_TYPES = {exp.DataType.Type.VARCHAR, exp.DataType.Type.NVARCHAR, exp.DataType.Type.CHAR, exp.DataType.Type.NCHAR,
               exp.DataType.Type.TEXT}
_NUMBER_TYPES = {exp.DataType.Type.TINYINT, exp.DataType.Type.UTINYINT, exp.DataType.Type.SMALLINT,
                 exp.DataType.Type.INT, exp.DataType.Type.BIGINT, exp.DataType.Type.DECIMAL}
_VALUE = ("JSON_MODIFY's new value isn't mapped yet unless its type is written in the query: text, a whole number, a "
          "decimal, NULL, or JSON from JSON_QUERY or JSON_MODIFY. A float or bit value, and a column or expression whose "
          "type isn't written, aren't carried. Nothing ran. Write a literal, or CAST the value to VARCHAR, INT or "
          "DECIMAL.")
_PATH_NOT_WRITTEN = ("JSON_MODIFY's path isn't mapped yet unless it's written in the query as text, such as "
                     "'$.name' or 'append strict $.tags'. Nothing ran.")


class JsonModifyError(ValueError):
    pass


def _path_steps(text: str) -> tuple[bool, bool, list[str | int]]:
    """``(append, strict, steps)`` of a JSON_MODIFY path; a key is a str, an array index an int."""
    found = _PATH.fullmatch(text.strip())  # stripped first, so spaces aren't backtracked over
    if found is None or not found.group(3).startswith("$"):
        raise JsonModifyError("JSON path is not properly formatted. Unexpected character is found at position 0.")
    rest, steps = found.group(3)[1:], []
    at = 0
    while at < len(rest):
        step = _STEP.match(rest, at)
        if step is None:
            raise JsonModifyError(f"JSON path is not properly formatted. Unexpected character '{rest[at]}' is found at "
                                  f"position {at + 1}.")
        quoted, bare, index = step.groups()
        steps.append(int(index) if index is not None else bare if bare is not None
                     else re.sub(r"\\(.)", r"\1", quoted))
        at = step.end()
    return bool(found.group(1)), (found.group(2) or "lax").lower() == "strict", steps


def rewrite(tree: exp.Expression) -> None:
    """Each JSON_MODIFY as ``__kf_json_modify(expression, path, value as text, kind)``, deepest first, so a JSON_MODIFY
    given as another's value is JSON. Runs before N'' text and JSON_QUERY are rewritten, which hide what they were."""
    calls = [n for n in tree.find_all(exp.Anonymous) if n.name.upper() == "JSON_MODIFY" and len(n.expressions) == 3]
    for call in reversed(calls):
        document, path, value = call.expressions
        if not (isinstance(path, exp.Literal) and path.is_string):
            raise ValueError(_NOT_YET + _PATH_NOT_WRITTEN)
        try:
            _path_steps(path.name)  # a path T-SQL can't read stops here, before anything runs
        except JsonModifyError as exc:
            raise ValueError(str(exc)) from None
        kind = _kind(value)
        text = exp.Null() if kind == "null" else exp.cast(value.copy(), "VARCHAR")
        call.replace(exp.Anonymous(this=NAME, expressions=[document.copy(), exp.Literal.string(path.name), text,
                                                           exp.Literal.string(kind)]))


def _kind(value: exp.Expression) -> str:
    """How the new value goes into the JSON: "text" (a JSON string), "number", "json" (as it is) or "null"."""
    bare = value
    while isinstance(bare, exp.Paren):
        bare = bare.this
    if isinstance(bare, exp.Null):
        return "null"
    if isinstance(bare, exp.National) or isinstance(bare, exp.Literal) and bare.is_string:
        return "text"
    number = bare.this if isinstance(bare, exp.Neg) else bare
    if isinstance(number, exp.Literal) and "e" not in number.name.lower():
        return "number"
    if isinstance(bare, exp.JSONExtract) or isinstance(bare, exp.Anonymous) and bare.name in ("JSON_MODIFY", NAME):
        return "json"
    kind = bare.args.get("to") if isinstance(bare, (exp.Cast, exp.TryCast)) else \
        bare.this if isinstance(bare, exp.Convert) else None
    if isinstance(kind, exp.DataType) and kind.this in _TEXT_TYPES:
        return "text"
    if isinstance(kind, exp.DataType) and kind.this in _NUMBER_TYPES:
        return "number"
    if _whole(bare):  # Learn's increment example: CAST(JSON_VALUE(...) AS INT) + 1
        return "number"
    raise ValueError(_NOT_YET + _VALUE)


def _whole(value: exp.Expression) -> bool:
    """Whether ``value`` is a whole number written in the query: a whole-number literal, a CAST to a whole-number
    type, or +, - or * of two of them."""
    while isinstance(value, (exp.Paren, exp.Neg)):
        value = value.this
    if isinstance(value, (exp.Add, exp.Sub, exp.Mul)):
        return _whole(value.this) and _whole(value.expression)
    if isinstance(value, exp.Literal):
        return not value.is_string and value.name.isdigit()
    kind = value.args.get("to") if isinstance(value, (exp.Cast, exp.TryCast)) else \
        value.this if isinstance(value, exp.Convert) else None
    return isinstance(kind, exp.DataType) and kind.this in _NUMBER_TYPES - {exp.DataType.Type.DECIMAL}


# --- the edit, in Python -------------------------------------------------------------------------------------------

_ESCAPES = {'"': '\\"', "\\": "\\\\", "/": "\\/", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}
_WHITESPACE = " \t\n\r"


def escaped(text: str) -> str:
    """``text`` as a JSON string, escaped as T-SQL escapes it (STRING_ESCAPE's table)."""
    return '"' + "".join(_ESCAPES.get(c, f"\\u{ord(c):04x}" if ord(c) < 32 else c) for c in text) + '"'


class _Reader:
    """A JSON value's spans in the text: for an object, each member's key (decoded) and the spans of the member and its
    value; for an array, each element's span. Errors in T-SQL's words (Msg 13609)."""

    def __init__(self, text: str) -> None:
        self.text = text

    def fail(self, at: int) -> JsonModifyError:
        shown = self.text[at] if at < len(self.text) else ""
        return JsonModifyError(f"JSON text is not properly formatted. Unexpected character '{shown}' is found at "
                               f"position {at}.")

    def space(self, at: int) -> int:
        while at < len(self.text) and self.text[at] in _WHITESPACE:
            at += 1
        return at

    def value(self, at: int) -> int:
        """The end of the value starting at ``at`` (after spaces)."""
        at = self.space(at)
        if at >= len(self.text):
            raise self.fail(at)
        c = self.text[at]
        if c == "{":
            return self.members(at)[1]
        if c == "[":
            return self.elements(at)[1]
        if c == '"':
            return self.string(at)[1]
        word = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null").match(self.text, at)
        if word is None:
            raise self.fail(at)
        return word.end()

    def string(self, at: int) -> tuple[str, int]:
        found = re.compile(r'"((?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*)"').match(self.text, at)
        if found is None:
            raise self.fail(at)
        import json
        return json.loads(found.group(0)), found.end()

    def members(self, at: int) -> tuple[list[tuple[str, int, int, int]], int]:
        """``([(key, member start, value start, value end)], end)`` of the object at ``at``."""
        found: list[tuple[str, int, int, int]] = []
        at = self.space(at + 1)
        if at < len(self.text) and self.text[at] == "}":
            return found, at + 1
        while True:
            start = at
            if at >= len(self.text) or self.text[at] != '"':
                raise self.fail(at)
            key, at = self.string(at)
            at = self.space(at)
            if at >= len(self.text) or self.text[at] != ":":
                raise self.fail(at)
            value_start = self.space(at + 1)
            at = self.value(value_start)
            found.append((key, start, value_start, at))
            at = self.space(at)
            if at < len(self.text) and self.text[at] == ",":
                at = self.space(at + 1)
                continue
            if at < len(self.text) and self.text[at] == "}":
                return found, at + 1
            raise self.fail(at)

    def elements(self, at: int) -> tuple[list[tuple[int, int]], int]:
        found: list[tuple[int, int]] = []
        at = self.space(at + 1)
        if at < len(self.text) and self.text[at] == "]":
            return found, at + 1
        while True:
            start = self.space(at)
            at = self.value(start)
            found.append((start, at))
            at = self.space(at)
            if at < len(self.text) and self.text[at] == ",":
                at += 1
                continue
            if at < len(self.text) and self.text[at] == "]":
                return found, at + 1
            raise self.fail(at)


_MISSING = "Property cannot be found on the specified JSON path."


def _spaced(text: str, start: int, end: int) -> bool:
    """Whether the container text[start:end] has spaces or line breaks between its parts."""
    inside, at = False, start
    while at < end:
        c = text[at]
        if inside:
            if c == "\\":
                at += 1
            elif c == '"':
                inside = False
        elif c == '"':
            inside = True
        elif c in _WHITESPACE:
            return True
        at += 1
    return False


def _refuse(what: str) -> JsonModifyError:
    return JsonModifyError(_NOT_YET + f"JSON_MODIFY {what} isn't mapped yet, because a warehouse's answer for it isn't "
                           "documented. Nothing ran. Run it in a Fabric Warehouse.")


def modify(document: str | None, path: str, value: str | None, kind: str) -> str | None:
    """JSON_MODIFY's answer: ``document`` with ``value`` (text, a number's text or JSON, as ``kind`` says, or NULL)
    put at ``path``."""
    try:
        return _modify(document, path, value, kind)
    except RecursionError:  # JSON nested deeper than Python reads: T-SQL's words, not Python's
        raise JsonModifyError("JSON text is not properly formatted. It's nested too deeply to read on this PC, so "
                              "flatten it or run the query in a Fabric Warehouse.") from None


def _modify(document: str | None, path: str, value: str | None, kind: str) -> str | None:
    if document is None:
        return None
    append, strict, steps = _path_steps(path)
    if kind != "null" and value is None:
        kind = "null"  # a NULL from a column or a CAST
    reader = _Reader(document)
    end = reader.space(reader.value(0))
    if end != len(document):
        raise reader.fail(end)
    new = None if value is None or kind == "null" else escaped(value) if kind == "text" else \
        _checked_json(value) if kind == "json" else _checked_number(value)
    if not steps:  # what a warehouse does with a value at '$' isn't documented
        raise _refuse("of the whole document ($)")
    # follow the path to the parent of the last step
    start = reader.space(0)
    for step in steps[:-1]:
        located = _child(reader, start, step)
        if located is None:
            if strict:
                raise JsonModifyError(_MISSING)
            if new is None:
                return document
            raise _refuse("of a property whose parent object doesn't exist")
        start = located[0]
    last = steps[-1]
    located = _child(reader, start, last)
    if append:
        if new is None:
            raise _refuse("appending NULL")
        if located is None or document[located[0]] != "[":
            if strict and located is None:
                raise JsonModifyError(_MISSING)
            raise _refuse("appending to a property that isn't an array")
        items, close = reader.elements(located[0])
        if _spaced(document, located[0], close):
            raise _refuse("appending to an array with spaces or line breaks in it")
        return document[:close - 1] + ("," if items else "") + new + document[close - 1:]
    if located is not None:
        value_start, value_end = located
        if new is not None:
            return document[:value_start] + new + document[value_end:]
        if strict:
            return document[:value_start] + "null" + document[value_end:]
        if isinstance(last, int):
            raise _refuse("deleting an array element with NULL")
        return _deleted(reader, start, last)
    if strict:
        raise JsonModifyError(_MISSING)
    if new is None:
        return document
    if isinstance(last, int) or document[start] != "{":
        raise _refuse("adding an array element by its index, or a property to a value that isn't an object")
    members, close = reader.members(start)
    if _spaced(document, start, close):
        raise _refuse("adding a property to an object with spaces or line breaks in it")
    return document[:close - 1] + ("," if members else "") + escaped(last) + ":" + new + document[close - 1:]


def _child(reader: _Reader, start: int, step: str | int) -> tuple[int, int] | None:
    """The span of the value at ``step`` in the object or array at ``start``, or None."""
    text = reader.text
    if isinstance(step, str):
        if text[start] != "{":
            return None
        for key, _, value_start, value_end in reader.members(start)[0]:
            if key == step:
                return value_start, value_end
        return None
    if text[start] != "[":
        return None
    items = reader.elements(start)[0]
    return items[step] if step < len(items) else None


def _deleted(reader: _Reader, start: int, key: str) -> str:
    text = reader.text
    members, close = reader.members(start)
    if _spaced(text, start, close):
        raise _refuse("deleting a property from an object with spaces or line breaks in it")
    at = next(i for i, m in enumerate(members) if m[0] == key)
    member_start, member_end = members[at][1], members[at][3]
    if at + 1 < len(members):  # take the comma after it
        return text[:member_start] + text[members[at + 1][1]:]
    if at > 0:  # the last member: take the comma before it
        return text[:members[at - 1][3]] + text[member_end:]
    return text[:member_start] + text[member_end:]


def _checked_json(value: str | None) -> str:
    assert value is not None
    reader = _Reader(value)
    end = reader.space(reader.value(0))
    if end != len(value):
        raise reader.fail(end)
    return value.strip(_WHITESPACE)


def _checked_number(value: str | None) -> str:
    assert value is not None
    if re.fullmatch(r"-?\d+(?:\.\d+)?", value) is None:
        raise JsonModifyError(_NOT_YET + _VALUE)
    return value


def register(con: Any) -> None:
    """``__kf_json_modify`` on a DuckDB connection: NULL in, NULL out for the document; the value may be NULL."""
    from duckdb.sqltypes import VARCHAR
    con.create_function(NAME, modify, [VARCHAR, VARCHAR, VARCHAR, VARCHAR], VARCHAR, null_handling="special",
                        side_effects=False)
