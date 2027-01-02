"""T-SQL on the local engine (FD-LDE-004): a T-SQL script read with sqlglot and run as DuckDB SQL,
with the differences that change answers translated, and anything that can't be carried refused.

sqlglot already turns most T-SQL into DuckDB SQL (TOP, brackets, ISNULL, IIF, DATEADD, CROSS
APPLY, SELECT INTO, OFFSET/FETCH). On top of that this module:

- divides integers as integers (``7 / 2`` is 3), and averages integers as integers, as T-SQL
  does, using the project's column types to tell. A division whose types it can't tell is left
  as DuckDB divides and reported in ``notes``. Dividing by zero (``/`` and ``%``) is T-SQL's error,
  ``ROUND`` keeps its value's type, and ``ISNULL`` takes its first argument's type (WR-211);
- gives ``+``, ``-``, ``*``, ``/`` with a decimal side, and ``AVG`` of a decimal, T-SQL's precision and
  scale, and divides decimals exactly, cut at that scale (WR-206). What can't be done exactly here is
  done in floating point and reported in ``notes``;
- reads date parts by T-SQL's names (``y`` is day of year, ``w`` weekday, ``m`` month), counts
  ``DATEDIFF(week, ...)`` in Sundays crossed, starts ``DATETRUNC(week, ...)`` on Sunday, and keeps a
  date a date in ``DATEADD`` and ``DATETRUNC``;
- counts ``LEN`` without trailing spaces, numbers ``DATEPART(weekday)`` from Sunday = 1 and
  ``DATEPART(week)`` from the week of 1 January (Fabric's defaults: DATEFIRST 7, us_english);
- joins strings with ``+`` as T-SQL does when a side is known to be text;
- runs ``BIT`` as a boolean, and ``CHOOSE``, ``ROUND(x, n, 1)``, ``DATALENGTH``, ``STRING_SPLIT`` and
  ``TOP n WITH TIES``, which DuckDB doesn't have, and ``ISNUMERIC`` with SQL Server's rules (WR-265);
- runs ``QUOTENAME``, ``STR`` and ``FORMAT`` (dates, and ``N``, ``F`` and ``D`` for integers and
  decimals, in en-US; see tsql_format), and refuses by name a function DuckDB doesn't have;
- gives ``POWER`` its first argument's type (an integer base gives an integer; a decimal base is refused);
- matches ``LIKE`` patterns with ``[a-c]`` and ``[^a-c]`` character ranges, as a regular expression;
- compares text without trailing spaces (``'a' = 'a  '``) when both sides are known to be text, matches
  ``LIKE`` without the text's trailing spaces, notes that ``GROUP BY``, ``DISTINCT`` and ``UNION`` keep
  them apart, runs a binary ``COLLATE`` and refuses any other by name (WR-210); and pads text the same way in
  ``BETWEEN``, ``IN``/``= ANY`` with a subquery, ``NULLIF``, a simple ``CASE``, ``COUNT(DISTINCT ...)``,
  a window's ``PARTITION BY``/``ORDER BY`` and an ``ORDER BY`` key before the last (WR-246);
- keeps ``#temp`` tables apart from ordinary tables of the same name (as temporary ``"#name"``);
- returns ``GETDATE()`` and friends as UTC times without a zone, as a Fabric Warehouse does;
- reads text as a date as T-SQL does with DATEFORMAT mdy ('20240115', '01/15/2024', 'Jan 15 2024'; see
  tsql_dates), adds a number of days to a datetime with ``+`` and ``-``, and casts a number to a datetime as that
  many days after 1900-01-01 (WR-275).

It refuses, rather than half-translates: variables, control flow and batches (``DECLARE``,
``SET @x``, ``IF``, ``WHILE``, ``BEGIN ... END``, ``EXEC``, ``PRINT``), transactions (a Delta write
isn't part of one here), procedures and functions, ``USE``, and anything sqlglot reports it can't
write in DuckDB SQL (``FOR JSON``, ``OPTION (...)``). ``GO`` lines split the script.
"""

from __future__ import annotations

import datetime as dt
import functools
import logging
import math
import re
from collections.abc import Callable, Container, Iterator
from typing import Any, cast

import sqlglot
from sqlglot import ErrorLevel, exp, jsonpath
from sqlglot.dialects.tsql import TSQL
from sqlglot.errors import SqlglotError
from sqlglot.helper import seq_get
from sqlglot.tokens import Token, TokenType

from ..duckdb_functions import DECIMAL_EXACT
from ..sql import KfDuckDB, duckdb_sql
from . import (tsql_arity, tsql_binary, tsql_ctes, tsql_dates, tsql_format, tsql_hashbytes, tsql_hints,
               tsql_json_modify, tsql_math, tsql_merge, tsql_offsets, tsql_parts, tsql_precision, tsql_routines,
               tsql_shapes, tsql_tables, tsql_types, tsql_windows)
from .. import sql_dialects, tsql_clone

_GO = re.compile(r"^[ \t]*GO[ \t]*(?:--[^\n]*)?\r?$", re.IGNORECASE | re.MULTILINE)
_INTEGERS = exp.DataType.INTEGER_TYPES
_TEXT = exp.DataType.TEXT_TYPES
_NUMBERS = exp.DataType.NUMERIC_TYPES
# Session options the local engine honours, with the values it runs as: a warehouse's defaults. Another value is
# refused by name, never dropped: SET ANSI_NULLS OFF makes "x = NULL" true in T-SQL, and was run as ON.
_SETTINGS = {
    "NOCOUNT": {"ON", "OFF"},  # only the "rows affected" messages
    "XACT_ABORT": {"ON", "OFF"},  # a script stops at its first error either way (sql-compatibility.md)
    "ANSI_NULLS": {"ON"}, "QUOTED_IDENTIFIER": {"ON"}, "ANSI_WARNINGS": {"ON"}, "ANSI_PADDING": {"ON"},
    "ARITHABORT": {"ON"}, "CONCAT_NULL_YIELDS_NULL": {"ON"}, "NUMERIC_ROUNDABORT": {"OFF"},
    "DATEFORMAT": {"MDY"}, "LANGUAGE": {"US_ENGLISH", "ENGLISH"},
}

_REFUSED = {
    exp.Declare: "variables (DECLARE)",
    exp.IfBlock: "IF blocks",
    exp.WhileBlock: "WHILE loops",
    exp.Execute: "EXEC",
    exp.Use: "USE",
    exp.Transaction: "transactions (BEGIN TRAN)",
    exp.Commit: "transactions (COMMIT)",
    exp.Rollback: "transactions (ROLLBACK)",
}
# WR-234: what reads an error after it happened, which waits on the T-SQL interpreter (TRY...CATCH)
_ERROR_READERS = {"ERROR_NUMBER", "ERROR_MESSAGE", "ERROR_SEVERITY", "ERROR_STATE", "ERROR_LINE", "ERROR_PROCEDURE"}
_ERROR_READ = ("{name} isn't mapped yet. It reads an error after it happened, in TRY...CATCH or the next statement, "
               "and the local engine doesn't run TRY...CATCH yet. Here a script stops at its first error and names "
               "it, with its number where it's certain, such as \"Msg 8134, Level 16: Divide by zero error "
               "encountered.\" Run it in a Fabric Warehouse to handle the error in T-SQL.")
_LATER = ("Run the statements one at a time, with values in place of variables. A batch with variables and "
          "control flow runs in a Fabric Warehouse, not on the local engine yet.")


_GO_TIMES = re.compile(r"^[ \t]*GO[ \t]+(\d+)[ \t]*(?:--[^\n]*)?\r?$", re.IGNORECASE | re.MULTILINE)


def split_batches(sql: str) -> list[str]:
    """The script's batches: the text between ``GO`` lines. ``GO n`` (run the batch n times) is refused by name."""
    if (times := _GO_TIMES.search(sql)) is not None:
        raise ValueError(_NOT_YET + f"GO {times[1]} (run the batch {times[1]} times) isn't mapped yet. Repeat the "
                         "statements, or use GO on its own.")
    parts = _GO.split(sql)
    line = 1
    for part in parts[:-1]:
        line += part.count("\n")
        if (open_ := _left_open(part)) is not None:
            raise ValueError(_NOT_YET + f"the GO on line {line} is inside {open_}, and batches are split at every GO "
                             f"line here. Move the GO out of {open_.replace('a ', 'the ', 1)}, or put something else "
                             "on that line.")
    return [part for part in parts if part.strip()]


def _left_open(text: str) -> str | None:
    """What ``text`` ends inside: a string, a quoted or bracketed name, or a comment; None when nothing is open.
    T-SQL doubles a quote or ``]`` inside one, and nests ``/* */`` comments."""
    i, n, depth = 0, len(text), 0
    while i < n:
        c = text[i]
        if depth:
            if text.startswith("/*", i):
                depth, i = depth + 1, i + 2
            elif text.startswith("*/", i):
                depth, i = depth - 1, i + 2
            else:
                i += 1
            continue
        if text.startswith("--", i):
            end = text.find("\n", i)
            if end < 0:
                return None
            i = end + 1
        elif text.startswith("/*", i):
            depth, i = 1, i + 2
        elif c in "'\"[":
            close = "]" if c == "[" else c
            i += 1
            while True:
                end = text.find(close, i)
                if end < 0:
                    return {"'": "a string", '"': "a quoted name", "[": "a bracketed name"}[c]
                if text.startswith(close * 2, end):
                    i = end + 2
                    continue
                i = end + 1
                break
        else:
            i += 1
    return "a comment" if depth else None


def translate(sql: str, columns: dict[str, dict[str, dict[str, str]]] | None = None,
              known: Container[str] | None = None) -> tuple[list[str], list[str]]:
    """Each statement of the T-SQL script ``sql`` as DuckDB SQL, and notes on what may differ.

    ``columns`` is {schema: {table: {column: DuckDB type}}} for the tables the script may read; it
    lets divisions and ``+`` follow T-SQL's types. ``known`` is the upper-case names of the functions
    the DuckDB database has; a function call outside it is refused by name rather than left to DuckDB's
    catalog error. Raises ValueError for what isn't carried."""
    try:
        return _translate(sql, columns, known)
    except RecursionError:  # sqlglot reads and writes a tree by recursion, so a deep enough nesting stops it
        raise ValueError(_TOO_DEEP) from None


class InScript(ValueError):
    """WR-238: a refusal of statement ``index`` (from 0) of a script of ``count``, which is translated whole before
    any of it runs. ``str()`` is the refusal on its own; the engine adds which statement it was."""

    def __init__(self, message: str, index: int, count: int, kind: str) -> None:
        super().__init__(message)
        self.index, self.count, self.kind = index, count, kind


def _statement_kind(tree: exp.Expression) -> str:
    try:
        return (tree.sql(dialect="tsql").split(None, 1) or ["?"])[0].upper().rstrip("(;")
    except Exception:  # noqa: BLE001 - only names the statement in a message
        return type(tree).__name__.upper()


def _translate(sql: str, columns: dict[str, dict[str, dict[str, str]]] | None,
               known: Container[str] | None) -> tuple[list[str], list[str]]:
    texts: list[str] = []
    notes: list[str] = []
    skipped = False
    schema = _schema(columns or {})
    # every statement is read before any is translated, so a refusal can say which of how many it was
    parsed = [(batch, tree) for batch in split_batches(sql) for tree in _parse(batch)
              if not isinstance(tree, exp.Semicolon)]  # WR-236: only a comment after the last ``;``
    count = sum(not _harmless_setting(tree) for _, tree in parsed)
    index = -1
    for batch, tree in parsed:
        if _harmless_setting(tree):
            skipped = True
            continue
        index += 1
        try:
            text, more = _one(batch, tree, columns, known, schema)
        except ValueError as exc:
            if count < 2:
                raise
            raise InScript(str(exc), index, count, _statement_kind(tree)) from None
        notes += more
        if text.strip():
            texts.append(text)
    if not texts:
        raise ValueError("There's nothing to run: SET NOCOUNT, ANSI_NULLS and the other session options change "
                         "nothing on the local engine, so they're skipped." if skipped else "The query is empty.")
    return texts, list(dict.fromkeys(notes))


_DATENAME_WORDS = {"MONTH", "MM", "M", "WEEKDAY", "DW", "W"}


def _datename(args: list[exp.Expression]) -> exp.Expression:
    named = _datename_of(args)
    named.meta[tsql_hashbytes.NVARCHAR] = True  # DATENAME is nvarchar (WR-1032: HASHBYTES of it is refused)
    return named


def _datename_of(args: list[exp.Expression]) -> exp.Expression:
    """``DATENAME(part, d)``: the month's and the weekday's names, and every other part as DATEPART's number written
    as text (functions/datename-transact-sql: ``DATENAME(day, ...)`` is ``'2'``, ``DATENAME(millisecond, ...)``
    ``'123'``). sqlglot read the other parts as strftime patterns, so ``DATENAME(hour, d)`` was the month's short
    name and ``DATENAME(millisecond, d)`` six digits (WR-258)."""
    part, value = seq_get(args, 0), seq_get(args, 1)
    if len(args) != 2 or part is None or value is None or part.name.upper() in _DATENAME_WORDS:
        return TSQL.Parser.FUNCTIONS["DATENAME"](args)
    name = part.name.upper()
    if name in ("TZOFFSET", "TZ"):  # the offset as '+hh:mi' (WR-241)
        return exp.Anonymous(this=tsql_offsets.DATENAME_TZ, expressions=[value])
    if name not in _DATEPARTS:  # only a known date part's name is written into the DATEPART below, never other text
        raise ValueError(f"DATENAME: '{part.name[:40]}' isn't a date part T-SQL knows, so nothing ran on this PC "
                         "(T-SQL stops on it too). Write a part such as year, month, day, hour or minute.")
    number = sqlglot.parse_one(f"DATEPART({name}, kf_datename)", read=KfTSQL)
    for spot in list(number.find_all(exp.Column)):
        if spot.name == "kf_datename":
            spot.replace(value)
    return exp.Cast(this=number, to=exp.DataType.build("TEXT"))  # TEXT: no VARCHAR length check, which would copy the number
def _one(batch: str, tree: exp.Expression, columns: dict[str, dict[str, dict[str, str]]] | None,
         known: Container[str] | None, schema: Any) -> tuple[str, list[str]]:
    """One statement of ``batch`` as DuckDB SQL, and its notes."""
    notes: list[str] = []
    _no_engine_functions(tree)  # WR-1330: before any rewrite writes one
    tree = tsql_routines.statement(tree)  # WR-224: procedures, functions, sp_rename, sp_help ...
    _top_in_a_change(tree)  # WR-748: before any rewrite reads the TOP as a table
    _refuse(tree)
    tsql_merge.check(tree, columns)  # WR-244: MERGE's clauses as a warehouse takes them
    tsql_json_modify.rewrite(tree)  # WR-1033: before N'' text and JSON_QUERY are rewritten
    tsql_hashbytes.rewrite(tree)  # WR-1032: before N'' text and the casts are rewritten, which hide UTF-16
    notes += _collations(tree)
    _replicate_inputs(tree)  # WR-235: before N'' text and CONVERT's (MAX) are rewritten
    _national_lengths(tree)  # WR-724: before N'' text becomes plain text and an NVARCHAR cast a sized one
    _national_text(tree)
    _text_calls(tree)
    notes += tsql_ctes.check(tree)  # WR-230: no recursive CTE, no change through a CTE
    _delete_from_a_join(tree)  # WR-1031: after a change through a CTE is named, before _joined_changes
    notes += tsql_hints.check(tree)  # WR-231: labels and hints that change no rows, with a note
    tsql_format.parses(tree)  # WR-229: before the types are read, so a PARSE is its number type
    _temp_tables(tree)
    notes += tsql_types.check(tree)  # WR-223: types as a warehouse has them, before any rewrite
    _joined_changes(tree)
    tree = _views(tree, columns)
    tsql_shapes.check(tree)  # WR-739: after ALTER VIEW is a CREATE and a view's options are refused
    notes += _names(tree, columns)
    notes += _as_of(tree)
    _table_columns(tree)
    tsql_precision.round_writes(tree, columns)  # WR-800: before the casts' rounding is written
    notes += tsql_offsets.rewrite(tree, schema)  # WR-241: datetimeoffset, before CONVERT's rewrite
    for parts in list(tree.find_all(exp.TimeFromParts)):  # before CONVERT's rewrite reads it again
        parts.replace(_timefromparts(parts))
    _text_dates(tree)  # WR-275: before the datetime rounding reads the text written in the query
    _regexp_arguments(tree)  # the REGEXP_* calls the query wrote, before ISDATE's rewrite writes its own
    tsql_parts.rewrite(tree, columns)  # WR-740 to WR-743: before the casts' rounding and CONVERT's rewrite read its type
    tsql_types.round_datetimes(tree)  # before CONVERT's rewrite, which drops the type
    _null_dates(tree)  # WR-270: before CONVERT's rewrite and the casts' sizes, which hide a NULL
    _number_dates(tree)  # before CONVERT's rewrite and _big_integers, while the date arguments are as written
    notes += _converts(tree)
    _big_integers(tree)
    _regexps(tree)
    tsql_windows.check(tree)  # WR-281: before TOP's rewrite and the types, which read the counts and windows
    notes += _types(tree, schema)
    tree = tree.meta.pop(_REPLACED_BY, tree)  # WR-1112: a statement that is a UNION became a SELECT
    tsql_math.rewrite(tree)  # WR-747: after the types, which refuse a date and make text a float
    _percentiles(tree)
    notes += _likes(tree)
    _patindex(tree)
    notes += _json(tree)
    tsql_tables.rewrite(tree)  # WR-227: before _gaps, which reads TOP ... WITH TIES
    _functions(tree)
    _gaps(tree)
    _string_edges(tree)
    _char_codes(tree)
    _sharp_s(tree)
    _key_columns(tree)
    tsql_types.expand_datetimes(tree)
    _unknown_functions(tree, known)
    tsql_types.delta_times(tree, columns)  # last, so the passes above read the columns' own types
    if isinstance(tree, exp.Alter) and sum(isinstance(a, exp.ColumnDef)
                                           for a in tree.args.get("actions") or []) > 1:
        raise ValueError(_NOT_YET + "ALTER TABLE ... ADD of more than one column in one statement isn't "
                         "mapped yet. Add each column in an ALTER TABLE of its own.")
    try:
        text = tree.sql(dialect=KfDuckDB, unsupported_level=ErrorLevel.RAISE)
    except SqlglotError as exc:
        raise ValueError(f"This T-SQL can't be run on the local engine: {_first_line(exc)}") from None
    if len(text) > 50 * len(batch) + 200_000:  # a backstop: each rewrite reads its arguments once
        raise ValueError(_TOO_DEEP)
    return text, notes


def _sysdatetime(args: list[exp.Expression]) -> exp.Expression:
    """SYSDATETIME() is a datetime2, where GETDATE() and CURRENT_TIMESTAMP are datetimes (WR-275: + a number)."""
    node = exp.CurrentTimestamp.from_arg_list(args)
    node.meta[_DATETIME2_CLOCK] = True
    return node


_DATETIME2_CLOCK = "kf_datetime2_clock"


class KfTSQL(TSQL):
    """T-SQL as SQL Server reads it: ``FLOAT`` is an 8-byte float, ``FLOAT(1)`` to ``FLOAT(24)`` and
    ``REAL`` 4 bytes. sqlglot reads ``FLOAT`` as ``REAL``, which DuckDB runs as 4 bytes, so
    ``CAST(0.1 AS FLOAT)`` came back as 0.10000000149."""

    class Tokenizer(TSQL.Tokenizer):  # sqlglot sets Tokenizer per dialect at run time
        KEYWORDS = {**TSQL.Tokenizer.KEYWORDS, "FLOAT": TokenType.DOUBLE}

    # In T-SQL, W is weekday (as DW), not week: DATEPART(w, d) is 1 to 7.
    DATE_PART_MAPPING = {**TSQL.DATE_PART_MAPPING, "W": "DAYOFWEEK"}

    class Parser(TSQL.Parser):  # type: ignore[misc,valid-type]  # as Tokenizer above
        # FORMAT is kept as written until its value's type is known (tsql_format).
        # SQUARE is a float in T-SQL; sqlglot reads it as POWER(x, 2), which keeps an integer's type and
        # refuses a decimal (_power).
        # JSON_VALUE and JSON_QUERY keep their path as the text T-SQL was given; _json reads it (WR-219).
        # PARSE and TRY_PARSE take "x AS type USING culture", which sqlglot can't read (WR-229).
        FUNCTION_PARSERS = {**TSQL.Parser.FUNCTION_PARSERS, "PARSE": tsql_format.parser(False),
                            "TRY_PARSE": tsql_format.parser(True)}
        FUNCTIONS = {**TSQL.Parser.FUNCTIONS, "FORMAT": tsql_format.build, "DATENAME": _datename,
                     "SYSDATETIME": _sysdatetime, "HASHBYTES": tsql_hashbytes.build,
                     "SQUARE": lambda args: exp.Pow(this=exp.Cast(this=seq_get(args, 0), to=exp.DataType.build("DOUBLE")),
                                                    expression=exp.Literal.number(2)),
                     "JSON_VALUE": lambda args: exp.JSONExtractScalar(this=seq_get(args, 0), expression=seq_get(args, 1),
                                                                      scalar_only=True),
                     "JSON_QUERY": lambda args: exp.JSONExtract(this=seq_get(args, 0),
                                                                expression=seq_get(args, 1) or exp.Literal.string("$"),
                                                                json_query=True)}


def _refuse_output(batch: str) -> None:
    """T-SQL's OUTPUT clause names the rows a change wrote as ``inserted`` and ``deleted``. sqlglot reads it as
    RETURNING, which can't name either, so DuckDB stopped with its own binder error, or the query didn't read at
    all (DELETE ... OUTPUT). It is refused by name instead. OUTPUT is a reserved word in T-SQL, so a column called
    output is always bracketed or quoted, and isn't refused."""
    if "OUTPUT" not in batch.upper():
        return
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return  # left to the parser, which says what it can't read
    if any(t.token_type == TokenType.RETURNING and t.text.upper() == "OUTPUT" for t in tokens):
        raise ValueError(_NOT_YET + "OUTPUT isn't mapped yet: run the INSERT, UPDATE, DELETE or MERGE, then SELECT "
                         "the rows it changed.")


# WR-1031: statements/delete-transact-sql (read 2026-12-19): "Currently, the FROM clause cannot be specified in a
# DELETE statement on Warehouse in Microsoft Fabric."
_DELETE_FROM = ("DELETE with a second FROM, such as DELETE t FROM dbo.t AS t JOIN dbo.s AS s ON ..., because a Fabric "
                "Warehouse doesn't take a FROM clause in DELETE. Nothing ran. Name the rows in the WHERE instead: "
                "DELETE FROM dbo.t WHERE EXISTS (SELECT 1 FROM dbo.s WHERE s.id = dbo.t.id), or WHERE id IN "
                "(SELECT id FROM dbo.s).")


def _delete_from_a_join(tree: exp.Expression) -> None:
    """WR-1031: ``DELETE t FROM dbo.t AS t JOIN ...`` (a FROM after the table DELETE names) is refused by name, as a
    Fabric Warehouse refuses it. ``DELETE FROM dbo.t WHERE ...`` names the table in its only FROM and runs, and so does
    ``DELETE dbo.t WHERE ...``: T-SQL's first FROM is optional (``DELETE [ FROM ] table_or_view``), so it is run as
    ``DELETE FROM dbo.t``. A ``DELETE TOP`` is left to _top_in_a_change."""
    if not isinstance(tree, exp.Delete):
        return
    tables = tree.args.get("tables") or []
    if (not tree.this and len(tables) == 1 and isinstance(tables[0], exp.Table) and not tables[0].args.get("joins")
            and (tables[0].name.upper() != "TOP" or tables[0].this.args.get("quoted"))):
        tree.set("this", tables[0].pop())
        tree.set("tables", None)
        return
    if any(isinstance(t, exp.Table) and (t.name.upper() != "TOP" or t.this.args.get("quoted"))
           for t in tree.args.get("tables") or []):  # WR-1034: [top] is an alias, not TOP (n)
        raise ValueError(_NOT_YET + _DELETE_FROM)


def _joined_changes(tree: exp.Expression) -> None:
    """T-SQL names the table an UPDATE or DELETE changes in its FROM: ``UPDATE t SET ... FROM dbo.a AS t JOIN dbo.b
    AS s ON ...``, ``DELETE t FROM dbo.a AS t JOIN ...``. DuckDB names it once, after UPDATE or DELETE FROM, with
    the other tables in FROM (UPDATE) or USING (DELETE): ``UPDATE dbo.a AS t SET ... FROM dbo.b AS s WHERE ...``.
    Each JOIN becomes a filter in WHERE, which gives the same rows for an inner join. Read as written, DuckDB
    stopped (alias not found), or joined the table to itself and changed every row. A DELETE with a second FROM is
    refused before this (WR-1031), so only a ``DELETE TOP`` reaches the DELETE branch."""
    if isinstance(tree, exp.Update):
        what, named, source = "UPDATE", tree.this, tree.args.get("from_")
    elif isinstance(tree, exp.Delete) and tree.args.get("tables"):
        what, named, source = "DELETE", tree.args["tables"][0], exp.From(this=tree.this)
    else:
        return
    if not isinstance(source, exp.From) or not isinstance(named, exp.Table) or not isinstance(source.this, exp.Table):
        return
    first: exp.Table = source.this
    joins = first.args.get("joins") or []
    items = [first] + [j.this for j in joins]

    def is_target(item: exp.Expression) -> bool:
        if not isinstance(item, exp.Table):
            return False
        if item.alias:
            return not named.db and named.name.lower() == item.alias.lower()
        return named.name.lower() == item.name.lower() and (named.db or "dbo").lower() == (item.db or "dbo").lower()

    found = [i for i, item in enumerate(items) if is_target(item)]
    if not found:
        if what == "DELETE":  # DELETE dbo.a FROM dbo.b AS s WHERE dbo.a.id = s.id: the other tables are its USING
            tree.set("this", named.copy())
            tree.set("tables", None)
            tree.set("using", [first.copy()])
        return  # UPDATE dbo.a SET ... FROM dbo.b AS s WHERE ...: DuckDB reads it as T-SQL does
    if found != [0]:
        raise ValueError(_NOT_YET + f"{what} isn't mapped yet when the table it changes isn't the first one in FROM: "
                         "name it first, as FROM table AS t JOIN ...")
    if any(j.side or (j.kind and j.kind.upper() not in ("INNER", "CROSS")) for j in joins):
        raise ValueError(_NOT_YET + f"{what} isn't mapped yet with an outer join (LEFT, RIGHT or FULL JOIN) in its "
                         "FROM: use WHERE [NOT] EXISTS (...), or a MERGE.")
    filters = [j.args["on"] for j in joins if j.args.get("on") is not None]
    if any(j.args.get("using") for j in joins):
        raise ValueError(_NOT_YET + f"{what} isn't mapped yet with JOIN ... USING in its FROM: use JOIN ... ON.")
    where = tree.args.get("where")
    if where is not None:
        filters.append(where.this)
    target = first.copy()
    target.set("joins", None)
    others = [j.this.copy() for j in joins]
    tree.set("where", exp.Where(this=exp.and_(*[exp.paren(f.copy(), copy=False) for f in filters])) if filters else None)
    if what == "UPDATE":
        tree.set("this", target)
        if others:
            others[0].set("joins", [exp.Join(this=o) for o in others[1:]] or None)
        tree.set("from_", exp.From(this=others[0]) if others else None)
    else:
        tree.set("this", target)
        tree.set("tables", None)
        tree.set("using", others or None)
# T-SQL's reserved words for control flow and cursors: sqlglot read them as a column (RETURN) or a column with an
# alias (GOTO x), which reached DuckDB as a syntax error.
_RESERVED_STATEMENTS = {"RETURN": "RETURN", "BREAK": "BREAK", "CONTINUE": "CONTINUE", "GOTO": "GOTO",
                        "WAITFOR": "WAITFOR", "CHECKPOINT": "CHECKPOINT", "OPEN": "cursors (OPEN)",
                        "CLOSE": "cursors (CLOSE)", "DEALLOCATE": "cursors (DEALLOCATE)"}


_NOT_SCRIPT_ADVICE = {"WAITFOR", "CHECKPOINT", "OPEN", "CLOSE", "DEALLOCATE"}  # nothing to run one at a time


def _refuse_control(batch: str) -> None:
    """Refuse by name the statements sqlglot misreads: the reserved words above anywhere (a reserved word can't be
    an unquoted name), THROW where a statement starts (T-SQL wants a ; before it), SAVE TRANSACTION, SET
    TRANSACTION and labels (``name:``)."""
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return  # _parse reports it
    routine = any(tok.token_type == TokenType.CREATE and i + 1 < len(tokens)
                  and tokens[i + 1].text.upper() in ("PROCEDURE", "PROC", "FUNCTION", "TRIGGER")
                  for i, tok in enumerate(tokens))
    if routine:
        return  # _refuse names CREATE PROCEDURE and the rest, whose bodies may RETURN
    named = (TokenType.VAR, TokenType.SET)
    for i, tok in enumerate(tokens):
        if tok.token_type not in named:
            continue
        before = tokens[i - 1].token_type if i else None
        after = tokens[i + 1] if i + 1 < len(tokens) else None
        if before in (TokenType.DOT, TokenType.PARAMETER):
            continue  # t.x, @x
        word = tok.text.upper()
        what = None
        if tok.token_type == TokenType.VAR and word in _RESERVED_STATEMENTS:
            what = _RESERVED_STATEMENTS[word]
        elif word == "THROW" and before in (None, TokenType.SEMICOLON):
            what = "THROW"
        elif word in ("SAVE", "SET") and after is not None and after.text.upper() in ("TRAN", "TRANSACTION"):
            what = "transactions (SAVE TRANSACTION)" if word == "SAVE" else "SET TRANSACTION"
        elif tok.token_type == TokenType.VAR and after is not None and after.token_type == TokenType.COLON:
            what = f"labels ({tok.text}:)"
        if what is not None:
            advice = "Run it in a Fabric Warehouse." if word in _NOT_SCRIPT_ADVICE else _LATER
            raise ValueError(f"The local engine doesn't run T-SQL {what} yet. {advice}")


def _refuse_json_clauses(batch: str) -> None:
    """``FOR JSON PATH`` or ``AUTO`` at a query's end, and ``NULL ON NULL`` or ``ABSENT ON NULL`` in JSON_OBJECT and
    JSON_ARRAY, refused by name (WR-219): sqlglot drops the first and can't read the second. Tokens, not text."""
    if "JSON" not in batch.upper():
        return
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return  # _parse reports it
    words = [t.text.upper() if t.token_type not in (TokenType.STRING, TokenType.IDENTIFIER, TokenType.NATIONAL_STRING)
             else "" for t in tokens]
    for i, word in enumerate(words):
        if word == "FOR" and words[i + 1:i + 2] == ["JSON"]:
            mode = words[i + 2] if i + 2 < len(words) else ""
            raise ValueError(_NOT_YET + f"FOR JSON {mode if mode in ('PATH', 'AUTO') else ''}".rstrip()
                             + " isn't mapped yet. Build each row's JSON with JSON_OBJECT or JSON_ARRAY, or run it "
                             "in a Fabric Warehouse.")
        if word in ("NULL", "ABSENT") and words[i + 1:i + 3] == ["ON", "NULL"]:
            raise ValueError(_NOT_YET + f"{word} ON NULL in JSON_OBJECT or JSON_ARRAY isn't mapped yet. Leave it "
                             "out: JSON_OBJECT keeps a NULL value as null and JSON_ARRAY leaves it out, as T-SQL does "
                             "by default.")


_LOADING_NOTE = ("isn't mapped yet. It loads files from cloud storage (an Azure Storage or OneLake URL), which the "
                 "local engine doesn't read, so nothing was loaded. Put the file in one of this project's folders, "
                 "where it becomes a table such as dbo.orders, and INSERT ... SELECT from that table, or run it in a "
                 "Fabric Warehouse.")


def _from_text(tokens: list[Token], at: int) -> bool:
    """Whether the next FROM after ``at`` is followed by a string: COPY INTO's FROM 'url'. T-SQL reads no table
    from a string, so ``SELECT 1 copy INTO t FROM x`` (copy as an alias) isn't COPY INTO."""
    following = next((j for j in range(at, len(tokens)) if tokens[j].token_type == TokenType.FROM), None)
    return following is not None and following + 1 < len(tokens) \
        and tokens[following + 1].token_type in (TokenType.STRING, TokenType.NATIONAL_STRING)


def _refuse_loading(batch: str) -> None:
    """COPY INTO, BULK INSERT and OPENROWSET(BULK ...) load or read files from a URL (WR-220). sqlglot read COPY INTO
    as DuckDB's COPY, which reads files on this PC, and couldn't read the other two, so each is refused by its T-SQL
    name. Tokens, not text: a string or a bracketed name that holds the words isn't refused. COPY INTO starts a
    statement, or reads FROM a string (T-SQL needs no ; between statements); BULK and OPENROWSET are reserved words in T-SQL, so neither is an unquoted name."""
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return  # _parse reports it
    for i, tok in enumerate(tokens):
        word = tok.text.upper()
        after = tokens[i + 1] if i + 1 < len(tokens) else None
        start = i == 0 or tokens[i - 1].token_type == TokenType.SEMICOLON
        what = None
        if tok.token_type == TokenType.COPY and after is not None and after.token_type == TokenType.INTO \
                and (start or _from_text(tokens, i + 2)):
            what = "COPY INTO"
        elif tok.token_type == TokenType.VAR and word == "BULK" and after is not None \
                and after.token_type == TokenType.INSERT:
            what = "BULK INSERT"
        elif tok.token_type == TokenType.VAR and word == "OPENROWSET" and after is not None \
                and after.token_type == TokenType.L_PAREN:
            what = "OPENROWSET"
        if what is not None:
            raise ValueError(_NOT_YET + f"{what} {_LOADING_NOTE}")


def _refuse_dbcc(batch: str) -> None:
    """DBCC (CHECKIDENT, SHOW_STATISTICS, ...) starts a statement; sqlglot reads it as a command it passes through.
    Tokens, not text, so a string that holds "DBCC" isn't refused."""
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return  # _parse reports it
    starts = [tok for i, tok in enumerate(tokens) if i == 0 or tokens[i - 1].token_type == TokenType.SEMICOLON]
    if any(tok.token_type == TokenType.VAR and tok.text.upper() == "DBCC" for tok in starts):
        raise ValueError(_NOT_YET + "DBCC isn't mapped yet. Run it in a Fabric Warehouse.")


_SECURITY_NOTE = ("isn't applied on this PC, because the local engine has no users, roles or permissions. It's refused "
                  "rather than skipped, so a script never looks as if it set them. Apply it in the Fabric Warehouse.")
_PRINCIPALS = {"USER", "ROLE", "LOGIN", "APPLICATION"}


def _refuse_security(batch: str) -> None:
    """Permissions, impersonation, row-level security, dynamic data masking, users and roles, refused by name (WR-217).
    None of them may run as a no-op. GRANT, DENY, REVOKE and REVERT are reserved words in T-SQL; the rest are read
    where a statement names them. Tokens, not text, so a string or a [bracketed] name that holds the words is
    left alone."""
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return  # _parse reports it
    words = [t.text.upper() if t.token_type not in (TokenType.STRING, TokenType.IDENTIFIER, TokenType.NATIONAL_STRING)
             else "" for t in tokens]
    for i, word in enumerate(words):
        before = words[i - 1] if i else ""
        after = words[i + 1] if i + 1 < len(words) else ""
        if before == "." or (i and tokens[i - 1].token_type == TokenType.PARAMETER):
            continue  # t.user, @role
        what = None
        if word in ("GRANT", "DENY", "REVOKE"):
            what = f"{word} (permissions)"
        elif word in ("EXECUTE", "EXEC") and after == "AS":
            what = f"{word} AS (impersonation)"
        elif word == "REVERT":
            what = "REVERT (impersonation)"
        elif word in ("CREATE", "ALTER", "DROP") and after == "SECURITY":
            what = f"{word} SECURITY POLICY (row-level security)"
        elif word == "MASKED" and (after == "WITH" or before == "DROP"):
            what = "MASKED WITH (dynamic data masking)"
        elif word in ("CREATE", "ALTER", "DROP") and after in _PRINCIPALS:
            what = f"{word} {after}"
        elif word == "ALTER" and after == "AUTHORIZATION":
            what = "ALTER AUTHORIZATION"
        if what is not None:
            raise ValueError(_NOT_YET + f"{what} {_SECURITY_NOTE}")


_COMPOUND = (TokenType.PLUS, TokenType.DASH, TokenType.STAR, TokenType.SLASH, TokenType.MOD, TokenType.PIPE,
             TokenType.AMP, TokenType.CARET)


def _refuse_session_options(batch: str) -> None:
    """``SET option value`` for an option the local engine doesn't run (ROWCOUNT, STATISTICS IO, LOCK_TIMEOUT, ...),
    refused by name. The ones it runs, with their values, are in _SETTINGS. ``SET @x = ...`` is a variable, and
    ``UPDATE t SET col = ...`` (or ``+=``) an assignment: a name followed by =, an operator and =, or a dot isn't an
    option."""
    if "SET" not in batch.upper():
        return
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return
    for i, tok in enumerate(tokens[:-1]):
        if tok.token_type != TokenType.SET:
            continue
        name = tokens[i + 1]
        then = tokens[i + 2].token_type if i + 2 < len(tokens) else None
        if name.token_type != TokenType.VAR or then in (TokenType.EQ, TokenType.DOT):
            continue
        if then in _COMPOUND and i + 3 < len(tokens) and tokens[i + 3].token_type == TokenType.EQ:
            continue  # UPDATE t SET n += 1: an assignment, not an option
        option = name.text.upper()
        if option in _SETTINGS or option in ("DATEFIRST", "TRANSACTION"):
            continue
        if option in ("STATISTICS", "SHOWPLAN_ALL", "SHOWPLAN_TEXT", "SHOWPLAN_XML") and i + 2 < len(tokens):
            option += f" {tokens[i + 2].text.upper()}" if option == "STATISTICS" else ""
        raise ValueError(_NOT_YET + f"SET {option} isn't mapped yet. Remove it, or run it in a Fabric Warehouse.")


def _schema_authorization(batch: str) -> bool:
    """CREATE SCHEMA name AUTHORIZATION owner, read by tokens, so a string that holds the words isn't refused."""
    if "AUTHORIZATION" not in batch.upper():
        return False
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return False  # _parse reports it
    words = [t.text.upper() if t.token_type != TokenType.STRING else "" for t in tokens]
    return any(words[i:i + 2] == ["CREATE", "SCHEMA"] and i + 3 < len(words) and words[i + 3] == "AUTHORIZATION"
               for i in range(len(words)))


# Time travel (WR-222): Fabric's OPTION (FOR TIMESTAMP AS OF '<UTC time>') at the end of a SELECT reads every table
# as it was then. Here each table is read from its Delta history at that time (delta.rewrite_as_of).
_AS_OF_FORMAT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?")
AS_OF_DEFAULT_DAYS = 30  # a warehouse's history by default
AS_OF_MOST_DAYS = 120  # the most a warehouse keeps
_AS_OF_META = "kf_as_of"
_AS_OF_WORDS = ("OPTION", "(", "FOR", "TIMESTAMP", "AS", "OF")


def _take_as_of(batch: str) -> tuple[str, str | None]:
    """The batch without its OPTION (FOR TIMESTAMP AS OF '...'), and that time, or None when it has none. Tokens, so
    the words in a string or a comment aren't read. A time that isn't written out as T-SQL wants it is refused with
    T-SQL's own words; a variable or a second hint is refused by name."""
    if "TIMESTAMP" not in batch.upper():
        return batch, None
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        return batch, None  # _parse reports it
    found = [i for i in range(len(tokens) - 2) if tokens[i].text.upper() == "OPTION"
             and tokens[i + 1].token_type == TokenType.L_PAREN and tokens[i + 2].text.upper() == "FOR"]
    hinted = any(tokens[i].text.upper() == "FOR" and tokens[i + 1].text.upper() == "TIMESTAMP"
                 for i in range(len(tokens) - 1))
    if not found and hinted:  # beside another hint, OPTION (MAXDOP 1, FOR TIMESTAMP AS OF ...)
        raise ValueError(_NOT_YET + "OPTION (FOR TIMESTAMP AS OF ...) takes a time written out in quotes, such as "
                         "'2026-11-01T09:30:00' (UTC), and nothing else in the OPTION.")
    if not found:
        return batch, None
    if len(found) > 1:
        raise ValueError(_NOT_YET + "FOR TIMESTAMP AS OF can be used only once in a batch here, at the end of its "
                         "one SELECT, and this batch has it more than once. Put GO between the SELECTs.")
    i = found[0]
    words = [t.text.upper() for t in tokens[i:i + 6]]
    if words != list(_AS_OF_WORDS) or i + 7 >= len(tokens) or tokens[i + 6].token_type != TokenType.STRING \
            or tokens[i + 7].token_type != TokenType.R_PAREN:
        raise ValueError(_NOT_YET + "OPTION (FOR TIMESTAMP AS OF ...) takes a time written out in quotes, such as "
                         "'2026-11-01T09:30:00' (UTC), and nothing else in the OPTION. A warehouse doesn't take a "
                         "variable there either.")
    when = tokens[i + 6].text
    try:  # the shape, then the date itself: 2026-02-30 has the shape but isn't a day
        real = bool(_AS_OF_FORMAT.fullmatch(when)) and dt.datetime.fromisoformat(when) is not None
    except ValueError:
        real = False
    if not real:
        raise ValueError(f"FOR TIMESTAMP AS OF '{when}': An error occurred during timestamp conversion. Please "
                         "provide a timestamp in the format yyyy-MM-ddTHH:mm:ss[.fff].")
    return batch[:tokens[i].start] + " " + batch[tokens[i + 7].end + 1:], when


def _parse(batch: str) -> list[exp.Expression]:
    batch, when = _take_as_of(batch)
    batch = tsql_hints.take(batch, KfTSQL().tokenize)  # WR-231: statistics, and hints sqlglot can't read
    cloned = tsql_clone.local_refusal(batch)  # WR-226: never a no-op, never a full copy in a clone's place
    if cloned:
        raise ValueError(_NOT_YET + cloned)
    try:
        tokens = KfTSQL().tokenize(batch)
    except SqlglotError:
        tokens = []  # the parse below reports it
    tsql_arity.check(tokens)  # WR-278: DAY() and CEILING(1, 2, 3) in SQL Server's words, before sqlglot reads them
    batch = tsql_routines.bare_call(batch, tokens)  # WR-224: sp_rename 'a', 'b' with no EXEC
    tsql_routines.refuse_routines(batch, tokens)
    _refuse_json_clauses(batch)
    _refuse_security(batch)
    _refuse_session_options(batch)
    if _schema_authorization(batch):
        raise ValueError(_NOT_YET + "CREATE SCHEMA ... AUTHORIZATION isn't mapped yet: the local engine has no "
                         "users to own a schema. Use CREATE SCHEMA name, or run it in a Fabric Warehouse.")
    _refuse_loading(batch)
    _refuse_dbcc(batch)
    _refuse_output(batch)
    _refuse_control(batch)
    tsql_merge.refuse_unterminated(tokens)  # WR-244: a MERGE ends with ;
    unsupported: list[str] = []

    class Catch(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if not record.getMessage().startswith("Invalid JSON path syntax"):  # the path stays text; _json reads it
                unsupported.append(record.getMessage())

    handler = Catch(logging.WARNING)
    log = logging.getLogger("sqlglot")
    log.addHandler(handler)
    try:
        trees = [t for t in sql_dialects.parse(batch, read=KfTSQL) if t is not None]
    except SqlglotError as exc:
        if getattr(exc, "too_deep", False):  # sql_dialects.parse caught the RecursionError: the T-SQL message
            raise ValueError(_TOO_DEEP) from None
        raise ValueError(_unreadable(exc)) from None
    finally:
        log.removeHandler(handler)
    if unsupported:
        m = re.match(r"'(\S+)", unsupported[0])
        word = (m[1] if m else batch.strip().split(None, 1)[0]).upper()
        raise ValueError(f"The local engine doesn't run T-SQL {word} yet. {_LATER}")
    if when is not None:
        reads = (exp.Select, exp.Union, exp.Intersect, exp.Except)
        if len(trees) != 1:
            raise ValueError(_NOT_YET + "FOR TIMESTAMP AS OF is read here only in a batch that holds just that "
                             "SELECT, and this batch has more statements. Put GO before and after the SELECT.")
        if not isinstance(trees[0], reads) or trees[0].find(exp.Into) is not None:
            raise ValueError(_NOT_YET + "FOR TIMESTAMP AS OF on INSERT ... SELECT, SELECT ... INTO or CREATE TABLE "
                             "AS isn't mapped yet. Here it applies only to a plain SELECT. Run the SELECT with it, or "
                             "run it in a Fabric Warehouse.")
        trees[0].meta[_AS_OF_META] = when
    return cast(list[exp.Expression], trees)  # sqlglot types parse() as its Expr base


def _as_of(tree: exp.Expression, now: dt.datetime | None = None) -> list[str]:
    """Each table the SELECT reads, read as of its FOR TIMESTAMP AS OF time from the table's Delta history; a
    table with no history (a database table or a file) is refused by delta.rewrite_as_of's caller, never read as it
    is now. A #temp table and a CTE are read as they are, as in a warehouse. A time in the future, or further back
    than any warehouse keeps, is refused, so neither is answered from the current data."""
    when = tree.meta.get(_AS_OF_META)
    if when is None:
        return []
    at = dt.datetime.fromisoformat(when).replace(tzinfo=dt.timezone.utc)
    now = now or dt.datetime.now(dt.timezone.utc)
    if at > now:
        raise ValueError(f"FOR TIMESTAMP AS OF '{when}' is later than now (UTC). A time travel read is answered "
                         "only from a table's history, so a later time is refused rather than read as the tables "
                         "are now.")
    if now - at > dt.timedelta(days=AS_OF_MOST_DAYS):
        raise ValueError(f"FOR TIMESTAMP AS OF '{when}' is more than {AS_OF_MOST_DAYS} days ago, further back "
                         f"than a warehouse keeps history ({AS_OF_DEFAULT_DAYS} days by default, at most "
                         f"{AS_OF_MOST_DAYS}). Pick a later time.")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier) or table.name.startswith("#") \
                or (not table.db and table.name.lower() in ctes):
            continue
        table.set("when", exp.HistoricalData(this="AT", kind="TIMESTAMP",
                                             expression=exp.Literal.string(at.strftime("%Y-%m-%d %H:%M:%S.%f+00:00"))))
    if now - at > dt.timedelta(days=AS_OF_DEFAULT_DAYS):
        return [(f"FOR TIMESTAMP AS OF '{when}' is more than {AS_OF_DEFAULT_DAYS} days ago. A warehouse keeps "
                 f"{AS_OF_DEFAULT_DAYS} days of history unless its retention was raised (to at most "
                 f"{AS_OF_MOST_DAYS}), and doesn't answer for a time outside it. Here it's read from each table's "
                 "Delta history.")]
    return []


def _harmless_setting(tree: exp.Expression) -> bool:
    """``SET NOCOUNT ON`` and other session options that change nothing in a result."""
    if not isinstance(tree, exp.Set):
        return False
    items = tree.expressions
    names = [i.this.this.name.upper() if isinstance(i.this, exp.EQ) and isinstance(i.this.this, exp.Column) else ""
             for i in items]
    if names == ["DATEFIRST"]:
        value = items[0].this.expression
        if isinstance(value, exp.Literal) and value.name == "7":
            return True  # Fabric's default, which the translation already follows
        raise ValueError("The local engine counts weeks from Sunday (SET DATEFIRST 7, Fabric's default), and doesn't "
                         "run other DATEFIRST settings yet. Remove the SET DATEFIRST.")
    if not items or not all(n in _SETTINGS for n in names):
        return False  # _refuse names it
    for item, name in zip(items, names, strict=True):
        value = item.this.expression
        written = (value.name if isinstance(value, (exp.Var, exp.Literal, exp.National, exp.Column, exp.Identifier))
                   else value.sql(dialect="tsql")).upper()
        if written not in _SETTINGS[name]:
            runs_as = " or ".join(sorted(_SETTINGS[name]))
            raise ValueError(_NOT_YET + f"SET {name} {written} isn't mapped yet: the local engine runs as SET {name} "
                             f"{runs_as}, a Fabric Warehouse's default. Remove the SET, or run it in a Fabric "
                             "Warehouse.")
    return True


def _concat_arguments(tree: exp.Expression) -> None:
    """WR-721: CONCAT_WS with a NULL separator isn't described (functions/concat-ws-transact-sql), so it stops by
    name: a NULL written in the query before anything runs, a separator that is NULL in a row when that row is read.
    Too few values are tsql_arity's (Msg 189)."""
    for call in list(tree.find_all(exp.ConcatWs)):
        if not call.expressions:
            continue
        separator = call.expressions[0]
        message = (_NOT_YET + "CONCAT_WS with a NULL separator isn't mapped yet, because T-SQL's reference doesn't "
                   "say what it gives. {stopped} Use ISNULL(separator, '') for no separator.")
        if isinstance(separator, exp.Null) or isinstance(separator, exp.Cast) and isinstance(separator.this, exp.Null):
            raise ValueError(message.format(stopped="Nothing ran."))
        if isinstance(separator, exp.Literal) or _volatile(separator):
            continue
        stop = exp.Cast(this=exp.func("ERROR", exp.Literal.string(
            message.format(stopped="The statement stopped at that row."))), to=exp.DataType.build("VARCHAR"))

        def build(v: exp.Expression, stop: exp.Expression = stop) -> exp.Expression:  # the separator read once
            return exp.Case(ifs=[exp.If(this=exp.Is(this=v.copy(), expression=exp.Null()), true=stop.copy())],
                            default=v.copy())

        separator.replace(_once([separator], build))


def _refuse(tree: exp.Expression) -> None:
    _concat_arguments(tree)
    for kind, what in _REFUSED.items():
        if isinstance(tree, kind):
            raise ValueError(f"The local engine doesn't run T-SQL {what} yet. {_LATER}")
    if isinstance(tree, exp.Command):
        word = (tree.name or "").upper()
        raise ValueError(f"The local engine doesn't run T-SQL {word or 'this statement'} yet. {_LATER}")
    if isinstance(tree, exp.Set):
        raise ValueError(f"The local engine doesn't run T-SQL SET yet. {_LATER}")
    if isinstance(tree, exp.Create) and (tree.args.get("kind") or "").upper() in ("PROCEDURE", "PROC", "FUNCTION",
                                                                                   "TRIGGER"):
        raise ValueError(f"T-SQL CREATE {tree.args['kind'].upper()} doesn't run on the local engine. "
                         "Procedures and functions run in a Fabric Warehouse.")
    for p in tree.find_all(exp.Parameter, exp.SessionParameter):
        name = p.sql(dialect="tsql")
        if name.upper() == "@@ERROR":
            raise ValueError(_NOT_YET + _ERROR_READ.format(name="@@ERROR"))
        raise ValueError(f"The local engine doesn't run T-SQL variables ({name}) yet. {_LATER}")


_COLLATE_REFUSED = ("text here compares as a Fabric Warehouse's default collation (Latin1_General_100_BIN2_UTF8) "
                    "does, by code point and case-sensitive. Use UPPER or LOWER on both sides to compare without "
                    "case, or run it in a Fabric Warehouse.")
_CODE_PAGE_NOTE = ("COLLATE {name} runs here as Latin1_General_100_BIN2_UTF8. They agree on ASCII text, but a warehouse "
                   "first converts other text to {name}'s code page, which can order it another way (code page "
                   "1252 puts '€' before 'é') or turn a character it hasn't got into '?'. Use "
                   "Latin1_General_100_BIN2_UTF8 to compare as a warehouse does by default.")


def _collations(tree: exp.Expression) -> list[str]:
    """COLLATE as a Fabric Warehouse runs it (WR-210, WR-246). Text here always compares as the default
    Latin1_General_100_BIN2_UTF8, so that collation and ``database_default`` (a warehouse's own, the default one
    unless it was made case-insensitive) are taken off. Another binary collation is too, with a note: it agrees
    on ASCII and is a code page's order past it. Any other is refused by name, in a query and on a column."""
    notes: list[str] = []
    for collate in list(tree.find_all(exp.Collate)):
        name = collate.expression.sql(dialect="tsql").strip("[]\"'")
        if not re.search(r"_BIN2?(_|$)|^database_default$", name, re.IGNORECASE):
            raise ValueError(_NOT_YET + f"COLLATE {name} isn't mapped yet: {_COLLATE_REFUSED}")
        if not re.search(r"_BIN2_UTF8$|^database_default$", name, re.IGNORECASE):
            notes.append(_CODE_PAGE_NOTE.format(name=name))
        collate.replace(collate.this)  # a binary collation is how text compares here already (WR-210)
    for constraint in list(tree.find_all(exp.CollateColumnConstraint)):
        name = constraint.this.sql(dialect="tsql").strip("[]\"'")
        if name.upper() not in ("LATIN1_GENERAL_100_BIN2_UTF8", "DATABASE_DEFAULT"):
            column = constraint.find_ancestor(exp.ColumnDef)
            where = f" (column {column.name})" if column is not None else ""
            raise ValueError(_NOT_YET + f"a column with COLLATE {name}{where} isn't mapped yet, because a Fabric "
                             "Warehouse's tables take Latin1_General_100_BIN2_UTF8 and "
                             "Latin1_General_100_CI_AS_KS_WS_SC_UTF8 only, and text here always compares as the "
                             "first, by code point and case-sensitive. Leave the COLLATE out to get the warehouse's "
                             "default.")
        wrapper = constraint.parent
        (wrapper if isinstance(wrapper, exp.ColumnConstraint) else constraint).pop()
    for join in tree.find_all(exp.Join):  # an UPDATE's or DELETE's is refused in _joined_changes
        if join.args.get("using") and not isinstance(tree, (exp.Update, exp.Delete)):
            raise ValueError(_NOT_YET + "JOIN ... USING isn't T-SQL, so a Fabric Warehouse refuses it. Use JOIN ... ON.")
    return notes


_SYSTEM_SCHEMAS = {"sys"}
_INFORMATION_NOTE = ("INFORMATION_SCHEMA lists this project's local database as DuckDB describes it: TABLE_CATALOG "
                     "names the local database, not the warehouse, and some columns a warehouse has aren't there.")


def _names(tree: exp.Expression, columns: dict[str, dict[str, dict[str, str]]] | None) -> list[str]:
    """Names as a Fabric Warehouse resolves them, or refused by name, so a query never reads the wrong table.

    - ``warehouse.dbo.t`` (another warehouse or a lakehouse's SQL analytics endpoint) is refused: a project on
      this PC is one database. ``server.db.dbo.t`` is refused too; a warehouse has no linked servers.
    - ``sys.objects`` and the other catalog views are refused; INFORMATION_SCHEMA runs, with a note.
    - A name without a schema means dbo in T-SQL. DuckDB also looked in main, so ``SELECT * FROM m`` read main.m
      where a warehouse says "Invalid object name 'm'"; it is refused when dbo has no such table and another
      schema has. (A table the script makes before it reads it isn't known yet, and is left to DuckDB.)"""
    ctes = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    made = tree.this.this if isinstance(tree, exp.Create) and isinstance(tree.this, exp.Schema) else \
        tree.this if isinstance(tree, exp.Create) else None
    known = {s.lower(): {t.lower() for t in tables} for s, tables in (columns or {}).items()}
    notes: list[str] = []
    listed: list[exp.Table] = []
    for table in tree.find_all(exp.Table):
        if isinstance(table.this, exp.Dot):
            parts = table.this
            last = parts.expression.name if isinstance(parts.expression, exp.Identifier) else table.name
            schema_part = parts.this.name if isinstance(parts.this, exp.Identifier) else "dbo"
            raise ValueError(_NOT_YET + f"four-part names ({table.sql(dialect='tsql')}) aren't supported in a Fabric "
                             f"Warehouse either, because it has no linked servers. Write {schema_part}.{last} for this "
                             "project's table.")
        if not isinstance(table.this, exp.Identifier):
            continue  # a table function
        name, schema = table.name, table.db
        if table.catalog:
            raise ValueError(_NOT_YET + f"three-part names ({table.catalog}.{schema}.{name}) aren't mapped yet: on "
                             "this PC a project is one database, so another warehouse or a SQL analytics endpoint "
                             f"can't be named. Write {schema or 'dbo'}.{name} for this project's table, or run it in a "
                             "Fabric Warehouse.")
        if schema.lower() in _SYSTEM_SCHEMAS:
            raise ValueError(_NOT_YET + f"catalog views ({schema}.{name}) aren't mapped yet. "
                             "INFORMATION_SCHEMA.TABLES and INFORMATION_SCHEMA.COLUMNS list the project's tables and "
                             "columns.")
        if schema.lower() == "information_schema":
            tsql_routines.information_schema(name)
            notes.append(_INFORMATION_NOTE)
            listed.append(table)
            continue
        if schema or table is made or name.startswith("#") or name.lower() in ctes or not known \
                or _names_its_alias(tree, table):
            continue
        if name.lower() in known.get("dbo", set()):
            continue
        elsewhere = sorted(s for s, tables in known.items() if name.lower() in tables and s != "information_schema")
        if elsewhere:
            raise ValueError(f"Invalid object name '{name}': a name without a schema is looked for in dbo, as in "
                             f"T-SQL, and there's no dbo.{name}. Write {elsewhere[0]}.{name} for the one in "
                             f"{elsewhere[0]}.")
    for table in listed:
        tsql_routines.project_rows(table)
    return notes


def _names_its_alias(tree: exp.Expression, table: exp.Table) -> bool:
    """True for T-SQL's ``UPDATE x ... FROM dbo.t AS x`` and ``DELETE x FROM dbo.t AS x``: the x after UPDATE or
    DELETE names an alias in the statement's own FROM, not a table. Only that target, with no alias of its own."""
    if table.alias or table.db:
        return False
    if isinstance(tree, exp.Update) and table is tree.this:
        source = tree.args.get("from_")
        first = source.this if isinstance(source, exp.From) else None
    elif isinstance(tree, exp.Delete) and any(table is t for t in tree.args.get("tables") or []):
        first = tree.this
    else:
        return False
    if not isinstance(first, exp.Table):
        return False
    aliases = {t.alias.lower() for t in [first, *(j.this for j in first.args.get("joins") or [])]
               if isinstance(t, exp.Table) and t.alias}
    return table.name.lower() in aliases


def _views(tree: exp.Expression, columns: dict[str, dict[str, dict[str, str]]] | None) -> exp.Expression:
    """``ALTER VIEW v AS ...`` as ``CREATE OR REPLACE VIEW`` (DuckDB has no ALTER VIEW ... AS), once v is known to
    be there. In a view's query a name without a schema is written as dbo.name, as T-SQL binds it when the view is
    made: DuckDB binds a view's names each time it's read, so it could later read another schema's table."""
    if isinstance(tree, exp.Alter) and (tree.args.get("kind") or "").upper() == "VIEW":
        actions = tree.args.get("actions") or []
        if len(actions) != 1 or not isinstance(actions[0], exp.Query):
            raise ValueError(_NOT_YET + "this ALTER VIEW isn't mapped yet. Use ALTER VIEW name AS SELECT ...")
        target = tree.this
        known = {s.lower(): {t.lower() for t in tables} for s, tables in (columns or {}).items()}
        if columns is not None and target.name.lower() not in known.get((target.db or "dbo").lower(), set()):
            raise ValueError(f"Invalid object name '{target.db or 'dbo'}.{target.name}': ALTER VIEW changes a view "
                             "that's there. Use CREATE VIEW, or CREATE OR ALTER VIEW.")
        tree = exp.Create(this=target, kind="VIEW", replace=True, expression=actions[0])
    if not (isinstance(tree, exp.Create) and (tree.args.get("kind") or "").upper() == "VIEW"):
        return tree
    props = tree.args.get("properties")
    for prop in (props.expressions if isinstance(props, exp.Properties) else []):
        if isinstance(prop, exp.ViewAttributeProperty):
            raise ValueError(_NOT_YET + f"CREATE VIEW ... WITH {prop.name.upper()} isn't mapped yet. Remove it, or "
                             "run it in a Fabric Warehouse.")
    query = tree.expression
    if isinstance(query, exp.Expression):
        ctes = {cte.alias_or_name.lower() for cte in query.find_all(exp.CTE)}
        for table in query.find_all(exp.Table):
            if isinstance(table.this, exp.Identifier) and not table.db and not table.name.startswith("#") \
                    and table.name.lower() not in ctes:
                table.set("db", exp.to_identifier("dbo"))
    return tree


def _temp_tables(tree: exp.Expression) -> None:
    """``#t`` reads and makes the temporary table ``"#t"``, not an ordinary table ``t``."""
    for ident in tree.find_all(exp.Identifier):
        if ident.args.get("temporary"):
            ident.set("this", "#" + ident.this)
            ident.set("quoted", True)
            ident.set("temporary", None)
    if isinstance(tree, exp.Create):
        name = tree.this.this if isinstance(tree.this, exp.Schema) else tree.this
        if isinstance(name, exp.Table) and name.name.startswith("#"):
            props = tree.args.get("properties") or exp.Properties(expressions=[])
            if not any(isinstance(p, exp.TemporaryProperty) for p in props.expressions):
                props.append("expressions", exp.TemporaryProperty())
                tree.set("properties", props)


_SIZED_COLUMNS = {exp.DataType.Type.VARCHAR: "strlen", exp.DataType.Type.CHAR: "strlen",
                  exp.DataType.Type.VARBINARY: "octet_length", exp.DataType.Type.BINARY: "octet_length"}


_TEXT_COLUMNS = (exp.DataType.Type.VARCHAR, exp.DataType.Type.CHAR)


def _sized(column: exp.ColumnDef) -> int | None:
    """n for a VARCHAR(n), CHAR(n), VARBINARY(n) or BINARY(n) column; None for any other (VARCHAR(MAX) too)."""
    kind = column.args.get("kind")
    if not (isinstance(kind, exp.DataType) and kind.this in _SIZED_COLUMNS and kind.expressions):
        return None
    size = kind.expressions[0].this
    return int(size.name) if isinstance(size, exp.Literal) and size.is_int else None


def _table_columns(tree: exp.Expression) -> None:
    """``CREATE TABLE`` as a Fabric Warehouse defines it.

    - ``VARCHAR(n)``, ``CHAR(n)``, ``VARBINARY(n)`` and ``BINARY(n)`` hold at most n bytes (a warehouse's text is
      UTF-8). DuckDB ignores the length, so a longer value was kept whole; a CHECK now stops it with T-SQL's
      "String or binary data would be truncated", on INSERT and UPDATE. Trailing blanks past the length pass, as
      in T-SQL (which drops them; locally they're kept). DuckDB can't add a column with a CHECK, so ``ALTER TABLE
      ... ADD`` of a sized column is refused by name.
    - ``IDENTITY`` is refused by name: a warehouse takes only ``BIGINT IDENTITY`` with no seed or increment, and
      the local engine doesn't number rows that way yet.
    - ``##name`` is refused anywhere, since a warehouse has no global temporary tables (sqlglot read it as an
      ordinary table), and ``WITH (DISTRIBUTION = ...)``,
      which a warehouse takes only on a #temp table, is dropped there (it changes how the table is stored, not
      what it holds)."""
    for ident in tree.find_all(exp.Identifier):
        if ident.args.get("global_"):  # sqlglot reads ##g as g: it made and read an ordinary table
            raise ValueError(f"This T-SQL can't be run on the local engine: global temporary tables (##{ident.name}) "
                             "aren't supported in a Fabric Warehouse either. Use a #temp table.")
    if isinstance(tree, exp.Alter) and (tree.args.get("kind") or "").upper() == "TABLE":
        for column in tree.args.get("actions") or []:
            if isinstance(column, exp.ColumnDef):
                tsql_precision.refuse_added(column)  # WR-800
            if isinstance(column, exp.ColumnDef) and _sized(column) is not None:
                raise ValueError(_NOT_YET + f"ALTER TABLE ... ADD of a column with a length ({column.name}) isn't "
                                 "mapped yet: the local engine can't hold an added column to its length. Declare "
                                 "the column in CREATE TABLE, or run it in a Fabric Warehouse.")
        return
    if not (isinstance(tree, exp.Create) and (tree.args.get("kind") or "").upper() == "TABLE"):
        return
    name = tree.this.this if isinstance(tree.this, exp.Schema) else tree.this
    temporary = isinstance(name, exp.Table) and name.name.startswith("#")
    props = tree.args.get("properties")
    if isinstance(props, exp.Properties):
        for prop in list(props.expressions):
            if isinstance(prop, exp.Property) and prop.name.upper() == "DISTRIBUTION":
                if not temporary:
                    raise ValueError("This T-SQL can't be run on the local engine: WITH (DISTRIBUTION = ...) is only "
                                     "for #temp tables in a Fabric Warehouse. Remove it, or make the table a #temp table.")
                prop.pop()
    if not isinstance(tree.this, exp.Schema):
        return
    for column in tree.this.expressions:
        if not isinstance(column, exp.ColumnDef):
            continue
        constraints = column.args.get("constraints") or []
        identity = [c for c in constraints if isinstance(c.args.get("kind"), (exp.AutoIncrementColumnConstraint,
                                                                              exp.GeneratedAsIdentityColumnConstraint))]
        if identity:
            raise ValueError(_NOT_YET + f"IDENTITY isn't mapped yet (column {column.name}). A Fabric Warehouse takes "
                             "only BIGINT IDENTITY, with no seed or increment; until the local engine numbers rows "
                             "that way, give the column its values in the INSERT.")
        tsql_precision.add_check(column)  # WR-800: datetime2(n) and time(n) keep n digits of a second
        size = _sized(column)
        if size is None:
            continue
        kind = column.args["kind"]
        table = f"{name.db}.{name.name}" if isinstance(name, exp.Table) and name.db else \
            (name.name if isinstance(name, exp.Table) else "")
        value: exp.Expr = exp.column(column.name, quoted=column.this.quoted)
        if kind.this in _TEXT_COLUMNS:  # trailing blanks past the length are dropped, not an error, in T-SQL
            value = _rtrim(value)
        too_long = exp.GT(this=exp.func(_SIZED_COLUMNS[kind.this], value), expression=exp.Literal.number(size))
        message = exp.Literal.string(f"String or binary data would be truncated in table '{table}', column "
                                     f"'{column.name}'.")
        # A CHAR(n) column's check ends in 'char' IS NOT NULL (true, as the plain check's TRUE), so the engine can
        # tell it from a VARCHAR(n) one and read it padded to n (WR-723).
        passed: exp.Expr = exp.Not(this=exp.Is(this=exp.Literal.string("char"), expression=exp.Null())) \
            if kind.this == exp.DataType.Type.CHAR else exp.true()
        check = exp.Case(ifs=[exp.If(this=too_long, true=exp.func("ERROR", message))], default=passed)
        column.append("constraints", exp.ColumnConstraint(kind=exp.CheckColumnConstraint(this=check)))
        if kind.this in (exp.DataType.Type.VARBINARY, exp.DataType.Type.BINARY):
            kind.set("expressions", [])  # DuckDB's BLOB takes no length: VARBINARY(4) stopped CREATE TABLE


_SIZED_TEXT = re.compile(r"(?:VAR)?CHAR\(\d+\)")
_ROUNDED_TIMES = re.compile(r"(DATETIME2|TIME)\([1245]\)")


def _schema(columns: dict[str, dict[str, dict[str, str]]]) -> Any:
    from sqlglot.schema import MappingSchema
    clean: dict[str, dict[str, dict[str, object]]] = {}
    for schema, tables in columns.items():
        for table, cols in tables.items():
            kept: dict[str, object] = {}
            for col, kind in cols.items():
                # WR-800: the n is tsql_precision's; typed as DuckDB holds it. Before the build, which can't read
                # DATETIME2(n) in DuckDB's dialect.
                if _ROUNDED_TIMES.fullmatch(kind):
                    kept[col] = exp.DataType.build("TIME" if kind.startswith("TIME(") else "TIMESTAMP")
                    continue
                try:
                    built = exp.DataType.build(kind, dialect="duckdb")
                except SqlglotError:
                    continue  # a nested type sqlglot can't read; that column stays untyped
                # WR-717: sqlglot's DuckDB reading drops VARCHAR(n)'s length; T-SQL's keeps it
                kept[col] = exp.DataType.build(kind, dialect="tsql") if _SIZED_TEXT.fullmatch(kind) else built
            if kept:  # sqlglot refuses every statement when a table of the schema has no columns
                clean.setdefault(schema, {})[table] = kept
    return MappingSchema(cast(dict[str, object], clean), dialect="duckdb", normalize=True)


def _types(tree: exp.Expression, schema: Any) -> list[str]:
    """``_typed`` for a query, and for an UPDATE's SET values and an UPDATE's or DELETE's FROM and WHERE: sqlglot
    types no column of an UPDATE or a DELETE, so ``SET v = v + 'x'`` added text as numbers (a DuckDB binder error)
    and a WHERE compared text with its trailing spaces. They are typed as a SELECT that lends them its scope."""
    lent = _change_as_select(tree)
    if lent is None:
        return _typed(tree, schema)
    proxy, give_back = lent
    try:
        return _typed(proxy, schema)
    finally:
        give_back()


def _change_as_select(tree: exp.Expression) -> tuple[exp.Select, Callable[[], None]] | None:
    """A SELECT of an UPDATE's SET values and WHERE (or a DELETE's WHERE), FROM its tables: the nodes themselves,
    lent, so what ``_typed`` rewrites in them is rewritten in the statement, and a function that gives them back."""
    if isinstance(tree, exp.Update):
        sets = list(tree.expressions)
        if not sets or not all(isinstance(e, exp.EQ) for e in sets):
            return None
        source = tree.args.get("from_")
    elif isinstance(tree, exp.Delete):
        sets, source = [], None
        if tree.args.get("using") not in (None, False) or tree.args.get("tables") and len(tree.args["tables"]) > 1:
            return None
    else:
        return None
    where = tree.args.get("where")
    if not sets and where is None:
        return None
    target = tree.this
    if not isinstance(target, exp.Table):
        return None
    values = [e.expression for e in sets] + ([where.this] if where is not None else [])
    proxy = exp.Select(expressions=values)
    if source is None:
        proxy.set("from_", exp.From(this=target.copy()))
    else:
        proxy.set("from_", source)
        named = {t.alias_or_name.lower() for t in source.find_all(exp.Table)}
        if target.alias_or_name.lower() not in named:  # UPDATE dbo.t SET ... FROM dbo.s: t is read too
            proxy.set("joins", [exp.Join(this=target.copy())])

    def give_back() -> None:
        lent = list(proxy.expressions)
        for eq, value in zip(sets, lent, strict=False):
            eq.set("expression", value)
        if where is not None:
            where.set("this", lent[-1])
        if source is not None:
            tree.set("from_", proxy.args.get("from_"))

    return proxy, give_back


def _typed(tree: exp.Expression, schema: Any) -> list[str]:
    """Make integer division and averages, ``+`` on text, and casts to integers behave as in T-SQL. The types come from
    a qualified copy of the tree (qualifying renames output columns, so the copy isn't run)."""
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify

    kinds = (exp.Div, exp.Avg, exp.Add, exp.Sub, exp.Mul, exp.Cast, exp.TryCast, exp.DateAdd, exp.TimestampTrunc,
             exp.Extract, exp.Pow,
             exp.Ceil, exp.Floor, exp.Degrees, exp.Radians,
             tsql_format.TsqlFormat, exp.Concat, exp.ConcatWs, exp.Mod, exp.Round, exp.Coalesce, exp.WithinGroup,
             exp.Case, exp.If, exp.TsOrDsToDate, exp.TimeStrToTime, exp.Min, exp.Max, exp.Sum, exp.Lag, exp.Lead,
             exp.GroupConcat, *_ARGUMENT_KINDS, *_WHOLE_ARGUMENTS, exp.Sign, exp.Exp)
    here = _typed_calls(_in_order(tree, kinds))
    compared = _in_order(tree, _COMPARISONS)
    sized_ints = _sized_ints(tree)
    grouped = any(True for _ in tree.find_all(exp.Group, exp.Distinct, exp.SetOperation, *_COLLATED))
    if not here and not compared and not grouped and not sized_ints:
        return []
    sized = [n for n in here if isinstance(n, (exp.Cast, exp.TryCast))]
    typed = tree.copy()
    try:
        typed = qualify(typed, schema=schema, dialect="duckdb", db="dbo", expand_stars=False,
                        validate_qualify_columns=False, quote_identifiers=False, identify=False)
    except (SqlglotError, AssertionError):  # sqlglot asserts an ORDER BY 1 names an alias, not a *
        pass  # unknown tables: literals still get their types
    try:
        typed = annotate_types(typed, schema=schema, dialect="duckdb")
    except SqlglotError:
        for cast_node in sized:
            if not _binary_cast(cast_node, None):
                _sized_text(cast_node, None)
        return [("Couldn't tell the column types, so divisions, averages, casts to integers, text comparisons and "
                "floats joined into text are done as DuckDB does them (T-SQL divides and averages integers as "
                "integers, cuts a decimal cast to an integer toward zero, ignores trailing spaces when it compares "
                "text, and writes a float in CONCAT with at most 6 significant digits).")]
    collated = _in_order(tree, _COLLATED)
    # WR-804: the comparisons' padding is written last, so a LIKE's copies of its value copy it with + on text
    # already joined (DuckDB has no + for text)
    compared_types = _in_order(typed, _COMPARISONS)
    trimmed = _trimmed_groups(tree, typed)  # WR-803: before the padding, which reads the comparisons as written
    set_plan = _trimmed_set_plan(tree, typed)  # WR-1112: rewritten last, after _set_operation_types
    trimmed |= {id(info) for _, info, _ in set_plan}
    notes = _grouped_text(typed, tree, schema, trimmed)
    typed_ints = _sized_ints(typed)
    if len(typed_ints) == len(sized_ints):
        # Before the rest: each keeps its node in the tree, so a rewrite around it that copies it copies this too.
        for node, info in reversed(list(zip(sized_ints, typed_ints, strict=True))):
            if isinstance(node, exp.Neg):
                _negated(node, _int_kind(info.this))
            elif isinstance(node, exp.Sum):
                _sum_keeps_type(node, info)
            elif isinstance(node, exp.Count):
                _count_is_an_int(node)
    # A copy _collated makes of a value isn't in ``here``, so the passes below (+ on text becoming ||, say) miss
    # it: it is made again from the rewritten value once they have run.
    later: list[Callable[[], None]] = []
    notes += _collated(collated, _in_order(typed, _COLLATED), later)
    there = _typed_calls(_in_order(typed, kinds))
    if len(there) != len(here):
        for cast_node in sized:
            if not _binary_cast(cast_node, None):
                _sized_text(cast_node, None)
        for again in later:
            again()
        _trim_set_operations(set_plan)  # its own typed nodes, not ``there``
        return notes + [("Couldn't match the query's columns to their types, so divisions, averages, casts to "
                "integers and floats joined into text are done as DuckDB does them (T-SQL divides and averages "
                "integers as integers, cuts a decimal cast to an integer toward zero, and writes a float in CONCAT "
                "with at most 6 significant digits).")]
    pairs = list(zip(here, there, strict=True))
    for node, info in pairs:
        if isinstance(node, _ARGUMENT_KINDS):
            _argument_types(node, info)
    done: set[int] = set()
    for node, info in pairs:  # WR-715: before the decimal arithmetic around a SIGN reads its type
        if isinstance(node, exp.Sign) and (sign := _sign_type(info)) is not None:
            info.type = sign
    for node, info in reversed(pairs):  # WR-275, inner first, before a rewrite around a value copies it
        if _text_or_number_date(node, info):
            done.add(id(node))
    for node, info in reversed(pairs):  # WR-1039: a number's cut to an integer, before arithmetic around it copies it
        if isinstance(node, (exp.Cast, exp.TryCast)) and id(node) not in done:
            _cut_decimal(node, info)
    _finite_floats([(node, info) for node, info in pairs if id(node) not in done])
    # One pass, inner before outer, so a rewrite that copies its operands copies them after their own rewrites: decimal
    # arithmetic used to go first, and copied a ROUND, a % or a CAST to INT inside it before its check or cut was
    # written (Fuzz round 8).
    for node, info in reversed(pairs):
        if id(node) in done:
            continue
        if isinstance(node, tuple(_DECIMAL_OPS)) and (sides := _decimal_operands(info)) is not None:
            if _decimal_math(node, *sides) and _FLOAT_NOTE not in notes:
                notes.append(_FLOAT_NOTE)
            continue
        if isinstance(node, exp.Avg) and (number := _tsql_number(info.this)) is not None and number[2]:
            # T-SQL's AVG of decimal(p, s) is decimal(38, max(s, 6)); DuckDB's is a double.
            _decimal_average(node, number[1])  # WR-1330: exactly, not as DuckDB's double
            continue
        if isinstance(node, exp.Sum) and (number := _tsql_number(info.this)) is not None and number[2] \
                and number[0] > _SUM_ROOM:
            _decimal_sum(node, number[1])
            continue
        _whole_arguments(node, info)
        _no_bit_arithmetic(node, info)
        if isinstance(node, _INT_OPS):
            _int_operands(node, info)
        if isinstance(node, (exp.TsOrDsToDate, exp.TimeStrToTime)):
            pass  # WR-275: read by _text_or_number_date already
        elif isinstance(node, exp.Sub | exp.Mul):
            pass  # numbers, as DuckDB does them; only decimals need T-SQL's precision and scale
        elif isinstance(node, exp.WithinGroup):
            ordered = info.expression.expressions if isinstance(info.expression, exp.Order) else []
            if ordered:
                node.meta[_ORDER_TYPE] = ordered[0].this.type  # for _percentiles
        elif isinstance(node, exp.Div):
            a, b = info.this.type, info.expression.type
            if _integer_division(node, info):
                pass
            elif _is(a, _NUMBERS) and _is(b, _NUMBERS):
                _by_zero(node, "/")  # a float, or a number with one: an error too, not inf or NULL
            elif _unknown(a) or _unknown(b):
                notes.append(f"Couldn't tell the types in {node.sql(dialect='tsql')}: it divides as DuckDB does, "
                             "and T-SQL divides two integers as integers.")
        elif isinstance(node, (exp.Min, exp.Max, exp.Sum)):
            _aggregate_operand(node, info)
        elif isinstance(node, (exp.Lag, exp.Lead)):
            _lag_types(node, info)  # WR-281: an integer value's default and the offset
            _default_takes_value_type(node, info)  # WR-717: a sized text value's default
        elif isinstance(node, exp.GroupConcat):
            _string_agg_text(node, info)
        elif isinstance(node, exp.Avg):
            _aggregate_operand(node, info)
            if _is(info.this.type, _INTEGERS):
                # AVG(x) OVER (...) is a Window around the AVG: the whole window is what gets cut. avg-transact-sql:
                # of a tinyint, smallint or int it is an int, of a bigint a bigint (it can't pass either)
                whole = node.parent if isinstance(node.parent, exp.Window) and node.parent.this is node else node
                kept = "INT" if _is(_int_kind(info.this), _SUMMED_AS_INT) else "BIGINT"
                whole.replace(exp.Cast(this=exp.Trunc(this=whole.copy()), to=exp.DataType.build(kept)))
        elif isinstance(node, exp.Mod):
            if _written_float(node.this) or _written_float(node.expression):
                # WR-748: language-elements/modulo-transact-sql takes integers, money and numeric only
                raise ValueError(_NOT_YET + _MODULO_FLOAT)
            _float_columns_stop(node, info)
            if _numeric(info.this) and _numeric(info.expression):
                _by_zero(node, "%")
        elif isinstance(node, exp.Round):
            _round_keeps_type(node, info)
            _whole_result(node, info, info.this.type)
        elif isinstance(node, exp.Coalesce):
            if node.args.get("is_null"):
                _isnull_first_type(node, info)
            else:
                _values_by_precedence(_branch_values(node), _branch_values(info))
        elif isinstance(node, exp.Case | exp.If):
            if not isinstance(node.parent, exp.Case):  # a CASE's WHEN ... THEN is an If too
                _values_by_precedence(_branch_values(node), _branch_values(info))
        elif isinstance(node, exp.Sign):
            _sign_keeps_type(node, info)
        elif isinstance(node, exp.Pow):
            notes += _power(node, info.this.type)
            _whole_result(node, info, exp.DataType.build("BIGINT") if _is(info.this.type, {exp.DataType.Type.BIGINT})
                          else exp.DataType.build("INT"))
        elif isinstance(node, (exp.Ceil, exp.Floor, exp.Degrees, exp.Radians)):
            notes += _same_type(node, info.this.type)
            _whole_result(node, info, info.this.type)
        elif isinstance(node, tsql_format.TsqlFormat):
            tsql_format.rewrite(node, info.this.type)
        elif isinstance(node, (exp.Concat, exp.ConcatWs)):
            notes += _floats_joined(node, info)
        elif isinstance(node, (exp.DateAdd, exp.TimestampTrunc, exp.Extract)):
            key = "expression" if isinstance(node, exp.Extract) else "this"
            value = node.args.get(key)
            if _is(info.args[key].type if info.args.get(key) is not None else None, _TEXT) \
                    and isinstance(value, exp.Expression) and not (isinstance(value, exp.Literal) and value.is_string):
                # WR-270: T-SQL reads a text column as a datetime here (data-type-conversion-database-engine);
                # DuckDB had no overload for text, so even a NULL one stopped with a binder error. Skipped when
                # WR-275's _text_or_number_date has already read it the way T-SQL reads date text.
                if not (isinstance(value, exp.Cast) and value.to.is_type(exp.DataType.Type.TIMESTAMP)):
                    node.set(key, exp.cast(value, "TIMESTAMP"))
            elif isinstance(node, exp.TimestampTrunc):
                _datetrunc_of(node, info.this.type)
            elif not isinstance(node, exp.Extract) and _is(info.this.type, {exp.DataType.Type.DATE}):
                _stays_a_date(node)
                _date_add_in_range(node, "date")
            elif isinstance(node, exp.DateAdd) and _is(info.this.type, {exp.DataType.Type.TIMESTAMP,
                                                                         exp.DataType.Type.DATETIME2}):
                _date_add_in_range(node, "datetime2")
        elif isinstance(node, exp.DateFromParts):
            _date_from_parts(node)
        elif isinstance(node, exp.Add):
            # WR-1163: through brackets, so ('5' + LEFT(a, 1)) + 1 sees the text the inner + was typed as
            a, b = info.this.unnest().type, info.expression.unnest().type
            if _texty(info.this) and (_texty(info.expression) or _null(info.expression)) or _null(info.this) \
                    and _texty(info.expression):
                # string-concatenation-transact-sql: with CONCAT_NULL_YIELDS_NULL ON, a warehouse's setting, text +
                # NULL is NULL, of the text's type; DuckDB has no + for text and NULL (WR-276).
                for side in ("this", "expression"):
                    if _null(node.args[side]):
                        node.set(side, exp.cast(exp.null(), "VARCHAR"))
                node.replace(exp.DPipe(this=node.this, expression=node.expression, safe=False))
                if not _is(info.type, _TEXT):  # WR-1163: so a + around it joins text too ('[' + LEFT(a, 1) + ']')
                    info.type = exp.DataType.build("VARCHAR")
            elif _is(a, _TEXT) and _is(b, _NUMBERS):
                # A number outranks text in T-SQL: '1' + 1 is 2 (and 'x' + 1 is an error).
                assert b is not None
                _text_as_number(node, "this", b)
                if _unknown(info.type):  # WR-1163: a number for a + around it, as T-SQL gives
                    info.type = b.copy()
            elif _is(b, _TEXT) and _is(a, _NUMBERS):
                assert a is not None
                _text_as_number(node, "expression", a)
                if _unknown(info.type):
                    info.type = a.copy()
            elif (_is(a, _TEXT) or _is(b, _TEXT)) and (_unknown(a) or _unknown(b)):
                notes.append(f"Couldn't tell the types in {node.sql(dialect='tsql')}: T-SQL adds a number to text "
                             "as numbers and joins two strings, and here it is done as DuckDB does it.")
        elif isinstance(node, (exp.Cast, exp.TryCast)) and _binary_cast(node, info.this.type):
            pass  # WR-1111: to or from binary(n) and varbinary(n)
        elif isinstance(node, (exp.Cast, exp.TryCast)):  # the rest are _argument_types' (WR-280)
            to = node.args.get("to")
            if isinstance(to, exp.DataType) and to.this in _INTEGERS - {exp.DataType.Type.BIT} \
                    and _unknown(info.this.type) and not isinstance(node.this, exp.Null) \
                    and not node.meta.get("kf_digits"):  # NULL, and PARSE's checked digits, convert the same
                notes.append(f"Couldn't tell the type in {node.sql(dialect='tsql')}: it converts as DuckDB does, "
                             "and T-SQL cuts a decimal toward zero and refuses text that isn't a whole number.")
            written = None if isinstance(node.this, exp.TimeToStr) else node.meta.get("kf_written")  # not styled
            source = _numeric_style(node, info) or written or info.this.type
            if (unchecked := node.meta.pop("tsql_unchecked_style", None)) is not None:
                notes.append(_unchecked_style(unchecked))
            _empty_text(node, info.this.type)
            _no_exponent_decimal(node, info.this.type)
            _truncated(node, info.this.type)
            _sized_text(node, source)  # a no-op for the integer casts _truncated may replace
            _finite_text(node, info.this.type)
    _set_operation_types(tree, typed)
    for again in later:
        again()
    _trim_set_operations(set_plan)  # last: it moves the sides into a new query
    return _padded(compared, compared_types) + notes


# WR-278: the arguments T-SQL converts to text, to an int or to a float on the way in (functions/<name>-transact-sql;
# data-type-conversion-database-engine), where DuckDB has no overload and stopped with its binder error.
_TEXT_ARGS: dict[type, tuple[str, ...]] = {
    exp.Lower: ("this",), exp.Upper: ("this",), exp.Reverse: ("this",), exp.Trim: ("this", "expression"),
    exp.Replace: ("this", "expression", "replacement"), exp.Left: ("this",), exp.Right: ("this",),
    exp.Substring: ("this",), exp.StrPosition: ("this", "substr"), exp.Repeat: ("this",),
    exp.Stuff: ("this", "expression"), exp.Translate: ("this", "from_", "to"), exp.Unicode: ("this",),
    exp.Ascii: ("this",),
    # WR-280: functions/regexp-like-transact-sql (and -replace, -count, -instr) take char, nchar, varchar or nvarchar,
    # json-value / json-query the JSON text, json-object "a character expression" as a key
    exp.RegexpLike: ("this", "expression"), exp.RegexpReplace: ("this", "expression", "replacement"),
    exp.RegexpCount: ("this", "expression"), exp.RegexpInstr: ("this", "expression"),
    exp.JSONExtract: ("this",), exp.JSONExtractScalar: ("this",), exp.JSONKeyValue: ("this",)}
# WR-280: the same for calls sqlglot keeps by name: which arguments, from 0, are text (isjson-, quotename-, patindex-)
_ANONYMOUS_TEXT = {"ISJSON": (0,), "QUOTENAME": (0,), "PATINDEX": (1,)}
_SPREAD_NAMES = ("VAR", "VARP", "STDEVP")  # functions/var-transact-sql: numbers "except for the bit data type"
_TYPED_CALLS = {*_ANONYMOUS_TEXT, *_SPREAD_NAMES, "DATALENGTH", "BIT_COUNT", "CHOOSE"}  # CHOOSE: _whole_arguments
_INT_ARGS: dict[type, tuple[str, ...]] = {
    exp.Left: ("expression",), exp.Right: ("expression",), exp.Substring: ("start", "length"),
    exp.StrPosition: ("position",), exp.Stuff: ("start", "length"),  # REPLICATE's count is _repeat's
    # WR-280: functions/regexp-instr-transact-sql: start, occurrence, return_option and group are int
    exp.RegexpReplace: ("position", "occurrence"), exp.RegexpCount: ("position",),
    exp.RegexpInstr: ("position", "occurrence", "option", "group")}
_REGEXP_FLAGS: dict[type, str] = {exp.RegexpLike: "flag", exp.RegexpReplace: "modifiers",
                                  exp.RegexpCount: "parameters", exp.RegexpInstr: "parameters"}
_GIVES_TEXT = (exp.Lower, exp.Upper, exp.Reverse, exp.Trim, exp.Replace, exp.Left, exp.Right, exp.Substring,
               exp.Stuff, exp.Translate, exp.RegexpReplace)
_FLOAT_ARGS = (exp.Abs, exp.Ceil, exp.Floor, exp.Sign, exp.Round)  # text converts to a float
_NUMBER_ONLY = (exp.Abs, exp.Ceil, exp.Floor, exp.Sign, exp.Round, exp.Sqrt, exp.Exp, exp.Ln, exp.Log, exp.Atan2,
                exp.Pow, exp.Sin, exp.Cos, exp.Tan, exp.Cot, exp.Acos, exp.Asin, exp.Atan, exp.Degrees, exp.Radians,
                exp.Sum, exp.Avg, exp.Stddev)
_AGGREGATES = (exp.Sum, exp.Avg, exp.Stddev)
_ARGUMENT_KINDS = tuple(dict.fromkeys([*_TEXT_ARGS, *_INT_ARGS, *_NUMBER_ONLY, exp.ConcatWs, exp.Anonymous]))
_TSQL_NAMES: dict[type, str] = {exp.StrPosition: "CHARINDEX", exp.Repeat: "REPLICATE", exp.Ceil: "CEILING", exp.Ln: "LOG",
               exp.Atan2: "ATN2", exp.Pow: "POWER", exp.Stddev: "STDEV", exp.RegexpLike: "REGEXP_LIKE",
               exp.RegexpReplace: "REGEXP_REPLACE", exp.RegexpCount: "REGEXP_COUNT", exp.RegexpInstr: "REGEXP_INSTR",
               exp.JSONExtract: "JSON_QUERY", exp.JSONExtractScalar: "JSON_VALUE", exp.JSONKeyValue: "JSON_OBJECT"}
_DATES_AND_TIMES = {exp.DataType.Type.DATE, *exp.DataType.TEMPORAL_TYPES}
_AS_TEXT_SAME = (_INTEGERS - {exp.DataType.Type.BIT, exp.DataType.Type.BOOLEAN}) | {exp.DataType.Type.DECIMAL, exp.DataType.Type.DATE}


def _typed_calls(nodes: list[exp.Expression]) -> list[exp.Expression]:
    """``nodes`` without the calls kept by name that ``_argument_types`` doesn't read, so NEWID() alone isn't typed."""
    return [n for n in nodes if not isinstance(n, exp.Anonymous) or n.name.upper() in _TYPED_CALLS]


def _tsql_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return node.name.upper()
    if isinstance(node, exp.Trim):
        return {"LEADING": "LTRIM", "TRAILING": "RTRIM"}.get(str(node.args.get("position") or "").upper(), "TRIM")
    return _TSQL_NAMES.get(type(node), type(node).__name__.upper())


def _argument_types(node: exp.Expression, info: exp.Expression) -> None:
    """A number where T-SQL takes text is written as T-SQL writes it (``LOWER(1)`` is '1'); text where it takes an int
    or a float is converted, so 'a' stops with T-SQL's conversion error; and a date or time where it takes a number,
    which T-SQL refuses too, is refused by name."""
    name = _tsql_name(node)
    if isinstance(node, _GIVES_TEXT) and not _is(info.type, _TEXT):
        info.type = exp.DataType.build("VARCHAR")  # so LEFT(123, 2) + '|' joins text, as T-SQL's LEFT gives text
    if isinstance(node, exp.ConcatWs):  # CONCAT_WS writes each value as text; a float and a bit are _floats_joined's
        for arg, typed in zip(list(node.expressions), info.expressions, strict=True):
            if _is(typed.type, _AS_TEXT_SAME) and not _written_decimal(arg):
                arg.replace(exp.Cast(this=arg.copy(), to=exp.DataType.build("VARCHAR")))
        return
    if isinstance(node, exp.Anonymous):
        _named_call(node, info, name)
        return
    for key in _TEXT_ARGS.get(type(node), ()):
        value, kind = node.args.get(key), info.args[key].type if info.args.get(key) is not None else None
        if isinstance(value, exp.Expression):
            node.set(key, _as_text(value, kind, name))
    for key in _INT_ARGS.get(type(node), ()):
        value, kind = node.args.get(key), info.args[key].type if info.args.get(key) is not None else None
        if isinstance(value, exp.Expression) and _is(kind, _TEXT):  # '' is 0 and '2.5' T-SQL's error, as _int_of has it
            node.set(key, _int_of(value) if isinstance(value, exp.Literal) else _once([value], _int_of))
        elif _is(kind, _DATES_AND_TIMES):
            assert kind is not None
            raise ValueError(_NOT_YET + f"{name} takes a whole number there, and this is a {kind.sql('tsql').lower()} "
                             "(T-SQL stops on it too, with \"Operand type clash\"). Nothing ran.")
    flags = _REGEXP_FLAGS.get(type(node))
    if flags and info.args.get(flags) is not None and not isinstance(node.args.get(flags), exp.Null):
        kind = info.args[flags].type
        if not (_is(kind, _TEXT) or _unknown(kind)):
            raise ValueError(_NOT_YET + f"{name}'s flags are text, such as 'i' or 'ms' (functions/regexp-like-"
                             "transact-sql), and these aren't. Nothing ran. Write the flags as text.")
    if isinstance(node, _NUMBER_ONLY):
        for key in ("this", "expression"):
            value, kind = node.args.get(key), info.args[key].type if info.args.get(key) is not None else None
            if not isinstance(value, exp.Expression) or not isinstance(info.args.get(key), exp.Expression):
                continue
            if isinstance(node, _AGGREGATES):
                _aggregated(name, kind)
            elif _is(kind, _DATES_AND_TIMES):
                assert kind is not None
                raise ValueError(_NOT_YET + f"{name} takes a number, and this is a {kind.sql('tsql').lower()} (T-SQL "
                                 "stops on it too, with \"Operand type clash\"). Nothing ran.")
            if _is(kind, _TEXT) and isinstance(node, _FLOAT_ARGS) and key == "this":
                node.set(key, exp.Cast(this=value, to=exp.DataType.build("DOUBLE")))
            elif isinstance(node, exp.Abs) and (wider := _abs_takes(kind)) is not None:
                node.set(key, exp.Cast(this=value, to=exp.DataType.build(wider)))


def _abs_takes(kind: exp.DataType | None) -> str | None:
    """WR-747: ABS of a tinyint or smallint is an int, and of a bit a float (functions/abs-transact-sql), so
    ABS(CAST(-32768 AS smallint)) is 32768. DuckDB kept the smallint and overflowed, and took no boolean."""
    if _is(kind, _TINY | {exp.DataType.Type.SMALLINT}):
        return "INT"
    return "DOUBLE" if _is(kind, _BITS) else None


def _as_text(value: exp.Expression, kind: exp.DataType | None, name: str) -> exp.Expr:
    """``value`` as T-SQL writes it as text where ``name`` takes text: a number or a date in its own form, a float
    with at most 6 significant digits, a bit as 1 or 0; text, NULL, JSON and an unknown type as they are."""
    if isinstance(value, exp.Null) or _is(kind, _TEXT | {exp.DataType.Type.JSON}) or _unknown(kind):
        return value
    if _is(kind, _AS_TEXT_SAME) or _written_decimal(value):  # 1.50 is a decimal: '1.50'
        return exp.Cast(this=value, to=exp.DataType.build("VARCHAR"))
    if _is(kind, _FLOATS):
        return _float_text(value)
    if _is(kind, _BITS):
        return _bit_text(value)
    assert kind is not None
    raise ValueError(_NOT_YET + f"{name} takes text, and T-SQL writes a {kind.sql('tsql').lower()} as text in "
                     "a form the local engine doesn't copy here. Nothing ran. CONVERT the value to VARCHAR "
                     "first, such as CONVERT(VARCHAR(30), x, 126).")


def _aggregated(name: str, kind: exp.DataType | None) -> None:
    """SUM, AVG, STDEV, VAR, VARP and STDEVP take "the exact numeric or approximate numeric data type category, except
    for the bit data type" (functions/sum-transact-sql, var-transact-sql): text or a date is refused by name, and a
    bit is T-SQL's error 8117. SUM and AVG are left to WR-281's _aggregate_operand, which gives the same answers."""
    if name in ("SUM", "AVG"):
        return
    if _is(kind, _DATES_AND_TIMES):
        assert kind is not None
        raise ValueError(_NOT_YET + f"{name} takes a number, and this is a {kind.sql('tsql').lower()} (T-SQL stops "
                         "on it too, with \"Operand type clash\"). Nothing ran.")
    if _is(kind, _BITS):  # T-SQL's own error 8117, as WR-281 gives it for MIN, MAX, SUM and AVG
        raise ValueError(f"Operand data type bit is invalid for {name.lower()} operator.")
    if _is(kind, _TEXT):
        raise ValueError(_NOT_YET + f"{name} takes numbers, and this is text (T-SQL stops on it too: \"Operand "
                         f"data type varchar is invalid for {name.lower()} operator.\"). Nothing ran. CAST the "
                         "value to a number type.")


# WR-280: DATALENGTH of a number or date is its type's size (data-types/int-bigint-smallint-and-tinyint-transact-sql,
# float-and-real-transact-sql, decimal-and-numeric-transact-sql, bit-transact-sql, date-transact-sql)
_SIZES = {exp.DataType.Type.TINYINT: 1, exp.DataType.Type.UTINYINT: 1, exp.DataType.Type.SMALLINT: 2,
          exp.DataType.Type.INT: 4, exp.DataType.Type.BIGINT: 8, exp.DataType.Type.FLOAT: 4,
          exp.DataType.Type.DOUBLE: 8, exp.DataType.Type.BIT: 1, exp.DataType.Type.BOOLEAN: 1,
          exp.DataType.Type.DATE: 3}
_INT_RANGE = range(-2 ** 31, 2 ** 31)


def _named_call(node: exp.Anonymous, info: exp.Expression, name: str) -> None:
    """``_argument_types`` for ISJSON, QUOTENAME, PATINDEX, DATALENGTH, BIT_COUNT, VAR, VARP and STDEVP."""
    args, typed = list(node.expressions), list(info.expressions)
    if len(args) != len(typed) or not args:
        return
    if name == "QUOTENAME":
        info.type = exp.DataType.build("VARCHAR")  # nvarchar(258), so QUOTENAME(x) + '|' joins text
    texts = _ANONYMOUS_TEXT.get(name, ())
    if texts:
        node.set("expressions", [_as_text(a, t.type, name) if at in texts else a
                                 for at, (a, t) in enumerate(zip(args, typed, strict=True))])
    if name in _SPREAD_NAMES:
        _aggregated(name, typed[0].type)
    elif name == "BIT_COUNT":
        kind = typed[0].type
        if not (_unknown(kind) or _is(kind, (_INTEGERS - _BITS) | {exp.DataType.Type.VARBINARY, exp.DataType.Type.BINARY,
                                                                     exp.DataType.Type.BLOB})):
            assert kind is not None
            raise ValueError(_NOT_YET + "BIT_COUNT takes an integer or binary value (functions/bit-count-transact-sql: "
                             f"tinyint, smallint, int, bigint, binary or varbinary), and this is a "
                             f"{kind.sql('tsql').lower()}. Nothing ran. CAST the value to an integer type.")
    elif name == "DATALENGTH" and len(args) == 1 and tsql_binary.is_binary(typed[0].type):
        # WR-1111: a binary value's bytes, as cut to its binary(n) or varbinary(n); an int, as T-SQL gives it
        node.replace(exp.Cast(this=exp.Anonymous(this="OCTET_LENGTH", expressions=[args[0]]),  # args[0] itself: its cast
                             to=exp.DataType.build("INT")))  # is rewritten after this
    elif name == "DATALENGTH" and len(args) == 1:
        size = _datalength_of(args[0], typed[0].type)
        if size is not None:
            value = args[0]
            node.replace(exp.Literal.number(size) if isinstance(value.unnest(), (exp.Literal, exp.Neg)) else exp.Case(
                ifs=[exp.If(this=exp.Is(this=value, expression=exp.Null()), true=exp.cast(exp.Null(), "INT"))],
                default=exp.Literal.number(size)))


def _datalength_of(value: exp.Expression, kind: exp.DataType | None) -> int | None:
    """The bytes T-SQL keeps for a value that isn't text, or None for text, an unknown type and a literal other than
    a whole number in int's range (``1.5`` is a decimal(2,1), which _datalength refuses). A decimal's size comes from
    a column's precision; a type the local engine doesn't keep as T-SQL does is refused by name."""
    if _is(kind, _TEXT) or _unknown(kind) or isinstance(value, exp.Null):
        return None
    assert kind is not None
    written = value.to if isinstance(value, (exp.Cast, exp.TryCast)) else None
    numbers = [n for n in value.walk() if isinstance(n, exp.Literal) and not n.is_string] if written is None else []
    if any(not n.is_int or n.to_py() not in _INT_RANGE for n in numbers):  # 3000000000 is a decimal in T-SQL
        return None if isinstance(value.unnest(), (exp.Literal, exp.Neg)) else _refuse_size(kind)
    plain = isinstance(value, (exp.Column, exp.Cast, exp.TryCast)) or isinstance(value.unnest(), (exp.Literal, exp.Neg))
    if kind.this == exp.DataType.Type.DECIMAL and kind.expressions and (
            isinstance(value, exp.Column) or written is not None and written.is_type(exp.DataType.Type.DECIMAL)
            and written.expressions):  # a column's precision, or one written in the CAST
        digits = kind.expressions[0].this.to_py()
        return 5 if digits <= 9 else 9 if digits <= 19 else 13 if digits <= 28 else 17
    if kind.this in _SIZES and (plain or kind.this in (exp.DataType.Type.INT, exp.DataType.Type.BIGINT,
                                                       exp.DataType.Type.DOUBLE, exp.DataType.Type.DATE)):
        return _SIZES[kind.this]
    return _refuse_size(kind)


def _refuse_size(kind: exp.DataType) -> int:
    raise ValueError(_NOT_YET + f"DATALENGTH of this {kind.sql('tsql').lower()} isn't worked out here, because its size "
                     "depends on the T-SQL type, which the local engine doesn't keep for it. Nothing ran. DATALENGTH "
                     "of a column of a number type, or of a CAST to int, bigint, smallint, float or date, runs.")


def _branch_values(node: exp.Expression) -> list[exp.Expression]:
    """The values a CASE, IIF or COALESCE can give, in order."""
    if isinstance(node, exp.Case):
        values = [i.args["true"] for i in node.args.get("ifs") or []]
        return values + ([node.args["default"]] if node.args.get("default") is not None else [])
    if isinstance(node, exp.If):
        return [node.args["true"]] + ([node.args["false"]] if node.args.get("false") is not None else [])
    return [node.this, *node.expressions]


_WIDER_INTS = (exp.DataType.Type.BIGINT, exp.DataType.Type.INT, exp.DataType.Type.SMALLINT, exp.DataType.Type.TINYINT,
               exp.DataType.Type.UTINYINT)
_TIMES = {exp.DataType.Type.DATE, exp.DataType.Type.DATETIME2, exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIME}


def _precedence_target(kinds: list[exp.DataType | None]) -> exp.DataType | None:
    """The type T-SQL converts text to when it meets values of ``kinds`` in a CASE, IIF, COALESCE or set operation
    (data-types/data-type-precedence-transact-sql: "the data type with the lower precedence is first converted to
    the data type with the higher precedence", and text ranks below every number, bit and date): the widest
    integer, bit, or a date or time type that all the other values share. None when no text meets one of those, or
    a type can't be told; decimals and floats are left as DuckDB converts them."""
    if any(k is None or k.this == exp.DataType.Type.UNKNOWN for k in kinds):
        return None
    known = [k for k in kinds if k is not None and k.this != exp.DataType.Type.NULL]
    others = [k for k in known if not _is(k, _TEXT)]
    if not others or len(others) == len(known):
        return None
    if all(_is(k, _INTEGERS | _BITS) for k in others):
        ints = [k for k in others if not _is(k, _BITS)]
        if not ints:
            return exp.DataType.build("BOOLEAN")
        return min(ints, key=lambda k: _WIDER_INTS.index(k.this) if k.this in _WIDER_INTS else 0).copy()
    if all(_is(k, _TIMES) and k.this == others[0].this for k in others):
        return others[0].copy()
    return None


def _text_converted(value: exp.Expression, to: exp.DataType) -> None:
    """``value`` (text, in the tree) converted to ``to`` as T-SQL converts it: text for an integer has to be a
    whole number ('2.5' is an error, where DuckDB rounded it to 3, and '' is 0)."""
    cast = exp.Cast(this=exp.Null(), to=to.copy())
    value.replace(cast)
    cast.set("this", value)
    if to.this in _INTEGERS - _BITS:
        _whole_text(cast, to)


def _values_by_precedence(values: list[exp.Expression], typed: list[exp.Expression]) -> None:
    """A CASE's, IIF's or COALESCE's text values converted to the type that ranks highest among its values
    (expressions/case-transact-sql: "Returns the highest precedence type from the set of types in
    result_expressions"; COALESCE and IIF the same). DuckDB rounded '2.5' to 3, and stopped on a text column."""
    if len(values) != len(typed):
        return
    kinds = [exp.DataType.build("NULL") if isinstance(t, exp.Null) else t.type for t in typed]
    to = _precedence_target(kinds)
    if to is None:
        return
    for value, kind in zip(values, kinds, strict=True):
        if _is(kind, _TEXT):
            _text_converted(value, to)


def _set_leaves(query: exp.Expr) -> list[exp.Select] | None:
    if isinstance(query, exp.Subquery):
        return _set_leaves(query.this)
    if isinstance(query, exp.SetOperation):
        left, right = _set_leaves(query.left), _set_leaves(query.right)
        return None if left is None or right is None else left + right
    return [query] if isinstance(query, exp.Select) else None


def _set_operation_types(tree: exp.Expression, typed: exp.Expression) -> None:
    """A UNION's, INTERSECT's or EXCEPT's text column converted to the type that ranks highest among its
    columns (queries/set-operators-union-transact-sql: "When data types differ, the resulting data type is
    determined based on the rules for data type precedence"): ``SELECT 1 UNION SELECT '2'`` is an int column, so
    ' 1' and 1 are one row and '2.5' is an error. DuckDB made such a column text."""
    here, there = _in_order(tree, (exp.SetOperation,)), _in_order(typed, (exp.SetOperation,))
    if len(here) != len(there):
        return
    for node, info in zip(here, there, strict=True):
        if isinstance(node.parent, exp.SetOperation) or isinstance(node.parent, exp.Subquery) and isinstance(
                node.parent.parent, exp.SetOperation):
            continue  # an inner one: the outermost set operation types all of its columns
        leaves, typed_leaves = _set_leaves(node), _set_leaves(info)
        if not leaves or not typed_leaves or len(leaves) != len(typed_leaves):
            continue
        widths = {len(leaf.expressions) for leaf in leaves + typed_leaves}
        if len(widths) != 1 or any(p.is_star for leaf in leaves for p in leaf.expressions):
            continue
        for i in range(widths.pop()):
            kinds = [leaf.expressions[i].type for leaf in typed_leaves]
            to = _precedence_target(kinds)
            if to is None:
                continue
            for n, (leaf, kind) in enumerate(zip(leaves, kinds, strict=True)):
                if not _is(kind, _TEXT):
                    continue
                projection = leaf.expressions[i]
                if isinstance(projection, exp.Alias):
                    _text_converted(projection.this, to)
                elif isinstance(projection, exp.Column):
                    named = projection.replace(exp.alias_(projection.copy(), projection.name))
                    _text_converted(named.this, to)
                elif n:  # only the first SELECT names the columns
                    _text_converted(projection, to)
                else:  # an unnamed first column: converted, under the name DuckDB gave it as written
                    named = projection.replace(exp.alias_(projection.copy(), duckdb_sql(projection), quoted=True))
                    _text_converted(named.this, to)


_BY_ZERO = "Divide by zero error encountered."


def _by_zero(node: exp.Expression, op: str) -> None:
    """``a / b`` or ``a % b`` stops with T-SQL's error when ``b`` is 0, for integers and floats too (WR-211);
    DuckDB gives NULL, or infinity for a float. ``//`` divides integers as integers. A divisor written as a
    number other than 0 can't be 0, and is left as it is."""
    value = _number(node.expression)
    if value is not None and value != 0:
        if op == "//":
            node.replace(exp.IntDiv(this=node.this, expression=node.expression))
        return
    # NULL / 0 is NULL in T-SQL: the error is only for a value divided by zero.
    _fill_in(node, f"CASE WHEN (__b) = 0 AND (__a) IS NOT NULL THEN error('{_BY_ZERO}') ELSE (__a) {op} (__b) END")


def _integer_division(node: exp.Expression, info: exp.Expression) -> bool:
    """WR-1035: ``a / b`` of two integers divided as integers, cut toward zero, as T-SQL divides them, and whether it
    was. A side written as text ('2') meets the integer as an integer, since text ranks below every number
    (data-types/data-type-precedence-transact-sql): ``7 / '2'`` is 3, where DuckDB gave 3.5, and ``7 / '2.5'`` is
    T-SQL's conversion error. The pass it's in goes inner before outer, so the decimal arithmetic around it copies it
    once it's written (``w * (7 / 2)`` of a decimal(28,10) multiplied by 3.5 when decimals went first)."""
    a, b = info.this.type, info.expression.type
    for side, other in (("this", b), ("expression", a)):
        written = info.args[side]
        if _is(other, _INTEGERS - _BITS) and isinstance(written, exp.Literal) and written.is_string:
            assert other is not None
            _text_converted(node.args[side], other)
            written.type = other.copy()
            a, b = info.this.type, info.expression.type
    if not (_is(a, _INTEGERS) and _is(b, _INTEGERS)):
        return False
    _by_zero(node, "//")
    assert a is not None and b is not None
    wider = [k for k in (a, b) if k.this in _INT_RANK]
    if wider:  # an integer for the rewrite around it, as T-SQL gives (WR-711)
        info.type = max(wider, key=lambda k: _INT_RANK.index(k.this)).copy()
    return True


_FLOAT_OPS = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Pow, exp.Exp, exp.Sum)
_FLOAT_TYPES = {exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT}
_INVALID_FLOAT = "An invalid floating point operation occurred."


def _float_result(node: exp.Expression, info: exp.Expression) -> bool:
    """Whether ``node`` is float arithmetic, POWER, EXP or SUM whose result is a float in T-SQL. POWER of an integer
    or decimal keeps its argument's type, a windowed SUM is left as it is, and an operand of % is left to %'s own
    refusal of floats (WR-748)."""
    up = info.parent
    while isinstance(up, exp.Paren):
        up = up.parent
    def floaty(typed: exp.Expression) -> bool:
        return _is(typed.type, _FLOAT_TYPES) and _tsql_number(typed) is None

    return (isinstance(node, _FLOAT_OPS) and floaty(info)
            and (not isinstance(info, exp.Binary) or floaty(info.this) or floaty(info.expression))
            and not (isinstance(node, exp.Sum) and isinstance(node.parent, exp.Window))
            and not (isinstance(node, exp.Pow) and not _is(info.this.type, _FLOAT_TYPES))
            and not isinstance(up, exp.Mod))


def _finite_floats(pairs: list[tuple[exp.Expression, exp.Expression]]) -> None:
    """WR-1038: a float result past float's range stops, as in T-SQL, which has no infinity or NaN: arithmetic, POWER
    and SUM with error 8115 ("Arithmetic overflow error converting expression to data type float."), and EXP with
    3623. DuckDB gave inf or nan. Only the outermost of a chain of float arithmetic is checked, since inf and nan
    carry through the rest; the value is read once, from a one-element list, and the node stays in the tree for the
    rewrites after this one (a zero divisor's error, say)."""
    floats = [(node, info) for node, info in pairs if _float_result(node, info)]
    inner = {id(info) for _, info in floats}
    for node, info in floats:
        up = info.parent
        while isinstance(up, exp.Paren):
            up = up.parent
        if id(up) in inner and not isinstance(node, exp.Exp):
            continue
        kind = "real" if _is(info.type, {exp.DataType.Type.FLOAT}) else "float"
        message = _INVALID_FLOAT if isinstance(node, exp.Exp) else _OVERFLOW.format(kind=kind)
        _finite(node, exp.func("ERROR", exp.Literal.string(message)))


def _finite(node: exp.Expression, otherwise: exp.Expr) -> None:
    """``node`` (a float) as it is, or ``otherwise`` when it is infinite or NaN. ``node`` is read once, from a
    one-element list, and stays in the tree."""
    v = exp.to_identifier("kf_float")
    bad = exp.or_(exp.func("ISINF", v.copy()), exp.func("ISNAN", v.copy()))
    # ERROR() and NULL take the value's type, so a value that is a decimal after all stays one (Fuzz round 8)
    check = exp.Case(ifs=[exp.If(this=bad, true=otherwise)], default=v.copy())
    bound = exp.Bracket(this=exp.func("LIST_TRANSFORM", exp.Array(expressions=[]), exp.Lambda(this=check,
                                                                                               expressions=[v])),
                        expressions=[exp.Literal.number(1)], offset=1)
    listed = bound.find(exp.Array)  # exp.func copies its arguments, so the list is found in the result
    assert listed is not None
    node.replace(bound)
    listed.append("expressions", node)


def _finite_text(node: exp.Expression, source: exp.DataType | None) -> None:
    """WR-1038: text to FLOAT or REAL that names infinity or NaN ('inf', 'NaN'), or overflows ('1e400'), isn't a
    float in T-SQL, which has neither: CAST and CONVERT stop with error 8114, and TRY_CAST and TRY_CONVERT give
    NULL. DuckDB gave inf or nan."""
    to = node.args.get("to")
    if not isinstance(to, exp.DataType) or to.this not in _FLOAT_TYPES or not _is(source, _TEXT):
        return
    if isinstance(node.this, exp.Literal) and node.this.is_string and re.fullmatch(
            r" *[+-]?[0-9]{0,30}(?:\.[0-9]*)? *", node.this.name):
        return  # plain text, which can't be past float's range or name infinity or NaN
    name = "real" if to.this == exp.DataType.Type.FLOAT else "float"
    _finite(node, exp.Null() if isinstance(node, exp.TryCast) else exp.func(
        "ERROR", exp.Literal.string(f"Error converting data type varchar to {name}.")))


_OVERFLOW = "Arithmetic overflow error converting expression to data type {kind}."
_TSQL_INT_NAMES = {exp.DataType.Type.UTINYINT: "tinyint", exp.DataType.Type.TINYINT: "tinyint",
                   exp.DataType.Type.SMALLINT: "smallint", exp.DataType.Type.INT: "int", exp.DataType.Type.BIGINT: "bigint"}


_SUMMED_AS_INT = {exp.DataType.Type.UTINYINT, exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT,
                  exp.DataType.Type.INT}


_INT_RANK = [exp.DataType.Type.UTINYINT, exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT, exp.DataType.Type.INT,
             exp.DataType.Type.BIGINT]


def _int_kind(typed: exp.Expression) -> exp.DataType | None:
    """``typed``'s type, where an integer divided by (or modulo) an integer has the wider one's type, as in T-SQL;
    sqlglot types ``i / 2`` of an int as a BIGINT or a float."""
    while isinstance(typed, exp.Paren):
        typed = typed.this
    if isinstance(typed, (exp.Div, exp.Mod)):
        a, b = _int_kind(typed.this), _int_kind(typed.expression)
        if a is not None and b is not None and a.this in _INT_RANK and b.this in _INT_RANK:
            return max(a, b, key=lambda k: _INT_RANK.index(k.this))
    return typed.type


def _sized_ints(tree: exp.Expression) -> list[exp.Expression]:
    """The SUMs, COUNTs and negations whose integer result keeps its size in T-SQL (WR-247), outside ORDER BY (qualifying
    turns ``ORDER BY SUM(v)`` into the select's alias, and the order is the same either way) and PIVOT (whose
    aggregate DuckDB takes only as a plain call)."""
    return [n for n in _in_order(tree, (exp.Sum, exp.Neg, exp.Count))
            if not (isinstance(n, exp.Neg) and isinstance(n.this.unnest(), exp.Literal))  # -5 and -(5) can't overflow
            and not (isinstance(n, exp.Count) and n.args.get("big_int"))  # COUNT_BIG is a bigint, as DuckDB's is
            and not any(isinstance(up, (exp.Order, exp.Pivot)) for up in _ancestors(n))]


def _sum_keeps_type(node: exp.Sum, info: exp.Expression) -> None:
    """WR-247: ``SUM`` of an int, smallint or tinyint is an int in T-SQL, and of a bigint a bigint, so a total past
    it stops with error 8115; DuckDB's total is a HUGEINT, which gave 4294967294 where a warehouse stops."""
    kind = _int_kind(info.this)
    if not _is(kind, _SUMMED_AS_INT | {exp.DataType.Type.BIGINT}):
        return
    assert kind is not None
    to, name = ("BIGINT", "bigint") if kind.this == exp.DataType.Type.BIGINT else ("INT", "int")
    whole = node.parent if isinstance(node.parent, exp.Window) and node.parent.this is node else node
    _checked(whole, f"CASE WHEN kf_value IS NOT NULL AND TRY_CAST(kf_value AS {to}) IS NULL "
                    f"THEN CAST(error('{_OVERFLOW.format(kind=name)}') AS {to}) ELSE CAST(kf_value AS {to}) END")


def _count_is_an_int(node: exp.Count) -> None:
    """aggregate-functions/count-transact-sql: "COUNT always returns an int data type value" (COUNT_BIG a bigint),
    so a count past an int stops with error 8115; DuckDB's COUNT is a BIGINT, read back as int64."""
    whole = node.parent if isinstance(node.parent, exp.Window) and node.parent.this is node else node
    _checked(whole, f"CASE WHEN TRY_CAST(kf_value AS INT) IS NULL THEN CAST(error('{_OVERFLOW.format(kind='int')}') "
                    "AS INT) ELSE CAST(kf_value AS INT) END")


def _checked(node: exp.Expression, case: str) -> None:
    """``node`` replaced by the DuckDB SQL ``case`` on its value, ``kf_value``, which is worked out once, as
    LIST_TRANSFORM([node], kf_value -> case)[1]. The node itself stays in the tree, so later rewrites still find it."""
    v = exp.to_identifier("kf_value")
    bound = exp.func("LIST_TRANSFORM", exp.Array(expressions=[exp.column("kf_holder")]),
                     exp.Lambda(this=sqlglot.parse_one(case, read="duckdb"), expressions=[v]))
    at = exp.Bracket(this=bound, expressions=[exp.Literal.number(1)], offset=1)  # DuckDB lists count from 1
    if isinstance(node.parent, exp.Select) and node.arg_key == "expressions":
        # an unnamed column keeps the name T-SQL gives it (COUNT(*)), not the SQL written for it here
        node.replace(exp.alias_(at, node.sql(dialect="tsql"), quoted=True, copy=False))
    else:
        node.replace(at)
    next(c for c in at.find_all(exp.Column) if c.name == "kf_holder").replace(node)


_NEGATED_IN = {exp.DataType.Type.SMALLINT: ("SMALLINT", "INT", "smallint"), exp.DataType.Type.INT: ("INT", "BIGINT", "int"),
               exp.DataType.Type.BIGINT: ("BIGINT", "HUGEINT", "bigint")}
_TINY = {exp.DataType.Type.UTINYINT, exp.DataType.Type.TINYINT}


def _texty(typed: exp.Expression) -> bool:
    """WR-804: ``typed`` is text in T-SQL, where sqlglot leaves it untyped: a + of text (sqlglot types + as a
    number), and a COALESCE, ISNULL or CASE whose values are all text or NULL."""
    while isinstance(typed, exp.Paren):
        typed = typed.this
    if _is(typed.type, _TEXT):
        return True
    if not _unknown(typed.type):
        return False
    if isinstance(typed, exp.Add):
        sides = [typed.this, typed.expression]
    elif isinstance(typed, exp.Coalesce):
        sides = [typed.this, *typed.expressions]
    elif isinstance(typed, exp.Case):
        sides = [i.args["true"] for i in typed.args.get("ifs") or []] + \
            ([typed.args["default"]] if typed.args.get("default") is not None else [])
    else:
        return False
    values = [v for v in sides if not _null(v)]
    return bool(values) and all(_texty(v) for v in values)


def _len_is_an_int(value: exp.Expression) -> bool:
    """LEN of ``value`` is an int: functions/len-transact-sql gives bigint only for varchar(max) and nvarchar(max).
    sqlglot reads LEN(x) as LENGTH(CAST(x AS TEXT)), so the type is read under that cast. A value written as
    CAST(x AS VARCHAR(MAX)), or typed as text of no stated length, stays a bigint."""
    while isinstance(value, exp.Paren):
        value = value.this
    if isinstance(value, exp.Cast) and _is_max_text(value.to):
        value = value.this
        while isinstance(value, exp.Paren):
            value = value.this
        if isinstance(value, exp.Cast):
            return not _is_max_text(value.to)
    if isinstance(value, exp.Literal):
        return True
    kind = value.type
    return kind is None or _unknown(kind) or not _is_max_text(kind)


def _is_max_text(kind: exp.DataType | None) -> bool:
    return kind is not None and _is(kind, _TEXT) and (not kind.expressions or any(
        isinstance(e, exp.DataTypeParam) and e.name.upper() == "MAX" for e in kind.expressions))


def _null(typed: exp.Expression) -> bool:
    """``typed`` is NULL as written, maybe in brackets."""
    while isinstance(typed, exp.Paren):
        typed = typed.this
    return isinstance(typed, exp.Null)


_INT_OPS = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod)


def _tsql_int(typed: exp.Expression) -> Any:
    """The T-SQL integer type of ``typed``, a DataType.Type (UTINYINT for tinyint; sqlglot's Type is a variable,
    which mypy doesn't take as a type), or None when it isn't an integer: an operator on
    two integers has the wider one's type (data-types/data-type-precedence-transact-sql), and ``-`` of a tinyint is a
    smallint (language-elements/unary-operators-negative)."""
    while isinstance(typed, exp.Paren):
        typed = typed.this
    if isinstance(typed, exp.Neg):
        inner = _tsql_int(typed.this)
        return exp.DataType.Type.SMALLINT if inner in _TINY else inner
    if isinstance(typed, _INT_OPS):
        a, b = _tsql_int(typed.this), _tsql_int(typed.expression)
        return None if a is None or b is None else max(a, b, key=_INT_RANK.index)
    # WR-802: sqlglot types these as DuckDB computes them (LENGTH is a BIGINT, and a CASE takes a branch's widened
    # type), where T-SQL's LEN is an int and a CASE, COALESCE or NULLIF has its values' type
    if isinstance(typed, exp.Length) and _len_is_an_int(typed.this):
        return exp.DataType.Type.INT
    if isinstance(typed, exp.Nullif):
        return _tsql_int(typed.this)
    if isinstance(typed, (exp.Case, exp.If, exp.Coalesce)):
        if isinstance(typed, exp.Coalesce):
            values = [typed.this, *typed.expressions]
        elif isinstance(typed, exp.If):
            values = [typed.args["true"], typed.args.get("false")]
        else:
            values = [i.args["true"] for i in typed.args.get("ifs") or []] + [typed.args.get("default")]
        kinds = [_tsql_int(v) for v in values if v is not None and not _null(v)]
        if kinds and all(k is not None for k in kinds):
            return max(kinds, key=_INT_RANK.index)
        return None
    kind = _int_kind(typed)
    if kind is None or kind.this not in _INT_RANK:
        return None
    return exp.DataType.Type.UTINYINT if kind.this in _TINY else kind.this


def _int_operands(node: exp.Expression, info: exp.Expression) -> None:
    """WR-276: ``+ - * / %`` of two integers of different sizes converts the smaller one to the larger one's type
    first (data-types/data-type-precedence-transact-sql: "the data type with the lower precedence is first converted
    to the data type with the higher precedence"), so ``si + 1`` of a smallint 32767 is the int 32768. DuckDB kept
    the literal at the column's size and overflowed a SMALLINT. Two of the same type keep it, as in T-SQL, and
    overflow with error 8115 in that type's name (tsql_errors)."""
    a, b = _tsql_int(info.this), _tsql_int(info.expression)
    if a is None or b is None:
        return
    to = max(a, b, key=_INT_RANK.index)
    for side, kind in (("this", a), ("expression", b)):
        held = _int_kind(info.args[side])
        # the smaller side converts up; a side DuckDB holds wider than T-SQL's type (WR-802: LEN, a CASE) comes back
        # to it, so the sum overflows where T-SQL's does
        if kind != to or held is not None and held.this in _INT_RANK and held.this != to and \
                _INT_RANK.index(held.this) > _INT_RANK.index(to):
            node.set(side, exp.Cast(this=node.args[side], to=exp.DataType.build(to)))


def _negated(node: exp.Neg, kind: exp.DataType | None) -> None:
    """WR-247: ``-x`` of an int's (or a bigint's) smallest value is error 8115 in T-SQL. DuckDB says "Overflow in
    negation of numeric value!", without the type, and DuckDB 2.0 works ``-(-2147483647 - 1)`` out as a BIGINT,
    2147483648. So it is negated a size wider and checked on the way back."""
    if kind is not None and kind.this in _TINY:  # WR-276: -tinyint is a smallint, which -255 always fits
        node.set("this", exp.Cast(this=node.this, to=exp.DataType.build("SMALLINT")))
        return
    if kind is None or kind.this not in _NEGATED_IN:
        return
    to, wider, name = _NEGATED_IN[kind.this]
    node.set("this", exp.Cast(this=node.this, to=exp.DataType.build(wider)))
    _checked(node, f"CASE WHEN kf_value IS NOT NULL AND TRY_CAST(kf_value AS {to}) IS NULL "
                   f"THEN CAST(error('{_OVERFLOW.format(kind=name)}') AS {to}) ELSE CAST(kf_value AS {to}) END")


_MODULO_FLOAT = ("% takes integers and decimals, and one side here is a float (T-SQL stops on it too). Nothing ran. "
                 "CAST the float to a DECIMAL first.")
_ARITHMETIC_PARTS = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Neg, exp.Paren)


def _float_columns_stop(node: exp.Mod, info: exp.Expression) -> None:
    """WR-748: a column in ``%`` (alone or in + - * /, where a float makes the whole a float) stops when the table
    gives it a float. A column whose type is known and isn't a float is left alone. sqlglot types a decimal in a
    VALUES list as a float too, so for a float or an unknown type the check is DuckDB's own type of the column as the
    query runs, which tells them apart; only the column is read again, never a whole expression. ``info`` is ``node``
    with sqlglot's types, so its columns come in the same order."""
    message = exp.Literal.string(_NOT_YET + _MODULO_FLOAT)
    for side, typed in ((node.this, info.this), (node.expression, info.expression)):
        columns, seen = _arithmetic_columns(side), _arithmetic_columns(typed)
        kinds = [c.type for c in seen] if len(seen) == len(columns) else [None] * len(columns)  # unsure: check all
        for column, kind in zip(columns, kinds, strict=True):
            if not (_unknown(kind) or _is(kind, _FLOATS)):
                continue
            is_float = exp.In(this=exp.func("TYPEOF", column.copy()),
                              expressions=[exp.Literal.string("DOUBLE"), exp.Literal.string("FLOAT")])
            column.replace(exp.Case(ifs=[exp.If(this=is_float, true=exp.Anonymous(this="error", expressions=[message]))],
                                    default=column.copy()))


def _arithmetic_columns(value: exp.Expression) -> list[exp.Column]:
    """The columns ``value`` is made of through + - * / and brackets only."""
    if isinstance(value, exp.Column):
        return [value]
    if isinstance(value, _ARITHMETIC_PARTS):
        return [c for part in (value.this, value.args.get("expression")) if isinstance(part, exp.Expression)
                for c in _arithmetic_columns(part)]
    return []


def _written_float(node: exp.Expression) -> bool:
    """WR-748: a float as the query writes it: ``2e0``, or a CAST or CONVERT to FLOAT or REAL. sqlglot types a decimal
    such as ``5.5 + 1`` as a float too, so its types can't tell."""
    while isinstance(node, (exp.Paren, exp.Neg)):
        node = node.this
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):  # a float makes the whole a float
        return _written_float(node.this) or _written_float(node.expression)
    if isinstance(node, exp.Literal) and node.is_number:
        return "e" in node.name.lower()
    kind = tsql_types.written_type(node)
    return kind is not None and kind.this in _FLOATS


_CHANGE_TOP = re.compile(r"\b(?P<verb>DELETE|UPDATE|INSERT)\s+TOP\s*\(", re.IGNORECASE)
_TOP_VERBS = {"DELETE": "deletes", "UPDATE": "changes", "INSERT": "inserts"}


def _top_refusal(verb: str) -> str:
    return (_NOT_YET + f"{verb} TOP (n) isn't mapped, because it {_TOP_VERBS[verb]} any n rows, which the local "
            "engine can't choose as a warehouse would. Nothing ran. Name the rows you mean"
            + (", with INSERT ... SELECT TOP (n) ... ORDER BY ..." if verb == "INSERT" else
               " with a WHERE, such as WHERE id IN (SELECT TOP (n) id FROM ... ORDER BY ...)") + ".")


def _top_in_a_change(tree: exp.Expression) -> None:
    """WR-748: ``DELETE TOP (n)`` deletes any n rows in T-SQL (statements/delete-transact-sql). sqlglot reads the TOP
    as a table named TOP, and DuckDB stopped with a syntax error; it is refused by name. A table named [TOP] isn't.
    The forms sqlglot can't read at all (UPDATE TOP, DELETE TOP (n) PERCENT) are named in ``_unreadable``."""
    if isinstance(tree, exp.Delete) and any(isinstance(t, exp.Table) and t.name.upper() == "TOP"
                                            and not t.this.args.get("quoted")
                                            for t in tree.args.get("tables") or []):
        raise ValueError(_top_refusal("DELETE"))


def _round_keeps_type(node: exp.Round, info: exp.Expression) -> None:
    """``ROUND`` keeps its value's type in T-SQL (WR-211): ``ROUND(1234.567, -2)`` is 1200.000, and a result
    that no longer fits the type is an error (``ROUND(999.5, 0)``, a decimal(4,1), would be 1000.0). DuckDB
    gives a decimal of another scale, or a BIGINT for an integer. A float stays as DuckDB rounds it."""
    kind = info.this.type
    number = _tsql_number(info.this)
    _round_length(node, info, number is not None and number[2])
    if number is not None and number[2]:
        precision, scale = number[0], number[1]
        to, name = f"DECIMAL({precision}, {scale})", "numeric"
        # Rounded at full width: DuckDB rounds a narrow decimal past its digits to 0 (748.58 at -3).
        node.set("this", exp.Cast(this=node.this, to=exp.DataType.build(f"DECIMAL(38, {scale})")))
    elif _is(kind, set(_TSQL_INT_NAMES)) and not _written_decimal(node.this):
        assert kind is not None
        to, name = ("UTINYINT" if kind.this == exp.DataType.Type.TINYINT else kind.this.value), _TSQL_INT_NAMES[kind.this]
        # Rounded in a wider type: DuckDB's ROUND on an integer wraps past its type (ROUND(2147483647, -1)).
        node.set("this", exp.Cast(this=node.this, to=exp.DataType.build("HUGEINT")))
    else:
        return
    message = _OVERFLOW.format(kind=name)
    if not _small(node.this.this):
        # WR-1331: a nested value is rounded once, not three times a level (ROUND over a CASE, or a ROUND in a ROUND)
        _checked(node, f"CASE WHEN kf_value IS NOT NULL AND TRY_CAST(kf_value AS {to}) IS NULL "
                       f"THEN CAST(error('{message}') AS {to}) ELSE CAST(kf_value AS {to}) END")
        return
    _fill_in_one(node, f"CASE WHEN (__x) IS NOT NULL AND TRY_CAST((__x) AS {to}) IS NULL "
                       f"THEN CAST(error('{message}') AS {to}) ELSE CAST((__x) AS {to}) END")


_ROUND_LENGTH = ("This T-SQL can't be run on the local engine: ROUND of a decimal needs its length written in the query, such as ROUND(x, 2), "
                 "because the local engine can't round a decimal to a length read from a column, a subquery or a function such as RAND. Nothing ran. "
                 "Write the length as a number, or use a CASE with one ROUND for each length.")
# What makes an argument change from row to row: a column, a subquery, a window or an aggregate, or a function
# that gives a new value each call. Anything else (CHAR(44), 1 + 0, ', ' + '') is worked out before the query runs.
_PER_ROW = (exp.Column, exp.Query, exp.Subquery, exp.Window, exp.AggFunc, exp.Rand, exp.CurrentTimestamp,
            exp.CurrentDate, exp.CurrentTime, exp.Uuid)


def _per_row(arg: exp.Expression) -> bool:
    # WR-278: a lambda's parameter, such as kf_value in an overflow check's rewrite, is no column
    bound = {p.name for lam in arg.find_all(exp.Lambda) for p in lam.expressions}
    return any(isinstance(n, _PER_ROW) and not (isinstance(n, exp.Column) and not n.table and n.name in bound)
               or isinstance(n, exp.Anonymous) and n.name.upper() in ("NEWID", "RANDOM") for n in arg.walk())


def _round_length(node: exp.Round, info: exp.Expression, decimal: bool) -> None:
    """WR-270: ROUND's length is an int in T-SQL (functions/round-transact-sql: "length ... must be an expression
    of type tinyint, smallint, or int"), and a bigint converts to one; DuckDB had no ROUND for a BIGINT length, so
    ROUND(x, CAST(NULL AS BIGINT)) was a binder error, where T-SQL gives NULL. DuckDB rounds a decimal only to a
    length it knows before it runs, so any other length of a decimal is refused by name, not left to its
    "not implemented" error."""
    length = node.args.get("decimals")
    if length is None:
        return
    if decimal and _per_row(length):
        raise ValueError(_ROUND_LENGTH)
    if decimal and any(True for _ in length.find_all(exp.Lambda)):  # WR-278: an overflow check, worked out as it runs
        raise ValueError(_NOT_YET + "ROUND of a decimal needs a length the local engine can work out before the query "
                         "runs, and a length such as -ABS(1) is checked for overflow as the query runs here. Nothing "
                         "ran. Write the length as a number, such as ROUND(x, -1).")
    if isinstance(length, exp.Null) or isinstance(length, exp.Cast) and isinstance(length.this, exp.Null):
        # A NULL length gives NULL; DuckDB 2.0 refuses a NULL length for a decimal. CASE WHEN FALSE THEN x END is
        # NULL of x's type, so the result keeps its type.
        node.set("this", exp.Case(ifs=[exp.If(this=exp.false(), true=node.this)]))
        node.set("decimals", exp.Literal.number(0))
        return
    kind = info.args["decimals"].type if info.args.get("decimals") is not None else None
    if not isinstance(length, exp.Literal) and _is(kind, _INTEGERS - {exp.DataType.Type.INT}):
        node.set("decimals", exp.cast(length, "INT"))


def _fill_in_one(node: exp.Expression, text: str) -> None:
    """``node`` replaced by the DuckDB SQL ``text``, with ``__x`` standing for the node itself (kept, so later
    rewrites still find it)."""
    filled = sqlglot.parse_one(text, read="duckdb")
    holders = [c for c in filled.find_all(exp.Column) if c.name == "__x"]
    node.replace(filled)
    for placeholder in holders:
        placeholder.replace(node.copy())


_CHAIN_ROOM = {False: 8000, True: 4000}  # a varchar holds up to 8000, an nvarchar up to 4000 (data-types/nchar-and-nvarchar)


def _text_chain_size(node: exp.Expression) -> tuple[int, bool, bool] | None:
    """``(length, national, padded)`` of sized text or a text + chain of it, as T-SQL types a concatenation: the
    lengths add up (string-operators-concatenation-transact-sql), an nvarchar side makes it nvarchar, and it's char
    only when every side is. None when a side's length can't be told (MAX, unsized, a number, '')."""
    typed = node.unnest()
    if isinstance(typed, (exp.Add, exp.DPipe)):
        left, right = _text_chain_size(typed.this), _text_chain_size(typed.expression)
        if left is None or right is None:
            return None
        return left[0] + right[0], left[1] or right[1], left[2] and right[2]
    if isinstance(typed, exp.National):
        return (len(typed.name), True, False) if typed.name else None
    if isinstance(typed, exp.Literal):
        return (len(typed.name), False, False) if typed.is_string and typed.name else None
    kind = typed.type
    if not isinstance(kind, exp.DataType) or kind.this not in _SIZED or len(kind.expressions) != 1:
        return None
    size = kind.expressions[0].this
    if not (isinstance(size, exp.Literal) and not size.is_string):
        return None
    national = kind.this in (exp.DataType.Type.NVARCHAR, exp.DataType.Type.NCHAR)
    return int(size.name), national, kind.this in _PADDED


def _text_chain_type(typed: exp.Expression) -> exp.DataType | None:
    """WR-1333: the type T-SQL gives a text + chain, such as varchar(4) for ``varchar(3) + 'x'``, so ISNULL cuts its
    second value to the whole chain's length rather than the first side's. Unsized VARCHAR for a text chain with a
    length that can't be told (T-SQL's is MAX or past what its pages give), so it isn't cut; None for anything that
    isn't a text chain. Every side sized text makes it one even where sqlglot doesn't type it (N'' text)."""
    if not isinstance(typed.unnest(), (exp.Add, exp.DPipe)):
        return None
    found = _text_chain_size(typed)
    if found is None:
        return exp.DataType.build("VARCHAR") if _is(typed.type, _TEXT) else None
    length, national, padded = found
    name = ("NCHAR" if padded else "NVARCHAR") if national else ("CHAR" if padded else "VARCHAR")
    return exp.DataType.build(f"{name}({min(length, _CHAIN_ROOM[national])})")


def _isnull_first_type(node: exp.Coalesce, info: exp.Expression) -> None:
    """``ISNULL(a, b)`` has ``a``'s type in T-SQL, so ``b`` is converted to it: ``ISNULL(CAST(NULL AS
    VARCHAR(2)), 'abcd')`` is 'ab' and ``ISNULL(int_column, 2.7)`` is 2. ``COALESCE`` takes the type that
    ranks highest instead, as DuckDB does (WR-211). An ``a`` whose type can't be told is left as it is."""
    first = node.this
    kind = first.args["to"] if isinstance(first, (exp.Cast, exp.TryCast)) else \
        _text_chain_type(info.this) or info.this.type
    if len(node.expressions) != 1 or not isinstance(kind, exp.DataType) or _unknown(kind):
        return
    if _is(kind, _TEXT) and _unknown(info.type):  # WR-1163: so '[' + ISNULL(RIGHT(a, 1), 'n') joins text
        info.type = kind.copy()
    other, other_type = node.expressions[0], info.expressions[0].type
    if kind.this in _SIZED and kind.expressions:
        _cut_to_text(node, "expressions", other, other_type, kind)
    elif kind.this in _INTEGERS - {exp.DataType.Type.BIT, exp.DataType.Type.BOOLEAN} and not _is(other_type, _INTEGERS):
        cut = exp.Cast(this=other, to=kind.copy())
        node.set("expressions", [cut])
        _truncated(cut, other_type)  # toward zero, as a CAST to an integer; text has to be a whole number
    elif kind.this == exp.DataType.Type.DECIMAL and kind.expressions:
        node.set("expressions", [exp.Cast(this=other, to=kind.copy())])


# WR-714: the arguments T-SQL reads as an int or a bigint (LEFT, RIGHT, REPLICATE and SPACE already cut theirs). A decimal or float there is converted as CAST converts it,
# cut toward zero (functions/cast-and-convert-transact-sql: numeric to int, "Truncate"; float to int, "Truncate"):
# CHOOSE(1.9, 'a', 'b') is 'a' (functions/logical-functions-choose-transact-sql, "implicitly converted to an
# integer") and DATEADD(day, 1.9, d) adds 1 (functions/dateadd-transact-sql, "truncates a specified number value that
# has a decimal fraction"). DuckDB rounded them, gave NULL, or stopped. TOP, NTILE, LAG and LEAD are tsql_windows', and
# a start or length written as a number is _int_literal's.
_WHOLE_ARGUMENTS: dict[type[exp.Expression], tuple[str, ...]] = {
    exp.Substring: ("start", "length"), exp.Stuff: ("start", "length"), exp.StrPosition: ("position",),
    exp.DateAdd: ("expression",), exp.DateFromParts: ("year", "month", "day"), exp.Round: ("decimals",),
}


def _whole_arguments(node: exp.Expression, info: exp.Expression) -> None:
    """An argument T-SQL takes as a whole number (``_WHOLE_ARGUMENTS``, and CHOOSE's index) cut toward zero when it
    is a decimal or a float. A number written in the query is left to ``_int_literal``, which also gives T-SQL's
    overflow error past a bigint."""
    if isinstance(node, exp.Anonymous):
        if node.name.upper() != "CHOOSE" or not node.expressions or not info.expressions:
            return
        places = [(node.expressions[0], info.expressions[0])]
    elif type(node) in _WHOLE_ARGUMENTS:
        places = [(node.args.get(k), info.args.get(k)) for k in _WHOLE_ARGUMENTS[type(node)]]
    else:
        return
    for arg, typed in places:
        if not isinstance(arg, exp.Expression) or not isinstance(typed, exp.Expression):
            continue
        if isinstance(node, (exp.Substring, exp.StrPosition)) and _number(arg) is not None:
            continue
        if _is(typed.type, _NUMBERS - _INTEGERS) or _written_decimal(arg):
            cut = exp.Cast(this=exp.Null(), to=exp.DataType.build("BIGINT"))
            arg.replace(cut)
            cut.set("this", exp.Trunc(this=arg))
            typed.type = exp.DataType.build("BIGINT")


def _sign_keeps_type(node: exp.Sign, info: exp.Expression) -> None:
    """WR-715: ``SIGN`` gives its argument's type in T-SQL (functions/sign-transact-sql: bigint gives bigint, int,
    smallint and tinyint give int, numeric/decimal gives numeric/decimal, other types float), so ``SIGN(2.50) / 2``
    is 0.5 and ``SIGN(CAST(5 AS FLOAT)) / 2`` is 0.5. DuckDB gave a TINYINT for every type, so both divided as
    integers to 0."""
    to = _sign_type(info)
    if to is None:
        return
    cast = exp.Cast(this=exp.Null(), to=to)
    node.replace(cast)
    cast.set("this", node)


def _sign_type(info: exp.Expression) -> exp.DataType | None:
    """The type T-SQL gives ``SIGN`` of ``info``'s argument; None when it can't be told."""
    kind = info.this.type
    number = _tsql_number(info.this)
    if number is not None and number[2]:
        return exp.DataType.build(f"DECIMAL({number[0]}, {number[1]})")
    if kind is None or _unknown(kind) or not _is(kind, _NUMBERS):
        return None
    if _is(kind, {exp.DataType.Type.BIGINT}):
        return exp.DataType.build("BIGINT")
    if _is(kind, _INTEGERS - _BITS):
        return exp.DataType.build("INT")
    return exp.DataType.build("DOUBLE")


def _default_takes_value_type(node: exp.Lag | exp.Lead, info: exp.Expression) -> None:
    """WR-717: ``LAG`` and ``LEAD`` have their value's type in T-SQL (functions/lag-transact-sql, "Return types:
    The data type of the specified scalar_expression"), so a VARCHAR(n) value cuts its default to n characters. An
    integer value's default of a number is WR-281's ``_lag_types``; one of text converts as CAST converts it, so
    '2.5' is T-SQL's error 245."""
    default, typed = node.args.get("default"), info.args.get("default")
    kind = info.this.type
    if default is None or typed is None or kind is None:
        return
    if kind.this in _SIZED and kind.expressions:
        _cut_to_text(node, "default", default, typed.type, kind)
    elif _is(kind, _INTEGERS - _BITS) and _is(typed.type, _TEXT):
        cut = exp.Cast(this=default, to=kind.copy())
        node.set("default", cut)
        _truncated(cut, typed.type)


def _cut_to_text(node: exp.Expression, key: str, other: exp.Expression, other_type: exp.DataType | None,
                 kind: exp.DataType) -> None:
    """``other`` (node's ``key``) converted to the sized text ``kind``, as ISNULL and LAG convert their second
    value: text is cut to the length, and a number too long for it isn't cut ('12' for 12345): it converts as
    CAST(12345 AS VARCHAR(2))."""
    size = kind.expressions[0].this
    if not (isinstance(size, exp.Literal) and not size.is_string):
        return
    if _is(other_type, _NUMBERS):
        sized = exp.Cast(this=other, to=kind.copy())
        node.set(key, [sized] if key == "expressions" else sized)
        _sized_text(sized, other_type)
    else:
        cut = byte_cut(exp.cast(other, "VARCHAR"), int(size.name), kind.this in _PADDED)
        node.set(key, [cut] if key == "expressions" else cut)


# T-SQL converts an integer to a decimal of this precision when it meets one in arithmetic.
_INTEGER_DIGITS = {exp.DataType.Type.TINYINT: 3, exp.DataType.Type.UTINYINT: 3, exp.DataType.Type.SMALLINT: 5,
                   exp.DataType.Type.INT: 10, exp.DataType.Type.BIGINT: 19}
_FLOAT_NOTE = ("A decimal division with RAND or NEWID in it is done in floating point and then given T-SQL's precision "
               "and scale (WR-1330 works out every other decimal division, product, sum and AVG exactly). About the "
               "first 15 significant digits match the warehouse; later digits can differ.")
_DECIMAL_OPS: dict[type[exp.Expression], str] = {exp.Add: "+", exp.Sub: "-", exp.Mul: "*", exp.Div: "/"}
_HUGEINT_ROOM = 38  # a HUGEINT holds every whole number of up to 38 digits


def _decimal_ps(kind: exp.DataType | None) -> tuple[int, int] | None:
    """A decimal's (precision, scale), or an integer's as T-SQL widens it to a decimal; None for anything else."""
    if kind is None:
        return None
    if kind.this in _INTEGER_DIGITS:
        return _INTEGER_DIGITS[kind.this], 0
    if kind.this != exp.DataType.Type.DECIMAL:
        return None
    params = [int(p.name) for p in kind.expressions if p.name.isdigit()]
    if not params:
        return 18, 3  # DuckDB's DECIMAL with no size
    return params[0], params[1] if len(params) > 1 else 0


def tsql_decimal(op: str, p1: int, s1: int, p2: int, s2: int) -> tuple[int, int]:
    """The precision and scale T-SQL gives ``+``, ``-``, ``*`` or ``/`` of decimal(p1, s1) and decimal(p2, s2),
    with its rules for a result wider than 38 digits (Microsoft Learn, "Precision, scale, and length")."""
    if op in "+-":
        integral = max(p1 - s1, p2 - s2)
        scale = max(s1, s2)
        precision = scale + integral + 1
        if precision > 38:
            precision, scale = 38, max(min(scale, 38 - integral), 0)
        return precision, scale
    if op == "*":
        precision, scale = p1 + p2 + 1, s1 + s2
    else:
        scale = max(6, s1 + p2 + 1)
        precision = p1 - s1 + s2 + scale
    if precision > 38:
        integral = precision - scale
        if integral < 32:
            scale = min(scale, 38 - integral)
        elif scale > 6:
            scale = 6
        precision = 38
    return precision, scale


def _as_typed(value: exp.Expression) -> tuple[int, int, bool] | None:
    """``value``'s number as a function or CASE gives it on: a whole number written in the query meets a decimal as
    decimal(its digits, 0), but ABS(2) or CEILING(2) is an int, decimal(10, 0)."""
    number = _tsql_number(value)
    bare = value
    while isinstance(bare, (exp.Paren, exp.Neg)):
        bare = bare.this
    if number is None or number[2] or not isinstance(bare, exp.Literal):
        return number
    return 10, 0, False


def _tsql_number(node: exp.Expression) -> tuple[int, int, bool] | None:
    """``(precision, scale, is_decimal)`` of a number as T-SQL types it, from the typed copy of the tree; None when
    it isn't a decimal or an integer. sqlglot types ``1.5`` as a float, ``a / b`` of decimals as DuckDB does, and
    ``SUM`` or ``AVG`` of a decimal as its argument, so those are worked out here by T-SQL's rules."""
    if isinstance(node, (exp.Paren, exp.Neg)):
        return _tsql_number(node.this)
    if isinstance(node, exp.Abs):  # WR-1036: ABS gives its argument's type
        return _as_typed(node.this)
    if isinstance(node, exp.Mod):
        # WR-1036: language-elements/modulo-transact-sql gives % the type of its operands; for decimals that is
        # decimal(min(p1 - s1, p2 - s2) + max(s1, s2), max(s1, s2))
        a, b = _tsql_number(node.this), _tsql_number(node.expression)
        if a is not None and b is not None and (a[2] or b[2]):
            scale = max(a[1], b[1])
            return min(min(a[0] - a[1], b[0] - b[1]) + scale, 38), scale, True
    if isinstance(node, exp.Coalesce) and not node.args.get("is_null") or isinstance(node, exp.Case | exp.If):
        # WR-1036: COALESCE, CASE and IIF have the type of highest precedence among their values; decimals and
        # integers meet as decimal(max(s) + max(p - s), max(s))
        numbers = [_tsql_number(v) for v in _branch_values(node)]
        if numbers and all(n is not None for n in numbers) and any(n[2] for n in numbers if n is not None):
            known = [n for n in numbers if n is not None]
            scale = max(n[1] for n in known)
            return min(scale + max(n[0] - n[1] for n in known), 38), scale, True
    if isinstance(node, (exp.Ceil, exp.Floor, exp.Round)) and not node.args.get("decimals" if isinstance(
            node, (exp.Ceil, exp.Floor)) else "truncate"):
        # WR-1039: CEILING, FLOOR and ROUND give their argument's type (functions/ceiling-transact-sql,
        # floor-transact-sql, round-transact-sql); CEILING and FLOOR of a decimal have no places left
        inner = _as_typed(node.this)
        if inner is not None and not isinstance(node, exp.Round):
            return inner[0], 0, inner[2]
        return inner
    if isinstance(node, exp.Literal) and node.is_number:
        text = node.name.lstrip("-+")
        if "e" in text.lower():
            return None  # 2e0 is a float
        if "." not in text:
            # A whole number meets a decimal as decimal(its digits, 0), so 1.0 / 3 is 0.333333; it is an int,
            # or a decimal when it is too big for an int.
            return max(len(text.lstrip("0")), 1), 0, int(text) >= 2 ** 31
        whole, fraction = text.split(".", 1)
        return max(len(whole.lstrip("0")) + len(fraction), 1), len(fraction), True
    op = _DECIMAL_OPS.get(type(node))
    if op is not None:
        a, b = _tsql_number(node.this), _tsql_number(node.expression)
        if a is not None and b is not None and (a[2] or b[2]):
            return (*tsql_decimal(op, a[0], a[1], b[0], b[1]), True)
    if isinstance(node, exp.Window) and isinstance(node.this, (exp.Sum, exp.Avg)):
        return _tsql_number(node.this)
    if isinstance(node, (exp.Sum, exp.Avg)):
        inner = _tsql_number(node.this)
        if inner is not None and inner[2]:
            return 38, inner[1] if isinstance(node, exp.Sum) else max(inner[1], 6), True
    kind = node.type
    ps = _decimal_ps(kind)
    if kind is None or ps is None:
        return None
    return ps[0], ps[1], kind.this == exp.DataType.Type.DECIMAL


def _decimal_operands(info: exp.Expression) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """Both sides' (precision, scale) when ``info`` is decimal arithmetic: a decimal on one side, and a decimal or
    an integer on the other."""
    a, b = _tsql_number(info.this), _tsql_number(info.expression)
    if a is None or b is None or not (a[2] or b[2]):
        return None
    return a[:2], b[:2]


_CUT_NOT_ASCII = ("This T-SQL can't be run on the local engine: cutting text with characters past ASCII to {n} bytes isn't mapped yet. A warehouse's "
                  "varchar(n) and char(n) hold n bytes of UTF-8, and T-SQL's reference doesn't say how a character "
                  "that would be split is cut. The statement stopped at that value. Make the length long enough for "
                  "the text, or cut it with LEFT first.")


_NOT_ASCII = "[^\\x00-\\x7F]"
_SUPPLEMENTARY = "[\\x{10000}-\\x{10FFFF}]"


def byte_cut(text: exp.Expression, n: int, pad: bool) -> exp.Expression:
    """WR-724: ``text`` cut to n bytes, as a warehouse's UTF-8 varchar(n) holds n bytes (data-types/char-and-varchar:
    "n defines the string length in bytes"), and padded with spaces to n bytes when ``pad``. Text that is all ASCII
    is cut by characters, which are bytes there; text past ASCII that doesn't fit stops by name, because how a
    split character is cut isn't documented. Written text is checked here, before anything runs, and cut with
    LEFT alone, which DuckDB folds to a constant where one is needed (STRING_AGG's separator). A written NULL
    stays as it is."""
    if _written_null(text):
        return text.copy()
    if (written := _written_text(text)) is not None:
        if len(written.encode("utf-8")) > n and not written.isascii():
            raise ValueError(_CUT_NOT_ASCII.format(n=n).replace("The statement stopped at that value.", "Nothing ran."))
        cut: exp.Expression = exp.Left(this=text.copy(), expression=exp.Literal.number(n))
        return padded(cut, n) if pad else cut

    def build(t: exp.Expression) -> exp.Expression:
        too_long = exp.and_(exp.GT(this=exp.func("STRLEN", t.copy()), expression=exp.Literal.number(n)),
                            exp.func("REGEXP_MATCHES", t.copy(), exp.Literal.string(_NOT_ASCII)))
        stop = exp.func("ERROR", exp.Literal.string(_CUT_NOT_ASCII.format(n=n)))
        cut: exp.Expression = exp.Case(ifs=[exp.If(this=too_long, true=stop)],
                                       default=exp.func("LEFT", t.copy(), exp.Literal.number(n)))
        return padded(cut, n) if pad else cut
    return _once([text], build)


def _written_text(text: exp.Expr) -> str | None:
    """The string of a text literal, or of a CAST of one to VARCHAR; None for anything else."""
    text = _uncast_text(text)
    return text.name if isinstance(text, exp.Literal) and text.is_string else None


def _written_null(text: exp.Expr) -> bool:
    """Whether ``text`` is NULL written out, or a CAST of it to VARCHAR."""
    return isinstance(_uncast_text(text).unnest(), exp.Null)


def _uncast_text(text: exp.Expr) -> exp.Expr:
    """``text`` without the CASTs to an unsized VARCHAR around it."""
    while isinstance(text, exp.Cast) and not isinstance(text, exp.TryCast) and text.to.this in {
            exp.DataType.Type.VARCHAR, exp.DataType.Type.TEXT} and not text.to.expressions:
        text = text.this
    return text


def padded(text: exp.Expression, n: int) -> exp.Expression:
    """WR-723: ``text`` padded with spaces to n bytes, as a char(n) value is (statements/set-ansi-padding-transact-sql:
    "Pad original value (with trailing blanks for char columns) ... to the length of the column"), after dropping
    trailing spaces past it. NULL stays NULL."""
    if _written_null(text):
        return text.copy()

    def build(t: exp.Expression) -> exp.Expression:
        bare = exp.func("RTRIM", t.copy(), exp.Literal.string(" "))
        spaces = exp.func("REPEAT", exp.Literal.string(" "), exp.func(
            "GREATEST", exp.Sub(this=exp.Literal.number(n), expression=exp.func("STRLEN", bare.copy())),
            exp.Literal.number(0)))
        return exp.DPipe(this=bare, expression=spaces, safe=True)
    return _once([text], build)


def _volatile(node: exp.Expression) -> bool:
    """Whether reading ``node`` twice could give two answers (RAND, NEWID)."""
    return any(isinstance(n, (exp.Rand, exp.Uuid)) or (isinstance(n, exp.Anonymous) and n.name.upper() in
                                                         ("NEWID", "RAND")) for n in node.walk())


def _decimal_math(node: exp.Expression, left: tuple[int, int], right: tuple[int, int]) -> bool:
    """``+``, ``-``, ``*`` or ``/`` with a decimal side given T-SQL's precision and scale and T-SQL's value (WR-206).
    DuckDB widens decimals by its own rules, keeps every digit of scale where T-SQL cuts it, and divides decimals
    as doubles. Whether a value can end up worked out in floating point (the caller notes it)."""
    op = _DECIMAL_OPS[type(node)]
    precision, scale = tsql_decimal(op, *left, *right)
    if op == "/":
        return _division(node, left, right, precision, scale)
    kept = left[1] + right[1] if op == "*" else max(left[1], right[1])
    kind = f"DECIMAL({precision}, {scale})"
    if kept > _HUGEINT_ROOM:
        # The sides' scales add up past 38: DuckDB can't type the product at all (decimal(38,20) * decimal(38,20)),
        # where T-SQL cuts the scale to 6. It is worked out exactly in text (WR-1330).
        _fill_in(node, _exact_as(op, scale, kind))
        return False
    if kept <= scale or _volatile(node):
        if op == "*" and precision > 18:
            # DuckDB multiplies two decimals of up to 18 digits in 18 (WR-247): 4294967296 * 4294967296 overflowed
            node.set("this", exp.Cast(this=node.this, to=exp.DataType.build(f"DECIMAL(38, {left[1]})")))
        _cast_in_place(node, precision, scale)
        return False
    # T-SQL cut the scale to make room for whole digits. DuckDB keeps the scale, so a big value overflows there and
    # not in a warehouse: such a value is worked out in floating point instead, and the rest exactly. The check is
    # in floating point too, a digit short of DuckDB's room, so rounding in it can't let an overflow through.
    size = f"ABS(CAST((__a) AS DOUBLE)) {'*' if op == '*' else '+'} ABS(CAST((__b) AS DOUBLE))"
    text = (f"CASE WHEN {size} < 1e{_HUGEINT_ROOM - 1 - kept} THEN CAST((__a) {op} (__b) AS {kind}) "
            f"ELSE {_exact_as(op, scale, kind)} END")
    _fill_in_once(node, text)  # WR-1330: each side read once, so nested wide arithmetic grows linearly
    return False


def _decimal_average(node: exp.Avg, scale: int) -> None:
    """WR-1330: AVG of a decimal(p, s) as T-SQL gives it, decimal(38, max(s, 6)), worked out exactly: its SUM (exact
    in DuckDB) divided by its COUNT as ``_division`` divides decimals, cut toward zero. DuckDB's AVG is a double, so
    digits past about the 16th were wrong. A windowed AVG divides the SUM and COUNT over the same window."""
    whole = node.parent if isinstance(node.parent, exp.Window) and node.parent.this is node else node
    value = node.this  # x, or DISTINCT x, which SUM and COUNT take as it is
    total: exp.Expr = exp.Sum(this=value.copy())
    count: exp.Expression = exp.Count(this=value.copy())
    if whole is not node:
        total, count = whole.copy(), whole.copy()
        total.set("this", exp.Sum(this=value.copy()))
        count.set("this", exp.Count(this=value.copy()))
    total = _sum_fits(total, scale)
    quotient = exp.Div(this=total, expression=count)
    whole.replace(quotient)
    _division(quotient, (38, scale), (19, 0), 38, max(scale, 6))


# A decimal column of up to 28 digits needs ten billion rows before its SUM passes 38, so only wider ones are checked.
_SUM_ROOM = 28


def _decimal_sum(node: exp.Sum, scale: int) -> None:
    """WR-1330: SUM of a wide decimal(p, s) stops with 8115 when it doesn't fit decimal(38, s), as T-SQL's does, on every
    DuckDB (a windowed SUM too)."""
    whole = node.parent if isinstance(node.parent, exp.Window) and node.parent.this is node else node
    placeholder = exp.column("__kf_sum_here")
    whole.replace(placeholder)
    placeholder.replace(_sum_fits(whole, scale))


def _sum_fits(total: exp.Expr, scale: int) -> exp.Expr:
    """``total``, a decimal SUM, checked: T-SQL sums in decimal(38, s) and stops with 8115 when the SUM doesn't fit.
    DuckDB 2 stops too (in its own words, which tsql_errors turns into 8115); DuckDB 1.x carries the extra digit, so
    the SUM's text is checked. The SUM is read once."""
    sql = (f"LIST_TRANSFORM([__kf_total], kf_sum -> CASE WHEN TRY_CAST(CAST(kf_sum AS VARCHAR) AS DECIMAL(38, {scale})) "
           f"IS NULL AND kf_sum IS NOT NULL THEN ERROR('{_OVERFLOW.format(kind='numeric')}') ELSE kf_sum END)[1]")
    checked = sqlglot.parse_one(sql, read="duckdb")
    next(c for c in checked.find_all(exp.Column) if c.name == "__kf_total").replace(total)
    return checked


def _no_engine_functions(tree: exp.Expression) -> None:
    """WR-1330: a call the query writes itself to one of the local engine's own functions (``__kf_...``, such as
    ``__kf_decimal_exact``) is refused by name: they're there for the translation, not for queries to depend on."""
    for call in tree.find_all(exp.Anonymous):
        if call.name.lower().startswith("__kf_"):
            raise ValueError(_NOT_YET + f"{call.name} is kept for the local engine's own use, so a query can't call "
                             "it. Nothing ran.")


def _exact_as(op: str, scale: int, kind: str) -> str:
    """WR-1330: ``(__a) op (__b)`` worked out exactly (``_exact``) as the decimal ``kind``. A result too wide for it
    stops with T-SQL's error 8115, as a warehouse's does, not DuckDB's conversion error."""
    return (f"LIST_TRANSFORM([{_exact(op, '(__a)', '(__b)', scale)}], kf_exact -> CASE WHEN TRY_CAST(kf_exact AS {kind}) "
            f"IS NULL AND kf_exact IS NOT NULL THEN ERROR('{_OVERFLOW.format(kind='numeric')}') "
            f"ELSE CAST(kf_exact AS {kind}) END)[1]")


def _exact(op: str, a: str, b: str, scale: int) -> str:
    """WR-1330: DuckDB SQL for ``a op b`` of two decimals worked out exactly at ``scale`` places, as text, by the
    function every connection running translated T-SQL has (duckdb_functions): for digits past DuckDB's 38. Each
    side is read once."""
    return f"{DECIMAL_EXACT}('{op}', CAST({a} AS VARCHAR), CAST({b} AS VARCHAR), {scale})"


def _fill_in_once(node: exp.Expression, text: str) -> None:
    """``_fill_in``, with each side that isn't small read once (``_once``): ``text`` may name ``__a`` and ``__b``
    many times without copying a nested rewrite into each place."""
    def build(a: exp.Expression, b: exp.Expression) -> exp.Expression:
        filled = sqlglot.parse_one(text, read="duckdb")
        for placeholder in list(filled.find_all(exp.Column)):
            if placeholder.name in ("__a", "__b"):
                placeholder.replace((a if placeholder.name == "__a" else b).copy())
        assert isinstance(filled, exp.Expression)
        return filled

    if node.find_ancestor(exp.Having):
        # DuckDB's HAVING binder reads the bound struct's fields as columns (column a must appear in the GROUP BY),
        # so there each side is bound by a lambda of its own, one inside the other
        node.replace(_once_each([node.this, node.expression], build))
        return
    node.replace(_once([node.this, node.expression], build))


def _fill_in(node: exp.Expression, text: str) -> None:
    """``node`` (a op b) replaced by the DuckDB SQL ``text``, with ``__a`` and ``__b`` standing for its sides."""
    filled = sqlglot.parse_one(text, read="duckdb")
    for placeholder in list(filled.find_all(exp.Column)):
        if placeholder.name in ("__a", "__b"):
            placeholder.replace((node.this if placeholder.name == "__a" else node.expression).copy())
    node.replace(filled)


def _unscaled(side: str, scale: int) -> str:
    """A decimal's digits as a whole number (2.50 at scale 2 is 250), in HUGEINT: the value at exactly ``scale``
    places, written out with its point taken away. Arithmetic would have to pass a wide value through a decimal
    that can't hold it."""
    if scale == 0:
        return f"CAST({side} AS HUGEINT)"
    return f"CAST(REPLACE(CAST(CAST({side} AS DECIMAL(38, {scale})) AS VARCHAR), '.', '') AS HUGEINT)"


def _division(node: exp.Expression, left: tuple[int, int], right: tuple[int, int], precision: int,
              scale: int) -> bool:
    """``a / b`` with a decimal side as T-SQL divides: exactly, cut toward zero at the result's scale, and stopping
    on a zero divisor ("Divide by zero error encountered"). Both sides become whole numbers (their digits, in
    HUGEINT), the dividend moved left so the quotient lands at the result's scale. A value whose digits would not
    fit in 38 is divided in floating point instead. Whether that can happen (the caller notes it)."""
    (p1, s1), (p2, s2) = left, right
    shift = scale - s1 + s2  # places the dividend moves left (or, below zero, the divisor)
    if _volatile(node) or abs(shift) > _HUGEINT_ROOM:
        _cast_in_place(node, precision, scale)
        return True
    a_shift, b_shift = max(shift, 0), max(-shift, 0)
    a, b = _unscaled("(__a)", s1), _unscaled("(__b)", s2)
    kind = f"DECIMAL({precision}, {scale})"
    quotient = (f"CAST(CAST(CASE WHEN ((__a) < 0) <> ((__b) < 0) THEN -1 ELSE 1 END * (ABS({a}) * "
                f"CAST('{10 ** a_shift}' AS HUGEINT) // (ABS({b}) * CAST('{10 ** b_shift}' AS HUGEINT))) "
                f"AS DECIMAL(38, 0)) * CAST('0.{'0' * (scale - 1)}1' AS DECIMAL({scale}, {scale})) AS {kind})")
    fits = [f"ABS({digits}) < CAST('{10 ** (_HUGEINT_ROOM - moved)}' AS HUGEINT)"
            for digits, p, moved in ((a, p1, a_shift), (b, p2, b_shift)) if p + moved > _HUGEINT_ROOM]
    zero = "WHEN (__b) = 0 AND (__a) IS NOT NULL THEN error('Divide by zero error encountered.')"  # NULL / 0 is NULL
    if fits:
        text = (f"CASE {zero} WHEN {' AND '.join(fits)} THEN {quotient} "
                f"ELSE {_exact_as('/', scale, kind)} END")
    else:
        text = f"CASE {zero} ELSE {quotient} END"
    _fill_in_once(node, text)  # WR-1330: each side read once, so nested divisions grow linearly
    return False  # WR-1330: a value too wide for the native division is divided exactly too


def _cast_in_place(node: exp.Expression, precision: int, scale: int) -> None:
    """``node`` cast to DECIMAL(precision, scale), keeping the node itself in the tree (later rewrites find it)."""
    cast = exp.Cast(to=exp.DataType.build(f"DECIMAL({precision}, {scale})"))
    node.replace(cast)
    cast.set("this", node)


def _text_as_number(node: exp.Expression, side: str, to: exp.DataType) -> None:
    """The text side of ``+`` converted to the number's type, as T-SQL does: ``'' + 1`` is 1 and ``f + ''`` is f,
    since '' converts to 0 for an integer or a float (DuckDB refuses it); text for an integer has to be a whole
    number, as in a CAST. A decimal refuses '' in both."""
    cast = exp.Cast(this=node.args[side], to=to.copy())
    node.set(side, cast)
    if to.this in _INTEGERS - {exp.DataType.Type.BIT}:
        _whole_text(cast, to)
    elif to.this in _FLOATS:
        v = exp.to_identifier("kf_text")
        blank = exp.EQ(this=exp.func("TRIM", v.copy()), expression=exp.Literal.string(""))
        case = exp.Case(ifs=[exp.If(this=blank, true=exp.Cast(this=exp.Literal.number(0), to=to.copy()))],
                        default=exp.Cast(this=v.copy(), to=to.copy()))
        bound = exp.func("LIST_TRANSFORM", exp.Array(expressions=[cast.this]), exp.Lambda(this=case, expressions=[v]))
        cast.replace(exp.Bracket(this=bound, expressions=[exp.Literal.number(1)], offset=1))


def _floats_joined(node: exp.Expression, info: exp.Expression) -> list[str]:
    """``CONCAT`` and ``CONCAT_WS`` write a float as text in T-SQL's style 0 (``0.333333``), as a CAST to text does;
    DuckDB writes its shortest exact form. An argument whose type can't be told is left as it is, with a note."""
    notes = []
    for arg, typed in zip(list(node.expressions), info.expressions, strict=True):
        if _is(typed.type, _FLOATS) and not _written_decimal(arg):  # 1.50 is a decimal: '1.50' (WR-210)
            arg.replace(_float_text(arg.copy()))
        elif _is(typed.type, _BITS):
            arg.replace(_bit_text(arg.copy()))
        elif _unknown(typed.type) and not isinstance(arg, (exp.Literal, exp.Null)):
            notes.append(f"Couldn't tell the type of {arg.sql(dialect='tsql')} in {node.sql(dialect='tsql')}: a float "
                         "there is written as DuckDB does (0.3333333333333333), and T-SQL writes at most 6 "
                         "significant digits (0.333333).")
    return notes


_BITS = {exp.DataType.Type.BIT, exp.DataType.Type.BOOLEAN}


def _bit_text(value: exp.Expression) -> exp.Expr:
    """A BIT as text is ``1`` or ``0`` in T-SQL; DuckDB writes its boolean as ``true`` (WR-210)."""
    return exp.cast(exp.cast(value, "INT"), "VARCHAR")


def _power(node: exp.Pow, base: exp.DataType | None) -> list[str]:
    """``POWER(x, y)`` has x's type in T-SQL: an integer base gives an integer, cut toward zero
    (``POWER(2, -1)`` is 0), and a result too big for that type is an error. A decimal base keeps the
    decimal's scale, which isn't carried here, so it is refused rather than answered differently."""
    written_decimal = _written_decimal(node.this)
    if _is(base, _INTEGERS - {exp.DataType.Type.BIT}) and not written_decimal:
        assert base is not None
        if base.this == exp.DataType.Type.BIGINT:
            node.replace(exp.Cast(this=exp.Trunc(this=node.copy()), to=exp.DataType.build("BIGINT")))
        else:  # tinyint and smallint give an int, as T-SQL's POWER does, and one too big is its error 232 (WR-247)
            _checked(node, "CASE WHEN ISFINITE(kf_value) AND TRY_CAST(TRUNC(kf_value) AS INT) IS NULL THEN CAST(error("
                           "'Arithmetic overflow error for type int, value = ' || PRINTF('%f', kf_value) || '.') AS INT) "
                           "ELSE CAST(TRUNC(kf_value) AS INT) END")
    elif written_decimal or _is(base, {exp.DataType.Type.DECIMAL, exp.DataType.Type.MONEY,
                                        exp.DataType.Type.SMALLMONEY}):
        raise ValueError(_NOT_YET + "POWER of a decimal keeps the decimal's scale in T-SQL, which isn't mapped "
                         "yet. Cast the first argument to FLOAT, or to the integer type you mean.")
    elif _unknown(base):
        return [(f"Couldn't tell the type in {node.sql(dialect='tsql')}: it raises as DuckDB does, in floating "
                "point, and T-SQL gives the first argument's type (an integer base gives an integer).")]
    return []


def _written_decimal(node: exp.Expression) -> bool:
    """``2.0`` is a decimal in T-SQL and ``2e0`` a float; sqlglot types both as a float."""
    first = node.this if isinstance(node, exp.Neg) else node
    return isinstance(first, exp.Literal) and not first.is_string and "." in first.name \
        and "e" not in first.name.lower()


def _whole_result(node: exp.Expression, info: exp.Expression, kind: exp.DataType | None) -> None:
    """WR-711: ``CEILING``, ``FLOOR``, ``DEGREES``, ``RADIANS``, ``ROUND`` and ``POWER`` of an integer give an
    integer in T-SQL, where sqlglot types them as a float. The typed copy is told, so the rewrite around one
    (``CEILING(i / 2) / 2``, ``CAST(FLOOR(i / 2) AS VARCHAR(10))``) works on an integer: ``CEILING(3) / 2`` is 1,
    not 1.5."""
    if _is(info.this.type, _INTEGERS - _BITS) and not _written_decimal(node.this) and kind is not None:
        info.type = kind.copy()


def _same_type(node: exp.Expression, arg: exp.DataType | None) -> list[str]:
    """``CEILING``, ``FLOOR``, ``DEGREES`` and ``RADIANS`` give their argument's type in T-SQL: ``CEILING(5)`` is the
    integer 5 and ``DEGREES(1)`` the integer 57 (cut toward zero), where DuckDB gives a float. ``DEGREES`` and
    ``RADIANS`` of a decimal keep the decimal's scale, which isn't carried here, so they are refused."""
    name = "DEGREES" if isinstance(node, exp.Degrees) else "RADIANS"
    if isinstance(node, (exp.Degrees, exp.Radians)) and (
            _written_decimal(node.this) or _is(arg, {exp.DataType.Type.DECIMAL, exp.DataType.Type.MONEY,
                                                     exp.DataType.Type.SMALLMONEY})):
        raise ValueError(_NOT_YET + f"{name} of a decimal keeps the decimal's scale in T-SQL, which isn't mapped "
                         "yet. Cast the argument to FLOAT.")
    if _is(arg, _INTEGERS - {exp.DataType.Type.BIT}) and not _written_decimal(node.this):
        assert arg is not None
        inner = node.copy() if isinstance(node, (exp.Ceil, exp.Floor)) else exp.Trunc(this=node.copy())
        node.replace(exp.Cast(this=inner, to=arg.copy()))
    elif _unknown(arg):
        return [(f"Couldn't tell the type in {node.sql(dialect='tsql')}: it gives a float, as DuckDB does, and T-SQL "
                "gives the argument's type (an integer gives an integer).")]
    return []


# WR-718: CAST and CONVERT's page says only that '' to a decimal is an error (as it is here, 8114); '' to an int is
# 0 (WR-247), and to a date or date-and-time 1900-01-01 (WR-275). What '' gives for these types isn't written down,
# so it's refused by name rather than guessed.
_EMPTY_UNKNOWN = {exp.DataType.Type.DOUBLE: "float", exp.DataType.Type.FLOAT: "real", exp.DataType.Type.BOOLEAN: "bit",
                  exp.DataType.Type.BIT: "bit", exp.DataType.Type.TIME: "time"}


def _empty_text(node: exp.Expression, source: exp.DataType | None) -> None:
    """``CAST('' AS FLOAT)``, ``TRY_CONVERT(DATE, '')`` and the like stop by name: DuckDB stopped on a cast, gave
    NULL for a TRY_, or answered 241 or 8114 where T-SQL's reference gives no answer. Text written in the query is
    refused before anything runs; a text value is checked as each row is read."""
    to = node.args.get("to")
    if not isinstance(to, exp.DataType) or to.this not in _EMPTY_UNKNOWN or not _is(source, _TEXT):
        return
    name = "TRY_CAST or TRY_CONVERT" if isinstance(node, exp.TryCast) else "CAST or CONVERT"
    message = (_NOT_YET + f"{name} of empty text ('') to {_EMPTY_UNKNOWN[to.this]} isn't mapped yet, because T-SQL's "
               "reference doesn't say what it gives. {stopped} Use NULLIF(x, '') to make it NULL first.")
    value = node.this
    if isinstance(value, exp.Literal) and value.is_string:
        if not value.name.strip(" "):
            raise ValueError(message.format(stopped="Nothing ran."))
        return
    message = message.format(stopped="The statement stopped at that value.")
    if not isinstance(value, exp.Expression) or isinstance(value, exp.Null) or _volatile(value):
        return
    stop = exp.Cast(this=exp.func("ERROR", exp.Literal.string(message)), to=exp.DataType.build("VARCHAR"))

    def build(v: exp.Expression) -> exp.Expression:  # the value read once, so nesting grows linearly
        empty = exp.EQ(this=exp.func("TRIM", v.copy(), exp.Literal.string(" ")), expression=exp.Literal.string(""))
        return exp.Case(ifs=[exp.If(this=empty, true=stop.copy())], default=v.copy())

    node.set("this", _once([value], build))


def _no_exponent_decimal(node: exp.Expression, source: exp.DataType | None) -> None:
    """WR-1037: text in scientific notation ('1e3') doesn't convert to a decimal in T-SQL, which converts it only to a
    float or real: CAST and CONVERT stop with error 8114, and TRY_CAST and TRY_CONVERT give NULL. DuckDB read it as
    1000. The text is read once, so nesting grows linearly."""
    to = node.args.get("to")
    if not isinstance(to, exp.DataType) or to.this != exp.DataType.Type.DECIMAL or not _is(source, _TEXT):
        return
    value = node.this
    if not isinstance(value, exp.Expression) or isinstance(value, exp.Null) or _volatile(value):
        return
    if isinstance(value, exp.Literal) and value.is_string and not re.search("[eE]", value.name):
        return
    text = "nvarchar" if any(n.meta.get(_NATIONAL) for n in value.walk()) else "varchar"
    other: exp.Expression = exp.Null() if isinstance(node, exp.TryCast) else exp.Cast(
        this=exp.func("ERROR", exp.Literal.string(f"Error converting data type {text} to numeric.")),
        to=exp.DataType.build("VARCHAR"))

    def build(v: exp.Expression) -> exp.Expression:
        exponent = exp.func("REGEXP_MATCHES", exp.Cast(this=v.copy(), to=exp.DataType.build("VARCHAR")),
                            exp.Literal.string("[eE]"))
        return exp.Case(ifs=[exp.If(this=exponent, true=other.copy())], default=v.copy())

    node.set("this", _once([value], build))


def _numeric(typed: exp.Expression) -> bool:
    """Whether ``typed`` is a number: by sqlglot's type, or by T-SQL's rules where sqlglot can't tell (WR-1039:
    sqlglot types CEILING and FLOOR of a decimal, and arithmetic on them, as unknown)."""
    return _is(typed.type, _NUMBERS) or _tsql_number(typed) is not None


def _cut_decimal(node: exp.Expression, info: exp.Expression) -> bool:
    """WR-1039: ``CAST(x AS INT)`` of a decimal or float cut toward zero before the arithmetic around it copies it
    (``CAST(w AS INT) * w`` of a decimal(28,10) 99.5 multiplied 100 by it), and whether it was."""
    to = node.args.get("to")
    if not (isinstance(to, exp.DataType) and to.this in _INTEGERS - {exp.DataType.Type.BIT}):
        return False
    number = _tsql_number(info.this)
    if not (number is not None and number[2] or _is(info.this.type, _NUMBERS - _INTEGERS) and number is None):
        return False  # neither a decimal nor a float
    node.set("this", exp.Trunc(this=node.this))
    node.meta["kf_cut"] = True
    return True


def _truncated(node: exp.Expression, source: exp.DataType | None) -> None:
    """``CAST(3.7 AS INT)`` is 3 in T-SQL, which cuts a decimal or float toward zero on the way to an
    integer type; DuckDB rounds it to 4. TRUNC first, so -3.7 is -3 as well."""
    to = node.args.get("to")
    if not (isinstance(to, exp.DataType) and to.this in _INTEGERS - {exp.DataType.Type.BIT}) or node.meta.get("kf_cut"):
        return
    if _is(source, _NUMBERS - _INTEGERS):
        node.set("this", exp.Trunc(this=node.this))
    elif _is(source, _TEXT):
        _whole_text(node, to)


def _whole_text(node: exp.Expression, to: exp.DataType) -> None:
    """Text to an integer type: T-SQL takes only a whole number, with spaces around it, and '' as 0;
    ``CAST('3.7' AS INT)`` fails (TRY_CAST gives NULL), where DuckDB rounds it to 4. The text is
    bound once, as LIST_TRANSFORM([text], v -> ...)[1], so a source that changes each time it's read
    is read once."""
    v = exp.to_identifier("kf_text")
    whole = exp.func("REGEXP_FULL_MATCH", v.copy(), exp.Literal.string(" *[+-]?[0-9]+ *"))
    blank = exp.EQ(this=exp.func("TRIM", v.copy()), expression=exp.Literal.string(""))
    # WR-247: SQL Server's error 245, with the value; it names N'' text nvarchar and other text varchar
    text = "nvarchar" if any(n.meta.get(_NATIONAL) for n in node.this.walk()) else "varchar"
    name = _TSQL_INT_NAMES.get(to.this, to.sql(dialect="tsql").lower())
    said = exp.func("CONCAT", exp.Literal.string(f"Conversion failed when converting the {text} value '"), _echoed(v),
                    exp.Literal.string(f"' to data type {name}."))
    other = exp.Null() if isinstance(node, exp.TryCast) else exp.func("ERROR", said)
    cast = node.copy()
    cast.set("this", v.copy())
    if not isinstance(node, exp.TryCast) and to.this == exp.DataType.Type.INT:
        # a whole number too big for an int is error 248 (SQL Server's words for the other sizes vary)
        too_big = exp.func("CONCAT", exp.Literal.string(f"The conversion of the {text} value '"), _echoed(v),
                           exp.Literal.string("' overflowed an int column."))
        safe = exp.TryCast(this=v.copy(), to=to.copy())
        cast = exp.Case(ifs=[exp.If(this=exp.Is(this=safe, expression=exp.Null()),
                                    true=exp.Cast(this=exp.func("ERROR", too_big), to=to.copy()))], default=cast)
    case = exp.Case(ifs=[exp.If(this=whole, true=cast),
                         exp.If(this=blank, true=exp.Cast(this=exp.Literal.number(0), to=to.copy())),
                         exp.If(this=exp.Is(this=v.copy(), expression=exp.Null()),
                                true=exp.Cast(this=exp.Null(), to=to.copy()))],
                    default=other)
    # Read as VARCHAR: sqlglot may take a value for text that DuckDB types otherwise (COALESCE('7', 2) is an
    # INTEGER there), and REGEXP_FULL_MATCH of an integer stopped with DuckDB's binder error.
    as_text = exp.Cast(this=node.this, to=exp.DataType.build("VARCHAR"))
    bound = exp.func("LIST_TRANSFORM", exp.Array(expressions=[as_text]), exp.Lambda(this=case, expressions=[v]))
    node.replace(exp.Bracket(this=bound, expressions=[exp.Literal.number(1)], offset=1))  # DuckDB lists count from 1


_FLOATS = {exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT}


def _float_text(value: exp.Expression) -> exp.Expr:
    """A float as text in T-SQL's style 0: at most 6 significant digits, in scientific notation
    from 1e+006 up and below 0.0001, with a three-digit exponent (``0.333333``, ``1.23457e+006``). That is C's
    ``%g`` with the exponent padded; DuckDB writes the shortest exact form instead."""
    printed = exp.func("PRINTF", exp.Literal.string("%g"), value)  # a float always converts
    return exp.func("REGEXP_REPLACE", printed, exp.Literal.string(r"e([+-])(\d\d)$"), exp.Literal.string(r"e\10\2"))


def _numeric_style(node: exp.Expression, info: exp.Expression) -> exp.DataType | None:
    """sqlglot reads a ``CONVERT`` style as a date style, so ``CONVERT(VARCHAR, x, 1)`` of a number
    became ``STRFTIME(x, '%m/%d/%y')``, which fails. For an integer or a decimal T-SQL ignores the
    style, and so does this; a float's styles 1, 2 and 3 (8, 16 and 17 digits) are refused. Returns
    the number's type when the STRFTIME was taken off."""
    style = node.meta.get("tsql_style")
    if style is None or not isinstance(node.this, exp.TimeToStr) or not isinstance(info.this, exp.TimeToStr):
        return None
    kind = info.this.this.type
    if tsql_binary.is_binary(kind):  # WR-1111: a binary style, not a date's
        hexed = tsql_binary.binary_text(node.this.this, style)
        node.set("this", hexed if hexed is not None else tsql_binary.decoded(node.this.this, _once))
        return exp.DataType.build("VARCHAR")
    if not _is(kind, _NUMBERS):
        _date_style(node.this, node.meta.get("kf_written") or kind, style)
        if style not in CHECKED_DATE_STYLES:
            node.meta["tsql_unchecked_style"] = style
        return None
    if style != "0" and _is(kind, _FLOATS):
        raise ValueError(f"This T-SQL can't be run on the local engine: CONVERT style {style} for a float isn't "
                         "carried yet. Leave the style out, or use 0.")
    node.set("this", node.this.this)
    return kind


_BINARY_STYLE = "kf_binary_style"


def _binary_cast(node: exp.Expression, source: exp.DataType | None) -> bool:
    """WR-1111: a CAST or CONVERT to binary(n) or varbinary(n), or of a binary value to an int type, as T-SQL does it
    (see tsql_binary). True when ``node`` was one, and was rewritten or refused."""
    to = node.args.get("to")
    if not isinstance(to, exp.DataType):
        return False
    if tsql_binary.is_binary(to):
        node.replace(tsql_binary.to_binary(cast(exp.Cast, node), source, node.meta.get(_BINARY_STYLE), _once))
        return True
    if not tsql_binary.is_binary(source):
        return False
    if to.this in _TEXT:  # style 0 (styles 1 and 2 are _numeric_style's): the bytes as UTF-8 text, then the cast
        node.set("this", tsql_binary.decoded(node.this, _once))
        return False
    if to.this in tsql_binary.INT_BYTES:
        node.replace(tsql_binary.from_binary(cast(exp.Cast, node), _once))
        return True
    raise tsql_binary.refuse_from_binary(to)


def _date_style(text: exp.TimeToStr, kind: exp.DataType | None, style: str) -> None:
    """A date written as text with a style, as T-SQL writes it (WR-208): a ``date`` has no time, so styles
    120, 121 and 126 give only ``yyyy-mm-dd``; and style 126 leaves the fraction off when it is zero
    (``2024-02-29T13:04:05``). A ``time`` is put on T-SQL's base date, 1900-01-01, first: DuckDB's STRFTIME
    takes no time alone, and a style with a date writes that date in T-SQL."""
    if _is(kind, {exp.DataType.Type.TIME}):
        text.set("this", exp.Add(this=exp.cast(exp.Literal.string("1900-01-01"), "DATE"), expression=text.this))
    fmt = text.args.get("format")
    if isinstance(fmt, exp.Literal) and fmt.name == _STYLE_0:
        text.replace(_style_0_text(text.this))
        return
    if not isinstance(fmt, exp.Literal) or not fmt.name.startswith("%Y-%m-%d"):
        return
    if _is(kind, {exp.DataType.Type.DATE}):
        text.set("format", exp.Literal.string("%Y-%m-%d"))
        return
    written: exp.Expr = text
    if (_is(kind, {exp.DataType.Type.DATETIME, exp.DataType.Type.SMALLDATETIME}) or tsql_types.is_rounded(text.this)) \
            and fmt.name.endswith(".%f"):
        fmt = exp.Literal.string(fmt.name[:-len(".%f")] + ".%g")  # datetime is written to the millisecond (WR-223)
        text.set("format", fmt)
    elif fmt.name.endswith(".%f") and (digits := _fraction_digits(kind)) is not None:
        # Styles 121 and 126 write a datetime2(n) or time(n) with its n digits, as CAST does (121 is its default
        # style), zeros too (WR-258).
        written = _fraction_text(text.this, fmt.name[:-len(".%f")], digits)
    if style == "126" and fmt.name.endswith((".%f", ".%g")):
        # A fraction that is all zeros is left off, with its point; the value is read once.
        written = exp.func("REGEXP_REPLACE", written.copy(), exp.Literal.string(r"\.0*$"), exp.Literal.string(""))
    if written is not text:
        text.replace(written)


# sqlglot's pattern for CONVERT style 0 and 100, and CAST's for a datetime: mon dd yyyy hh:miAM.
_STYLE_0 = "%b %d %Y %-I:%M%p"


def _style_0_text(value: exp.Expression) -> exp.Expr:
    """T-SQL's style 0 (and 100), its default for datetime and smalldatetime: the day and the hour take two places,
    a space in front of one digit (``Jan  2 2024  3:04AM``), where sqlglot's pattern wrote ``Jan 02 2024 3:04AM``
    (WR-258). The value is read once."""
    def build(v: exp.Expression) -> exp.Expression:
        stamp: exp.Expression = exp.Cast(this=v, to=exp.DataType.build("TIMESTAMP"))

        def part(fmt: str) -> exp.Expression:
            return exp.Anonymous(this="STRFTIME", expressions=[stamp.copy(), exp.Literal.string(fmt)])

        def padded(fmt: str) -> exp.Expr:
            return exp.func("LPAD", part(fmt), exp.Literal.number(2), exp.Literal.string(" "))
        pieces: list[exp.Expr] = [part("%b "), padded("%-d"), part(" %Y "), padded("%-I"), part(":%M%p")]
        out: exp.Expression = exp.DPipe(this=pieces[0], expression=pieces[1], safe=False)
        for piece in pieces[2:]:
            out = exp.DPipe(this=out, expression=piece, safe=False)
        return out
    return _once([value], build)


_SIZED = {exp.DataType.Type.VARCHAR, exp.DataType.Type.NVARCHAR, exp.DataType.Type.CHAR, exp.DataType.Type.NCHAR}
_PADDED = {exp.DataType.Type.CHAR, exp.DataType.Type.NCHAR}


def _sized_text(node: exp.Expression, source: exp.DataType | None) -> None:
    """``CAST(x AS VARCHAR(3))`` cuts text to 3 characters in T-SQL (and ``CHAR(3)`` pads it); DuckDB
    ignores the length. With no length a CAST or CONVERT to text is 30 characters long. A number too
    long for the length is an error, not cut."""
    to = node.args.get("to")
    if not isinstance(to, exp.DataType) or to.this not in _SIZED:
        return
    size = to.expressions[0].this if to.expressions else exp.Literal.number(30)
    if not (isinstance(size, exp.Literal) and not size.is_string):
        to.set("expressions", [])  # VARCHAR(MAX): DuckDB's VARCHAR has no limit and takes no MAX
        return
    if _written_null(node.this):
        return  # NULL cut or padded is NULL, and the cast keeps its size for ISNULL's type (WR-724)
    n = int(size.name)
    text: exp.Expr = exp.Cast(this=node.this, to=exp.DataType.build("VARCHAR"), safe=isinstance(node, exp.TryCast))
    if isinstance(node, exp.TryCast):
        text = exp.TryCast(this=node.this, to=exp.DataType.build("VARCHAR"))
    if _is(source, _BITS):
        text = _bit_text(node.this)
    if source is not None and (digits := _fraction_digits(source)) is not None:
        text = _time_text(node.this, source, digits)
    elif _is(source, {exp.DataType.Type.DATETIME, exp.DataType.Type.SMALLDATETIME}) or tsql_types.is_rounded(node.this):
        text = _style_0_text(node.this)  # CAST's style for a datetime is 0, mon dd yyyy hh:miAM (WR-258)
    if _is(source, _NUMBERS):
        # A float in T-SQL's style; a number written with a point (1.50) is a decimal there, and keeps its digits.
        shown = _float_text(node.this) if _is(source, _FLOATS) and not _written_decimal(node.this) else text
        message = exp.Literal.string(f"The number doesn't fit in {to.sql(dialect='tsql')}.")
        # Read once: a value that changes each time it's read (RAND, NEWID) is checked and shown the same, and a
        # nested one isn't copied, so nesting grows the SQL linearly.
        once = exp.column("kf_shown") if _volatile(node.this) or not (isinstance(shown, exp.Expression) and _small(shown)) else shown
        too_long = exp.GT(this=exp.func("LENGTH", once.copy()), expression=exp.Literal.number(n))
        # WR-716: an int, smallint or tinyint too long for the text is "Too short to display", shown as '*'
        # (functions/cast-and-convert-transact-sql, "Truncating and rounding results"); the other numbers are an error.
        short = exp.Literal.string("*") if _is(source, _STARRED) else exp.func("ERROR", message)
        cut: exp.Expr = exp.Case(ifs=[exp.If(this=too_long, true=short)], default=once.copy())
        if once is not shown:
            cut = exp.Bracket(this=exp.func("LIST_TRANSFORM", exp.Array(expressions=[shown]), exp.Lambda(
                this=cut, expressions=[exp.to_identifier("kf_shown")])), expressions=[exp.Literal.number(1)], offset=1)
    else:
        assert isinstance(text, exp.Expression)
        cut = byte_cut(text, n, False)
    if to.this in _PADDED:
        assert isinstance(cut, exp.Expression)
        cut = padded(cut, n)
    node.replace(cut)


_STARRED = {exp.DataType.Type.INT, exp.DataType.Type.SMALLINT, exp.DataType.Type.TINYINT, exp.DataType.Type.UTINYINT}


def _fraction_digits(source: exp.DataType | None) -> int | None:
    """A datetime2(n) or time(n): T-SQL shows n digits of a second as text, zeros too; with no n written it is 7
    (WR-258: datetime2 and time are datetime2(7) and time(7), and CAST(x AS VARCHAR) writes 7 digits)."""
    if not (isinstance(source, exp.DataType) and source.this in (exp.DataType.Type.DATETIME2, exp.DataType.Type.TIME)):
        return None
    if not source.expressions:
        return 7
    size = source.expressions[0].this
    return int(size.name) if isinstance(size, exp.Literal) and not size.is_string and size.name.isdigit() else None


def _time_text(value: exp.Expression, source: exp.DataType, digits: int) -> exp.Expr:
    """``CAST(x AS VARCHAR)`` of a datetime2(n) or time(n): its n digits of a second, as a Fabric Warehouse
    answered in live run 11 (``2024-02-29 13:04:05.000000`` for a datetime2(6)), where DuckDB drops zeros."""
    stamp: exp.Expression = value.copy()
    shape = "%Y-%m-%d %H:%M:%S"
    if source.this == exp.DataType.Type.TIME:
        stamp = exp.Add(this=exp.cast(exp.Literal.string("1970-01-01"), "DATE"), expression=stamp)
        shape = "%H:%M:%S"
    return _fraction_text(stamp, shape, digits)


def _fraction_text(stamp: exp.Expression, shape: str, digits: int) -> exp.Expr:
    """``stamp`` written with ``shape`` and n digits of a second, zeros too; the value is read once. It is made a
    TIMESTAMP first: DuckDB's STRFTIME of a TIMESTAMP_S or TIMESTAMP_MS goes through nanoseconds, which stop before
    1678."""
    stamp = exp.Cast(this=stamp, to=exp.DataType.build("TIMESTAMP"))
    if digits <= 0:
        return exp.Anonymous(this="STRFTIME", expressions=[stamp, exp.Literal.string(shape)])
    text = exp.Anonymous(this="STRFTIME", expressions=[stamp, exp.Literal.string(shape + ".%f")])
    if digits == 7:
        # The 7th digit is 0 here: text with another 7th digit is refused before it gets here (tsql_types).
        return exp.DPipe(this=text, expression=exp.Literal.string("0"), safe=False)
    if digits >= 6:
        return text
    return exp.func("REGEXP_REPLACE", text, exp.Literal.string(f"[0-9]{{{6 - digits}}}$"), exp.Literal.string(""))


# The date styles whose values are checked against T-SQL's (WR-208); 0 is the default, as a CAST.
CHECKED_DATE_STYLES = ("0", "101", "103", "112", "120", "121", "126")


def _unchecked_style(style: str) -> str:
    return (f"CONVERT style {style} runs as a translation that hasn't been checked against T-SQL's answers; "
            f"styles {', '.join(CHECKED_DATE_STYLES[1:-1])} and {CHECKED_DATE_STYLES[-1]} have been. "
            "Compare its values in Fabric if they matter.")


# T-SQL's datetime runs from 1753-01-01 to 9999-12-31: as days from 1900-01-01, these.
_DATETIME_DAYS = (-53690, 2958463)
# The T-SQL functions whose date argument sqlglot keeps in this slot, each as T-SQL names it.
_DATE_SLOTS: dict[type, tuple[str, str]] = {
    exp.Year: ("YEAR", "this"), exp.Month: ("MONTH", "this"), exp.Day: ("DAY", "this"),
    exp.LastDay: ("EOMONTH", "this"), exp.TimeToStr: ("DATENAME", "this"), exp.Extract: ("DATEPART", "expression"),
    exp.DateAdd: ("DATEADD", "this"), exp.TimestampTrunc: ("DATETRUNC", "this"),
}


def _date_args(tree: exp.Expression) -> list[tuple[str, exp.Expression, str, exp.Expression]]:
    """(the function's T-SQL name, holder, key, argument) for each date argument of a date function, under
    sqlglot's own date cast around it."""
    out: list[tuple[str, exp.Expression, str, exp.Expression]] = []
    for node in list(tree.find_all(*_DATE_SLOTS, exp.DateDiff)):
        slots: list[tuple[str, exp.Expression, str]]
        if isinstance(node, exp.DateDiff):
            slots = [("DATEDIFF", node, "this"), ("DATEDIFF", node, "expression")]
        else:
            named = _DATE_SLOTS[type(node)]
            slots = [(named[0], node, named[1])]
        for name, holder, key in slots:
            arg = holder.args.get(key)
            if isinstance(arg, (exp.TsOrDsToDate, exp.TimeStrToTime)) or (
                    isinstance(arg, exp.Cast) and arg.to.is_type(*exp.DataType.TEMPORAL_TYPES)):
                holder, key, arg = arg, "this", arg.this  # sqlglot's own date cast around the argument
            if arg is not None:
                out.append((name, holder, key, arg))
    return out


def _text_date_literal(value: exp.Expression) -> None:
    """A text literal read as a date, rewritten to the ISO text T-SQL reads it as (tsql_dates)."""
    if isinstance(value, exp.Literal) and value.is_string and (iso := tsql_dates.literal(value.name)) is not None:
        value.replace(exp.Literal.string(iso))


_SECONDS_DATETIMES = {exp.DataType.Type.DATETIME: "datetime", exp.DataType.Type.SMALLDATETIME: "smalldatetime"}


def _text_dates(tree: exp.Expression) -> None:
    """WR-275: text written in the query where T-SQL reads a date (a date function's date, and CAST, CONVERT with
    no style, and their TRY_ forms, to date, datetime, datetime2 or smalldatetime) as T-SQL reads it with DATEFORMAT
    mdy: '20240115', '01/15/2024' and 'Jan 15 2024' are 2024-01-15 (tsql_dates). And a number cast or converted to a
    datetime or smalldatetime is that many days after 1900-01-01, a fraction being part of a day ("+ (Addition)"
    and cast-and-convert: 45000 is 2023-03-17); to a date or datetime2 it is T-SQL's error. Text and numbers from a
    column are done in _typed, which knows their types."""
    slotted = set()
    for _, holder, key, arg in _date_args(tree):
        slotted.add(id(holder))  # sqlglot's own cast around a date argument, which _number_dates reads
        _text_date_literal(arg)
        if isinstance(holder, exp.DateAdd) and isinstance(holder.args.get(key), exp.Literal) \
                and holder.args[key].is_string:
            # Text in DATEADD is a datetime, its time kept (dateadd-transact-sql: "the return value data type is
            # ... datetime" for a string literal); sqlglot cast it to a date, so DATEADD(hour, 1, '... 10:30') was 01:00.
            holder.set(key, exp.Cast(this=holder.args[key], to=exp.DataType.build("DATETIME")))
    for node in list(tree.find_all(exp.Cast, exp.Convert)):
        to = node.args.get("to") if isinstance(node, exp.Cast) else node.this
        if not isinstance(to, exp.DataType) or to.this not in tsql_dates.TARGETS or id(node) in slotted:
            continue
        source = node.this if isinstance(node, exp.Cast) else node.expression
        safe = isinstance(node, exp.TryCast) or bool(node.args.get("safe"))
        if _number(source) is not None:
            if to.this not in _SECONDS_DATETIMES:
                raise ValueError(f"{_NOT_YET}Explicit conversion from data type {_number_name(source, None)} to "
                                 f"{_date_type_name(to)} is not allowed. T-SQL gives the same error. "
                                 "For the date n days after 1900-01-01, use DATEADD(day, n, '1900-01-01').")
            literal = source.this if isinstance(source, exp.Neg) else source
            text = tsql_dates.number_text(("-" if isinstance(source, exp.Neg) else "") + literal.name)
            low, high = tsql_dates.RANGES[to.this]
            if to.this == exp.DataType.Type.SMALLDATETIME:
                high += dt.timedelta(seconds=29.998)  # rounds down to the last minute
            if text is None or not low <= dt.datetime.fromisoformat(text) <= high:
                if safe:
                    node.replace(exp.null())
                    continue
                raise ValueError(f"{_NOT_YET}Arithmetic overflow error converting expression to data type "
                                 f"{_SECONDS_DATETIMES[to.this]}. T-SQL gives the same error.")
            source.replace(exp.Literal.string(text))
            if isinstance(node, exp.Convert):
                node.set("style", None)  # a number takes no date style
        elif not isinstance(node, exp.Convert) or node.args.get("style") is None:
            _text_date_literal(source)


def _date_type_name(kind: exp.DataType) -> str:
    return {exp.DataType.Type.DATE: "date", exp.DataType.Type.TIME: "time"}.get(
        kind.this, _SECONDS_DATETIMES.get(kind.this, "datetime2"))


def _number_name(value: exp.Expression, kind: exp.DataType | None) -> str:
    """A number's T-SQL type name, as T-SQL's messages write it: a literal with a point is a numeric."""
    while isinstance(value, (exp.Neg, exp.Paren)):
        value = value.this
    if isinstance(value, exp.Literal) and not value.is_string:
        return "int" if value.name.isdigit() and int(value.name) <= 2 ** 31 - 1 else \
            "float" if "e" in value.name.lower() else "numeric" if "." in value.name else "bigint"
    if kind is not None and kind.this in _TSQL_INT_NAMES:
        return _TSQL_INT_NAMES[kind.this]
    if kind is not None and kind.this in _BITS:
        return "bit"
    return {exp.DataType.Type.DOUBLE: "float", exp.DataType.Type.FLOAT: "real"}.get(
        kind.this if kind is not None else exp.DataType.Type.UNKNOWN, "decimal")


def _number_dates(tree: exp.Expression) -> None:
    """A whole number where a date function takes a date is that many days after 1900-01-01, a datetime, as
    T-SQL converts it: ``YEAR(5)`` is 1900 and ``DATEADD(day, DATEDIFF(day, 0, d), 0)`` is d's date. DuckDB
    won't cast a number to a date. A number with a fraction (part of a day, rounded as a datetime) is refused
    by name, and one past a datetime's range is T-SQL's overflow error."""
    for name, holder, key, arg in _date_args(tree):
        if _number(arg) is None:
            continue
        literal = arg.this if isinstance(arg, exp.Neg) else arg
        assert isinstance(literal, exp.Literal)
        if not literal.name.isdigit():
            raise ValueError(f"{_NOT_YET}{name} of a number with a fraction of a day ({arg.sql('tsql')}), which "
                             "T-SQL reads as a datetime after 1900-01-01, isn't carried yet. Write the date "
                             "and time instead.")
        days = -_digits(literal.name, "int") if isinstance(arg, exp.Neg) else _digits(literal.name, "int")
        if not _DATETIME_DAYS[0] <= days <= _DATETIME_DAYS[1]:
            raise ValueError(f"{_NOT_YET}Arithmetic overflow error converting expression to data type datetime. "
                             "T-SQL gives the same error.")
        holder.set(key, sqlglot.parse_one(f"CAST('1900-01-01' AS TIMESTAMP) + INTERVAL ({days}) DAY",
                                          read="duckdb"))


def _converts(tree: exp.Expression) -> list[str]:
    """``CONVERT`` fails on a value it can't convert, as ``CAST`` does; sqlglot writes it as TRY_CAST,
    which gives NULL instead. Write it as sqlglot does, then make the outer conversion strict. A date
    style that hasn't been checked against T-SQL runs as sqlglot maps it, and the notes say so."""
    notes: list[str] = []
    for node in list(tree.find_all(exp.Convert)):
        try:
            new = sqlglot.parse_one(node.sql(dialect=KfDuckDB, unsupported_level=ErrorLevel.RAISE), read="duckdb")
        except SqlglotError as exc:
            raise ValueError(f"This T-SQL can't be run on the local engine: {_first_line(exc)}") from None
        if isinstance(new, exp.StrToTime):
            # To a datetime or datetime2 sqlglot writes the bare STRPTIME; wrap it as for a date, so
            # TRY_CONVERT's NULL and the ISO styles' optional parts apply there too (WR-208).
            new = exp.Cast(this=new, to=node.this.copy())
        written = tsql_types.written_type(node.expression)
        if _holds_binary_cast(node.expression):
            # WR-1111: keep the value's own tree. The DuckDB text writes BINARY(n) as BLOB, so a binary(n) inside
            # lost its zero padding, and a CONVERT's binary style inside was dropped.
            held = new.this if isinstance(new, (exp.Cast, exp.TryCast)) else None
            if isinstance(held, (exp.TimeToStr, exp.StrToTime)):
                held.set("this", node.expression)
            elif held is not None:
                new.set("this", node.expression)
        if isinstance(new, (exp.Cast, exp.TryCast)):
            # Keep CONVERT's own type, length included (the DuckDB text drops it), and TRY_CONVERT's NULL.
            kind = exp.TryCast if node.args.get("safe") else exp.Cast
            new = kind(this=new.this, to=node.this.copy())
            if written is not None:
                # The value's type as written: the DuckDB text made a datetime2(3) or a datetime a TIMESTAMP.
                new.meta["kf_written"] = written
            if isinstance(new.this, exp.StrToTime):
                fmt = new.this.args.get("format")
                if isinstance(fmt, exp.Literal) and fmt.name.startswith("%Y-%m-%d"):
                    # Styles 120, 121 and 126 read ISO text, with or without its time and fraction (WR-208),
                    # which a plain cast does; the style's own pattern would demand every part.
                    new.set("this", new.this.this)
                    new.meta[_STYLED] = True  # read as the style reads it, not as text with no style
                elif kind is exp.TryCast:
                    new.this.set("safe", True)  # TRY_CONVERT gives NULL for a date that doesn't exist, not an error
            style = node.args.get("style")
            if isinstance(style, exp.Literal) and not style.is_string and tsql_binary.is_binary(node.this):
                new.meta[_BINARY_STYLE] = style.name  # the DuckDB text dropped it (WR-1111)
            if style is not None and not (isinstance(style, exp.Literal) and not style.is_string):
                raise ValueError(f"{_NOT_YET}CONVERT's style has to be a number written in the query. A style "
                                 f"from {style.sql('tsql')} isn't carried yet. Write the style as a number, such as 101.")
            if isinstance(new.this, exp.StrToTime) and isinstance(style, exp.Literal) \
                    and style.name not in CHECKED_DATE_STYLES:
                notes.append(_unchecked_style(style.name))  # text read as a date; a date written as text: _types
            if isinstance(new.this, exp.TimeToStr) and isinstance(style, exp.Literal):
                new.meta["tsql_style"] = style.name  # a date style, unless _types finds a number (_numeric_style)
        node.replace(new)
    return notes


def _holds_binary_cast(value: exp.Expression) -> bool:
    """A binary CAST inside, or a CONVERT inside: written as DuckDB text and read back, the CONVERT would be a plain
    cast or a STRFTIME before its own turn, its style lost (CONVERT(VARBINARY, CONVERT(VARCHAR, b, 2), 2))."""
    for inner in value.walk():
        if isinstance(inner, exp.Convert):
            return True
        to = inner.args.get("to") if isinstance(inner, exp.Cast) else None
        if isinstance(to, exp.DataType) and tsql_binary.is_binary(to):
            return True
    return False


_LIKE_NOTE = ("A LIKE pattern that isn't written in the query (such as LIKE other_column) matches as DuckDB's LIKE "
              "does, which takes no [a-c] character ranges.")


def _likes(tree: exp.Expression) -> list[str]:
    """T-SQL's ``LIKE`` takes ``[a-c]`` and ``[^a-c]`` character ranges, which DuckDB's doesn't: there
    ``'b1' LIKE '[a-c]1'`` is false. A pattern with a range is matched as a regular expression instead."""
    notes: list[str] = []
    for like in list(tree.find_all(exp.Like)):
        escape = like.parent if isinstance(like.parent, exp.Escape) else None
        pattern = like.expression
        if not (isinstance(pattern, exp.Literal) and pattern.is_string):
            notes.append(_LIKE_NOTE)
            continue
        char = escape.expression.name if escape is not None and isinstance(escape.expression, exp.Literal) else ""
        if "[" not in pattern.name or (escape is not None and len(char) != 1):
            continue
        match: exp.Expression = exp.RegexpFullMatch(this=like.this, expression=exp.Literal.string(_like_regex(pattern.name, char)))
        if like.args.get("negate"):
            match = exp.Not(this=match)
        (escape or like).replace(match)
    return notes


def _regexps(tree: exp.Expression) -> None:
    """T-SQL's regular expression flags and result types (WR-257). functions/regexp-like-transact-sql: "m
    Multi-line mode: ^ and $ match begin/end line in addition to begin/end text", "s Let . match \\n", and
    for c and i "SQL Server uses the last character". DuckDB's m option changed only what . matches, and 'sm'
    turned s off again, so m and s become RE2's (?m) and (?s) in the pattern (regex_flags). REGEXP_COUNT and
    REGEXP_INSTR return int (functions/regexp-instr-transact-sql: "Return value int"), so REGEXP_COUNT(...) / 2
    divides as integers; here their type was BIGINT or HUGEINT, which a division read as a decimal. Their c flag
    stopped the query (regex_flags.case_flag_only_i)."""
    from ..regex_flags import case_flag_only_i, inline_flags
    for node in list(tree.find_all(exp.RegexpLike, exp.RegexpReplace)):
        inline_flags(node, "flag" if isinstance(node, exp.RegexpLike) else "modifiers")
    for counted in list(tree.find_all(exp.RegexpCount, exp.RegexpInstr)):
        case_flag_only_i(counted)
        if not (isinstance(counted.parent, exp.Cast) and counted.parent.to.is_type(exp.DataType.Type.INT)):
            counted.replace(exp.cast(counted.copy(), exp.DataType.Type.INT))


def _patindex(tree: exp.Expression) -> None:
    """``PATINDEX(pattern, s)``: where in ``s`` the LIKE pattern first matches, from 1, or 0; DuckDB has
    no PATINDEX. A pattern that starts with ``%`` is looked for anywhere, the rest of it matched from
    there to the end (``PATINDEX('%b%', 'abc')`` is 2); without one it must match from the start, so the
    answer is 1 or 0. NULL in, NULL out. The pattern has to be a literal, or NULL."""
    for node in list(tree.find_all(exp.Anonymous)):
        if node.name.upper() != "PATINDEX":
            continue
        if len(node.expressions) != 2:
            raise ValueError("This T-SQL can't be run on the local engine: PATINDEX takes a pattern and a text.")
        pattern, text = node.expressions
        bare = pattern
        # CAST(NULL AS VARCHAR(10)), which _types has made LEFT(CAST(NULL AS VARCHAR), 10), or (NULL)
        while isinstance(bare, (exp.Cast, exp.Paren, exp.Left)):
            bare = bare.this
        if isinstance(bare, exp.Null):  # a NULL pattern finds nothing: NULL, as in T-SQL
            node.replace(exp.null())
            continue
        if not (isinstance(pattern, exp.Literal) and pattern.is_string):
            raise ValueError("This T-SQL can't be run on the local engine: PATINDEX needs its pattern written out "
                             "as text ('%b%'), not taken from a column or an expression.")
        core = pattern.name.lstrip("%")
        body = _like_regex(core)[len("(?s)"):]
        if not core:  # '%' alone matches from the first character (UNVERIFIED for an empty text)
            found: exp.Expression = exp.Literal.number(1)
        elif core == pattern.name:  # anchored at the start: the whole text has to match
            found = exp.Case(
                ifs=[exp.If(this=exp.RegexpFullMatch(this=text.copy(), expression=exp.Literal.string("(?s)" + body)),
                            true=exp.Literal.number(1))], default=exp.Literal.number(0))
        else:  # the shortest lead-in after which the rest matches to the end
            before = exp.func("REGEXP_REPLACE", text.copy(), exp.Literal.string(f"(?s)^(.*?){body}$"),
                              exp.Literal.string("\\1"))
            # Anonymous: LENGTH here counts trailing spaces (LEN, which _functions rewrites, doesn't).
            length = exp.Anonymous(this="LENGTH", expressions=[before])
            matches = exp.RegexpFullMatch(this=text.copy(), expression=exp.Literal.string("(?s).*" + body))
            found = exp.Case(ifs=[exp.If(this=matches, true=length + exp.Literal.number(1))],
                             default=exp.Literal.number(0))
        node.replace(exp.Case(ifs=[exp.If(this=exp.Is(this=text.copy(), expression=exp.null()), true=exp.null())],
                              default=found))


def _like_regex(pattern: str, escape: str = "") -> str:
    """A T-SQL LIKE pattern as an RE2 expression for a whole-string match."""
    out, i = ["(?s)"], 0  # % and _ match a line break too
    while i < len(pattern):
        c = pattern[i]
        if escape and c == escape and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        if c == "[" and (found := _like_range(pattern, i + 1, escape)) is not None:
            text, i = found
            out.append(text)
            continue
        out.append(".*" if c == "%" else "." if c == "_" else re.escape(c))
        i += 1
    return "".join(out)


_NOTHING, _ANY = "[^\\x{0}-\\x{10FFFF}]", "[\\x{0}-\\x{10FFFF}]"


def _like_range(pattern: str, start: int, escape: str) -> tuple[str, int] | None:
    """The ``[...]`` that opens before ``start`` as an RE2 class, and where the pattern goes on; None
    when it isn't closed (the ``[`` is then an ordinary character). The escape character counts inside
    too, and a range written backwards (``[z-a]``) matches nothing, as in SQL Server."""
    chars: list[tuple[str, bool]] = []  # each character, and whether it was escaped
    i = start
    while i < len(pattern):
        c = pattern[i]
        if escape and c == escape and i + 1 < len(pattern):
            chars.append((pattern[i + 1], True))
            i += 2
            continue
        if c == "]" and chars:
            break
        chars.append((c, False))
        i += 1
    else:
        return None
    negate = len(chars) > 1 and chars[0] == ("^", False)
    if negate:
        chars = chars[1:]
    parts: list[str] = []
    k = 0
    while k < len(chars):
        if k + 2 < len(chars) and chars[k + 1] == ("-", False):
            low, high = chars[k][0], chars[k + 2][0]
            if low <= high:
                parts.append(_in_class(low) + "-" + _in_class(high))
            k += 3
        else:
            parts.append(_in_class(chars[k][0]))
            k += 1
    if not parts:  # only backwards ranges
        return (_ANY if negate else _NOTHING), i + 1
    return "[" + ("^" if negate else "") + "".join(parts) + "]", i + 1


def _in_class(ch: str) -> str:
    return "\\" + ch if ch in "\\[]^-" else ch


_COMPARISONS = (exp.EQ, exp.NEQ, exp.LT, exp.LTE, exp.GT, exp.GTE, exp.In, exp.Like, exp.Between)
_PADDED_NOTE = ("Couldn't tell the types in some comparisons, so they are done as DuckDB does them: T-SQL ignores "
                "trailing spaces when it compares text ('a' = 'a  ', and 'a  ' LIKE 'a'), and here they count.")
_TOP = "\U0010ffff"  # the last character: 'ab ' and then it sorts after 'ab', any spaces, and anything after them


def _padded(here: list[exp.Expression], there: list[exp.Expression]) -> list[str]:
    """T-SQL compares text as if the shorter side were padded with spaces (ANSI padding), so
    ``'a' = 'a  '`` is true, in ``=``, ``<>``, ``<`` and the rest and in ``IN``; DuckDB compares exactly.
    Where both sides are known to be text, trailing spaces are taken off first. ``GROUP BY``,
    ``DISTINCT``, ``UNION`` and ``JOIN ... USING`` still keep 'a' and 'a ' apart (docs/local-data.md)."""
    if len(here) != len(there):
        return [_PADDED_NOTE] if here else []
    unsure = False
    for node, info in zip(here, there, strict=True):
        if isinstance(node, exp.Like):
            if _is(info.this.type, _TEXT):
                _like_padded(node)
            elif _unknown(info.this.type) and _is(info.expression.type, _TEXT):
                unsure = True  # as for =: a text pattern on a value whose type can't be told
            continue
        if isinstance(node, exp.Between):
            if _text_against_dates(node, info, ["this", "low", "high"]) or \
                    _text_against_numbers(node, info, ["this", "low", "high"]):
                continue
            sides = [info.this, info.args["low"], info.args["high"]]
            if all(_is(v.type, _TEXT) for v in sides):
                for key in ("this", "low", "high"):
                    node.set(key, _rtrim(node.args[key]))
            elif any(_is(v.type, _TEXT) for v in sides) and any(_unknown(v.type) for v in sides):
                unsure = True
            continue
        if isinstance(node, exp.In) and info.args.get("query") is not None:
            unsure |= _padded_subquery(node, node, "query", info.this, info.args["query"])
            continue
        if isinstance(node, exp.In):
            if not info.expressions:
                continue
            sides = [info.this, *info.expressions]
            if _text_against_dates(node, info, ["this"], listed=True) or \
                    _text_against_numbers(node, info, ["this"], listed=True):
                continue
            if all(_is(v.type, _TEXT) for v in sides):
                node.set("this", _rtrim(node.this))
                node.set("expressions", [_rtrim(v) for v in node.expressions])
            elif any(_is(v.type, _TEXT) for v in sides) and any(_unknown(v.type) for v in sides):
                unsure = True
            continue
        if isinstance(node.expression, (exp.Any, exp.All)) and isinstance(node.expression.this, exp.Query):
            if not isinstance(node.expression.this, exp.Subquery):  # sqlglot reads ALL (SELECT ...) as a bare Select
                node.expression.set("this", exp.Subquery(this=node.expression.this))
            unsure |= _padded_subquery(node, node.expression, "this", info.this, info.expression.this)
            continue
        a, b = info.this.type, info.expression.type
        if _text_against_dates(node, info, ["this", "expression"]) or \
                _text_against_numbers(node, info, ["this", "expression"]):
            continue
        if _is(a, _TEXT) and _is(b, _TEXT):
            if isinstance(node, exp.EQ) and _column_and_text(node):
                _padded_equal(node)
            else:
                node.set("this", _rtrim(node.this))
                node.set("expression", _rtrim(node.expression))
        elif (_is(a, _TEXT) or _is(b, _TEXT)) and (_unknown(a) or _unknown(b)):
            unsure = True
    return [_PADDED_NOTE] if unsure else []


_GROUPED_NOTE = ("T-SQL counts text that differs only in trailing spaces ('a' and 'a  ') as one value in GROUP BY, "
                 "DISTINCT, UNION, INTERSECT and EXCEPT, and here they stay apart. If the text can end in spaces, "
                 "group on RTRIM(...) to get T-SQL's groups.")


def _grouped_text(typed: exp.Expression, tree: exp.Expression | None = None, schema: Any = None,
                  trimmed: set[int] | None = None) -> list[str]:
    """T-SQL's padding also makes ``'a'`` and ``'a  '`` one group, one distinct value and one row of a
    ``UNION``; here they are two. That isn't rewritten (T-SQL shows either one), so a query that groups
    text says so (WR-210). Text already trimmed with RTRIM, and a literal without trailing spaces, can't
    differ. The typed copy keeps its stars (it lines up with the tree node for node), so a star in a grouped
    list (``SELECT DISTINCT *``, a UNION of ``SELECT *``) is read again from a copy of ``tree`` with its stars
    expanded."""
    def risky(node: exp.Expression) -> bool:
        if isinstance(node, exp.Alias):
            node = node.this
        if isinstance(node, (exp.Trim, exp.Literal)) or (isinstance(node, exp.Anonymous) and node.name.upper() == "RTRIM"):
            return isinstance(node, exp.Literal) and node.is_string and node.name.endswith(" ")
        return _is(node.type, _TEXT)
    sets: list[list[Any]] = []
    for node in typed.find_all(exp.Group, exp.Distinct, exp.SetOperation):
        if trimmed and id(node) in trimmed:
            continue  # WR-803: grouped on RTRIM already
        if isinstance(node, exp.SetOperation):
            if node.args.get("distinct") is False:
                continue  # UNION ALL keeps every row anyway
            sets += [side.selects for side in (node.left, node.right) if isinstance(side, exp.Query)]
        elif isinstance(node, exp.Distinct) and isinstance(node.parent, exp.Count):
            continue  # COUNT(DISTINCT text) counts RTRIM(text): _collated
        elif isinstance(node, exp.Distinct) and not node.expressions and isinstance(node.parent, exp.Select):
            sets.append(node.parent.selects)  # SELECT DISTINCT: its columns
        else:
            sets.append(node.expressions)
            if isinstance(node, exp.Group):  # ROLLUP, CUBE and GROUPING SETS keep theirs apart too (WR-1112)
                items = [*node.expressions, *(i for k in ("rollup", "cube", "grouping_sets") for i in node.args.get(k) or [])]
                sets += [list(item.find_all(exp.Column)) for item in items if isinstance(item, _GROUPING_SHAPES)]
    if any(risky(e) for exprs in sets for e in exprs):
        return [_GROUPED_NOTE]
    starred = any(isinstance(e, exp.Star) or (isinstance(e, exp.Column) and isinstance(e.this, exp.Star))
                  for exprs in sets for e in exprs)
    if not starred or tree is None:
        return []
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify
    try:
        expanded = annotate_types(qualify(tree.copy(), schema=schema, dialect="duckdb", db="dbo",
                                          validate_qualify_columns=False, quote_identifiers=False, identify=False),
                                  schema=schema, dialect="duckdb")
    except SqlglotError:
        return []
    return _grouped_text(expanded)


def _trimmed_groups(tree: exp.Expression, typed: exp.Expression) -> set[int]:
    """WR-803: ``GROUP BY`` and ``SELECT DISTINCT`` of a text column make 'abc' and 'abc ' one group in T-SQL, as
    its comparisons do (trailing spaces don't count). A plain text column is grouped on RTRIM(column) here, and
    where the query shows the column outside an aggregate it shows MIN(column): one of the group's own values,
    which is what T-SQL shows (it doesn't say which). A SELECT DISTINCT becomes a GROUP BY of its columns. Left as
    written, with _GROUPED_NOTE, are a group on anything but a plain column, ROLLUP, CUBE and GROUPING SETS, a
    query with a window function, DISTINCT ON, and UNION, INTERSECT and EXCEPT. Returns the typed copy's GROUP and
    DISTINCT nodes it rewrote."""
    done: set[int] = set()
    selects, infos = _in_order(tree, (exp.Select,)), _in_order(typed, (exp.Select,))
    if len(selects) != len(infos):
        return done
    for select, info in reversed(list(zip(selects, infos, strict=True))):  # inner first
        if any(w.find_ancestor(exp.Select) is select for w in select.find_all(exp.Window, exp.Grouping,
                                                                                exp.GroupingId)):
            continue  # GROUPING(s) names the group as written
        group, distinct = select.args.get("group"), select.args.get("distinct")
        if group is not None and distinct is None:
            if any(group.args.get(k) for k in ("rollup", "cube", "grouping_sets", "totals")) \
                    or any(isinstance(g, _GROUPING_SHAPES) for g in group.expressions):  # sqlglot 30 keeps them here
                continue
            pairs = list(zip(group.expressions, info.args["group"].expressions, strict=False))
            if len(pairs) != len(group.expressions):
                continue
            texts = [g for g, i in pairs if _is(i.type, _TEXT)]
            if not texts or not all(isinstance(g, exp.Column) for g in texts) or _named_in_a_subquery(select, texts):
                continue
            _shown_as_min(select, texts)
            for column in texts:
                column.replace(_rtrim(column.copy()))
            done.add(id(info.args["group"]))
        elif distinct is not None and group is None and not distinct.args.get("on") \
                and select.args.get("having") is None:
            shown = [e.this if isinstance(e, exp.Alias) else e for e in select.expressions]
            kinds = [e.this.type if isinstance(e, exp.Alias) else e.type for e in info.expressions]
            if len(kinds) != len(shown) or not all(isinstance(c, exp.Column) and not isinstance(c.this, exp.Star)
                                                   for c in shown):
                continue
            texts = [c for c, k in zip(shown, kinds, strict=True) if _is(k, _TEXT)]
            if not texts:
                continue
            keys = [_rtrim(c.copy()) if c in texts else c.copy() for c in shown]
            _shown_as_min(select, texts)
            select.set("distinct", None)
            select.set("group", exp.Group(expressions=keys))
            done.add(id(info.args["distinct"]))
    return done


_GROUPING_SHAPES = (exp.Rollup, exp.Cube, exp.GroupingSets)


def _named_in_a_subquery(select: exp.Expression, columns: list[exp.Expression]) -> bool:
    """Whether a subquery in ``select``'s list, HAVING or ORDER BY names one of ``columns`` (by name, whichever table):
    a correlated reference to a grouped column can't follow the group onto RTRIM(column), so that query is left as
    written, with _GROUPED_NOTE."""
    names = {c.name.lower() for c in columns}
    parts = [*select.expressions, *(select.args[k] for k in ("having", "order") if select.args.get(k) is not None)]
    return any(c.name.lower() in names for part in parts for sub in part.find_all(exp.Select) if sub is not select
               for c in sub.find_all(exp.Column))


def _trimmed_set_plan(tree: exp.Expression, typed: exp.Expression) -> list[tuple[exp.Expression, exp.Expression, set[int]]]:
    """WR-1112: the UNION, INTERSECT and EXCEPT (not UNION ALL) that ``_trim_set_operations`` rewrites, each with its
    typed copy and the positions of its text columns. Left as written, with _GROUPED_NOTE: one with a star, with
    sides of different widths, or with no text column."""
    here, there = _in_order(tree, (exp.SetOperation,)), _in_order(typed, (exp.SetOperation,))
    if len(here) != len(there):
        return []
    plan = []
    for node, info in zip(here, there, strict=True):
        if node.args.get("distinct") is False:
            continue
        leaves, typed_leaves = _set_leaves(node), _set_leaves(info)
        if not leaves or not typed_leaves or len(leaves) != len(typed_leaves):
            continue
        widths = {len(leaf.expressions) for leaf in leaves + typed_leaves}
        if len(widths) != 1 or any(p.is_star for leaf in leaves for p in leaf.expressions):
            continue
        root: exp.Expr = info  # the outermost set operation types every column (_set_operation_types), an inner one too
        while isinstance(root.parent, exp.SetOperation) or isinstance(root.parent, exp.Subquery) and isinstance(
                root.parent.parent, exp.SetOperation):
            root = root.parent if isinstance(root.parent, exp.SetOperation) else cast(exp.Expr, root.parent.parent)
        root_leaves = _set_leaves(root) or typed_leaves
        width = widths.pop()
        if any(len(leaf.expressions) != width for leaf in root_leaves):
            continue
        texts = {i for i in range(width) if _all_text([leaf.expressions[i].type for leaf in root_leaves])}
        if texts:
            plan.append((node, info, texts))
    return plan


def _all_text(kinds: list[exp.DataType | None]) -> bool:
    """A set operation's column that stays text: some text, and nothing but text and NULL. With a number or a date
    T-SQL converts the text to it (_set_operation_types), and a type that can't be told is left alone."""
    known = [k for k in kinds if not (k is not None and k.this == exp.DataType.Type.NULL)]
    return any(_is(k, _TEXT) for k in known) and all(_is(k, _TEXT) for k in known)


def _trim_set_operations(plan: list[tuple[exp.Expression, exp.Expression, set[int]]]) -> None:
    """WR-1112: trailing spaces don't count in a UNION's, INTERSECT's or EXCEPT's text columns, as in T-SQL's
    comparisons: 'ab' in a char(5) column and 'ab' in a char(8) one are one row. DuckDB compared the padded values.
    Inner first, each becomes a SELECT grouped on RTRIM of its text columns, showing MAX of each (one of the group's
    own values, the longest padding: T-SQL shows either):
    - ``A UNION B``: of ``A UNION ALL B``;
    - ``A INTERSECT B`` and ``A EXCEPT B``: of A's rows with (or without) a row of B equal to it, RTRIM on text and
      NULL equal to NULL, as a set operation compares.
    The sides themselves move into the new query (not copies), so the rewrites already made in them stay."""
    for node, _, texts in reversed(plan):
        _trim_set_operation(cast(exp.SetOperation, node), texts)


def _trim_set_operation(node: exp.SetOperation, texts: set[int]) -> None:
    """One of ``_trim_set_operations``."""
    leaves = _set_leaves(node)
    assert leaves is not None
    width = len(leaves[0].expressions)
    names = [e.alias_or_name or f"kf_set_{i}" for i, e in enumerate(leaves[0].expressions)]
    cols = [exp.to_identifier(f"kf_set_{i}") for i in range(width)]

    def key(i: int, table: str) -> exp.Expr:
        column = exp.column(cols[i].copy(), table=table)
        return _rtrim(column) if i in texts else column

    def side(query: exp.Expr, alias: str) -> exp.Subquery:
        body = query.this if isinstance(query, exp.Subquery) else query
        return exp.Subquery(this=body, alias=exp.TableAlias(this=exp.to_identifier(alias),
                                                            columns=[c.copy() for c in cols]))
    left, right = node.left, node.right
    if isinstance(node, exp.Union):
        source = side(exp.Union(this=left, expression=right, distinct=False), "kf_set")
        where = None
    else:
        source = side(left, "kf_set")
        match = exp.and_(*[exp.NullSafeEQ(this=key(i, "kf_set"), expression=key(i, "kf_other"))
                           for i in range(width)])
        other = exp.select(exp.Literal.number(1)).from_(side(right, "kf_other"), copy=False).where(match, copy=False)
        found = exp.Exists(this=other)
        where = found if isinstance(node, exp.Intersect) else exp.Not(this=found)
    shown = [exp.alias_(exp.Max(this=exp.column(cols[i].copy(), table="kf_set")) if i in texts
                        else exp.column(cols[i].copy(), table="kf_set"), names[i], quoted=True)
             for i in range(width)]
    query = exp.select(*shown).from_(source, copy=False)  # the sides themselves, not copies
    if where is not None:
        query = query.where(where, copy=False)
    query.set("group", exp.Group(expressions=[key(i, "kf_set") for i in range(width)]))
    for k in ("order", "limit", "offset", "with", "with_"):  # sqlglot keeps a WITH under "with_"
        if node.args.get(k) is not None:
            query.set(k, node.args[k])
    if node.parent is None:
        node.meta[_REPLACED_BY] = query  # the statement itself: _one takes the new one
    else:
        node.replace(query)


_REPLACED_BY = "kf_replaced_by"


def _shown_as_min(select: exp.Expression, columns: list[exp.Expression]) -> None:
    """Each reference to one of ``columns`` in ``select``'s list, HAVING and ORDER BY, outside an aggregate and
    outside a subquery, as MIN(column); a bare one keeps its name as an alias."""
    def key(c: exp.Expression) -> tuple[str, str]:
        return c.name.lower(), str(c.args.get("table") or "").lower()

    names = {key(c) for c in columns}
    bare = {c.name.lower() for c in columns}
    parts: list[exp.Expression] = list(select.expressions)
    for k in ("having", "order"):
        if select.args.get(k) is not None:
            parts.append(select.args[k])
    for part in parts:
        for ref in list(part.find_all(exp.Column)):
            if ref.find_ancestor(exp.Select) not in (select, None) or ref.find_ancestor(exp.AggFunc) is not None:
                continue
            if key(ref) not in names and not (not ref.table and ref.name.lower() in bare):
                continue
            least = exp.Min(this=ref.copy())
            if ref is part and ref.parent is select:
                ref.replace(exp.alias_(least, ref.name, quoted=ref.this.quoted))
            else:
                ref.replace(least)


def _like_padded(node: exp.Like) -> None:
    """``x LIKE p`` ignores the trailing spaces of ``x`` in T-SQL, any number of them (every character of ``p``
    counts): ``'abc  ' LIKE 'abc'``, ``'abc  ' LIKE 'abc_'`` and ``'abc  ' LIKE 'abc__'`` are all true, as a Fabric
    Warehouse answered in live run 11. So it matches when ``x`` does with none, some or all of its trailing spaces
    taken off (WR-210)."""
    if isinstance(node.this, exp.Literal) and node.this.is_string and not node.this.name.endswith(" "):
        return
    whole: exp.Expression = node.parent if isinstance(node.parent, exp.Escape) else node
    negate = bool(node.args.get("negate"))  # x NOT LIKE p: no form matches
    node.set("negate", None)
    text = node.this
    base = _rtrim(text.copy())
    one = whole.copy()
    like = one.this if isinstance(one, exp.Escape) else one
    like.set("this", exp.DPipe(this=base.copy(), expression=exp.Anonymous(this="REPEAT", expressions=[
        exp.Literal.string(" "), exp.cast(exp.column("kf_n"), "INT")])))
    spaces = exp.Sub(this=exp.Anonymous(this="LENGTH", expressions=[text.copy()]),
                     expression=exp.Anonymous(this="LENGTH", expressions=[base]))
    counts = exp.Anonymous(this="RANGE", expressions=[exp.Literal.number(0), exp.Add(
        this=spaces, expression=exp.Literal.number(1))])
    tried = exp.Anonymous(this="LIST_TRANSFORM", expressions=[
        counts, exp.Lambda(this=one, expressions=[exp.to_identifier("kf_n")])])
    any_form: exp.Expression = exp.Anonymous(this="LIST_BOOL_OR", expressions=[tried])
    whole.replace(exp.not_(any_form) if negate else any_form)


def _rtrim(node: exp.Expr) -> exp.Expr:
    if isinstance(node, exp.Literal) and node.is_string:
        return exp.Literal.string(node.name.rstrip(" "))
    # T-SQL takes off spaces only; DuckDB's RTRIM(x) also takes off other whitespace, such as a no-break space.
    # The node itself goes inside, not a copy (exp.func copies): a later pass that rewrites it, such as + on
    # text becoming ||, must find it in the tree, or its rewrite took the RTRIM's place (WR-246).
    return exp.Trim(this=node, expression=exp.Literal.string(" "), position="TRAILING")


def _column_and_text(node: exp.EQ) -> bool:
    sides = (node.this, node.expression)
    return any(isinstance(x, exp.Column) for x in sides) and any(isinstance(x, exp.Literal) and x.is_string
                                                                 for x in sides)


_CONVERTED = (_INTEGERS - {exp.DataType.Type.BIT}) | {exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT}


def _text_against_numbers(node: exp.Expression, info: exp.Expression, keys: list[str], listed: bool = False) -> bool:
    """Text compared with an integer or a float, converted to the number's type as T-SQL converts it (a number
    outranks text): ``0 = ''`` is true and ``2 = '1.5'`` is T-SQL's conversion error, where DuckDB stopped on ''
    and rounded '1.5' to 2. ``keys`` name the compared sides (with ``listed``, IN's list too). Whether any was."""
    sides: list[tuple[exp.Expression, exp.Expression, str | int]] = [(node, info, key) for key in keys]
    if listed:
        sides += [(node, typed, i) for i, typed in enumerate(info.expressions)]
    kinds = [(i.args[k] if isinstance(k, str) else i).type for _, i, k in sides]
    numbers = [k for k in kinds if k is not None and _is(k, _CONVERTED)]
    if not numbers or not any(_is(k, _TEXT) for k in kinds) or any(k is not None and not (
            _is(k, _TEXT) or _is(k, _NUMBERS)) for k in kinds):
        return False
    to = numbers[0]
    if any(not _is(k, _CONVERTED) and not _is(k, _TEXT) for k in kinds) or any(
            k is not None and k.this != to.this for k in numbers):
        return False  # a decimal, or numbers of two types: T-SQL's precedence picks one, left to DuckDB
    items = list(node.expressions) if listed else []
    for (_, _, key), kind in zip(sides, kinds, strict=True):
        if not _is(kind, _TEXT):
            continue
        if isinstance(key, str):
            _text_as_number(node, key, to)
        else:
            holder = exp.Paren(this=items[key].copy())
            _text_as_number(holder, "this", to)
            items[key] = holder.this
    if listed:
        node.set("expressions", items)
    return True


_DATE_KINDS = {exp.DataType.Type.DATE, exp.DataType.Type.DATETIME, exp.DataType.Type.DATETIME2,
               exp.DataType.Type.SMALLDATETIME, exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMP_S,
               exp.DataType.Type.TIMESTAMP_MS, exp.DataType.Type.TIMESTAMP_NS, exp.DataType.Type.TIMESTAMPNTZ}


def _text_against_dates(node: exp.Expression, info: exp.Expression, keys: list[str], listed: bool = False) -> bool:
    """WR-275: text compared with a date or a date and time is read as T-SQL reads it (a date outranks text):
    ``d >= '20240101'`` and ``d = '01/15/2024'`` compare with 2024-01-01 and 2024-01-15 (tsql_dates). Whether
    any side was."""
    sides: list[tuple[str | int, exp.Expression]] = [(key, info.args[key]) for key in keys]
    if listed:
        sides += list(enumerate(info.expressions))
    kinds = [typed.type for _, typed in sides]
    if not any(_is(k, _DATE_KINDS) for k in kinds) or not any(_is(k, _TEXT) for k in kinds):
        return False
    items = list(node.expressions) if listed else []
    for (key, _), kind in zip(sides, kinds, strict=True):
        if _is(kind, _TEXT):
            _text_as_date(node.args[key] if isinstance(key, str) else items[key])
    return True


def _text_as_date(value: exp.Expression) -> None:
    if isinstance(value, exp.Literal) and value.is_string:
        _text_date_literal(value)
    else:
        tsql_dates.column(value)


def _clock_kind(node: exp.Expression, kind: exp.DataType | None) -> str | None:
    """The T-SQL date type of a value with a date or time type: 'datetime', 'smalldatetime', 'datetime2', 'date'
    or 'time'; '' when it is a date and time whose type can't be told (datetime or datetime2), None when it isn't a
    date or time. A table's date and time column here is a datetime2 (a warehouse table holds no datetime)."""
    while isinstance(node, exp.Paren):
        node = node.this
    if kind is None:
        return None
    if (rounded := tsql_types.rounded_kind(node)) is not None:
        return rounded  # CONVERT's rewrite, through DuckDB SQL, made the datetime a TIMESTAMP
    t = exp.DataType.Type
    if kind.this in (t.DATETIME, t.SMALLDATETIME):
        return _SECONDS_DATETIMES[kind.this]
    if kind.this in (t.DATE, t.TIME, t.DATETIME2):
        return _date_type_name(kind)
    if kind.this not in _DATE_KINDS:
        return None
    if isinstance(node, exp.CurrentTimestamp):
        return "datetime2" if node.meta.get(_DATETIME2_CLOCK) else "datetime"  # GETDATE(), CURRENT_TIMESTAMP
    if isinstance(node, exp.Column):
        return "datetime2"
    return ""


def _whole_days(number: exp.Expression, kind: exp.DataType | None) -> exp.Expression:
    """``number`` days as an interval: whole for an integer, else to the microsecond (rounded as a datetime later)."""
    if _is(kind, _INTEGERS):
        return exp.Anonymous(this="TO_DAYS", expressions=[exp.cast(number, "INTEGER")])
    micro = exp.Round(this=exp.Mul(this=exp.paren(number, copy=False), expression=exp.Literal.number(86_400_000_000)))
    return exp.Anonymous(this="TO_MICROSECONDS", expressions=[exp.cast(micro, "BIGINT")])


_DATE_NUMBERS = _NUMBERS - _BITS


def _text_or_number_date(node: exp.Expression, info: exp.Expression) -> bool:
    """WR-275, for values whose types the query's columns tell: text from a column read as a date where T-SQL reads
    one (CAST, CONVERT with no style, and a date function's date), as tsql_dates reads it; a number cast to a
    datetime or smalldatetime, that many days after 1900-01-01; and a datetime + or - a number of days ("+
    (Addition)": "can also add a number, in days, to a date", ``@startdate + 1.25`` is 1.25 days later). T-SQL
    refuses a number with a datetime2, date or time, and so does this, in T-SQL's words. Whether it rewrote
    ``node``."""
    if isinstance(node, (exp.Cast, exp.TryCast)):
        to = node.args.get("to")
        if not isinstance(to, exp.DataType) or to.this not in tsql_dates.TARGETS:
            return False
        source = info.this.type
        if _is(source, _TEXT) and not isinstance(node.this, exp.Literal) and not node.meta.get(_STYLED):
            tsql_dates.column(node.this)
            return True
        if not _is(source, _DATE_NUMBERS):
            return False
        if to.this not in _SECONDS_DATETIMES:
            raise ValueError(f"{_NOT_YET}Explicit conversion from data type {_number_name(node.this, source)} to "
                             f"{_date_type_name(to)} is not allowed. T-SQL gives the same error. "
                             "For the date n days after 1900-01-01, use DATEADD(day, n, '1900-01-01').")
        base = exp.cast(exp.Literal.string("1900-01-01"), "TIMESTAMP")
        node.set("this", exp.Add(this=base, expression=_whole_days(node.this, source)))
        mark = node.parent
        if isinstance(mark, exp.Anonymous) and len(mark.expressions) == 4:  # tsql_types' rounding, which says why
            mark.expressions[3].replace(exp.Literal.string(
                f"Arithmetic overflow error converting expression to data type {_SECONDS_DATETIMES[to.this]}."))
        return True
    if isinstance(node, (exp.TsOrDsToDate, exp.TimeStrToTime, exp.DateAdd, exp.Extract, exp.TimestampTrunc)):
        key = "expression" if isinstance(node, exp.Extract) else "this"
        value = node.args.get(key)
        if value is not None and _is(info.args[key].type, _TEXT) and not isinstance(value, exp.Literal):
            read = tsql_dates.column(value)
            if isinstance(node, (exp.DateAdd, exp.Extract, exp.TimestampTrunc)):  # read as a datetime there
                stamp = exp.Cast(this=exp.Null(), to=exp.DataType.build("TIMESTAMP"))
                read.replace(stamp)
                stamp.set("this", read)
        return False
    if not isinstance(node, (exp.Add, exp.Sub)):
        return False
    a, b = info.this.type, info.expression.type
    clock_a, clock_b = _clock_kind(node.this, a), _clock_kind(node.expression, b)
    if clock_a is not None and _is(b, _NUMBERS | _BITS):
        clock, stamp, number, kind = clock_a, node.this, node.expression, b
    elif clock_b is not None and _is(a, _NUMBERS | _BITS):
        clock, stamp, number, kind = clock_b, node.expression, node.this, a
        if isinstance(node, exp.Sub):
            raise ValueError(f"{_NOT_YET}a number minus a date isn't carried yet. Write "
                             "DATEADD(day, -x, d), or d - x for a datetime d.")
    else:
        return False
    if clock in ("datetime2", "date", "time"):
        raise ValueError(f"{_NOT_YET}Operand type clash: {clock} is incompatible with {_number_name(number, kind)}. "
                         "T-SQL gives the same error. Use DATEADD(day, n, x).")
    if clock == "":
        raise ValueError(f"{_NOT_YET}{node.sql('tsql')} adds a number to a date and time whose type here can't be "
                         "told. T-SQL adds days to a datetime and refuses a datetime2. Use DATEADD(day, n, x) instead.")
    if _is(kind, _BITS):  # a bit is 0 or 1 day (bit converts to datetime implicitly); DuckDB's is a boolean
        number, kind = exp.cast(number, "INTEGER"), exp.DataType.build("INT")
    days = _whole_days(number, kind)
    new: exp.Expression = exp.Add(this=stamp, expression=days) if isinstance(node, exp.Add) else \
        exp.Sub(this=stamp, expression=days)
    node.replace(new)
    tsql_types.mark_rounded(new, exp.DataType(this=exp.DataType.Type[clock.upper()]),
                            f"Arithmetic overflow error converting expression to data type {clock}.")
    return True


_STYLED = "kf_styled"


def _padded_equal(node: exp.EQ) -> None:
    """``column = 'text'`` as a range on the column and then the exact test, so a file's row groups
    can still be skipped by their min and max (an RTRIM on the column alone reads them all)."""
    column, text = (node.this, node.expression) if isinstance(node.this, exp.Column) else (node.expression, node.this)
    value = text.name.rstrip(" ")
    low, high = exp.Literal.string(value), exp.Literal.string(value + " " + _TOP)
    node.replace(exp.paren(exp.and_(
        exp.GTE(this=column.copy(), expression=low), exp.LTE(this=column.copy(), expression=high),
        exp.EQ(this=_rtrim(column), expression=low.copy())), copy=False))


def _padded_subquery(node: exp.Expression, holder: exp.Expression, key: str, value: exp.Expression,
                     query: exp.Expression) -> bool:
    """``x IN (SELECT y ...)`` and ``x = ANY (SELECT y ...)`` compare as ``=`` does, without trailing spaces:
    the value and the subquery's one column are both taken through RTRIM when both are text. A subquery that is
    one SELECT has its column trimmed in place; a UNION is read from inside a FROM. True when it couldn't
    tell the types and one side is text."""
    inner = query.this if isinstance(query, exp.Subquery) else query
    selects = inner.selects if isinstance(inner, exp.Query) else []
    there = selects[0].type if len(selects) == 1 else None
    if not (_is(value.type, _TEXT) and _is(there, _TEXT)):
        return (_is(value.type, _TEXT) or _is(there, _TEXT)) and (_unknown(value.type) or _unknown(there))
    node.set("this", _rtrim(node.this))
    subquery = holder.args[key]
    body = subquery.this
    if isinstance(body, exp.Select) and len(body.expressions) == 1:
        column = body.expressions[0]
        if isinstance(column, exp.Alias):
            column.set("this", _rtrim(column.this))
        else:
            body.set("expressions", [_rtrim(column)])
    elif isinstance(body, exp.Query):
        subquery.set("this", exp.select(_rtrim(exp.column("kf_v", table="kf_in"))).from_(exp.Subquery(
            this=body, alias=exp.TableAlias(this=exp.to_identifier("kf_in"), columns=[exp.to_identifier("kf_v")]))))
    return False


_COLLATED = (exp.Window, exp.Order, exp.Nullif, exp.Case, exp.Count)
_SET_ORDER_NOTE = ("T-SQL counts text that differs only in trailing spaces ('a' and 'a  ') as equal, so in ORDER BY "
                   "text, then another column, the next column orders them. After a UNION, INTERSECT or EXCEPT, "
                   "here they stay in code point order ('a' before 'a  ') and the next column only breaks real "
                   "ties. Put the set operation in a FROM and order by RTRIM(...) to get T-SQL's order.")


def _collated(here: list[exp.Expression], there: list[exp.Expression], later: list[Callable[[], None]]) -> list[str]:
    """The rest of T-SQL's padding (WR-246): text that differs only in trailing spaces is one value to
    ``NULLIF``, a simple ``CASE x WHEN ...``, ``COUNT(DISTINCT ...)``, a window's ``PARTITION BY`` and
    ``ORDER BY`` (so ``RANK`` ties them, and ``ROW_NUMBER`` counts them as one partition), and a query's
    ``ORDER BY`` before its last key (``ORDER BY s, n`` orders 'a' and 'a ' by n). Where the text is known
    to be text, it is compared through RTRIM; the values shown stay as they are."""
    if len(here) != len(there):
        return []
    notes: list[str] = []
    for node, info in zip(here, there, strict=True):
        if isinstance(node, exp.Nullif):
            if _is(info.this.type, _TEXT) and _is(info.expression.type, _TEXT) and not _volatile(node.this):
                twin = node.this.copy()  # NULLIF's value is read twice: compared through RTRIM, and shown
                case = exp.Case(ifs=[exp.If(this=exp.EQ(this=_rtrim(twin), expression=_rtrim(node.expression)),
                                            true=exp.null())], default=node.this)
                node.replace(case)
                later.append(functools.partial(_again_default, twin, case))
        elif isinstance(node, exp.Case):
            if node.this is None or not _is(info.this.type, _TEXT):
                continue
            arms = [(arm, seen) for arm, seen in zip(node.args.get("ifs") or [], info.args.get("ifs") or [],
                                                     strict=False)]
            if len(arms) != len(info.args.get("ifs") or []) or not all(_is(seen.this.type, _TEXT) for _, seen in arms):
                continue
            node.set("this", _rtrim(node.this))
            for arm, _ in arms:
                arm.set("this", _rtrim(arm.this))
        elif isinstance(node, exp.Count):
            if isinstance(node.this, exp.Distinct) and len(node.this.expressions) == 1 \
                    and _is(info.this.expressions[0].type, _TEXT):
                node.this.set("expressions", [_rtrim(node.this.expressions[0])])
        elif isinstance(node, exp.Window):
            parts, seen = node.args.get("partition_by") or [], info.args.get("partition_by") or []
            if len(parts) == len(seen):
                node.set("partition_by", [_rtrim(p) if _is(s.type, _TEXT) else p
                                          for p, s in zip(parts, seen, strict=True)])
            order, typed_order = node.args.get("order"), info.args.get("order")
            if isinstance(order, exp.Order) and isinstance(typed_order, exp.Order):
                _trimmed_keys(order.expressions, typed_order.expressions, later)
        elif isinstance(node, exp.Order) and not isinstance(node.parent, exp.Window):
            keys, seen = node.expressions[:-1], info.expressions[:-1]  # the last key's ties are any order
            if isinstance(node.parent, exp.SetOperation):
                if any(_is(s.this.type, _TEXT) for s in seen):
                    notes.append(_SET_ORDER_NOTE)
            elif isinstance(node.parent, exp.Select):
                _trimmed_keys(keys, seen, later, node.parent)
    return notes


def _again(twin: exp.Expression, source: exp.Expression | None) -> None:
    """Make ``twin`` again from ``source``, now that the passes that rewrite ``source`` in place have run."""
    if source is not None and twin.parent is not None:
        twin.replace(source.copy())


def _again_default(twin: exp.Expression, case: exp.Case) -> None:
    _again(twin, case.args.get("default"))


def _again_shown(twin: exp.Expression, select: exp.Select, at: int) -> None:
    _again(twin, _shown(select, at))


def _trimmed_keys(keys: list[exp.Expression], seen: list[exp.Expression], later: list[Callable[[], None]],
                  select: exp.Select | None = None) -> None:
    """Order by RTRIM(key) for each key that is text. In a query's ORDER BY, a key that names an output column
    (``ORDER BY 2``, or its alias) is ordered by that column's expression, since RTRIM(alias) could read a
    table's column of the same name. A SELECT DISTINCT is left alone: DuckDB orders it only by its columns."""
    if len(keys) != len(seen) or (select is not None and select.args.get("distinct")):
        return
    for key, typed in zip(keys, seen, strict=True):
        if not isinstance(key, exp.Ordered) or not isinstance(typed, exp.Ordered):
            continue
        value, kind = key.this, typed.this.type
        if select is not None:
            named = _output_column(select, value)
            if named is not None:
                at, column = named
                if isinstance(column, exp.Star) or _has_window(column):
                    continue
                kind = _typed_select_column(typed, at) or column.type
                if _is(kind, _TEXT):
                    twin = (column.this if isinstance(column, exp.Alias) else column).copy()
                    key.set("this", _rtrim(twin))
                    later.append(functools.partial(_again_shown, twin, select, at))
                continue
            if isinstance(value, exp.Literal):
                continue
        if _is(kind, _TEXT):
            key.set("this", _rtrim(value))  # the key itself, not a copy, so the passes below still find it


def _shown(select: exp.Select, at: int) -> exp.Expression | None:
    """The expression of the select's column ``at``, without its alias."""
    columns = select.expressions
    if not 0 <= at < len(columns):
        return None
    return columns[at].this if isinstance(columns[at], exp.Alias) else columns[at]


def _output_column(select: exp.Select, key: exp.Expression) -> tuple[int, exp.Expression] | None:
    columns = select.expressions
    if isinstance(key, exp.Literal) and not key.is_string:
        at = int(key.name) - 1 if key.name.isdigit() else -1
        return (at, columns[at]) if 0 <= at < len(columns) else None
    if isinstance(key, exp.Column) and not key.table:
        for at, column in enumerate(columns):
            if isinstance(column, exp.Alias) and column.alias.lower() == key.name.lower():
                return at, column
    return None


def _has_window(node: exp.Expression) -> bool:
    return any(True for _ in node.find_all(exp.Window))


def _typed_select_column(typed: exp.Ordered, at: int) -> exp.DataType | None:
    order = typed.parent
    select = order.parent if order is not None else None
    if isinstance(select, exp.Select) and at < len(select.expressions):
        column = select.expressions[at]
        return column.this.type if isinstance(column, exp.Alias) else column.type
    return None


def _in_order(tree: exp.Expression, kinds: tuple) -> list[exp.Expression]:
    # Depth first: qualifying wraps columns in aliases, which moves nodes between levels but not in this order.
    return [n for n in tree.walk(bfs=False) if isinstance(n, kinds)]


def _is(kind: exp.DataType | None, group: set) -> bool:
    return kind is not None and kind.this in group


def _unknown(kind: exp.DataType | None) -> bool:
    return kind is None or kind.this in (exp.DataType.Type.UNKNOWN, exp.DataType.Type.NULL)


_ORDER_TYPE = "kf_order_type"


def _percentiles(tree: exp.Expression) -> None:
    """``PERCENTILE_CONT`` and ``PERCENTILE_DISC`` as T-SQL gives them.

    - ``PERCENTILE_CONT`` is a float in T-SQL. DuckDB kept a decimal's type, so 0.25 of 1.25, 2.50 and
      4.00 came back as 1.88, not 1.875: the values are made floats first.
    - With ``ORDER BY x DESC``, p counts from the largest value. DuckDB's windowed QUANTILE ignores the
      DESC and counted from the smallest, so the 0.25 percentile came back as the 0.75 one. Here the
      values are negated, so ascending order is T-SQL's descending one, and the answer is negated back:
      integers in a wider type, so the smallest one doesn't overflow, then returned to their own type."""
    for group in list(tree.find_all(exp.WithinGroup)):
        window = group.parent
        order_kind: exp.DataType | None = group.meta.get(_ORDER_TYPE)
        if isinstance(group.this, exp.PercentileCont) and not _unknown(order_kind) \
                and not _is(order_kind, _NUMBERS | _BITS):
            # WR-281: "The expression must evaluate to an exact or approximate numeric type" (percentile-cont-...)
            raise ValueError("PERCENTILE_CONT takes numbers only in its WITHIN GROUP (ORDER BY ...), as in T-SQL. "
                             "Use PERCENTILE_DISC for text or dates.")
        if not (isinstance(group.this, (exp.PercentileCont, exp.PercentileDisc)) and isinstance(window, exp.Window)
                and window.this is group and isinstance(group.expression, exp.Order)
                and len(group.expression.expressions) == 1):
            continue
        ordered = group.expression.expressions[0]
        cont = isinstance(group.this, exp.PercentileCont)
        if cont:
            ordered.set("this", exp.Cast(this=ordered.this, to=exp.DataType.build("DOUBLE")))
        if not ordered.args.get("desc"):
            continue
        kind: exp.DataType | None = group.meta.get(_ORDER_TYPE)
        if not cont and not _unknown(kind) and (not _is(kind, _NUMBERS) or _is(kind, {exp.DataType.Type.BIT})):
            raise ValueError(_NOT_YET + "PERCENTILE_DISC with ORDER BY ... DESC on a value that isn't a number "
                             "isn't mapped yet. Run it in a Fabric Warehouse.")
        value = ordered.this
        if not cont and _is(kind, _INTEGERS):
            value = exp.Cast(this=value, to=exp.DataType.build("HUGEINT"))
        ordered.set("this", exp.Neg(this=exp.paren(value, copy=False)))
        ordered.set("desc", False)
        ordered.set("nulls_first", True)
        answer: exp.Expression = exp.Neg(this=exp.paren(window.copy(), copy=False))
        if not cont and _is(kind, _INTEGERS):
            assert kind is not None
            answer = exp.Cast(this=answer, to=kind.copy())
        window.replace(answer)


_OPERATORS: dict[type[exp.Expression], str] = {exp.Min: "min", exp.Max: "max", exp.Sum: "sum", exp.Avg: "avg"}


def _operand(info: exp.Expression) -> exp.Expression:
    """An aggregate's value, inside its DISTINCT or a WITHIN GROUP's ORDER BY."""
    value = info.this
    if isinstance(value, exp.Distinct) and value.expressions:
        return value.expressions[0]
    return value.this if isinstance(value, exp.Order) else value


def _aggregate_operand(node: exp.Expression, info: exp.Expression) -> None:
    """WR-281: MIN, MAX, SUM and AVG of a bit are T-SQL's error 8117 (min-transact-sql: "not with bit columns"),
    where DuckDB gave False and True, and SUM a text '2'; SUM and AVG take numbers only (sum-transact-sql,
    avg-transact-sql), where DuckDB stopped with its own binder error."""
    kind = _operand(info).type
    operator = _OPERATORS[type(node)]
    if _is(kind, _BITS):
        raise ValueError(f"Operand data type bit is invalid for {operator} operator.")
    if operator in ("sum", "avg") and (_is(kind, _TEXT) or _is(kind, _TEMPORAL)):
        what = "text" if _is(kind, _TEXT) else "a date or time"
        raise ValueError(f"{operator.upper()} takes numbers only, as in T-SQL, and here its value is {what}. "
                         "CAST it to a number first.")


_TEMPORAL = set(exp.DataType.TEMPORAL_TYPES)
_LAG_NEGATIVE = "The offset of {} can't be a negative value, as in T-SQL. Use {} to look the other way."


def _lag_types(node: exp.Lag | exp.Lead, info: exp.Expression) -> None:
    """WR-281: LAG and LEAD as lag-transact-sql has them.

    - The answer has the type of the value, so a default is converted to it: LAG(int_column, 1, 2.5) is 2, cut toward
      zero as T-SQL converts a decimal to an int. DuckDB rounded it to 3.
    - The offset is converted to bigint (1.7 is 1; DuckDB rounded it to 2), and can't be negative: a negative
      offset worked out as the query runs is an error, where DuckDB looked the other way."""
    kind, default = info.this.type, node.args.get("default")
    typed_default = info.args.get("default")
    if default is not None and typed_default is not None and _is(kind, _INTEGERS - _BITS) \
            and _is(typed_default.type, _NUMBERS) and not _is(typed_default.type, _INTEGERS):
        assert kind is not None
        node.set("default", exp.Cast(this=exp.Trunc(this=default.copy()), to=kind.copy()))
    offset, typed_offset = node.args.get("offset"), info.args.get("offset")
    if offset is None or typed_offset is None or tsql_windows.written_number(offset):
        return
    if _is(typed_offset.type, _NUMBERS) and not _is(typed_offset.type, _INTEGERS):
        offset = exp.Cast(this=exp.Trunc(this=offset.copy()), to=exp.DataType.build("BIGINT"))
    message = _LAG_NEGATIVE.format(*(("LAG", "LEAD") if isinstance(node, exp.Lag) else ("LEAD", "LAG")))

    def build(v: exp.Expression) -> exp.Expression:
        return exp.Case(ifs=[exp.If(this=exp.LT(this=v, expression=exp.Literal.number(0)),
                                    true=exp.Anonymous(this="ERROR", expressions=[exp.Literal.string(message)]))],
                        default=v.copy())
    node.set("offset", _once([offset], build))


def _string_agg_text(node: exp.GroupConcat, info: exp.Expression) -> None:
    """WR-281: STRING_AGG converts each value to text as T-SQL converts it (string-agg-transact-sql): a float in
    style 0 (3, not DuckDB's 3.0) and a bit as 1 or 0 (not true). A date and time's text is refused by name, since
    datetime and datetime2 write it differently and a column's type here doesn't tell them apart."""
    value = node.this.this if isinstance(node.this, exp.Order) else node.this
    kind = _operand(info).type
    if _is(kind, _FLOATS) and not _written_decimal(value):
        value.replace(_float_text(value.copy()))
    elif _is(kind, _BITS):
        value.replace(_bit_text(value.copy()))
    elif _is(kind, _TEMPORAL) and not _is(kind, {exp.DataType.Type.DATE}):
        raise ValueError(_NOT_YET + "STRING_AGG of a time or a date with a time isn't mapped yet. CONVERT each "
                         "value to text with a style first, as in STRING_AGG(CONVERT(VARCHAR(30), d, 126), ',').")


_SPREADS = {"VAR": exp.Variance, "VARP": exp.VariancePop, "STDEVP": exp.StddevPop}


def _functions(tree: exp.Expression) -> None:
    for trim in tree.find_all(exp.Trim):
        if trim.args.get("expression") is None:  # RTRIM, LTRIM and TRIM take off spaces only, as in T-SQL
            trim.set("expression", exp.Literal.string(" "))
    for kind in tree.find_all(exp.DataType):
        if kind.this == exp.DataType.Type.DOUBLE and kind.expressions:
            # FLOAT(n): 4 bytes up to 24 bits of mantissa, 8 from 25 to 53, as SQL Server stores it.
            bits = kind.expressions[0].this
            if not (isinstance(bits, exp.Literal) and bits.is_int and 1 <= int(bits.name) <= 53):
                raise ValueError("FLOAT(n) takes a whole number from 1 to 53.")
            small = int(bits.name) <= 24
            kind.set("this", exp.DataType.Type.FLOAT if small else exp.DataType.Type.DOUBLE)
            kind.set("expressions", [])
        # NVARCHAR(MAX) and VARBINARY(MAX): DuckDB's types have no limit and take no MAX.
        if any(isinstance(p.this, exp.Var) and p.this.name.upper() == "MAX" for p in kind.expressions
               if isinstance(p, exp.DataTypeParam)):
            kind.set("expressions", [])
    for join in tree.find_all(exp.Join):
        # CROSS / OUTER APPLY come out as a LATERAL join, which DuckDB wants an ON for.
        apply = join.this.args.get("cross_apply") if isinstance(join.this, exp.Lateral) else None
        if apply is not None:
            join.this.set("cross_apply", None)
            join.set("side", None if apply else "LEFT")
            join.set("on", exp.true())
    for node in list(tree.find_all(exp.Length, exp.Extract, exp.CurrentTimestamp, exp.Anonymous, exp.DateDiff,
                                   exp.DateAdd, exp.TimestampTrunc)):
        if isinstance(node, exp.DateDiff):
            part = _datepart(node, "DATEDIFF")
            if part == "WEEK":
                _sunday_weeks(node)
            elif part == "ISO_WEEK":
                _sunday_weeks(node, shift=0)
            elif not node.args.get("big_int"):
                _int_datediff(node)
        elif isinstance(node, exp.DateAdd):
            _datepart(node, "DATEADD")
        elif isinstance(node, exp.TimestampTrunc):
            if _datepart(node, "DATETRUNC") == "WEEK":
                _sunday_week_start(node)
        elif isinstance(node, exp.Length):
            # LEN doesn't count trailing spaces.
            node.set("this", _rtrim(node.this))
        elif isinstance(node, exp.Extract):
            unit = node.this.name.upper()
            if isinstance(node.expression, exp.Literal) and node.expression.is_string:
                node.set("expression", exp.cast(node.expression, "TIMESTAMP"))  # T-SQL reads the text as a datetime
            day = node.expression
            if unit in ("MILLISECOND", "MICROSECOND"):  # within the second, as T-SQL counts them (DuckDB adds the seconds)
                node.replace(exp.paren(exp.Mod(this=node.copy(), expression=exp.Literal.number(
                    1000 if unit == "MILLISECOND" else 1_000_000)), copy=False))
            elif unit in ("DAYOFWEEK", "DW", "WEEKDAY"):  # Sunday = 1 (DATEFIRST 7)
                node.replace(exp.paren(exp.func("DAYOFWEEK", day) + 1, copy=False))
            elif unit in ("WEEK", "WK", "WW"):  # 1 January is in week 1; weeks start on Sunday
                sunday_first = exp.EQ(this=exp.func("DAYOFWEEK", exp.func("DATE_TRUNC", exp.Literal.string("year"),
                                                                          day.copy())),
                                      expression=exp.Literal.number(0))
                node.replace(exp.paren(
                    exp.cast(exp.func("STRFTIME", day, exp.Literal.string("%U")), "INT")
                    + exp.Case(ifs=[exp.If(this=sunday_first, true=exp.Literal.number(0))],
                               default=exp.Literal.number(1)), copy=False))
        elif isinstance(node, exp.Anonymous) and node.name.upper() in _SPREADS and len(node.expressions) == 1:
            # VAR is the sample variance, VARP the population's, STDEVP the population's standard deviation
            # (STDEV is read as the sample's already). DuckDB has none of these names.
            node.replace(_SPREADS[node.name.upper()](this=node.expressions[0]))
        elif isinstance(node, exp.CurrentTimestamp) or (
                isinstance(node, exp.Anonymous) and node.name.upper() in ("GETUTCDATE", "SYSUTCDATETIME")):
            # A Fabric Warehouse's clock is UTC, and GETDATE() has no time zone. The project runs in UTC.
            node.replace(exp.cast(exp.CurrentTimestamp(), "TIMESTAMP"))


_NOT_YET = "This T-SQL can't be run on the local engine: "

_TOO_DEEP = (_NOT_YET + "the query nests calls or brackets too deeply to translate. Take the inner part out into a "
             "CTE, a subquery or a variable.")


def _gaps(tree: exp.Expression) -> None:
    """T-SQL functions DuckDB doesn't have, written as DuckDB SQL that gives T-SQL's answer; or, where
    that can't be done faithfully yet, refused with a message that says so (not DuckDB's own error)."""
    for kind in list(tree.find_all(exp.DataType)):
        if kind.this == exp.DataType.Type.BIT:  # DuckDB's BIT is a bit string: CAST(1 AS BIT) was 32 characters
            kind.replace(exp.DataType.build("BOOLEAN"))
    for node in list(tree.find_all(exp.Cast, exp.TryCast)):
        to, value = node.to, node.this
        if to.this == exp.DataType.Type.BOOLEAN and isinstance(value, exp.Literal) and value.is_string:
            text = value.name.strip().upper()
            if text in ("TRUE", "FALSE"):  # T-SQL converts 'true' and 'false', and numbers written as text
                node.replace(exp.Boolean(this=text == "TRUE"))
            else:
                inner = exp.TryCast if isinstance(node, exp.TryCast) else exp.Cast
                node.set("this", inner(this=value, to=exp.DataType.build("DECIMAL(38, 10)")))
    if any(True for _ in tree.find_all(exp.OpenJSON)):
        raise ValueError(_NOT_YET + "OPENJSON isn't mapped yet. JSON_VALUE and JSON_QUERY read one value or object "
                         "from JSON text.")
    _refused_by_name(tree)
    for rounded in list(tree.find_all(exp.Round)):
        mode = rounded.args.get("truncate")
        if mode is None:
            continue
        if not (isinstance(mode, exp.Literal) and not mode.is_string):
            raise ValueError(_NOT_YET + "ROUND's third argument has to be a number written in the query.")
        rounded.set("truncate", None)
        if mode.name not in ("0", "0.0"):  # ROUND(x, n, 1): cut, not round
            rounded.replace(exp.Anonymous(this="TRUNC", expressions=[rounded.this, rounded.args.get("decimals")
                                                                  or exp.Literal.number(0)]))
    if any(True for _ in tree.find_all(tsql_format.TsqlFormat)):  # _types couldn't tell the value's type
        raise ValueError(_NOT_YET + "FORMAT needs to know its value's type, and here it can't be told. "
                         "CAST the value to DATETIME2, DATE or DECIMAL.")
    for limit in list(tree.find_all(exp.Limit)):
        options = limit.args.get("limit_options")
        if options is not None and options.args.get("with_ties"):
            _with_ties(limit)
    for call in reversed(list(tree.find_all(exp.Anonymous))):  # inner first: an outer call copies its argument
        if call.name.upper() == "ISNUMERIC" and len(call.expressions) == 1:
            call.replace(_once([call.expressions[0]], _isnumeric))
    for call in list(tree.find_all(exp.Anonymous)):
        name = call.name.upper()
        args = call.expressions
        if name == "CHOOSE" and len(args) >= 2:
            call.replace(exp.Case(this=args[0], ifs=[exp.If(this=exp.Literal.number(i), true=a)
                                                     for i, a in enumerate(args[1:], 1)]))
        elif name == "DATALENGTH" and len(args) == 1:
            call.replace(_datalength(args[0]))
        elif name == "STRING_SPLIT":
            _string_split(call)
        elif name == "QUOTENAME" and 1 <= len(args) <= 2:
            call.replace(_quotename(args))
        elif name == "STR" and 1 <= len(args) <= 3:
            call.replace(_str(args))


# ISNUMERIC (WR-265), as RE2 patterns on the text. The rules are SQL Server's as reported for each character in
# Jeff Moden's "Why doesn't ISNUMERIC work correctly?" (SQLServerCentral, with the per-character table in its forum)
# and Microsoft's money page for the currency symbols: before the value spaces, tabs, line feeds and carriage
# returns; after it spaces, vertical tabs, form feeds and non-breaking spaces ('1' + a tab is 0); a currency
# symbol or a sign, then digits with commas anywhere before the decimal point ('1,2,3' is 1); or a float with an
# exponent written e or d ('1d5' is 1, 'e5' and '1e' are 0); or alone one currency symbol, '+', '-', '.' or ',',
# or one tab, line feed, vertical tab, form feed, carriage return or non-breaking space. '' and spaces are 0.
_ISNUM_CURRENCY = (r"[$\\\x{A2}-\x{A5}\x{9F2}\x{9F3}\x{E3F}\x{17DB}\x{20A0}-\x{20B1}\x{FDFC}\x{FE69}\x{FF04}"
                   r"\x{FFE0}\x{FFE1}\x{FFE5}\x{FFE6}]")
_ISNUM_BEFORE = r"[ \t\n\r]*"
_ISNUM_AFTER = r"[ \x{0B}\x{0C}\x{A0}]*"
_ISNUM_SPACES = r"[ \t\n\r\x{0B}\x{0C}\x{A0}]"
_ISNUM_DIGITS = r"(?:[0-9,]*[0-9][0-9,]*(?:\.[0-9]*)?|[0-9,]*\.[0-9]+)"
_ISNUM_FLOAT = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)[eEdD][+-]?[0-9]+"
_ISNUM_MARKS = f"(?:{_ISNUM_CURRENCY}|[+-]|{_ISNUM_CURRENCY}[+-]|[+-]{_ISNUM_CURRENCY})"
_ISNUM_YES = (f"{_ISNUM_BEFORE}(?:(?:{_ISNUM_CURRENCY}|[+-])?{_ISNUM_DIGITS}|[+-]?{_ISNUM_FLOAT}){_ISNUM_AFTER}"
              f"|{_ISNUM_CURRENCY}|[+.,-]|[\\t\\n\\x{{0B}}\\x{{0C}}\\r\\x{{A0}}]")
# What no source gives SQL Server's answer for: refused when a row has it, rather than guessed.
_ISNUM_UNSURE = "|".join([
    f"{_ISNUM_SPACES}*[\\t\\n\\r\\x{{0B}}\\x{{0C}}\\x{{A0}}]{_ISNUM_SPACES}*",  # more than one, with a tab or line break
    f"{_ISNUM_BEFORE}(?:{_ISNUM_CURRENCY}[+-]?[.,]*|[+-]{_ISNUM_CURRENCY}?[.,]*|[.,]+){_ISNUM_AFTER}",  # no digits
    f"{_ISNUM_BEFORE}(?:{_ISNUM_CURRENCY}[+-]|[+-]{_ISNUM_CURRENCY}){_ISNUM_DIGITS}{_ISNUM_AFTER}",  # '$-1', '-$1'
    f"{_ISNUM_BEFORE}{_ISNUM_MARKS} +(?:{_ISNUM_DIGITS}|{_ISNUM_FLOAT}){_ISNUM_AFTER}",  # '- 1', '$ 1'
    f"{_ISNUM_BEFORE}{_ISNUM_MARKS}?[0-9,]*\\.[0-9,]*,[0-9,]*{_ISNUM_AFTER}",  # a comma after the point
    f"{_ISNUM_BEFORE}{_ISNUM_MARKS}?(?:[0-9,]+\\.?[0-9,]*|[0-9,]*\\.[0-9,]+)[eEdD][+-]?[0-9]+{_ISNUM_AFTER}",  # '1,000e5'
])
_ISNUM_NUMBERS = r"(?:U?(?:TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT)|DECIMAL\(.*\)|DOUBLE|FLOAT|BOOLEAN)"
_ISNUM_TIMES = r"(?:DATE|TIME|TIMESTAMP)(?:_[A-Z]+| WITH TIME ZONE)?"
_ISNUM_UNKNOWN = (_NOT_YET + "ISNUMERIC of this value isn't mapped yet, because SQL Server's documented rules don't "
                  "say what it gives. That's so only for a few unusual values, such as a sign or currency symbol with "
                  "no digits, a space after a sign, a comma after the decimal point, or a number too big for a float. "
                  "Nothing ran. Use TRY_CAST(x AS FLOAT) IS NOT NULL, or TRY_CAST to the type you need.")
_ISNUM_OTHER_TYPE = (_NOT_YET + "ISNUMERIC runs here on text, numbers, BIT and dates and times. CAST the value "
                     "to VARCHAR first.")


def _isnumeric(value: exp.Expression) -> exp.Expression:
    """``ISNUMERIC(x)``: 1 when T-SQL could convert x to one of its number types, else 0 (and 0 for NULL). A number
    or BIT is 1 and a date or time 0; text follows SQL Server's rules above (``'$'``, ``'-'``, ``','``, ``'1,000'``,
    ``'1d5'`` and ``' 1 '`` are 1), and text with no documented answer stops the query by name. ``value`` is
    read once (see _once)."""
    kind = exp.Anonymous(this="TYPEOF", expressions=[value.copy()])
    text = exp.cast(value.copy(), "VARCHAR")

    def full(subject: exp.Expression, pattern: str) -> exp.Expression:
        return exp.Anonymous(this="REGEXP_FULL_MATCH", expressions=[subject.copy(), exp.Literal.string(pattern)])

    # A float that the text overflows or underflows: SQL Server's answer isn't documented, so it's refused too.
    plain = exp.Anonymous(this="TRANSLATE", expressions=[
        exp.Anonymous(this="REGEXP_REPLACE", expressions=[text.copy(), exp.Literal.string("[^0-9.eEdD+-]"),
                                                          exp.Literal.string(""), exp.Literal.string("g")]),
        exp.Literal.string("dD"), exp.Literal.string("ee")])
    number = exp.TryCast(this=plain, to=exp.DataType.build("DOUBLE"))
    mantissa = exp.Anonymous(this="REGEXP_REPLACE", expressions=[text.copy(), exp.Literal.string("[eEdD].*"),
                                                                exp.Literal.string("")])
    beyond = exp.or_(exp.Anonymous(this="ISINF", expressions=[number.copy()]),
                     exp.and_(exp.LT(this=exp.Abs(this=number.copy()),
                                     expression=exp.Literal.number("2.2250738585072014e-308")),
                              exp.Anonymous(this="REGEXP_MATCHES", expressions=[mantissa, exp.Literal.string("[1-9]")])))
    error = exp.func("ERROR", exp.Literal.string(_ISNUM_UNKNOWN))
    one, zero = exp.Literal.number(1), exp.Literal.number(0)
    return exp.Case(ifs=[
        exp.If(this=exp.Is(this=value.copy(), expression=exp.Null()), true=zero.copy()),
        exp.If(this=full(kind, _ISNUM_NUMBERS), true=one.copy()),
        exp.If(this=full(kind, _ISNUM_TIMES), true=zero.copy()),
        exp.If(this=exp.NEQ(this=kind.copy(), expression=exp.Literal.string("VARCHAR")),
               true=exp.func("ERROR", exp.Literal.string(_ISNUM_OTHER_TYPE))),
        exp.If(this=full(text, _ISNUM_YES), true=exp.Case(ifs=[exp.If(this=beyond, true=error.copy())],
                                                          default=one.copy())),
        exp.If(this=full(text, _ISNUM_UNSURE), true=error.copy()),
    ], default=zero.copy())


# functions/string-escape-transact-sql: the JSON special characters, and CHAR(0) to CHAR(31) as \u0000 to \u001f.
# The reverse solidus goes first, so the ones the others add aren't escaped again.
_JSON_ESCAPES = [(92, "\\\\"), (34, '\\"'), (47, "\\/"), (8, "\\b"), (12, "\\f"), (10, "\\n"), (13, "\\r"),
                 (9, "\\t")] + [(c, f"\\u{c:04x}") for c in range(32) if c not in (8, 9, 10, 12, 13)]


def _string_escape(args: list[exp.Expression]) -> exp.Expression:
    """``STRING_ESCAPE(text, 'json')`` (WR-276): text with each character of the page's tables replaced by its
    sequence, NULL for NULL. The text is read once, at the heart of the REPLACEs."""
    kind = args[1]
    if not (isinstance(kind, exp.Literal) and kind.is_string and kind.name == "json"):
        raise ValueError(_NOT_YET + "STRING_ESCAPE runs here with its type written as 'json', the one type T-SQL "
                         "takes.")
    # nvarchar(max) in and out, as the page has it: a CAST to text with no length would be cut to 30 characters,
    # and the outer one types the REPLACEs as text for the passes after (+ joining it to text).
    out: exp.Expression = exp.Cast(this=args[0].copy(), to=exp.DataType.build("VARCHAR(MAX)", dialect="tsql"))
    for code, sequence in _JSON_ESCAPES:
        out = exp.Replace(this=out, expression=exp.Chr(expressions=[exp.Literal.number(code)]),
                          replacement=exp.Literal.string(sequence))
    return exp.Cast(this=out, to=exp.DataType.build("VARCHAR(MAX)", dialect="tsql"))


_QUOTES = {"[": ("[", "]"), "]": ("[", "]"), '"': ('"', '"'), "'": ("'", "'")}


def _quotename(args: list[exp.Expression]) -> exp.Expression:
    """``QUOTENAME(s [, q])``: s between brackets (or q), the closing character doubled inside, and NULL
    for more than 128 characters, as T-SQL does."""
    quote = "["
    if len(args) == 2:
        q = args[1]
        if not (isinstance(q, (exp.Literal, exp.National)) and q.is_string and q.name in _QUOTES):
            raise ValueError(_NOT_YET + "QUOTENAME runs here with [, ], \" or ' written in the query.")
        quote = q.name
    left, right = _QUOTES[quote]
    text = args[0]
    quoted = exp.DPipe(this=exp.DPipe(this=exp.Literal.string(left), expression=exp.func(
        "REPLACE", text.copy(), exp.Literal.string(right), exp.Literal.string(right * 2)), safe=False),
        expression=exp.Literal.string(right), safe=False)
    return exp.Case(ifs=[exp.If(this=exp.GT(this=exp.Length(this=text.copy()), expression=exp.Literal.number(128)),
                                true=exp.Null())], default=quoted)


def _timefromparts(node: exp.TimeFromParts) -> exp.Expression:
    """``TIMEFROMPARTS(hour, minute, seconds, fractions, precision)``: fractions are tenths, hundredths and so
    on of a second, by the precision, which T-SQL needs written in the query. DuckDB's time keeps
    microseconds, so precision 7 runs here only with fractions written in the query that end in 0."""
    precision = node.args.get("precision")
    if not (isinstance(precision, exp.Literal) and not precision.is_string and precision.name.isdigit()
            and int(precision.name) <= 7):
        raise ValueError(_NOT_YET + "TIMEFROMPARTS's precision has to be a whole number from 0 to 7 written in the query.")
    places = int(precision.name)
    fractions = node.args.get("fractions") or exp.Literal.number(0)
    written = isinstance(fractions, exp.Literal) and not fractions.is_string and fractions.name.isdigit()
    if written and int(fractions.name) >= 10 ** places:
        raise ValueError(f"TIMEFROMPARTS's fractions ({fractions.name}) don't fit a precision of {places}.")
    if places == 7 and not (written and int(fractions.name) % 10 == 0):
        raise ValueError(_NOT_YET + "TIMEFROMPARTS with precision 7 needs fractions written in the query that end "
                         "in 0: times here keep microseconds.")
    micros: exp.Expression = (exp.Literal.number(int(fractions.name) // 10) if places == 7 else
                              exp.Mul(this=exp.Cast(this=fractions.copy(), to=exp.DataType.build("BIGINT")),
                                      expression=exp.Literal.number(10 ** (6 - places))))
    if not written:  # fractions from a column or an expression: stop as T-SQL does, never carry into the seconds
        f = exp.Cast(this=fractions.copy(), to=exp.DataType.build("BIGINT"))
        micros = exp.Case(ifs=[exp.If(this=exp.or_(exp.LT(this=f, expression=exp.Literal.number(0)),
                                                   exp.GTE(this=f.copy(), expression=exp.Literal.number(10 ** places))),
                                      true=exp.Anonymous(this="ERROR", expressions=[exp.Literal.string(
                                          f"TIMEFROMPARTS's fractions don't fit a precision of {places}.")]))],
                          default=micros)
    seconds = exp.Add(this=exp.Cast(this=node.args["sec"].copy(), to=exp.DataType.build("DOUBLE")),
                      expression=exp.Div(this=exp.paren(micros), expression=exp.Literal.number(1000000.0)))
    return exp.Anonymous(this="MAKE_TIME", expressions=[node.args["hour"].copy(), node.args["min"].copy(), exp.paren(seconds)])


def _whole_literal(node: exp.Expression, what: str, low: int, high: int) -> int:
    if not (isinstance(node, exp.Literal) and not node.is_string and node.name.isdigit()
            and low <= int(node.name) <= high):
        raise ValueError(_NOT_YET + f"STR's {what} has to be a whole number from {low} to {high} written in the query.")
    return int(node.name)


def _str(args: list[exp.Expression]) -> exp.Expression:
    """``STR(x [, length [, decimals]])``: x as right-aligned text of ``length`` characters (10) with
    ``decimals`` places (0, at most 16), rounded; fewer places when they don't fit, and ``length``
    asterisks when the whole number doesn't, as T-SQL does."""
    length = _whole_literal(args[1], "length", 1, 8000) if len(args) > 1 else 10
    # WR-720: "If decimal is more than 16, the result is truncated to 16 places" (functions/str-transact-sql)
    places = min(_whole_literal(args[2], "decimals", 0, 8000), 16) if len(args) > 2 else 0
    value = exp.Cast(this=args[0].copy(), to=exp.DataType.build("DOUBLE"))
    width = exp.Literal.number(length)
    ifs = []
    for d in range(places, -1, -1):
        text = exp.func("PRINTF", exp.Literal.string(f"%.{d}f"), exp.Round(this=value.copy(),
                                                                         decimals=exp.Literal.number(d)))
        ifs.append(exp.If(this=exp.LTE(this=exp.Length(this=text.copy()), expression=width),
                          true=exp.func("LPAD", text, width.copy(), exp.Literal.string(" "))))
    return exp.Case(ifs=[exp.If(this=exp.Is(this=value.copy(), expression=exp.Null()), true=exp.Null()), *ifs],
                    default=exp.Literal.string("*" * length))


_JSON_NOTE = ("JSON_VALUE gives a JSON number in the local engine's form, which can differ from the text: 1.50 is "
              "1.5, and 1e2 is 100.0. T-SQL gives the number as written.")
_JSON_QUERY_NOTE = ("JSON_QUERY gives the object or array without the spaces between its parts here ([1,2] for "
                    "[1, 2]). It hasn't been checked whether a warehouse keeps them.")
_JSON_BUILD_NOTE = ("JSON_OBJECT and JSON_ARRAY write a decimal in its shortest form here (1.50 is 1.5). T-SQL keeps "
                    "its scale.")
_ISJSON_NOTE = ("ISJSON counts JSON with a trailing comma, or NaN, as valid here. T-SQL counts only standard JSON.")
_ISJSON_TYPES = {"VALUE": None, "ARRAY": ("ARRAY",), "OBJECT": ("OBJECT",),
                 "SCALAR": ("BIGINT", "UBIGINT", "HUGEINT", "DOUBLE", "VARCHAR")}


def _json_path(node: exp.Expression, name: str) -> tuple[str, bool]:
    """A JSON_VALUE or JSON_QUERY path as DuckDB reads it, and whether it's strict. T-SQL's path may start with
    ``lax`` (the default) or ``strict``, then ``$`` and keys and array positions. The path is written again from
    its parts, so a key with a quote or a space reaches DuckDB as that key. A wildcard, slice or filter, which
    T-SQL's paths don't take, and a path that isn't written out, are refused by name."""
    path = node.expression
    if isinstance(path, exp.Literal) and path.is_string:
        m = re.fullmatch(r"\s*(?:(lax|strict)\s+)?(\$.*)", path.name, re.IGNORECASE | re.DOTALL)
        try:
            parts = jsonpath.parse(m.group(2).strip()).expressions if m else []
        except (SqlglotError, ValueError):
            parts = []
        if not parts:
            raise ValueError(f"{name}: '{path.name}' isn't a JSON path. A path starts with $, or with lax or strict "
                             "and then $, such as '$.customer.id'.")
        strict = bool(m and (m.group(1) or "").lower() == "strict")
    else:
        raise ValueError(_NOT_YET + f"{name} with a path that isn't written out as text isn't mapped yet. Write the "
                         "path as text, such as '$.customer.id', or run it in a Fabric Warehouse.")
    text = ""
    for part in parts:
        if isinstance(part, exp.JSONPathRoot):
            text += "$"
        elif isinstance(part, exp.JSONPathKey) and isinstance(part.this, str):
            key = part.this
            text += f".{key}" if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) else \
                '."' + key.replace('"', '\\"') + '"'  # jsonpath.parse unescapes only an escaped quote; a backslash stays as written
        elif isinstance(part, exp.JSONPathSubscript) and isinstance(part.this, int):
            text += f"[{part.this}]"
        else:
            raise ValueError(_NOT_YET + f"{name} with a wildcard, slice or filter in its path isn't mapped yet. "
                             "T-SQL's paths take keys and array positions, such as '$.items[0].id'.")
    if not text.startswith("$"):
        raise ValueError(f"{name}: a JSON path starts with $, such as '$.customer.id'.")
    return text, strict


def _fail(message: str) -> exp.Expression:
    return exp.Anonymous(this="error", expressions=[exp.Literal.string(message)])


def _json(tree: exp.Expression) -> list[str]:
    """T-SQL's JSON functions with T-SQL's answers (WR-219):

    - ``ISJSON(x)`` is 1 for an object or array, 0 for anything else, and NULL for NULL. With ``VALUE``, ``ARRAY``,
      ``OBJECT`` or ``SCALAR`` (a number or a string) it tests for that kind.
    - ``JSON_VALUE`` gives a scalar's text. In lax mode (the default) a path that isn't there, an object or array, or
      text past 4000 characters gives NULL; in strict mode each is an error, as in T-SQL.
    - ``JSON_QUERY`` gives an object or array. In lax mode a scalar or a path that isn't there gives NULL; in strict
      mode an error.
    - ``JSON_ARRAY`` leaves NULLs out, T-SQL's default (DuckDB's keeps them). ``JSON_OBJECT`` keeps them as null,
      which is T-SQL's default and DuckDB's.
    """
    notes: list[str] = []
    if any(True for _ in tree.find_all(exp.JSONArrayAgg, exp.JSONObjectAgg)):
        raise ValueError(_NOT_YET + "JSON_ARRAYAGG and JSON_OBJECTAGG aren't mapped yet. JSON_ARRAY and JSON_OBJECT "
                         "build one row's JSON, or run it in a Fabric Warehouse.")
    if any(True for _ in tree.find_all(exp.JSONObject)):
        notes.append(_JSON_BUILD_NOTE)
    for node in reversed(list(tree.find_all(exp.Anonymous))):  # innermost first, so a nested call is replaced too
        name = node.name.upper()
        if name == "ISJSON":
            args = node.expressions
            if not 1 <= len(args) <= 2:
                raise ValueError("ISJSON takes the text, and optionally VALUE, ARRAY, OBJECT or SCALAR.")
            wanted = "" if len(args) == 1 else (args[1].name.upper() if isinstance(args[1], exp.Column) else "?")
            if wanted and wanted not in _ISJSON_TYPES:
                raise ValueError(f"ISJSON's second argument is VALUE, ARRAY, OBJECT or SCALAR, not {args[1].sql()}.")
            text = args[0]
            types = ("OBJECT", "ARRAY") if not wanted else _ISJSON_TYPES[wanted]
            test: exp.Expression = exp.true() if types is None else exp.In(
                this=exp.Anonymous(this="json_type", expressions=[text.copy()]),
                expressions=[exp.Literal.string(t) for t in types])
            node.replace(exp.Case(ifs=[
                exp.If(this=exp.Is(this=text.copy(), expression=exp.Null()), true=exp.Null()),
                exp.If(this=exp.Not(this=exp.Anonymous(this="json_valid", expressions=[text.copy()])),
                       true=exp.Literal.number(0)),
                exp.If(this=test, true=exp.Literal.number(1))], default=exp.Literal.number(0)))
            notes.append(_ISJSON_NOTE)
        elif name == "JSON_ARRAY":
            parts = [exp.Anonymous(this="to_json", expressions=[a.copy()]) for a in node.expressions]
            inner = exp.Anonymous(this="concat_ws", expressions=[exp.Literal.string(","), *parts]) if parts \
                else exp.Literal.string("")
            notes.append(_JSON_BUILD_NOTE)
            node.replace(exp.Cast(this=exp.DPipe(this=exp.DPipe(this=exp.Literal.string("["), expression=inner),
                                                 expression=exp.Literal.string("]")),
                                  to=exp.DataType.build("JSON")))  # JSON, so an outer JSON_ARRAY or JSON_OBJECT nests it
    for value in reversed(list(tree.find_all(exp.JSONExtractScalar))):
        path, strict = _json_path(value, "JSON_VALUE")

        def json_value(doc: exp.Expression, path: str = path, strict: bool = strict) -> exp.Expression:
            p = exp.Literal.string(path)
            kind = exp.Anonymous(this="json_type", expressions=[doc.copy(), p.copy()])
            text = exp.Anonymous(this="json_extract_string", expressions=[doc.copy(), p.copy()])
            long = exp.GT(this=exp.Anonymous(this="length", expressions=[text.copy()]),
                          expression=exp.Literal.number(4000))
            nested = exp.In(this=kind.copy(), expressions=[exp.Literal.string("OBJECT"), exp.Literal.string("ARRAY")])
            if strict:
                ifs = [exp.If(this=exp.Is(this=doc.copy(), expression=exp.Null()), true=exp.Null()),
                       exp.If(this=exp.Is(this=kind.copy(), expression=exp.Null()),
                              true=_fail(f"JSON_VALUE: the property at strict path '{path}' doesn't exist.")),
                       exp.If(this=nested, true=_fail(f"JSON_VALUE: the value at strict path '{path}' isn't a scalar. "
                                                      "Use JSON_QUERY instead.")),
                       exp.If(this=long, true=_fail(f"JSON_VALUE: the value at strict path '{path}' is longer than "
                                                    "4000 characters."))]
            else:
                ifs = [exp.If(this=nested, true=exp.Null()), exp.If(this=long, true=exp.Null())]
            return exp.Case(ifs=ifs, default=text)

        value.replace(_doc_once(value, json_value))  # WR-1334: the document read once, so nesting grows linearly
        notes.append(_JSON_NOTE)
    for query in reversed(list(tree.find_all(exp.JSONExtract))):
        if not query.args.get("json_query"):
            continue
        path, strict = _json_path(query, "JSON_QUERY")

        def json_query(doc: exp.Expression, path: str = path, strict: bool = strict) -> exp.Expression:
            p = exp.Literal.string(path)
            kind = exp.Anonymous(this="json_type", expressions=[doc.copy(), p.copy()])
            nested = exp.In(this=kind.copy(), expressions=[exp.Literal.string("OBJECT"), exp.Literal.string("ARRAY")])
            got = exp.Anonymous(this="json_extract", expressions=[doc.copy(), p.copy()])  # JSON, so it nests as JSON
            if strict:
                ifs = [exp.If(this=exp.Is(this=doc.copy(), expression=exp.Null()), true=exp.Null()),
                       exp.If(this=exp.Is(this=kind.copy(), expression=exp.Null()),
                              true=_fail(f"JSON_QUERY: the property at strict path '{path}' doesn't exist.")),
                       exp.If(this=nested, true=got)]
                default: exp.Expression = _fail(f"JSON_QUERY: the value at strict path '{path}' isn't an object or "
                                                "array. Use JSON_VALUE instead.")
            else:
                ifs, default = [exp.If(this=nested, true=got)], exp.Null()
            return exp.Case(ifs=ifs, default=default)

        query.replace(_doc_once(query, json_query))  # WR-1334: the document read once
        notes.append(_JSON_QUERY_NOTE)
    return notes


def _doc_once(node: exp.Expression, build: Callable[[exp.Expression], exp.Expression]) -> exp.Expression:
    """``build(document)`` for JSON_VALUE or JSON_QUERY ``node``, with a document that isn't small read once
    (``_once``, or ``_once_each`` under HAVING), so a call nested in the document isn't copied into each place the
    rewrite names it (WR-1334)."""
    if node.find_ancestor(exp.Having):
        return _once_each([node.this], build)
    return _once([node.this], build)


def _not_text_separator(separator: exp.Expression) -> bool:
    """A number written as STRING_AGG's separator, or a CAST of it to a type that isn't text (WR-280)."""
    bare = separator.unnest()
    if isinstance(bare, (exp.Cast, exp.TryCast)):
        return not bare.to.is_type(*_TEXT)
    return isinstance(bare, (exp.Neg, exp.Literal)) and not bare.is_string


def _refused_by_name(tree: exp.Expression) -> None:
    """Functions DuckDB has under the same name with another meaning (WR-203): each gave a different
    answer (the engine's user name) or DuckDB's own error. Refused by T-SQL's name. HASHBYTES, which gave hex text,
    runs as T-SQL's bytes from WR-1032 (tsql_hashbytes)."""
    user = any(True for _ in tree.find_all(exp.CurrentUser, exp.SessionUser)) or any(
        c.name.upper() == "USER" and not c.table and not c.this.args.get("quoted") for c in tree.find_all(exp.Column))
    if user:
        raise ValueError(_NOT_YET + "CURRENT_USER isn't mapped yet, and neither are USER, SESSION_USER, SYSTEM_USER, "
                         "SUSER_NAME and SUSER_SNAME: here they would give the local engine's user, not yours. "
                         "Run it in a Fabric Warehouse.")
    if any(True for _ in tree.find_all(exp.ObjectId)):
        raise ValueError(_NOT_YET + "OBJECT_ID isn't mapped yet: the local engine has no object ids. "
                         "Look a table up in INFORMATION_SCHEMA.TABLES.")
    if any(named.expressions or named.this for named in tree.find_all(exp.CurrentSchema)):
        raise ValueError(_NOT_YET + "SCHEMA_NAME of an id isn't mapped yet: the local engine has no schema ids. "
                         "SCHEMA_NAME() with no argument runs.")
    if any(True for _ in tree.find_all(exp.RegexpSubstr)):  # T-SQL's start and occurrence arguments differ
        raise ValueError(_NOT_YET + "REGEXP_SUBSTR isn't mapped yet. REGEXP_LIKE, REGEXP_REPLACE and REGEXP_COUNT run.")
    # DuckDB's GET_BIT and SET_BIT work on bit strings, not numbers
    if any(True for _ in tree.find_all(exp.Getbit)):
        raise ValueError(_NOT_YET + "GET_BIT isn't mapped yet. Use & with a power of 2, such as x & 4.")
    if any(a.name.upper() == "SET_BIT" for a in tree.find_all(exp.Anonymous)):
        raise ValueError(_NOT_YET + "SET_BIT isn't mapped yet. Use | with a power of 2, such as x | 4.")
    # WR-270: functions/string-agg-transact-sql takes a separator that is "literal or variable"; DuckDB stopped with
    # its own binder error for a column.
    # WR-278: and DuckDB takes only a constant, which an overflow check worked out as the query runs isn't
    # WR-280: and a separator "of nvarchar or varchar type": a number written there (STRING_AGG(v, 12)) isn't one
    if any(_per_row(agg.args["separator"]) or any(True for _ in agg.args["separator"].find_all(exp.Lambda))
           or _not_text_separator(agg.args["separator"])
           for agg in tree.find_all(exp.GroupConcat) if agg.args.get("separator") is not None):
        raise ValueError(_NOT_YET + "STRING_AGG's separator has to be text written in the query, such as ', ', as "
                         "T-SQL takes it. Nothing ran. Write the separator as text.")
    for ignored in tree.find_all(exp.IgnoreNulls):
        # WR-713: functions/lag-transact-sql's example C goes back offset rows and then on to the nearest non-NULL
        # value (-6 where the offset runs past the NULLs); DuckDB counts only non-NULL rows and gave the default.
        # With an offset of 1 the two agree (example D).
        call = ignored.this
        offset = call.args.get("offset") if isinstance(call, (exp.Lag, exp.Lead)) else None
        if offset is not None and _number(offset) != 1:
            name = "LAG" if isinstance(call, exp.Lag) else "LEAD"
            raise ValueError(_NOT_YET + f"{name} ... IGNORE NULLS with an offset other than 1 isn't mapped yet. T-SQL "
                             "goes back that many rows and then on to the nearest value that isn't NULL, and the "
                             "local engine counts only the rows that aren't NULL, so the two can give different values. "
                             "Nothing ran. Use an offset of 1, or run it in a Fabric Warehouse.")
    for grouping in tree.find_all(exp.Grouping, exp.GroupingId):
        # functions/grouping-transact-sql: "can be used only in SELECT <select> list, HAVING, and ORDER BY clauses when
        # GROUP BY is specified". DuckDB stopped with its binder error (WR-278).
        select = grouping.find_ancestor(exp.Select)
        if select is None or select.args.get("group") is None:
            name = "GROUPING_ID" if isinstance(grouping, exp.GroupingId) else "GROUPING"
            raise ValueError(_NOT_YET + f"{name} is used only in a query with GROUP BY, as in T-SQL, and this one has "
                             "none. Nothing ran.")
    for spec in tree.find_all(exp.WindowSpec):
        # queries/select-over-clause-transact-sql: "<unsigned value specification> PRECEDING ... This specification
        # isn't allowed for RANGE." (and FOLLOWING the same). A warehouse stops on it; DuckDB would run it.
        if str(spec.args.get("kind") or "").upper() == "RANGE" and any(
                end is not None and not (isinstance(end, str) and end.upper() in ("UNBOUNDED", "CURRENT ROW"))
                for end in (spec.args.get("start"), spec.args.get("end"))):
            raise ValueError("A window frame of RANGE with a number of rows before or after can't run, so nothing ran. "
                             "T-SQL takes RANGE only with UNBOUNDED PRECEDING, UNBOUNDED FOLLOWING and CURRENT ROW, and "
                             "a Fabric Warehouse stops on it. Use ROWS BETWEEN n PRECEDING AND CURRENT ROW to count rows.")


def _regexp_arguments(tree: exp.Expression) -> None:
    """The REGEXP_* arguments T-SQL refuses, refused with its own error, and REGEXP_INSTR's group, refused by name
    (sqlglot dropped it, so the position of the whole match came back instead). functions/regexp-instr-transact-sql:
    a flag outside c, i, s and m gives "Invalid flag provided. '<invalid character>' are not valid flags. Only
    {c,i,s,m} flags are valid." (DuckDB stopped with its own "Unrecognized Regex option"), and return_option is "0
    for the beginning, and 1 for the end ... The query returns error for any other value" (sqlglot took any other
    value as 0)."""
    node: exp.Expression
    for node in tree.find_all(*_REGEXP_FLAGS):
        flags: object = node.args.get(_REGEXP_FLAGS[type(node)])
        if isinstance(flags, exp.Literal) and flags.is_string:
            wrong = sorted(set(flags.name) - set("cism "))
            if wrong:
                raise ValueError(f"{_NOT_YET}Invalid flag provided. '{''.join(wrong)}' are not valid flags. Only "
                                 "{c,i,s,m} flags are valid. T-SQL gives the same error, so nothing ran. Use only c, i, s and "
                                 "m.")
    for found in tree.find_all(exp.RegexpInstr):
        option, group = found.args.get("option"), found.args.get("group")
        if option is not None and not isinstance(option, exp.Null):
            value = _number(option)
            if value is None:
                raise ValueError(_NOT_YET + "REGEXP_INSTR with a return_option worked out from a column or an "
                                 "expression isn't mapped yet, so nothing ran. Write 0 (where the match begins) or "
                                 "1 (just after it) in the query.")
            if value not in (0, 1):
                raise ValueError(_NOT_YET + "REGEXP_INSTR's return_option must be 0 (where the match begins) or 1 "
                                 "(just after it). T-SQL stops with an error for any other value too, so nothing ran.")
        if group is not None and _number(group) != 0:
            raise ValueError(_NOT_YET + "REGEXP_INSTR with a group argument other than 0 isn't mapped yet, so "
                             "nothing ran. Leave the group out to get the position of the whole match, or run it in "
                             "a Fabric Warehouse.")


# WR-276: T-SQL's built-in functions (Microsoft Learn's function lists) that aren't carried yet. Each reached DuckDB
# as written and stopped with its catalog error, or, for JARO_WINKLER_SIMILARITY, ran DuckDB's function of that name,
# a float from 0 to 1 where T-SQL's is an int from 0 to 100. They're refused by name whether or not the caller passes
# the engine's function list.
_NOT_CARRIED = frozenset("""
    APP_NAME APPLOCK_MODE APPLOCK_TEST ASSEMBLYPROPERTY ASYMKEY_ID ASYMKEYPROPERTY BINARY_CHECKSUM CERT_ID CERTENCODED
    CERTPRIVATEKEY CERTPROPERTY CHECKSUM CHECKSUM_AGG COL_LENGTH COL_NAME COLUMNPROPERTY COLUMNS_UPDATED
    CONNECTIONPROPERTY CONTEXT_INFO CRYPT_GEN_RANDOM CURRENT_REQUEST_ID CURRENT_TIMEZONE CURRENT_TIMEZONE_ID
    CURSOR_STATUS DATABASE_PRINCIPAL_ID DATABASEPROPERTYEX DATETIMEOFFSETFROMPARTS DB_ID
    DB_NAME DECOMPRESS DECRYPTBYASYMKEY DECRYPTBYCERT DECRYPTBYKEY DECRYPTBYKEYAUTOASYMKEY DECRYPTBYKEYAUTOCERT
    DECRYPTBYPASSPHRASE DIFFERENCE EDIT_DISTANCE EDIT_DISTANCE_SIMILARITY ENCRYPTBYASYMKEY ENCRYPTBYCERT ENCRYPTBYKEY
    ENCRYPTBYPASSPHRASE EVENTDATA FILE_ID FILE_IDEX FILE_NAME FILEGROUP_ID FILEGROUP_NAME FILEGROUPPROPERTY FILEPROPERTY
    FORMATMESSAGE FULLTEXTCATALOGPROPERTY FULLTEXTSERVICEPROPERTY GET_FILESTREAM_TRANSACTION_CONTEXT GETANSINULL
    HAS_DBACCESS HAS_PERMS_BY_NAME HASHBYTES HOST_ID HOST_NAME IDENT_CURRENT IDENT_INCR IDENT_SEED INDEX_COL
    INDEXKEY_PROPERTY INDEXPROPERTY IS_MEMBER IS_OBJECTSIGNED IS_ROLEMEMBER IS_SRVROLEMEMBER
    JARO_WINKLER_DISTANCE JARO_WINKLER_SIMILARITY JSON_PATH_EXISTS KEY_GUID KEY_ID KEY_NAME LEFT_SHIFT
    LOGINPROPERTY MIN_ACTIVE_ROWVERSION NEWSEQUENTIALID OBJECT_DEFINITION OBJECT_NAME OBJECT_SCHEMA_NAME OBJECTPROPERTY
    OBJECTPROPERTYEX ORIGINAL_DB_NAME ORIGINAL_LOGIN PERMISSIONS PWDCOMPARE PWDENCRYPT RIGHT_SHIFT ROWCOUNT_BIG
    SCHEMA_ID SCOPE_IDENTITY SERVERPROPERTY SESSION_CONTEXT SESSIONPROPERTY SIGNBYASYMKEY SIGNBYCERT
    SQL_VARIANT_PROPERTY STATS_DATE SUSER_ID SUSER_SID SWITCHOFFSET SYMKEYPROPERTY
    TODATETIMEOFFSET TRIGGER_NESTLEVEL TYPE_ID TYPE_NAME TYPEPROPERTY UNISTR USER_ID USER_NAME VECTOR_DISTANCE
    VECTOR_NORM VECTOR_NORMALIZE VECTORPROPERTY VERIFYSIGNEDBYASYMKEY VERIFYSIGNEDBYCERT XACT_STATE
""".split())
# T-SQL functions the translator rewrites when they have as many arguments as T-SQL takes: one left as written had
# another number, which T-SQL stops on too.
_REWRITTEN = tsql_arity.REWRITTEN


def _unknown_functions(tree: exp.Expression, known: Container[str] | None) -> None:
    """A function DuckDB doesn't have is refused by its T-SQL name, not with DuckDB's catalog error: a T-SQL built-in
    that isn't carried yet always, and with ``known`` (the engine's function names) any other."""
    for call in tree.find_all(exp.Anonymous):
        name = call.name.upper()
        if name in _ERROR_READERS:
            raise ValueError(_NOT_YET + _ERROR_READ.format(name=f"{name}()"))
        builtin = not isinstance(call.parent, exp.Dot)  # dbo.f(...) is a function of the project's own
        if builtin and name in _NOT_CARRIED:
            raise ValueError(_NOT_YET + f"{name} isn't mapped yet.")
        if builtin and name in _REWRITTEN:
            count = len(call.expressions)
            raise ValueError(f"{name} can't take {count} argument{'' if count == 1 else 's'}, so nothing ran "
                             "(T-SQL stops on it too). See its Microsoft Learn page for the arguments it takes.")
        if known is not None and name and name not in known:
            raise ValueError(_NOT_YET + f"{name} isn't mapped yet.")
    if any(True for _ in tree.find_all(exp.CurrentTimezone)):  # sqlglot reads CURRENT_TIMEZONE() as its own node
        raise ValueError(_NOT_YET + "CURRENT_TIMEZONE isn't mapped yet.")
    if any(True for _ in tree.find_all(exp.CurrentTimestampLTZ)):
        raise ValueError(_NOT_YET + "SYSDATETIMEOFFSET isn't mapped yet. A warehouse's clock is UTC: "
                         "SYSUTCDATETIME() gives the same time without the offset.")


_NATIONAL_TYPES = {exp.DataType.Type.NVARCHAR: False, exp.DataType.Type.NCHAR: True}


def _utf16_units(value: exp.Expression) -> exp.Expression:
    """The UTF-16 code units of ``value``: one a character, two for one past U+FFFF. The value is read once. The
    characters past U+FFFF are counted as a list's length, so no regular expression carries a flag T-SQL's own
    REGEXP_* check would refuse."""
    return _once([value], _utf16_count)


def _utf16_count(v: exp.Expression) -> exp.Expression:
    """``_utf16_units`` of a value that is already read once (a bound name): it is named twice here."""
    past = exp.Anonymous(this="REGEXP_EXTRACT_ALL", expressions=[v.copy(), exp.Literal.string(_SUPPLEMENTARY)])
    return exp.Add(this=exp.Anonymous(this="LENGTH", expressions=[v.copy()]),
                   expression=exp.Anonymous(this="LEN", expressions=[past]))


def _national_lengths(tree: exp.Expression) -> None:
    """WR-724: DATALENGTH of nvarchar or nchar is two bytes a UTF-16 code unit (data-types/nchar-and-nvarchar: "n
    defines the string size in byte-pairs"), so a character past U+FFFF is four. An N'...' literal, and a CAST or
    CONVERT to NVARCHAR(n) or NCHAR(n), are counted so; nchar(n) is padded to n. Any other expression with N'...'
    or nvarchar in it is refused by name: the local engine keeps text as UTF-8 and can't tell when T-SQL's
    result would be nvarchar (DATALENGTH(N'a' + N'b') was 2 here, where T-SQL gives 4)."""
    for call in list(tree.find_all(exp.Anonymous)):
        if call.name.upper() != "DATALENGTH" or len(call.expressions) != 1:
            continue
        value = call.expressions[0]
        if isinstance(value, exp.National):
            call.replace(exp.Literal.number(len(value.name.encode("utf-16-le"))))
            continue
        to = value.args.get("to") if isinstance(value, (exp.Cast, exp.TryCast)) else None
        if isinstance(value, exp.Convert) and value.args.get("style") is None:  # CONVERT(NVARCHAR(n), text)
            to, value = value.this, exp.Cast(this=value.expression, to=value.this)
        if isinstance(to, exp.DataType) and to.this in _NATIONAL_TYPES:
            size = to.expressions[0].this if to.expressions else exp.Literal.number(30)
            if not (isinstance(size, exp.Literal) and size.is_int) or any(
                    True for n in value.this.walk() if isinstance(n, exp.National) or isinstance(n, exp.DataType)
                    and n.this in _NATIONAL_TYPES):
                raise ValueError(_NOT_YET + "DATALENGTH of this nvarchar value isn't mapped yet. It runs on an N'...' "
                                 "literal and on CAST(text AS NVARCHAR(n)) or NCHAR(n).")
            n = int(size.name)
            text = exp.cast(value.this.copy(), "VARCHAR")
            # Read once, always bound (a NEWID() or RAND() inside would otherwise give a NULL check and a count
            # that disagree): the CASE reads the bound name four times.
            v = exp.to_identifier("__kf_nv")
            counted = _utf16_count(v)
            units: exp.Expr = exp.Literal.number(n) if _NATIONAL_TYPES[to.this] else exp.func(
                "LEAST", counted, exp.Literal.number(n))
            split = exp.and_(exp.GT(this=counted.copy(), expression=exp.Literal.number(n)),
                             exp.func("REGEXP_MATCHES", v.copy(), exp.Literal.string(_SUPPLEMENTARY)))
            stop = exp.func("ERROR", exp.Literal.string(_NOT_YET + f"cutting text with a character past U+FFFF to "
                            f"{n} UTF-16 code units isn't mapped yet. The statement stopped at that value."))
            case = exp.Case(ifs=[exp.If(this=exp.Is(this=v.copy(), expression=exp.Null()), true=exp.Null()),
                                 exp.If(this=split, true=stop)],
                            default=exp.Mul(this=exp.Literal.number(2), expression=units))
            call.replace(exp.Bracket(this=exp.func("LIST_TRANSFORM", exp.Array(expressions=[text]), exp.Lambda(
                this=case, expressions=[v.copy()])), expressions=[exp.Literal.number(1)], offset=1))
            continue
        if any(True for n in value.walk() if isinstance(n, exp.National) or isinstance(n, exp.DataType)
               and n.this in _NATIONAL_TYPES):
            raise ValueError(_NOT_YET + "DATALENGTH of an expression with nvarchar in it isn't mapped yet, because the "
                             "local engine keeps text as UTF-8 and can't tell when T-SQL's result is nvarchar. Nothing "
                             "ran. DATALENGTH runs on an N'...' literal and on CAST(text AS NVARCHAR(n)) or NCHAR(n).")


def _national_text(tree: exp.Expression) -> None:
    """An N'...' literal is nvarchar text. sqlglot reads it as exp.National, which the passes that type text
    (comparisons with ANSI padding, LIKE's [a-c] ranges, + joining two strings) didn't take for text. So
    ``WHERE col = N'abc'`` missed a row whose col is 'abc  ', ``LIKE N'[a-c]%'`` never matched, and
    ``N'a' + N'b'`` stopped with DuckDB's binder error. A warehouse keeps text as UTF-8 varchar, so here it is a
    plain string. DATALENGTH's own argument keeps its N, since it counts two bytes a character (_datalength)."""
    for node in list(tree.find_all(exp.National)):
        parent = node.parent
        if isinstance(parent, exp.Anonymous) and parent.name.upper() == "DATALENGTH":
            continue
        text = exp.Literal.string(node.name)
        text.meta[_NATIONAL] = True  # for the type error 245 names (WR-247)
        node.replace(text)


_NATIONAL = "kf_national"


def _big_integers(tree: exp.Expression) -> None:
    """WR-247: a whole number too big for an int is a decimal(its digits, 0) in T-SQL, not a bigint, so
    ``9223372036854775807 + 1`` is 9223372036854775808 and ``ABS(-2147483648)`` 2147483648, where DuckDB overflowed a
    BIGINT (or, from DuckDB 2.0, read -2147483648 as an INT). A row count (TOP, OFFSET, FETCH), a type's size and
    GENERATE_SERIES's bounds, which pick the series' type themselves (tsql_tables), stay as written."""
    for node in list(tree.find_all(exp.Literal)):
        text = node.name
        # the length first: int() refuses more than 4,300 digits, which DuckDB answers as too big
        digits = text.lstrip("0")
        if node.is_string or not text.isdigit() or len(digits) > 38 or len(digits) < 10 or int(digits) < 2 ** 31:
            continue
        if any(isinstance(up, (exp.Limit, exp.Offset, exp.Fetch, exp.DataType, exp.DataTypeParam, exp.ColumnDef,
                                exp.GenerateSeries))
               for up in _ancestors(node)):
            continue
        arg = node.parent if isinstance(node.parent, exp.Neg) else node  # -9223372036854775809 too
        if isinstance(arg.parent, (exp.Left, exp.Right, exp.Repeat, exp.Substring)) and arg.arg_key != "this":
            continue  # a bigint count or length, which those functions check against a bigint themselves
        node.replace(exp.Cast(this=node.copy(), to=exp.DataType.build(f"DECIMAL({len(text.lstrip('0'))}, 0)")))


def _ancestors(node: exp.Expression) -> Iterator[exp.Expr]:
    up = node.parent
    while up is not None:
        yield up
        up = up.parent


def _datalength(value: exp.Expression) -> exp.Expr:
    """``DATALENGTH``: the bytes of the text as UTF-8, as a warehouse's varchar holds it; an N'...'
    literal is nvarchar, two bytes a character (UTF-16)."""
    if isinstance(value, exp.National):
        return exp.Literal.number(len(value.name.encode("utf-16-le")))
    if isinstance(value, exp.Literal) and not value.is_string:
        raise ValueError(_NOT_YET + "DATALENGTH runs here only on text: a number's size depends on its T-SQL type.")
    if tsql_hashbytes.is_hash(value):  # WR-1032: already bytes
        return exp.func("OCTET_LENGTH", value)
    return exp.func("OCTET_LENGTH", exp.Anonymous(this="ENCODE", expressions=[value]))


def _with_ties(limit: exp.Limit) -> None:
    """``TOP n WITH TIES``: the first n rows by the ORDER BY and every row tied with the last of them,
    as a QUALIFY on their rank (DuckDB has no WITH TIES)."""
    select = limit.parent
    order = select.args.get("order") if isinstance(select, exp.Select) else None
    options = limit.args["limit_options"]
    if not isinstance(select, exp.Select) or order is None or options.args.get("percent") or select.args.get("distinct") or select.args.get("qualify"):
        raise ValueError(_NOT_YET + "TOP ... WITH TIES runs here only with an ORDER BY (as in T-SQL, which needs "
                         "one) and without DISTINCT or QUALIFY.")
    rank = exp.Window(this=exp.Anonymous(this="RANK", expressions=[]), order=order.copy())
    select.set("limit", None)
    select.set("qualify", exp.Qualify(this=exp.LTE(this=rank, expression=limit.expression)))


def _string_split(node: exp.Anonymous) -> None:
    """``STRING_SPLIT(text, separator)`` as a table of one ``value`` column, one row per part."""
    if len(node.expressions) == 3:  # enable_ordinal (WR-227): 0 or NULL leave the ordinal column off, as in T-SQL
        flag = node.expressions[2]
        if isinstance(flag, exp.Null) or (isinstance(flag, exp.Literal) and not flag.is_string and flag.name == "0"):
            node.set("expressions", node.expressions[:2])
        elif isinstance(flag, exp.Literal) and not flag.is_string and flag.name == "1":
            raise ValueError(_NOT_YET + "STRING_SPLIT with enable_ordinal 1 isn't mapped yet. Microsoft's page lists "
                             "the ordinal column for Azure SQL and SQL Server, not for a Fabric Warehouse. Leave "
                             "it out, or run it in a Fabric Warehouse to see whether it's there.")
        else:
            raise ValueError("STRING_SPLIT's enable_ordinal must be a constant 0 or 1, as in T-SQL.")
    if len(node.expressions) != 2:
        raise ValueError("STRING_SPLIT takes text, a separator of one character and, optionally, enable_ordinal.")
    separator = node.expressions[1]
    if isinstance(separator, exp.Null):
        raise ValueError(_NOT_YET + "STRING_SPLIT with a NULL separator isn't mapped yet. Microsoft's page doesn't "
                         "say what a warehouse returns. Give it a separator of one character.")
    if isinstance(separator, (exp.Literal, exp.National)) and len(separator.name) != 1:
        raise ValueError("STRING_SPLIT takes a separator of one character, as in T-SQL.")
    parts = exp.Unnest(expressions=[exp.func("STRING_SPLIT", *node.expressions)])
    query = exp.select(exp.alias_(parts, "value")).subquery()
    holder = node.parent
    if isinstance(holder, exp.Table):  # FROM STRING_SPLIT(...) [AS s]
        alias = holder.args.get("alias")
        query.set("alias", alias.copy() if alias else exp.TableAlias(this=exp.to_identifier("string_split")))
        holder.replace(query)
    elif isinstance(holder, exp.Lateral):  # CROSS / OUTER APPLY STRING_SPLIT(...) AS s
        node.replace(query)
    else:
        raise ValueError(_NOT_YET + "STRING_SPLIT runs here only in FROM or CROSS APPLY.")


def _whole(node: exp.Expression | None, low: int) -> bool:
    """A whole-number literal of at least ``low``: then the edge rules can't apply."""
    if not (isinstance(node, exp.Literal) and not node.is_string and node.name.isdigit()):
        return False
    return len(node.name.lstrip("0")) > 20 or int(node.name.lstrip("0") or "0") >= low  # past 20 digits is past any int, and int()
    # of 4,300 digits or more would stop with Python's own error


def _number(node: exp.Expression | None) -> float | None:
    """The value of a number literal such as ``2``, ``-1`` or ``-0.5``; None for anything else."""
    sign = 1.0
    if isinstance(node, exp.Neg):
        node, sign = node.this, -1.0
    if isinstance(node, exp.Literal) and not node.is_string:
        try:
            return sign * float(node.name)
        except ValueError:
            return None
    return None


def _string_edges(tree: exp.Expression) -> None:
    """Where DuckDB's string functions answer differently from T-SQL's at the edges, as T-SQL does:

    - ``SUBSTRING(s, start, n)`` with a start below 1 counts the positions before 1 and returns only
      what falls from 1 on (``SUBSTRING('abc', 0, 2)`` is ``'a'``); DuckDB counts a negative start
      from the end. A negative length is an error.
    - ``STUFF(s, start, n, x)`` is NULL when the start is below 1 or past the end, or the length is
      negative; a NULL ``x`` deletes without inserting.
    - ``REPLICATE(s, n)`` and ``SPACE(n)`` are NULL when ``n`` is negative, and a count with a fraction is
      cut toward zero first (``SPACE(1.7)`` is one space, ``SPACE(-0.5)`` is ''); DuckDB gave '' for a
      negative count, rounded ``SPACE``'s and didn't bind ``REPLICATE``'s.
    - ``LEFT`` and ``RIGHT`` with a negative length are an error (DuckDB drops from the other end).
    - ``TRANSLATE(s, a, b)`` with ``a`` and ``b`` of different lengths is an error (DuckDB drops the
      characters of ``a`` that have no partner in ``b``).

    - ``CHARINDEX(x, s, start)`` searches from the start when ``start`` is 0 or negative (DuckDB counted
      from the end), and is 0 for an empty ``x`` (DuckDB found it at 1) (WR-210).

    Literal starts and lengths that can't hit an edge are left as they are. The calls are rewritten innermost first,
    so a call inside another (``REPLICATE(REPLICATE(s, n), m)``) is rewritten too, not only copied by the outer one.
    Each argument the rewrite reads more than once is bound once (see _once), so nested calls grow the SQL in step,
    not twice or more a level."""
    for node in reversed(list(tree.find_all(exp.Substring, exp.Stuff, exp.Repeat, exp.Space, exp.Left, exp.Right,
                                            exp.Translate, exp.StrPosition))):
        if isinstance(node, exp.StrPosition):
            _charindex(node)
        elif isinstance(node, (exp.Left, exp.Right)):
            _left_right(node)
        elif isinstance(node, exp.Translate):
            _translate_lists(node)
        elif isinstance(node, exp.Substring):
            _substring(node)
        elif isinstance(node, exp.Stuff):
            _stuff(node)
        elif isinstance(node, (exp.Repeat, exp.Space)):
            _repeat(node)


# what a rewrite may copy freely: a column, a literal, or a cast or sign of one
_SMALL = (exp.Column, exp.Identifier, exp.Literal, exp.Null, exp.Boolean, exp.National, exp.Neg, exp.Paren, exp.Cast,
          exp.Trunc, exp.DataType, exp.DataTypeParam, exp.Var)
_BOUND = "__kf_bound_args"  # a lambda parameter no user column is likely to share


def _small(node: exp.Expression | None) -> bool:
    if node is None:
        return True
    nodes = list(node.walk())
    return len(nodes) <= 12 and all(isinstance(n, _SMALL) for n in nodes)


def _once(values: list[exp.Expression | None], build: Callable[..., exp.Expression]) -> exp.Expression:
    """``build(*values)``, with each value that isn't small read once: when any isn't, all of those are bound in one
    struct, as LIST_TRANSFORM([STRUCT_PACK(a := ..., ...)], __kf_bound_args -> ...)[1], and ``build`` gets its .a and so
    on in their place. So a rewrite can name an argument twice without copying a call nested in it, and the lambda's
    body holds no subquery, which DuckDB doesn't allow there. ``build`` may copy what it gets freely."""
    if all(_small(v) for v in values):
        return build(*(v.copy() if v is not None else None for v in values))
    fields: list[exp.Expression] = []
    args: list[exp.Expression | None] = []
    for i, value in enumerate(values):
        if _small(value):
            args.append(value.copy() if value is not None else None)
            continue
        name = "abcdefgh"[i]
        assert value is not None
        fields.append(exp.PropertyEQ(this=exp.to_identifier(name), expression=value.copy()))
        args.append(exp.column(name, table=_BOUND))
    pack = exp.Anonymous(this="STRUCT_PACK", expressions=fields)
    bound = exp.func("LIST_TRANSFORM", exp.Array(expressions=[pack]),
                     exp.Lambda(this=build(*args), expressions=[exp.to_identifier(_BOUND)]))
    return exp.Bracket(this=bound, expressions=[exp.Literal.number(1)], offset=1)  # DuckDB lists count from 1


def _once_each(values: list[exp.Expression], build: Callable[..., exp.Expression]) -> exp.Expression:
    """``_once`` without a struct, for HAVING: each value that isn't small is bound by its own one-element
    LIST_TRANSFORM, the later ones inside the earlier ones' lambdas, so each is still read once."""
    args: list[exp.Expression] = [v.copy() if _small(v) else exp.column(f"{_BOUND}_{'abcdefgh'[i]}")
                                  for i, v in enumerate(values)]
    out = build(*args)
    for i in reversed(range(len(values))):
        if _small(values[i]):
            continue
        bound = exp.func("LIST_TRANSFORM", exp.Array(expressions=[values[i].copy()]),
                         exp.Lambda(this=out, expressions=[exp.to_identifier(f"{_BOUND}_{'abcdefgh'[i]}")]))
        out = exp.Bracket(this=bound, expressions=[exp.Literal.number(1)], offset=1)
    return out


def _whole_count(count: exp.Expression) -> exp.Expression:
    """A count or length as T-SQL makes it an int: toward zero."""
    return count.copy() if _whole(count, 0) else exp.cast(exp.Trunc(this=count.copy()), "BIGINT")


# No text is longer than this (2 GB in T-SQL), so a longer LEFT or RIGHT is the whole text; DuckDB stops past 2^32 - 1.
_LONGEST = 2 ** 31 - 1


def _left_right(node: exp.Left | exp.Right) -> None:
    """``LEFT`` and ``RIGHT``: a negative length is an error (see _string_edges)."""
    name = "LEFT" if isinstance(node, exp.Left) else "RIGHT"
    length = node.expression
    message = f"Invalid length parameter passed to the {name} function."
    value = _number(length)
    if value is not None:
        # T-SQL makes the length an integer first, toward zero: LEFT(s, -0.5) is ''. It takes a bigint, so a
        # literal past one, or past a float (400 nines), is T-SQL's overflow error, not Python's.
        # A whole literal is read exactly (a float would round 9223372036854775807 up past a bigint).
        # So is a negated one: -9223372036854775809 as a float rounds to -2**63, inside a bigint.
        exact = _digits(length.name, "bigint") if _whole(length, 0) else \
            -_digits(length.this.name, "bigint") if isinstance(length, exp.Neg) and _whole(length.this, 0) else \
            int(value) if math.isfinite(value) else _INFINITE
        whole = _in_range(exact, "bigint")
        if whole < 0:
            raise ValueError(message)  # T-SQL's 536, in its words (WR-719)
        if not _whole(length, 0) or whole > _LONGEST:  # 2.0, 1e1, 2.7: DuckDB rounds or won't bind them
            node.set("expression", exp.Literal.number(min(whole, _LONGEST)))
        return
    if _whole(length, 0):
        return

    def build(text: exp.Expression, n: exp.Expression) -> exp.Expression:
        whole = _whole_count(n)
        longest = exp.func("LEAST", whole.copy(), exp.Literal.number(_LONGEST))
        call = type(node)(this=text, expression=longest)
        negative = exp.LT(this=whole.copy(), expression=exp.Literal.number(0))
        # LEAST skips a NULL, which would keep the whole text; a NULL length gives NULL in T-SQL.
        unknown = exp.Is(this=whole, expression=exp.null())
        return exp.Case(ifs=[exp.If(this=unknown, true=exp.null()),
                             exp.If(this=negative, true=exp.func("ERROR", exp.Literal.string(message)))], default=call)
    node.replace(_once([node.this, length], build))


def _translate_lists(node: exp.Translate) -> None:
    """``TRANSLATE``: lists of different lengths are an error (see _string_edges)."""
    source, target = node.args["from_"], node.args["to"]
    message = ("The second and third arguments of the TRANSLATE function must contain an equal number "
               "of characters.")
    if all(isinstance(x, exp.Literal) and x.is_string for x in (source, target)):
        if len(source.name) != len(target.name):
            raise ValueError(f"This T-SQL can't be run on the local engine: {message} T-SQL gives the same error.")
        return

    def build(text: exp.Expression, a: exp.Expression, b: exp.Expression) -> exp.Expression:
        differ = exp.NEQ(this=exp.func("LENGTH", a.copy()), expression=exp.func("LENGTH", b.copy()))
        return exp.Case(ifs=[exp.If(this=differ, true=exp.func("ERROR", exp.Literal.string(message)))],
                        default=exp.Translate(this=text, from_=a, to=b))
    node.replace(_once([node.this, source, target], build))


def _int_literal(node: exp.Expression | None) -> exp.Expression | None:
    """A number literal with a fraction (``2.7``, ``-0.5``, ``1e1``) as the bigint T-SQL makes it: cut toward zero
    (functions/cast-and-convert-transact-sql, "Truncating and rounding results": decimal and float to an integer
    type truncate). Past a bigint is T-SQL's overflow error. Anything else is returned as it is."""
    value = _number(node)
    if node is None or value is None or _whole(node, 0) or isinstance(node, exp.Neg) and _whole(node.this, 0):
        return node  # a whole number is _bigint_literal's, read from its digits
    return exp.Literal.number(_in_range(int(value) if math.isfinite(value) else _INFINITE, "bigint"))


def _bigint_literal(node: exp.Expression | None) -> None:
    """T-SQL's overflow error for a whole literal, or a negated one, that a bigint can't hold: a bigint count,
    start or length past one, which DuckDB would read as a HUGEINT or a decimal and answer in its own words."""
    if isinstance(node, exp.Neg) and _whole(node.this, 0):
        _in_range(-_digits(node.this.name, "bigint"), "bigint")
    elif _whole(node, 0):
        assert node is not None
        _in_range(_digits(node.name, "bigint"), "bigint")


def _substring(node: exp.Substring) -> None:
    """``SUBSTRING`` at a start below 1 or with a negative length (see _string_edges). A start or length with a
    fraction is made a bigint first, toward zero, as T-SQL converts it (DuckDB's SUBSTRING didn't bind a decimal
    or a float)."""
    for key in ("start", "length"):
        if node.args.get(key) is not None:
            node.set(key, _int_literal(node.args[key]))
    start, length = node.args.get("start"), node.args.get("length")
    _bigint_literal(start)
    _bigint_literal(length)
    if start is None or length is None or (_whole(start, 1) and _whole(length, 0)):
        return

    def build(text: exp.Expression, st: exp.Expression, n: exp.Expression) -> exp.Expression:
        st, n = (v if _number(v) is not None else _whole_count(v) for v in (st, n))
        cut: exp.Expression = exp.Substring(this=text, start=st.copy(), length=n.copy())
        if not _whole(start, 1):
            first = exp.func("GREATEST", st.copy(), exp.Literal.number(1))
            count = exp.func("GREATEST", exp.paren(st.copy() + n.copy() - first.copy(), copy=False),
                             exp.Literal.number(0))
            # GREATEST skips NULLs, so a NULL start or length is kept NULL first, as in T-SQL.
            unknown = exp.or_(exp.Is(this=st.copy(), expression=exp.null()),
                              exp.Is(this=n.copy(), expression=exp.null()))
            cut = exp.Case(ifs=[exp.If(this=unknown, true=exp.null())],
                           default=exp.Substring(this=text.copy(), start=first, length=count))
        if not _whole(length, 0):
            negative = exp.LT(this=n.copy(), expression=exp.Literal.number(0))
            error = exp.func("ERROR", exp.Literal.string("Invalid length parameter passed to the SUBSTRING function."))
            cut = exp.Case(ifs=[exp.If(this=negative, true=error)], default=cut)
        return cut
    node.replace(_once([node.this, start, length], build))


def _stuff(node: exp.Stuff) -> None:
    """``STUFF`` past the text's edges, or with a negative length or a NULL insert (see _string_edges)."""
    def build(text: exp.Expression, st: exp.Expression, n: exp.Expression, put: exp.Expression) -> exp.Expression:
        past = exp.or_(exp.LT(this=st.copy(), expression=exp.Literal.number(1)),
                       exp.GT(this=st.copy(), expression=exp.func("LENGTH", text.copy())),
                       exp.LT(this=n.copy(), expression=exp.Literal.number(0)))
        call = exp.Stuff(this=text, start=st, length=n,
                         expression=exp.func("COALESCE", put, exp.Literal.string("")))
        return exp.Case(ifs=[exp.If(this=past, true=exp.null())], default=call)
    node.replace(_once([node.this, node.args["start"], node.args["length"], node.expression], build))


_REPLICATE_CUT = ("REPLICATE gives more than {most} here, and a Fabric Warehouse cuts the result there, because "
                  "its input isn't {kind}(MAX). Cast the input to {kind}(MAX) to keep the whole result, as the "
                  "warehouse needs too, or use LEFT to cut it on purpose.")


def _replicate_inputs(tree: exp.Expression) -> None:
    """Mark each REPLICATE by its input as written: "max" for a cast or CONVERT to VARCHAR(MAX) or NVARCHAR(MAX),
    "national" for N'' text or a cast to NVARCHAR or NCHAR, else "text" (see _repeat). An outer REPLICATE of an
    inner one takes the inner one's kind, as a warehouse types the inner result."""
    for node in reversed(list(tree.find_all(exp.Repeat))):  # innermost first
        value = node.this
        if isinstance(value, exp.Repeat) and "kf_replicate" in value.meta:
            node.meta["kf_replicate"] = value.meta["kf_replicate"]
            continue
        kind = value.args.get("to") if isinstance(value, exp.Cast) else \
            value.this if isinstance(value, exp.Convert) else None
        if isinstance(kind, exp.DataType) and any(isinstance(p, exp.DataTypeParam) and p.name.upper() == "MAX"
                                                  for p in kind.expressions):
            node.meta["kf_replicate"] = "max"
        elif isinstance(value, exp.National) or (isinstance(kind, exp.DataType) and kind.this in (
                exp.DataType.Type.NVARCHAR, exp.DataType.Type.NCHAR)):
            node.meta["kf_replicate"] = "national"


def _repeat(node: exp.Repeat | exp.Space) -> None:
    """``REPLICATE(s, n)`` and ``SPACE(n)``: the count cut toward zero and NULL when negative (#2978), and REPLICATE
    refused at the row where T-SQL would cut the result at 8,000 bytes (4,000 characters of N'' text) because ``s``
    isn't VARCHAR(MAX) or NVARCHAR(MAX) (WR-235)."""
    replicate = isinstance(node, exp.Repeat)
    key = "times" if replicate else "this"
    count = node.args.get(key)
    if count is None:
        return
    # REPLICATE takes any integer type, bigint included; SPACE takes an int (functions/replicate-transact-sql,
    # functions/space-transact-sql). A negative count is NULL for both, as SQL Server answers it.
    width = "bigint" if replicate else "int"
    value = _number(count)
    if isinstance(count, exp.Neg) and _whole(count.this, 0):
        _in_range(-_digits(count.this.name, width), width)  # exactly: a float rounds -2**63 - 1 into a bigint
    if not _whole(count, 0) and value is not None and math.isfinite(value) and int(value) >= 0:
        count = exp.Literal.number(_in_range(int(value), width))  # 1.7 is 1 and -0.5 is 0: toward zero, as T-SQL
        node.set(key, count)
    elif _whole(count, 0):
        _in_range(_digits(count.name, width), width)
    elif value is not None and not math.isfinite(value):  # 1e400, or more digits than a float holds
        _in_range(_INFINITE, width)
    kind = node.meta.get("kf_replicate", "text") if replicate else "max"
    if _whole(count, 0) and kind == "max":
        return
    national = kind == "national"
    most = 4000 if national else 8000

    if not _whole(count, 0):
        # #3007: text is a whole number or an error, a number is cut toward zero. _int_of names its value several
        # times, so the count is read once first: RAND() is one value, and a nested call isn't copied.
        count = _once([count], lambda c: _int_of(c, width))

    def build(n: exp.Expression, text: exp.Expression | None) -> exp.Expression:
        whole = n
        ifs = []
        if not _whole(n, 0):
            if not replicate:  # a bigint past an int; a REPLICATE count past a bigint stops in _int_of's cast
                ifs.append(_past(whole, width))
            ifs.append(exp.If(this=exp.LT(this=whole.copy(), expression=exp.Literal.number(0)), true=exp.null()))
        if text is not None and kind != "max" and not _known_within(text, n, national, most):
            one = exp.func("LENGTH", text.copy()) if national else \
                exp.Anonymous(this="STRLEN", expressions=[exp.cast(text.copy(), "VARCHAR")])
            size = exp.Mul(this=exp.cast(one, "DOUBLE"), expression=whole.copy())  # DOUBLE: a huge count can't overflow
            message = _REPLICATE_CUT.format(most=f"{most:,} {'characters' if national else 'bytes'}",
                                            kind="NVARCHAR" if national else "VARCHAR")
            ifs.append(exp.If(this=exp.GT(this=size, expression=exp.Literal.number(most)),
                              true=exp.func("ERROR", exp.Literal.string(_NOT_YET + message))))
        call = exp.Repeat(this=text, times=whole) if text is not None else exp.Space(this=whole)
        return exp.Case(ifs=ifs, default=call) if ifs else call
    node.replace(_once([count, node.this if replicate else None], build))


def _known_within(text: exp.Expression, n: exp.Expression, national: bool, most: int) -> bool:
    """A literal input repeated a literal number of times, within the limit: no check at run time is needed."""
    literal = text.this if isinstance(text, exp.National) else text
    if not (isinstance(literal, exp.Literal) and literal.is_string and _whole(n, 0)):
        return False
    size = len(literal.name) if national else len(literal.name.encode("utf-8"))
    return size * int(n.name.lstrip("0") or "0") <= most


_INT_TEXT = re.compile(r"\s*([+-]?[0-9]+)?\s*")  # '' and spaces alone are 0, as T-SQL converts them
_INFINITE = 2 ** 64  # a literal past a float: past any int too
_RANGES = {"int": (-2 ** 31, 2 ** 31 - 1), "bigint": (-2 ** 63, 2 ** 63 - 1)}


def _digits(text: str, size: str) -> int:
    """A whole number's text as an int; T-SQL's overflow error past 20 digits, before Python's int() reads it
    (it stops at 4,300 digits with an error of its own)."""
    text = text.strip()
    sign = -1 if text.startswith("-") else 1
    body = text.lstrip("+-").lstrip("0")  # leading zeros count for nothing, also in int()'s 4,300 digits
    if len(body) > 20:
        raise ValueError(f"{_NOT_YET}{_OVERFLOW.format(kind=size)} T-SQL gives the same error.")
    return sign * int(body or "0")


def _in_range(value: int, size: str) -> int:
    """``value``, or T-SQL's overflow error when an int or a bigint (``size``) can't hold it."""
    low, high = _RANGES[size]
    if not low <= value <= high:
        raise ValueError(f"{_NOT_YET}{_OVERFLOW.format(kind=size)} T-SQL gives the same error.")
    return value


def _past(value: exp.Expression, size: str) -> exp.If:
    """The CASE branch that stops with T-SQL's overflow error when ``value`` is past an int or a bigint."""
    low, high = _RANGES[size]
    outside = exp.Not(this=exp.Between(this=value.copy(), low=exp.Literal.number(low), high=exp.Literal.number(high)))
    return exp.If(this=outside, true=exp.func("ERROR", exp.Literal.string(_OVERFLOW.format(kind=size))))


def _int_of(value: exp.Expression, size: str = "int") -> exp.Expression:
    """``value`` made an int as T-SQL makes a count or code one: a number is cut toward zero, and text
    must be a whole number (``'66'`` is 66, ``'6.5'`` is a conversion error, as in T-SQL; DuckDB's cast
    would round it). A column's type isn't known here, so both ways are written and DuckDB keeps the
    one its type takes; each reads the value through VARCHAR so that both bind whatever the type."""
    if isinstance(value, exp.Literal) and value.is_string:
        if not _INT_TEXT.fullmatch(value.name):
            raise ValueError(f"{_NOT_YET}{_not_whole(value.name, size)} T-SQL gives the same error.")
        return exp.Literal.number(_in_range(_digits(value.name, size), size))
    text = exp.cast(value.copy(), "VARCHAR")
    if size == "int":
        message: exp.Expression = exp.DPipe(
            this=exp.DPipe(this=exp.Literal.string("Conversion failed when converting the varchar value '"),
                           expression=_echoed(text)),
            expression=exp.Literal.string("' to data type int."))
    else:
        message = exp.Literal.string(_not_whole("", size))
    whole = exp.func("COALESCE", exp.Nullif(this=exp.func("TRIM", text.copy()), expression=exp.Literal.string("")),
                     exp.Literal.string("0"))
    strict = exp.Case(ifs=[exp.If(this=exp.func("REGEXP_FULL_MATCH", text.copy(), exp.Literal.string(_INT_TEXT.pattern)),
                                  true=exp.cast(whole, "BIGINT"))],
                      default=exp.func("ERROR", message))
    is_text = exp.EQ(this=exp.func("TYPEOF", value.copy()), expression=exp.Literal.string("VARCHAR"))
    cut = exp.cast(exp.Trunc(this=exp.cast(text.copy(), "DOUBLE")), "BIGINT")
    return exp.Case(ifs=[exp.If(this=is_text, true=strict)], default=cut)


_ECHOED = 1000  # SQL Server cuts an error message at 2,047 characters; a long cell is cut well before that


def _echoed(value: exp.Expression) -> exp.Expression:
    """The value an error message shows, cut to its first ``_ECHOED`` characters so a huge cell can't flood
    the error panel (WR-247 review)."""
    return exp.Left(this=value.copy(), expression=exp.Literal.number(_ECHOED))


def _not_whole(text: str, size: str) -> str:
    """T-SQL's error for text that isn't a whole number, made an int or a bigint."""
    if size == "int":
        return f"Conversion failed when converting the varchar value '{text}' to data type int."
    return f"Error converting data type varchar to {size}."


def _char_codes(tree: exp.Expression) -> None:
    """ASCII, UNICODE and CHAR at their edges, as T-SQL answers them:

    - ``ASCII('')`` and ``UNICODE('')`` are NULL (DuckDB gave 0 and -1).
    - ``CHAR(n)`` is NULL outside 0 to 255 ("CHAR returns a NULL value for integer expressions outside this
      input range", functions/char-transact-sql), and a count with a fraction is made an int first, toward
      zero (DuckDB gave the code point, stopped below 0, and didn't bind a decimal)."""
    for node in reversed(list(tree.find_all(exp.Ascii, exp.Unicode, exp.Chr))):  # deepest first: see _once
        if isinstance(node, exp.Chr) and node.meta.get(_NCHAR):
            _nchar(node)
            continue
        if isinstance(node, (exp.Ascii, exp.Unicode)):
            text = node.this
            if isinstance(node, exp.Ascii) and isinstance(text, exp.Literal) and text.is_string and text.name:
                node.replace(exp.Literal.number(text.name.encode("utf-8")[0]))  # WR-1030: see _first_byte
                continue
            if not (isinstance(text, exp.Literal) and text.is_string and text.name):
                node.set("this", exp.Nullif(this=text.copy(), expression=exp.Literal.string("")))
            if isinstance(node, exp.Ascii):
                node.replace(_once([node.copy()], _first_byte))
            continue
        if len(node.expressions) != 1:  # sqlglot keeps the others but writes only the first
            raise ValueError("The char function requires 1 argument(s). Nothing ran, because T-SQL stops on it too.")
        code = node.expressions[0]
        value = _number(code)
        if value is not None:
            whole = _in_range(int(value) if math.isfinite(value) else _INFINITE, "int")
            node.replace(exp.Chr(expressions=[exp.Literal.number(whole)]) if 0 <= whole <= 255
                         else exp.cast(exp.null(), "TEXT"))
            continue
        # The code is read once, and then its int once, so CHAR(RAND() * 300) draws one number, checks and
        # converts that one, and a call nested in the code is written once.
        node.replace(_once([code], lambda c: _once([_int_of(c)], _char_of)))


_LAST_CODE = 0x10FFFF
_SURROGATES = (0xD800, 0xDFFF)
_SURROGATE = ("NCHAR of 55296 to 57343 (0xD800 to 0xDFFF) isn't mapped yet. Each is half of a UTF-16 surrogate pair, "
              "which the local engine's text can't hold. Give the character's own code, such as NCHAR(143743).")


_NCHAR = "kf_nchar"


def _text_calls(tree: exp.Expression) -> None:
    """WR-276: NCHAR and STRING_ESCAPE as text before the types are read, so ``NCHAR(65) + 'b'`` joins two strings.
    NCHAR becomes CHAR's node, marked, and _char_codes gives it NCHAR's range."""
    for call in reversed(list(tree.find_all(exp.Anonymous))):  # deepest first
        name, args = call.name.upper(), call.expressions
        if name == "NCHAR" and len(args) == 1:
            node = exp.Chr(expressions=[args[0]])
            node.meta[_NCHAR] = True
            call.replace(node)
        elif name == "STRING_ESCAPE" and len(args) == 2:
            call.replace(_string_escape(args))


def _nchar(node: exp.Chr) -> None:
    """``NCHAR(n)`` (WR-276): the Unicode character n, for 0 to 1114111 (functions/nchar-transact-sql, with a
    collation that supports supplementary characters, as a warehouse's UTF-8 one does), and NULL outside it; a count
    with a fraction is made an int first, as CHAR's is. sqlglot read NCHAR as the type, and DuckDB stopped."""
    code = node.expressions[0]
    value = _number(code)
    if value is not None:
        whole = _in_range(int(value) if math.isfinite(value) else _INFINITE, "int")
        if _SURROGATES[0] <= whole <= _SURROGATES[1]:
            raise ValueError(_NOT_YET + _SURROGATE)
        node.replace(exp.Chr(expressions=[exp.Literal.number(whole)]) if 0 <= whole <= _LAST_CODE
                     else exp.cast(exp.null(), "TEXT"))
        return
    node.replace(_once([code], lambda c: _once([_int_of(c)], _nchar_of)))


def _nchar_of(v: exp.Expression) -> exp.Expression:
    """``NCHAR`` of the int ``v``: T-SQL's overflow error past an int, NULL outside 0 to 1114111."""
    half = exp.Between(this=v.copy(), low=exp.Literal.number(_SURROGATES[0]), high=exp.Literal.number(_SURROGATES[1]))
    inside = exp.Between(this=v.copy(), low=exp.Literal.number(0), high=exp.Literal.number(_LAST_CODE))
    return exp.Case(ifs=[_past(v, "int"), exp.If(this=half, true=exp.func("ERROR", exp.Literal.string(_SURROGATE))),
                         exp.If(this=inside, true=exp.Chr(expressions=[exp.cast(v.copy(), "INT")]))])


_UTF8_LEADS = ((128, 0, 1), (2048, 192, 64), (65536, 224, 4096))  # below, first byte's base, code divided by


def _first_byte(code: exp.Expression) -> exp.Expression:
    """WR-1030: ``ASCII`` of a character past 127 is the first byte of its UTF-8 form, as a warehouse's UTF-8 text
    gives it (functions/ascii-transact-sql: ``ASCII('æ')`` is 195, "the ASCII function is capable of reading the
    first 7-bit stream"). DuckDB's ASCII gave the code point, 230. ``code`` is that code point, read once."""
    ifs = [exp.If(this=exp.LT(this=code.copy(), expression=exp.Literal.number(below)),
                  true=code.copy() if base == 0 else
                  exp.Add(this=exp.Literal.number(base),
                          expression=exp.IntDiv(this=code.copy(), expression=exp.Literal.number(step))))
           for below, base, step in _UTF8_LEADS]
    return exp.Case(ifs=ifs, default=exp.Add(this=exp.Literal.number(240),
                                             expression=exp.IntDiv(this=code.copy(),
                                                                   expression=exp.Literal.number(262144))))


def _char_of(v: exp.Expression) -> exp.Expression:
    """``CHAR`` of the int ``v``: T-SQL's overflow error past an int, NULL outside 0 to 255."""
    inside = exp.Between(this=v.copy(), low=exp.Literal.number(0), high=exp.Literal.number(255))
    return exp.Case(ifs=[_past(v, "int"), exp.If(this=inside, true=exp.Chr(expressions=[exp.cast(v.copy(), "INT")]))])


def _key_columns(tree: exp.Expression) -> None:
    """A table's ``PRIMARY KEY (a, b)`` names its columns only, as DuckDB takes them: sqlglot's T-SQL reader
    gives each an order (``a NULLS FIRST``), which DuckDB can't read there, and an ASC or DESC changes nothing
    about which rows a key allows."""
    for key in tree.find_all(exp.PrimaryKey):
        for ordered in [e for e in key.expressions if isinstance(e, exp.Ordered)]:
            ordered.replace(ordered.this)


_SHARP_S = "\u00df"  # ß


def _sharp_s(tree: exp.Expression) -> None:
    """``UPPER`` keeps ``ß``, as T-SQL does: it has no one-letter capital in Unicode's simple case mapping, which
    T-SQL follows, and DuckDB alone gives the capital ``ẞ``. The text is split at each ``ß``, the parts are made
    upper case, and the ``ß`` are put back, so the value is read once."""
    for node in reversed(list(tree.find_all(exp.Upper))):  # deepest first, so an outer UPPER copies a rewritten one
        text = node.this
        if isinstance(text, exp.Literal) and _SHARP_S not in text.name:
            if not text.is_string:  # UPPER(5) is '5', as T-SQL makes the number text
                node.set("this", exp.cast(text.copy(), "VARCHAR"))
            continue
        part = exp.to_identifier("kf_tsql_part_")
        # sqlglot's own nodes, not anonymous calls, so the query doesn't need DuckDB's function list read
        parts = exp.Split(this=exp.cast(text.copy(), "VARCHAR"), expression=exp.Literal.string(_SHARP_S))
        upper = exp.Transform(this=parts, expression=exp.Lambda(this=exp.Upper(this=exp.column(part.copy())),
                                                                expressions=[part]))
        node.replace(exp.ArrayToString(this=upper, expression=exp.Literal.string(_SHARP_S)))


def _charindex(node: exp.StrPosition) -> None:
    """``CHARINDEX`` as T-SQL answers it at its edges (see _string_edges)."""
    if node.args.get("position") is not None:  # a start with a fraction is cut toward zero (see _int_literal)
        node.set("position", _int_literal(node.args["position"]))
    start, find, text = node.args.get("position"), node.args["substr"], node.this
    value = _number(start)
    if start is not None and value is not None and value <= 1:
        node.set("position", None)  # 0, negative or 1: from the start
        start = None
    plain_find = isinstance(find, exp.Literal) and find.is_string and find.name
    if plain_find and (start is None or value is not None or isinstance(start, exp.Null)):
        return

    def build(t: exp.Expression, f: exp.Expression, st: exp.Expression | None) -> exp.Expression:
        position = st
        if st is not None and value is None and not isinstance(start, exp.Null):
            # A NULL start keeps the answer NULL, as GREATEST alone (which skips NULLs) wouldn't.
            position = exp.Case(ifs=[exp.If(this=exp.Is(this=st.copy(), expression=exp.null()), true=exp.null())],
                                default=exp.func("GREATEST", _whole_count(st), exp.Literal.number(1)))
        call = exp.StrPosition(this=t.copy(), substr=f.copy(), position=position)
        if plain_find:
            return call
        empty = exp.EQ(this=exp.func("LENGTH", f.copy()), expression=exp.Literal.number(0))
        unknown = exp.Is(this=t.copy(), expression=exp.null())
        return exp.Case(ifs=[exp.If(this=unknown, true=exp.null()), exp.If(this=empty, true=exp.Literal.number(0))],
                        default=call)
    node.replace(_once([text, find, start], build))


_DATEDIFF_OVERFLOW = ("The datediff function resulted in an overflow. The number of dateparts separating two "
                      "date/time instances is too large. Try to use datediff with a less precise datepart.")


def _int_datediff(node: exp.DateDiff) -> None:
    """``DATEDIFF`` is an int in T-SQL, and a count past an int's range is an error there (WR-208:
    ``DATEDIFF(millisecond, ...)`` over more than 24 days), where DuckDB gives a BIGINT. ``DATEDIFF_BIG``
    keeps the BIGINT."""
    def build(count: exp.Expression) -> exp.Expression:
        # WR-270: a NULL date gives NULL (functions/datediff-transact-sql), so only a count known to be out of
        # range is the error; the count is read once.
        fits = exp.Between(this=count.copy(), low=exp.Literal.number(-(2 ** 31)),
                           high=exp.Literal.number(2 ** 31 - 1))
        error = exp.cast(exp.Anonymous(this="error", expressions=[exp.Literal.string(_DATEDIFF_OVERFLOW)]), "INT")
        return exp.Case(ifs=[exp.If(this=exp.Not(this=exp.paren(fits, copy=False)), true=error)],
                        default=exp.cast(count, "INT"))
    node.replace(_once([node.copy()], build))


def _sunday_weeks(node: exp.DateDiff, shift: int = 1) -> None:
    """``DATEDIFF(week, a, b)`` counts the Sundays crossed from ``a`` to ``b``, whatever the time of day
    (DATEFIRST doesn't change it); DuckDB's counts whole weeks, so Saturday to Sunday was 0, not 1. A
    day later each Sunday is a Monday, which starts DuckDB's weeks: count the days between those.
    ``shift=0`` counts Mondays, for ``iso_week``."""
    def monday(day: exp.Expression) -> exp.Expression:
        shifted = exp.Add(this=exp.cast(day.copy(), "DATE"), expression=exp.Literal.number(shift))
        return exp.Anonymous(this="DATE_TRUNC", expressions=[exp.Literal.string("week"), shifted])

    days = exp.Anonymous(this="DATE_DIFF", expressions=[exp.Literal.string("day"), monday(node.expression),
                                                        monday(node.this)])
    node.replace(exp.paren(exp.IntDiv(this=days, expression=exp.Literal.number(7)), copy=False))


# T-SQL's date parts by every name it takes (sqlglot reads some as other dialects do: Y as year,
# W as week, M in DATETRUNC as minute), and the functions each may be used with.
_DATEPARTS = {name: part for part, names in {
    "YEAR": ("YEAR", "YY", "YYYY"), "QUARTER": ("QUARTER", "QQ", "Q"), "MONTH": ("MONTH", "MM", "M"),
    "DAYOFYEAR": ("DAYOFYEAR", "DY", "Y"), "DAY": ("DAY", "DD", "D"), "WEEK": ("WEEK", "WK", "WW"),
    "WEEKDAY": ("WEEKDAY", "DW", "W"), "HOUR": ("HOUR", "HH"), "MINUTE": ("MINUTE", "MI", "N"),
    "SECOND": ("SECOND", "SS", "S"), "MILLISECOND": ("MILLISECOND", "MS"), "MICROSECOND": ("MICROSECOND", "MCS"),
    "NANOSECOND": ("NANOSECOND", "NS"), "ISO_WEEK": ("ISO_WEEK", "ISOWK", "ISOWW"),
}.items() for name in names}
_TIME_PARTS = {"HOUR", "MINUTE", "SECOND", "MILLISECOND", "MICROSECOND", "NANOSECOND"}
_TAKES = {
    "DATEADD": set(_DATEPARTS.values()) - {"ISO_WEEK", "NANOSECOND"},
    "DATEDIFF": set(_DATEPARTS.values()) - {"NANOSECOND"},
    "DATETRUNC": set(_DATEPARTS.values()) - {"WEEKDAY", "NANOSECOND"},
}
# What each T-SQL part is in DuckDB: day of year and weekday count in days.
_DUCKDB_PART = {"DAYOFYEAR": "DAY", "WEEKDAY": "DAY", "ISO_WEEK": "WEEK"}


def _datepart(node: exp.Expression, function: str) -> str:
    """The T-SQL date part of ``node``, which is set to DuckDB's name for it. Raises ValueError for one T-SQL
    doesn't take there, and for nanoseconds, which the local engine doesn't keep."""
    unit = node.args.get("unit")
    name = unit.name.upper() if unit is not None else "DAY"
    part = _DATEPARTS.get(name)
    if part == "NANOSECOND":
        raise ValueError(f"{function} with nanosecond can't be run on the local engine: its times are kept to the "
                         "microsecond.")
    if part not in _TAKES[function]:
        raise ValueError(f"{function} doesn't take the date part {name.lower()}.")
    node.set("unit", exp.var(_DUCKDB_PART.get(part, part)))
    return part


_DATE_ADD_OVERFLOW = "Adding a value to a ''{kind}'' column caused an overflow."
_DATE_PARTS_INVALID = "Cannot construct data type date, some of the arguments have values which are not valid."


def _date_add_in_range(node: exp.Expression, kind: str) -> None:
    """WR-719: ``DATEADD`` past 9999-12-31 or before 0001-01-01 is error 517 in T-SQL (Database Engine events and
    errors, 517: "Adding a value to a '%ls' column caused an overflow."). DuckDB's dates go on past 9999, so the
    value stopped only when it was shown, and a WHERE or an INSERT took year 10000 as it was. The DATEADD inside
    EOMONTH stops too, in words of its own."""
    if not isinstance(node, exp.DateAdd):
        return
    outer = node.parent
    while isinstance(outer, exp.Cast):
        outer = outer.parent
    to = "DATE" if kind == "date" else "TIMESTAMP"
    message = _DATE_ADD_OVERFLOW.format(kind=kind)
    if isinstance(outer, exp.LastDay):  # EOMONTH's page names no error, so it has no number here
        message = "EOMONTH''s result is past 9999-12-31 or before 0001-01-01. Check the date and the months you add to it."
    # a datetime2(7) value is a TIMESTAMP_NS, which DuckDB 2.0.1 can't compare with a DATE; read as TIMESTAMP it can
    seen = "kf_value" if kind == "date" else "CAST(kf_value AS TIMESTAMP)"
    _checked(node, f"CASE WHEN {seen} < CAST('0001-01-01' AS DATE) OR {seen} >= CAST('10000-01-01' AS DATE) "
                   f"THEN CAST(error('{message}') AS {to}) ELSE kf_value END")


def _date_from_parts(node: exp.DateFromParts) -> None:
    """WR-719: ``DATEFROMPARTS`` of a date that isn't there is error 289 in T-SQL (functions/datefromparts-transact-sql:
    "For invalid arguments, DATEFROMPARTS will raise an error"; Database Engine events and errors, 289). DuckDB's
    MAKE_DATE stopped in its own words for 2024-02-30, and made year 10000 or year 0 a date."""
    parts = [node.args.get(k) for k in ("year", "month", "day")]
    if any(not isinstance(p, exp.Expression) or _volatile(p) for p in parts):
        return
    template = sqlglot.parse_one(
        "CASE WHEN __y IS NULL OR __m IS NULL OR __d IS NULL THEN CAST(NULL AS DATE) "
        "WHEN __y BETWEEN 1 AND 9999 AND __m BETWEEN 1 AND 12 AND __d BETWEEN 1 AND 31 "
        "AND __d <= DAY(LAST_DAY(MAKE_DATE(CAST(LEAST(GREATEST(__y, 1), 9999) AS BIGINT), "
        "CAST(LEAST(GREATEST(__m, 1), 12) AS BIGINT), 1))) "
        "THEN MAKE_DATE(CAST(__y AS BIGINT), CAST(__m AS BIGINT), CAST(__d AS BIGINT)) "
        f"ELSE CAST(error('{_DATE_PARTS_INVALID}') AS DATE) END", read="duckdb")

    def build(*read: exp.Expression) -> exp.Expression:  # each part read once, so nesting grows linearly
        filled = template.copy()
        assert isinstance(filled, exp.Expression)
        by_name = dict(zip(("__y", "__m", "__d"), read, strict=True))
        for holder in list(filled.find_all(exp.Column)):
            if holder.name in by_name:
                holder.replace(exp.Paren(this=by_name[holder.name].copy()))
        return filled

    node.replace(_once(parts, build))


_ARITHMETIC_OPS: dict[type[exp.Expression], str] = {exp.Add: "+", exp.Sub: "-", exp.Mul: "*", exp.Div: "/", exp.Mod: "%"}


def _no_bit_arithmetic(node: exp.Expression, info: exp.Expression) -> None:
    """WR-720: ``+`` takes "any one of the data types in the numeric category except the bit data type"
    (language-elements/add-transact-sql; - * / % the same), so arithmetic on a bit is refused by name. DuckDB
    stopped with its own binder error."""
    op = _ARITHMETIC_OPS.get(type(node))
    if op is None or not isinstance(node, exp.Binary):
        return
    if _is(info.this.type, _BITS) or _is(info.expression.type, _BITS):
        raise ValueError(_NOT_YET + f"{op} with a bit value isn't mapped yet, because T-SQL's reference leaves bit "
                         "out of arithmetic. Nothing ran. CAST the bit to INT first.")


def _stays_a_date(node: exp.Expression) -> None:
    """``DATEADD`` and ``DATETRUNC`` on a date give a date, as in T-SQL (DuckDB gives a timestamp). A time
    part on a date is an error there too."""
    unit = node.args.get("unit")
    name = unit.name.upper() if unit is not None else "DAY"
    if _DATEPARTS.get(name) in _TIME_PARTS:
        raise _unsupported_part(name, "DATEADD" if isinstance(node, exp.DateAdd) else "DATETRUNC", "date")
    wrapper = exp.Cast(to=exp.DataType.build("DATE"))
    node.replace(wrapper)
    wrapper.set("this", node)  # the same node, so a later step still finds what's inside it


# The digits of a second each type keeps (DATETIME to 1/300 of a second, three digits; SMALLDATETIME to the minute),
# and how many each DATETRUNC part needs (functions/datetrunc-transact-sql: "to truncate to the millisecond datepart,
# the fractional time scale must be at least 3 ... microsecond ... at least 6").
_SCALES = {exp.DataType.Type.DATETIME2: ("datetime2", 7), exp.DataType.Type.TIME: ("time", 7),
           exp.DataType.Type.TIMESTAMPTZ: ("datetimeoffset", 7), exp.DataType.Type.DATETIME: ("datetime", 3),
           exp.DataType.Type.SMALLDATETIME: ("smalldatetime", 0)}
_PART_SCALE = {"MILLISECOND": 3, "MICROSECOND": 6}
_DAY_PARTS = {"YEAR", "QUARTER", "MONTH", "DAYOFYEAR", "DAY", "WEEK", "ISO_WEEK"}


def _unsupported_part(name: str, function: str, kind: str) -> ValueError:
    """T-SQL's Msg 9810, as functions/datetrunc-transact-sql shows it."""
    part = name.lower()
    return ValueError(f"{_NOT_YET}{function} doesn't take the date part {part} for a {kind}: \"The datepart {part} is "
                      f"not supported by date function {function.lower()} for data type {kind}.\" T-SQL gives the "
                      f"same error, so nothing ran. Use a date part that a {kind} keeps.")


def _datetrunc_of(node: exp.TimestampTrunc, kind: exp.DataType | None) -> None:
    """``DATETRUNC`` by the type of its value, as functions/datetrunc-transact-sql gives it: a date stays a date
    (_stays_a_date); a part finer than the type keeps (millisecond of a datetime2(2), microsecond of a datetime) is
    T-SQL's error 9810, as is a date part of a time; a time is truncated as a time (DuckDB's DATE_TRUNC takes no
    TIME). Text "that can resolve to a datetime2(7)" is WR-270's, read before this as a timestamp. A column whose
    type isn't known is left as it is."""
    if kind is None:
        return
    if _is(kind, {exp.DataType.Type.DATE}):
        _stays_a_date(node)
        return
    unit = node.args.get("unit")
    name = unit.name.upper() if unit is not None else "DAY"
    part = _DATEPARTS.get(name)
    if kind.this in _SCALES:
        written, scale = _SCALES[kind.this]
        params = [p.this for p in kind.expressions if isinstance(p, exp.DataTypeParam)]
        if written in ("datetime2", "time", "datetimeoffset") and params and isinstance(params[0], exp.Literal) \
                and params[0].name.isdigit():
            scale = int(params[0].name)
        if part in _PART_SCALE and scale < _PART_SCALE[part]:
            raise _unsupported_part(name, "DATETRUNC", written)
        if written == "time":
            if part in _DAY_PARTS:
                raise _unsupported_part(name, "DATETRUNC", written)
            if part in _TIME_PARTS:
                day = exp.cast(exp.Literal.string("1970-01-01"), "DATE")
                node.set("this", exp.Add(this=day, expression=node.this))
                wrapper = exp.Cast(to=exp.DataType.build("TIME"))
                node.replace(wrapper)
                wrapper.set("this", node)  # the same node, so _functions still sets its DuckDB part


def _null_text(node: exp.Expression | None) -> bool:
    """An untyped NULL, or a NULL cast to text: DuckDB can't pick a date function's overload for either."""
    if isinstance(node, exp.Null):
        return True
    return isinstance(node, (exp.Cast, exp.TryCast)) and isinstance(node.this, exp.Null) \
        and node.to.this in exp.DataType.TEXT_TYPES


def _null_dates(tree: exp.Expression) -> None:
    """WR-270: a NULL where a date function takes its date gives NULL in T-SQL (functions/datepart-transact-sql,
    dateadd-transact-sql, datetrunc-transact-sql, datename-transact-sql), where DuckDB couldn't choose among
    its overloads for an untyped NULL or a NULL written as text, and stopped with a binder error. Such a NULL
    is made a timestamp, which T-SQL converts text to there. (``CONVERT(type, NULL, style)`` needs nothing here:
    the CONVERT rewrite already gives NULL of the type, pinned in test_tsql_null_arguments.)"""
    timestamp = exp.DataType.build("TIMESTAMP")
    for node in list(tree.find_all(exp.Extract, exp.DateAdd, exp.TimestampTrunc)):
        key = "expression" if isinstance(node, exp.Extract) else "this"
        if _null_text(node.args.get(key)):
            node.set(key, exp.Cast(this=exp.null(), to=timestamp.copy()))


def _sunday_week_start(node: exp.TimestampTrunc) -> None:
    """``DATETRUNC(week, d)`` starts weeks on Sunday (DATEFIRST 7); DuckDB's start on Monday."""
    day = exp.Interval(this=exp.Literal.string("1"), unit=exp.var("DAY"))
    node.set("this", exp.Add(this=node.this, expression=day))
    wrapper = exp.Sub(expression=day.copy())
    node.replace(wrapper)
    wrapper.set("this", node)


# what starts a statement: after one of these, a parse error at it is a statement with no ``;`` before it
_STARTS = {"SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP", "TRUNCATE", "WITH",
           "DECLARE", "EXEC", "EXECUTE", "PRINT"}


def _unreadable(exc: Any) -> str:
    """WR-236: why sqlglot couldn't read a batch. T-SQL lets one statement follow another with no ``;``, which the
    local engine can't split safely, so that case is named rather than left as "Unexpected token"."""
    errors = getattr(exc, "errors", None) or [{}]
    first = errors[0]
    word = str(first.get("highlight") or "").upper()
    if first.get("description") == "Invalid expression / Unexpected token" and word in _STARTS and \
            str(first.get("start_context") or "").strip() and str(first.get("end_context") or "").strip():
        return (f"{_NOT_YET}the {word} on line {first.get('line')} starts a new statement with no ; before it. A "
                "warehouse reads that, but the local engine needs a ; (or a GO line) between statements. Add a ; at "
                "the end of the statement before it.")
    if found := _CHANGE_TOP.search(str(first.get("start_context") or "")):
        raise ValueError(_top_refusal(found["verb"].upper()))  # WR-748: UPDATE TOP (1) t, DELETE TOP (1) PERCENT ...
    return f"Could not read the query as T-SQL: {_first_line(exc)}"


def _first_line(exc: Any) -> str:
    return str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
