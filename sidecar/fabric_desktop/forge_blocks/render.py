"""Forge Block templates: a small, closed template language that turns a checked configuration into code.

A block's implementation is a text template (``blocks/<id>/<engine>.tmpl``). It may use only:

- ``{{ name|filter }}``: a value, always through a filter. A value with no filter is refused when the
  template loads, so nothing a person types can reach the code as it was typed.
- ``{% for item in name sep ", " %} ... {% endfor %}``: repeat for each element of a list value,
  with an optional separator between repeats.
- ``{% if name %}``, ``{% if name == "literal" %}``, ``{% if name != "literal" %}``, ``{% else %}``,
  ``{% endif %}``: include text when a value is set (or equals a literal).
- ``{% pystr %} ... {% endpystr %}``: write what's inside (SQL, usually) as one Python string literal:
  a triple-quoted block when that reads back the same, ``repr()`` otherwise. SQL quoting inside it
  (``sql_ident``, ``sql_str``) can then never end the Python string early.

The filters are fixed (``FILTERS``). Each one writes a value in one safe form: a Python literal through
``repr()``, a quoted SQL identifier or string, a checked number, a checked Python identifier, or one of a
parameter's fixed options. There are no expressions, calls, attribute lookups or includes, so the
generated code can only ever be the template's own text with those values in their places.
"""

from __future__ import annotations

import json
import keyword
import math
import re
from dataclasses import dataclass, field
from typing import Any

PY_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_TOKEN = re.compile(r"\{\{(.*?)\}\}|\{%(.*?)%\}", re.S)
_VALUE = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*\|\s*([a-z_]+)(?::([A-Za-z0-9_]+))?\s*")
_FOR = re.compile(r'\s*for\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+sep\s+"((?:[^"\\]|\\.)*)")?\s*')
_IF = re.compile(r'\s*if\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*(==|!=)\s*"([^"\\]*)")?\s*')


class TemplateError(ValueError):
    """A template that breaks the language's rules (a block author's mistake, caught when it loads)."""


class RenderError(ValueError):
    """A value that a filter refuses (a configuration that got past validation; should not happen)."""


def _sql_ident(value: Any) -> str:
    text = _text(value)
    return '"' + text.replace('"', '""') + '"'


def _spark_ident(value: Any) -> str:
    text = _text(value)
    return "`" + text.replace("`", "``") + "`"


def _sql_str(value: Any) -> str:
    return "'" + _text(value).replace("'", "''") + "'"


def _spark_str(value: Any) -> str:
    # Spark SQL string literals treat backslash as an escape; write both kinds of quote and backslash escaped.
    text = _text(value).replace("\\", "\\\\").replace("'", "\\'")
    return "'" + text + "'"


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise RenderError(f"expected text, got {type(value).__name__}")
    if any(ord(c) < 32 and c not in "\t" for c in value) or "\x7f" in value:
        raise RenderError("text with control characters")
    return value


def _py(value: Any) -> str:
    _check_py_value(value)
    return repr(value)


