"""Local T-SQL's errors in SQL Server's own words (WR-233), with its error number and severity (WR-234).

A Fabric Warehouse says "Invalid column name 'x'." (error 207), "Invalid object name 'x'." (208) and
"Ambiguous column name 'x'." (209), where DuckDB says "Binder Error: Referenced column ..." or "Catalog Error:
Table with name ... does not exist! Did you mean "pg_catalog.pg_settings"?". Only the DuckDB messages that
map to one of those with certainty are rewritten. Any other message keeps DuckDB's words, without a suggestion
that names one of DuckDB's own system tables, which a warehouse project never has. The caller logs DuckDB's
original text, so support can still read it.

A message that has a SQL Server number with certainty is shown as SQL Server prints it, "Msg 207, Level 16:
Invalid column name 'x'.", alone or in a script. Others show no number, because none is guessed.

WR-247: arithmetic and conversion errors too. An int, bigint, smallint, tinyint (WR-276) or decimal that
overflows in + - * or ABS is 8115,
"Arithmetic overflow error converting expression to data type int."; text that isn't a number for an integer is
245, for a decimal or float 8114, and for a date or time 241. The translator (tsql.py) raises some of these
itself with SQL Server's words (DuckDB adds "Invalid Input Error: "), such as 8115 for SUM of ints and 245 with
the value. A message whose SQL Server words depend on what DuckDB's text doesn't say (a constant, or the type
of a value DuckDB names only by its value) keeps DuckDB's words.

WR-738: the commonest mistakes after those, each with its own severity (147, 109 and 110 are 15, and DROP's 3701
is 11): 8120, 147, 213, 109, 110, 120, 121, 2714, 3701, 512, 205, 4104, 2760 and 1011. SQL Server's state isn't
given, because Microsoft Learn's list of errors doesn't give it.
WR-739: 1033, 145, 8155, 8156, 4511 and 4506, raised in SQL Server's words by tsql_shapes before anything runs.
WR-794: 174, 189 and 10759 are Level 15, as Microsoft Learn's list of errors gives them; 4112 stays 16, as it
gives that one.
"""

from __future__ import annotations

import re
from typing import Any

_COLUMN = [
    re.compile(r'^Binder Error: Referenced column "(?P<name>[^"]+)" not found in FROM clause!'),
    re.compile(r'^Binder Error: Table "[^"]+" does not have a column named "(?P<name>[^"]+)"'),
    re.compile(r'^Binder Error: Table "[^"]+" does not have a column with name "(?P<name>[^"]+)"'),
    re.compile(r"^Binder Error: Referenced update column (?P<name>.+?) not found in table!"),
]
_AMBIGUOUS = re.compile(r'^Binder Error: Ambiguous reference to column name "(?P<name>[^"]+)"')
_OBJECT = [
    re.compile(r'^Catalog Error: Table with name "(?P<name>[^"]+)" does not exist because schema "[^"]+" '
               r"does not exist\."),
    re.compile(r"^Catalog Error: Table with name (?P<name>\S+) does not exist!"),
]
_REFUSED = "This T-SQL can't be run on the local engine: "  # WR-748: a refusal raised as the query runs
_RAISED = "Invalid Input Error: "  # how DuckDB's error() gives a message the translator wrote in SQL Server's words
_INTEGERS = {"INT32": "int", "INT64": "bigint", "INT16": "smallint", "UINT8": "tinyint"}
_ARITHMETIC = re.compile(r"^Out of Range Error: Overflow in (?:addition|subtraction|multiplication) of "
                         r"(?P<kind>INT32|INT64|INT16|UINT8|DECIMAL\(\d+\)) \(")
_ABS = re.compile(r"^Out of Range Error: Overflow on abs\((?P<value>-\d+)\)$")
_ABS_KINDS = {str(-2 ** 31): "int", str(-2 ** 63): "bigint"}  # the one value of each whose ABS overflows
# WR-278: x / -1 overflows only for a type's smallest value, so the value names the type (a tinyint is never negative).
# DuckDB says the same for %, which this leaves in DuckDB's words.
_DIVISION = re.compile(r"^Out of Range Error: Overflow in division of (?P<value>-\d+) / -1$")
_DIVISION_KINDS = {str(-2 ** 15): "smallint", **_ABS_KINDS}
_QUOTED = re.compile(r"'(?:[^']|'')*'")
# A column's value that doesn't fit an integer type; a constant has its own words in SQL Server (220).
_COLUMN_CAST = re.compile(r"^Conversion Error: Type (?:U?INT\d+|DECIMAL\(\d+,\d+\)|DOUBLE|FLOAT) with value \S+ "
                          r"can't be cast because the value is out of range for the destination type "
                          r"(?P<kind>INT32|INT64|INT16|UINT8) when casting from source column ")
_TEXT_TO = re.compile(r"""^Conversion Error: Could not convert string (?P<q>["'])(?P<value>.*)(?P=q) to """
                      r"(?P<kind>INT32|INT64|INT16|UINT8|DECIMAL\(\d+,\d+\)|DOUBLE|FLOAT)"
                      r"(?: when casting from source column \S+)?$")  # WR-738: a column's text too
# WR-1322: a float too big for a real (CAST(1e39 AS REAL)) is T-SQL's overflow, 8115
_REAL_RANGE = re.compile(r"^Conversion Error: Type DOUBLE with value \S+ can't be cast because the value is out of "
                         r"range for the destination type FLOAT(?: when casting from source column \S+)?$")
# WR-1320: a date and time cast to a number; WR-1321: a date and time compared with a number. DuckDB has neither.
_TIME_TO_NUMBER = re.compile(r"^Conversion Error: Unimplemented type for cast \((?:TIMESTAMP(?:_MS|_S|_NS)?|DATE|TIME)"
                             r" -> (?:DOUBLE|FLOAT|INTEGER|BIGINT|SMALLINT|TINYINT|DECIMAL\(\d+,\d+\))\)")
_TIME_TO_NUMBER_TEXT = (_REFUSED + "a CAST of a date or time to a number isn't mapped yet. T-SQL gives a datetime's "
                        "days since 1900-01-01 and refuses a date, datetime2 or time (Msg 529). Use DATEDIFF from "
                        "'1900-01-01' instead.")
_TIME_AND_NUMBER = re.compile(r"^Binder Error: Cannot compare values of type (?:TIMESTAMP(?:_MS|_S|_NS)?|DATE|TIME) "
                              r"and type (?:INTEGER|BIGINT|SMALLINT|TINYINT|DOUBLE|FLOAT|DECIMAL\(\d+,\d+\))"
                              r"(?:_LITERAL)?|^Binder Error: Cannot compare values of type (?:INTEGER|BIGINT|SMALLINT|"
                              r"TINYINT|DOUBLE|FLOAT|DECIMAL\(\d+,\d+\))(?:_LITERAL)? and type "
                              r"(?:TIMESTAMP(?:_MS|_S|_NS)?|DATE|TIME)\b")
_TIME_AND_NUMBER_TEXT = (_REFUSED + "a date or time compared with a number isn't mapped yet. T-SQL refuses it for a "
                         "date, datetime2 or time (Msg 206, operand type clash) and reads the number as days since "
                         "1900-01-01 for a datetime. Compare with a date written as text, such as '20240101'.")
_NUMBER_TO_TIME = re.compile(r"^Conversion Error: Unimplemented type for cast \((?:DOUBLE|FLOAT|INTEGER|BIGINT|SMALLINT|"
                             r"TINYINT|DECIMAL\(\d+,\d+\)) -> (?:TIMESTAMP(?:_MS|_S|_NS)?|DATE|TIME)\)")
_NUMBER_TO_TIME_TEXT = (_REFUSED + "a number used as a date or time isn't mapped yet. T-SQL refuses it for a date, "
                        "datetime2 or time (Msg 206 or 529) and reads the number as days since 1900-01-01 for a "
                        "datetime. Write the date as text, such as '20240101'.")
_A_NUMBER = re.compile(r"^\s*[+-]?(?:\d+\.?\d*|\.\d+)\s*$")
_DATE_TIME = re.compile(r"^Conversion Error: (?:invalid (?:date|time|timestamp) field format|"
                        r"(?P<range>(?:date|time|timestamp) field value out of range)): \"")