def _check_py_value(value: Any, depth: int = 0) -> None:
    if depth > 3:
        raise RenderError("value nested too deeply")
    if value is None or isinstance(value, (bool, int, str)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise RenderError("number is not finite")
        return
    if isinstance(value, (list, tuple)):
        for v in value:
            _check_py_value(v, depth + 1)
        return
    raise RenderError(f"can't write a {type(value).__name__} as a Python literal")


def _py_ident(value: Any) -> str:
    if not isinstance(value, str) or not PY_IDENT.fullmatch(value) or keyword.iskeyword(value):
        raise RenderError(f"{value!r} isn't a Python name")
    return value


def _num(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RenderError("expected a number")
    if isinstance(value, float) and not math.isfinite(value):
        raise RenderError("number is not finite")
    return repr(value)


def _json_comment(value: Any) -> str:
    # One line: json.dumps escapes every control character, so a comment can't be broken out of.
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


FILTERS = {
    "py": _py,
    "py_ident": _py_ident,
    "sql_ident": _sql_ident,
    "sql_str": _sql_str,
    "spark_ident": _spark_ident,
    "spark_str": _spark_str,
    "num": _num,
    "json": _json_comment,
    "option": None,  # handled in render: the value must be one of its parameter's options
}


@dataclass
class _Node:
    kind: str  # text, value, for, if, pystr
    text: str = ""
    name: str = ""
    filt: str = ""
    suffix: str = ""
    var: str = ""
    sep: str = ""
    op: str = ""
    literal: str = ""
    body: list[_Node] = field(default_factory=list)
    orelse: list[_Node] = field(default_factory=list)


def parse(template: str) -> list[_Node]:
    """Parse a template, refusing anything outside the language."""
    root: list[_Node] = []
    stack: list[tuple[_Node | None, list[_Node]]] = [(None, root)]
    pos = 0
    for m in _TOKEN.finditer(template):
        if m.start() > pos:
            stack[-1][1].append(_Node("text", text=template[pos:m.start()]))
        pos = m.end()
        if m.group(1) is not None:
            v = _VALUE.fullmatch(m.group(1))
            if not v:
                raise TemplateError(f"a value needs a filter: {{{{{m.group(1).strip()}}}}}")
            if v.group(2) not in FILTERS:
                raise TemplateError(f"unknown filter {v.group(2)!r}")
            stack[-1][1].append(_Node("value", name=v.group(1), filt=v.group(2), suffix=v.group(3) or ""))
            continue
        tag = m.group(2)
        word = tag.split()[0] if tag.split() else ""
        if word == "for":
            f = _FOR.fullmatch(tag)
            if not f:
                raise TemplateError(f"bad for tag: {tag.strip()}")
            node = _Node("for", var=f.group(1), name=f.group(2), sep=json.loads('"' + (f.group(3) or "") + '"'))
            stack[-1][1].append(node)
            stack.append((node, node.body))
        elif word == "if":
            f = _IF.fullmatch(tag)
            if not f:
                raise TemplateError(f"bad if tag: {tag.strip()}")
            node = _Node("if", name=f.group(1), op=f.group(2) or "", literal=f.group(3) or "")
            stack[-1][1].append(node)
            stack.append((node, node.body))
        elif word == "else":
            top = stack[-1][0]
            if top is None or top.kind != "if" or stack[-1][1] is top.orelse:
                raise TemplateError("else without if")
            stack[-1] = (top, top.orelse)
        elif word == "pystr" and tag.strip() == "pystr":
            node = _Node("pystr")
            stack[-1][1].append(node)
            stack.append((node, node.body))
        elif word in ("endfor", "endif", "endpystr"):
            top = stack[-1][0]
            if top is None or top.kind != word[3:]:
                raise TemplateError(f"{word} without {word[3:]}")
            stack.pop()
        else:
            raise TemplateError(f"unknown tag: {tag.strip()}")
    if len(stack) != 1:
        raise TemplateError(f"unclosed {stack[-1][0].kind if stack[-1][0] else 'tag'}")
    if pos < len(template):
        root.append(_Node("text", text=template[pos:]))
    return root


def names_used(nodes: list[_Node], bound: frozenset[str] = frozenset()) -> set[str]:
    """The configuration names a template reads (loop variables excluded)."""
    out: set[str] = set()
    for n in nodes:
        if n.kind == "value" and n.name not in bound:
            out.add(n.name)
        elif n.kind == "for":
            if n.name not in bound:
                out.add(n.name)
            out |= names_used(n.body, bound | {n.var})
        elif n.kind == "if":
            if n.name not in bound:
                out.add(n.name)
            out |= names_used(n.body, bound) | names_used(n.orelse, bound)
        elif n.kind == "pystr":
            out |= names_used(n.body, bound)
    return out


def render(nodes: list[_Node], values: dict[str, Any], options: dict[str, list[str]]) -> str:
    """Write a parsed template with checked values. ``options`` maps enum parameters to their fixed options."""
    out: list[str] = []
    _render(nodes, values, options, {}, out)
    return "".join(out)


def _lookup(name: str, values: dict[str, Any], local: dict[str, Any]) -> Any:
    if name in local:
        return local[name]
    if name in values:
        return values[name]
    raise RenderError(f"no value for {name!r}")


def _render(nodes: list[_Node], values: dict[str, Any], options: dict[str, list[str]],
            local: dict[str, Any], out: list[str]) -> None:
    for n in nodes:
        if n.kind == "text":
            out.append(n.text)
        elif n.kind == "value":
            value = _lookup(n.name, values, local)
            if n.suffix:
                value = _text(value) + n.suffix
            if n.filt == "option":
                if n.name not in options or value not in options[n.name]:
                    raise RenderError(f"{value!r} isn't one of {n.name}'s options")
                out.append(value)
            else:
                out.append(FILTERS[n.filt](value))  # type: ignore[misc]
        elif n.kind == "for":
            items = _lookup(n.name, values, local)
            if not isinstance(items, list):
                raise RenderError(f"{n.name} isn't a list")
            for i, item in enumerate(items):
                if i and n.sep:
                    out.append(n.sep)
                _render(n.body, values, options, {**local, n.var: item}, out)
        elif n.kind == "if":
            value = _lookup(n.name, values, local)
            if n.op == "==":
                hit = value == n.literal
            elif n.op == "!=":
                hit = value != n.literal
            else:
                hit = bool(value)
            _render(n.body if hit else n.orelse, values, options, local, out)
        elif n.kind == "pystr":
            inner: list[str] = []
            _render(n.body, values, options, local, inner)
            out.append(py_string("".join(inner)))


def py_string(text: str) -> str:
    """A Python literal for ``text``: triple-quoted when that reads back exactly, else repr()."""
    if '"""' not in text and "\\" not in text and not text.endswith('"') and "\r" not in text \
            and all(ord(c) >= 32 or c in "\n\t" for c in text):
        return '"""' + text + '"""'
    return repr(text)