_DATE_TIME_TEXT = "Conversion failed when converting date and/or time from character string."
# datetime and smalldatetime say 242 for a date that isn't there; the translator checks their range in these words
_OLD_DATE_TIMES = re.compile(r"data type to a (?:small)?datetime data type resulted in an out-of-range value")
# SQL Server's number and severity for each message this module or the local engine gives in its words. Most are
# severity 16; a compile error such as 147 or 109 is 15, and DROP's 3701 is 11 (database-engine-events-and-errors).
_NUMBERS = [
    (re.compile(r"^Invalid column name '"), 207, 16),
    (re.compile(r"^Invalid object name '"), 208, 16),
    (re.compile(r"^Ambiguous column name '"), 209, 16),
    (re.compile(r"^Duplicate common table expression name '.*' was specified\.$"), 239, 16),
    (re.compile(r"^Divide by zero error encountered\.$"), 8134, 16),
    # WR-281: the translator's own words for these (tsql.py, tsql_windows.py)
    (re.compile(r"^Operand data type bit is invalid for (?:min|max|sum|avg|stdev|stdevp|var|varp) operator\.$"), 8117, 16),
    (re.compile(r"^The function '[A-Z_]+' must have an OVER clause with ORDER BY\.$"), 4112, 16),
    (re.compile(r"^Use of DISTINCT is not allowed with the OVER clause\.$"), 10759, 15),
    (re.compile(r"^Arithmetic overflow error converting expression to data type \w+\.$"), 8115, 16),
    # WR-747: ASIN and ACOS outside -1 to 1 (functions/asin-transact-sql gives Msg 3622, Level 16), and a float math
    # function with no float answer (Database Engine events and errors, 3000 to 3999)
    (re.compile(r"^A domain error occurred\.$"), 3622, 16),
    (re.compile(r"^An invalid floating point operation occurred\.$"), 3623, 16),
    (re.compile(r"^Arithmetic overflow error for type int, value = -?\d+\.\d{6}\.$"), 232, 16),
    (re.compile(r"^The \w+ function requires \d+ argument\(s\)\.$"), 174, 15),  # WR-278 (tsql_arity)
    (re.compile(r"^The \w+ function requires \d+ to \d+ arguments\.$"), 189, 15),
    (re.compile(r"^Conversion failed when converting the n?varchar value '.*' to data type \w+\.$", re.DOTALL), 245, 16),
    (re.compile(r"^The conversion of the n?varchar value '.*' overflowed an int column\.$", re.DOTALL), 248, 16),
    (re.compile(r"^Error converting data type varchar to (?:numeric|float|real)\.$"), 8114, 16),
    (re.compile(r"^Conversion failed when converting date and/or time from character string\.$"), 241, 16),
    # WR-719: Database Engine events and errors 289 and 517, in their words
    (re.compile(r"^Cannot construct data type date, some of the arguments have values which are not valid\.$"), 289, 16),
    (re.compile(r"^Adding a value to a '(?:date|datetime2)' column caused an overflow\.$"), 517, 16),
    (re.compile(r"^Invalid length parameter passed to the (?:LEFT|RIGHT) function\.$"), 536, 16),
    (re.compile(r"^The conversion of a varchar data type to a (?:small)?datetime data type resulted in an "
                r"out-of-range value\.$"), 242, 16),
    # WR-738: the commonest mistakes after those
    (re.compile(r"^Column '.*' is invalid in the select list because it is not contained in either an aggregate "
                r"function or the GROUP BY clause\.$"), 8120, 16),
    (re.compile(r"^An aggregate may not appear in the WHERE clause unless"), 147, 15),
    (re.compile(r"^Column name or number of supplied values does not match table definition\.$"), 213, 16),
    (re.compile(r"^There are more columns in the INSERT statement than values specified"), 109, 15),
    (re.compile(r"^There are fewer columns in the INSERT statement than values specified"), 110, 15),
    (re.compile(r"^The select list for the INSERT statement contains fewer items than the insert list\."), 120, 15),
    (re.compile(r"^The select list for the INSERT statement contains more items than the insert list\."), 121, 15),
    (re.compile(r"^There is already an object named '.*' in the database\.$"), 2714, 16),
    (re.compile(r"^Cannot drop the (?:table|view) '.*', because it does not exist or you do not have permission\.$"),
     3701, 11),
    (re.compile(r"^Subquery returned more than 1 value\. This is not permitted"), 512, 16),
    (re.compile(r"^All queries combined using a UNION, INTERSECT or EXCEPT operator must have an equal number of "
                r"expressions in their target lists\.$"), 205, 16),
    (re.compile(r'^The multi-part identifier ".*" could not be bound\.$'), 4104, 16),
    (re.compile(r'^The specified schema name ".*" either does not exist or you do not have permission to use it\.$'),
     2760, 16),
    (re.compile(r"^The correlation name '.*' is specified multiple times in a FROM clause\.$"), 1011, 16),
    # WR-739: shapes the translator refuses before anything runs (tsql_shapes)
    (re.compile(r"^The ORDER BY clause is invalid in views, inline functions, derived tables, subqueries, and common "
                r"table expressions, unless TOP, OFFSET or FOR XML is also specified\.$"), 1033, 15),
    (re.compile(r"^ORDER BY items must appear in the select list if SELECT DISTINCT is specified\.$"), 145, 15),
    (re.compile(r"^No column name was specified for column \d+ of '.*'\.$"), 8155, 16),
    (re.compile(r"^The column '.*' was specified multiple times for '.*'\.$"), 8156, 16),
    (re.compile(r"^Create View or Function failed because no column name was specified for column \d+\.$"), 4511, 16),
    (re.compile(r"^Column names in each view or function must be unique\. Column name '.*' in view or function '.*' "
                r"is specified more than once\.$"), 4506, 16),
]
LEVEL = 16  # the severity of most of these: a user error that stops the statement, as SQL Server grades it
# A suggestion of one of DuckDB's own catalog tables: a warehouse project has none of them.
_SYSTEM_HINT = re.compile(r'\n?Did you mean "(?:pg_catalog\.|pg_|information_schema\.|duckdb_|sqlite_|system\.|temp\.)'
                          r'[^"]*"\?', re.IGNORECASE)
# A statement a warehouse answers with another error than 208, such as DROP's 3701.
_OWN_MISSING_ERROR = {"drop", "alter", "truncate"}


# WR-738: DuckDB's words for the commonest mistakes after those, each with SQL Server's message
_GROUP_BY = re.compile(r'^Binder Error: column "(?P<name>[^"]+)" must appear in the GROUP BY clause or must be part '
                       r"of an aggregate function\.")
_GROUP_BY_TEXT = ("Column '{name}' is invalid in the select list because it is not contained in either an aggregate "
                  "function or the GROUP BY clause.")
_WHERE_AGGREGATE = re.compile(r"^Binder Error: WHERE clause cannot contain aggregates!")
_WHERE_AGGREGATE_TEXT = ("An aggregate may not appear in the WHERE clause unless it is in a subquery contained in a "
                         "HAVING clause or a select list, and the column being aggregated is an outer reference.")
_TABLE_VALUES = re.compile(r"^Binder Error: table \S+ has \d+ columns but \d+ values were supplied")
_LISTED_VALUES = re.compile(r"^Binder Error: Column name/value mismatch for insert on \S+: expected (?P<columns>\d+) "
                            r"columns but (?P<values>\d+) values were supplied")
_MISMATCH = "The number of values in the VALUES clause must match the number of columns specified in the INSERT statement."
_SELECTED = "The number of SELECT values must match the number of INSERT columns."
_EXISTS = re.compile(r'^Catalog Error: (?:Table|View) with name "?(?P<name>[^"!]+?)"? already exists!')
_NOT_THERE = re.compile(r"^Catalog Error: (?P<what>Table|View) with name \S+ does not exist!")
_DROPPED = re.compile(r"^\s*DROP\s+(?P<what>TABLE|VIEW)\s+(?P<name>[^\s,;]+)\s*;?\s*$", re.IGNORECASE)
_SUBQUERY = re.compile(r"^Invalid Input Error: More than one row returned by a subquery used as an expression")
_SUBQUERY_TEXT = ("Subquery returned more than 1 value. This is not permitted when the subquery follows =, !=, <, <= , "
                  ">, >= or when the subquery is used as an expression.")
_SET_COLUMNS = re.compile(r"^Binder Error: Set operations can only apply to expressions with the same number of "
                          r"result columns")
_SET_COLUMNS_TEXT = ("All queries combined using a UNION, INTERSECT or EXCEPT operator must have an equal number of "
                     "expressions in their target lists.")
_NO_TABLE = re.compile(r'^Binder Error: Referenced table "(?P<table>[^"]+)" not found!')
_NO_SCHEMA = re.compile(r"^Catalog Error: Schema with name (?P<schema>\S+) does not exist!")
_TWICE = re.compile(r'^Binder Error: Ambiguous reference to table "(?P<alias>[^"]+)" \(duplicate alias')


def warehouse(message: str, sql: str, kind: str) -> str | None:
    """SQL Server's message for DuckDB's ``message`` from statement ``sql`` of ``kind``, or None when there isn't
    one that's certain."""
    first = message.strip().split("\n", 1)[0]
    if first.startswith(_RAISED) and (numbered(own := message.strip()[len(_RAISED):]) != own
                                      or own.startswith(_REFUSED)):
        return own  # the translator's own words: "Divide by zero error encountered.", or a refusal as the query runs
    if (arithmetic := _arithmetic(first, sql)) is not None:
        return arithmetic
    for pattern in _COLUMN:
        if found := pattern.match(first):
            return f"Invalid column name '{found['name']}'."
    if found := _AMBIGUOUS.match(first):
        return f"Ambiguous column name '{found['name']}'."
    if (common := _common(first, sql, kind)) is not None:
        return common
    if kind in _OWN_MISSING_ERROR:
        return None
    for pattern in _OBJECT:
        if found := pattern.match(first):
            return f"Invalid object name '{_as_written(found['name'], sql)}'."
    return None


def _arithmetic(first: str, sql: str) -> str | None:
    """WR-247: SQL Server's words for an overflow or a failed conversion, where they are certain."""
    overflow = "Arithmetic overflow error converting expression to data type {}."
    if found := _ARITHMETIC.match(first):
        return overflow.format(_INTEGERS.get(found["kind"], "numeric"))
    if (found := _DIVISION.fullmatch(first)) and found["value"] in _DIVISION_KINDS and "%" not in _QUOTED.sub("", sql):
        return overflow.format(_DIVISION_KINDS[found["value"]])
    if (found := _ABS.fullmatch(first)) and found["value"] in _ABS_KINDS:
        return overflow.format(_ABS_KINDS[found["value"]])
    if found := _COLUMN_CAST.match(first):
        return overflow.format(_INTEGERS[found["kind"]])
    if _REAL_RANGE.fullmatch(first):
        return overflow.format("real")
    if _TIME_TO_NUMBER.match(first):
        return _TIME_TO_NUMBER_TEXT
    if _TIME_AND_NUMBER.match(first):
        return _TIME_AND_NUMBER_TEXT
    if _NUMBER_TO_TIME.match(first):
        return _NUMBER_TO_TIME_TEXT
    if found := _TEXT_TO.fullmatch(first):
        kind, value = found["kind"], found["value"]
        if kind in _INTEGERS:
            # A whole number too big for the type has other words (248 and 244), and '' is 0 in SQL Server
            if re.fullmatch(r"\s*(?:[+-]?\d+)?\s*", value):
                return None
            return f"Conversion failed when converting the varchar value '{value}' to data type {_INTEGERS[kind]}."
        if _A_NUMBER.fullmatch(value) or (not kind.startswith("DECIMAL") and not value.strip()):
            return None  # too big for the decimal (8115 in other words), or '' that a float takes as 0
        return "Error converting data type varchar to {}.".format(
            "numeric" if kind.startswith("DECIMAL") else "float" if kind == "DOUBLE" else "real")
    if (found := _DATE_TIME.match(first)) and not (found["range"] and _OLD_DATE_TIMES.search(sql)):
        return _DATE_TIME_TEXT
    return None


def without_system_hint(message: str) -> str:
    """``message`` without a "Did you mean" that names one of DuckDB's own system tables."""
    return _SYSTEM_HINT.sub("", message)


def _as_written(name: str, sql: str) -> str:
    """``name`` with its schema, when DuckDB left the schema out and the statement names it in one way only."""
    if "." in name:
        return name
    part = r'(?:"[^"]+"|\[[^\]]+\]|[A-Za-z_][\w$]*)'
    word = r'(?:"' + re.escape(name) + r'"|\[' + re.escape(name) + r'\]|' + re.escape(name) + r'(?![\w$]))'
    found = {m.group(1).strip('"[]').lower(): m.group(1).strip('"[]')
             for m in re.finditer(rf"(?<![\w$.\"\]])({part})\s*\.\s*{word}", sql, re.IGNORECASE)}
    return f"{next(iter(found.values()))}.{name}" if len(found) == 1 else name


_DELTA_WIDTH = re.compile(r"^The query returns \d+ columns and \S+ has \d+ \(.*\)\. INSERT matches columns by position; ")


def own(message: str) -> str:
    """WR-738: the local engine's own words for a T-SQL mistake, in SQL Server's where they're certain: an INSERT into
    one of the project's Delta tables with no column list and another number of values is 213, as on a database
    table."""
    if _DELTA_WIDTH.match(message):
        return "Column name or number of supplied values does not match table definition."
    return message


def numbered(message: str) -> str:
    """``message`` with SQL Server's number and severity in front, as SQL Server prints them, when it is one of
    the messages above; otherwise as it is."""
    for pattern, number, level in _NUMBERS:
        if pattern.match(message):
            return f"Msg {number}, Level {level}: {message}"
    return message


def _common(first: str, sql: str, kind: str) -> str | None:
    """WR-738: SQL Server's message for one of the commonest mistakes, or None when DuckDB's words don't say
    everything SQL Server's do (such as a column's table when the query reads more than one)."""
    if found := _GROUP_BY.match(first):
        name = _in_its_table(found["name"], sql)
        return None if name is None else _GROUP_BY_TEXT.format(name=name)
    if _WHERE_AGGREGATE.match(first):
        return _WHERE_AGGREGATE_TEXT
    if _TABLE_VALUES.match(first):
        return "Column name or number of supplied values does not match table definition."
    if found := _LISTED_VALUES.match(first):
        more = int(found["columns"]) > int(found["values"])
        source = _insert_source(sql)
        if source == "values":
            return (f"There are {'more' if more else 'fewer'} columns in the INSERT statement than values specified "
                    f"in the VALUES clause. {_MISMATCH}")
        if source == "select":
            return (f"The select list for the INSERT statement contains {'fewer' if more else 'more'} items than the "
                    f"insert list. {_SELECTED}")
        return None
    if kind == "create" and (found := _EXISTS.match(first)):
        return f"There is already an object named '{found['name'].rsplit('.', 1)[-1]}' in the database."
    if kind == "drop" and (found := _NOT_THERE.match(first)):
        dropped = _DROPPED.fullmatch(sql)
        if dropped is None or dropped["what"].lower() != found["what"].lower():
            return None
        name = ".".join(part.strip('"[]') for part in dropped["name"].split("."))
        return (f"Cannot drop the {found['what'].lower()} '{name}', because it does not exist or you do not have "
                "permission.")
    if _SUBQUERY.match(first):
        return _SUBQUERY_TEXT
    if _SET_COLUMNS.match(first):
        return _SET_COLUMNS_TEXT
    if found := _NO_TABLE.match(first):
        table = found["table"]
        columns = {m.group(1) for m in re.finditer(rf'(?<![\w$."\]]){re.escape(table)}\.("[^"]+"|\[[^\]]+\]|[A-Za-z_][\w$]*)',
                                                    sql)}
        if len(columns) != 1:
            return None
        return f'The multi-part identifier "{table}.{next(iter(columns)).strip(chr(34) + "[]")}" could not be bound.'
    if kind == "create" and (found := _NO_SCHEMA.match(first)):
        return (f'The specified schema name "{found["schema"]}" either does not exist or you do not have permission '
                "to use it.")
    if found := _TWICE.match(first):
        return f"The correlation name '{found['alias']}' is specified multiple times in a FROM clause."
    return None


def _query(sql: str) -> Any:
    from sqlglot import exp, parse_one
    from sqlglot.errors import SqlglotError
    try:
        tree = parse_one(sql, read="duckdb")
    except (SqlglotError, RecursionError):  # a query nested too deep to read keeps DuckDB's mapped words
        return None, exp
    return tree, exp


def _in_its_table(name: str, sql: str) -> str | None:
    """``name``, a column a GROUP BY leaves out, as SQL Server names it: with the name its one table has in the
    FROM clause (its alias, or the table as written). None when the query reads more than one table."""
    tree, exp = _query(sql)
    # An inner query (a subquery, EXISTS, IN or a CTE) may hold the mistake, so its table isn't certain.
    if not isinstance(tree, exp.Select) or tree.args.get("joins") or tree.args.get("with_") or tree.args.get("with") \
            or any(s is not tree for s in tree.find_all(exp.Select)):
        return None
    source = tree.args.get("from_") or tree.args.get("from")
    table = source.this if source is not None else None
    if not isinstance(table, exp.Table):
        return None
    column = name.rsplit(".", 1)[-1]
    exposed = table.alias or ".".join(p for p in (table.db, table.name) if p)
    return f"{exposed}.{column}"


def _insert_source(sql: str) -> str | None:
    """"values" or "select" for what an INSERT's rows come from, else None."""
    tree, exp = _query(sql)
    if not isinstance(tree, exp.Insert):
        return None
    source = tree.expression
    if isinstance(source, exp.Values):
        return "values"
    if isinstance(source, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        return "select"
    return None
