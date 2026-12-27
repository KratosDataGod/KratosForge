"""Best practices for T-SQL in a Fabric Warehouse, SQL analytics endpoint or SQL database.

Separate from the compatibility rules (rules.py): those say what an engine supports, these say what
is likely slow, fragile or hard to maintain. They read the same statements and tokens and never run
the SQL. DELETE or UPDATE without WHERE isn't repeated here; compatibility rule DES-003 reports it.

Findings have the shape the other best-practice checks give (notebook_practices, model_bpa):
severity, rule, category, object, description and url, plus the rule's id, line and column.
``settings`` maps a rule id to ``{"enabled": bool, "severity": "Error"|"Warning"|"Info"}``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from sqlglot.tokens import TokenType

from ..git.secrets import scan_text
from .analyzer import Stmt, _line_starts, _pos, split
from .profiles import profile
from .rules import _calls, _close, _is_name, _name_at, _verbs

SEVERITIES = ("Error", "Warning", "Info")
TARGETS = ("warehouse", "endpoint", "sqldb")
DOCS = "sql-best-practices.md"   # each rule has a section there, anchored by its id: #sq001


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str
    category: str
    name: str
    description: str


RULES: tuple[Rule, ...] = (
    Rule("SQ001", "Warning", "Maintenance", "SELECT * in a view, procedure or function",
         "The columns change when the table does, which breaks reports and callers. Name the columns."),
    Rule("SQ002", "Warning", "Performance", "Function on a column in WHERE",
         "Wrapping a column in a function (YEAR(order_date) = 2026) stops the engine skipping data by that "
         "column. Compare the column to a range instead (order_date >= '2026-01-01' AND order_date < '2027-01-01')."),
    Rule("SQ003", "Warning", "Performance", "varchar(max) or varbinary(max) column",
         "MAX columns are stored and read less efficiently. Give the column the length its values need."),
    Rule("SQ004", "Info", "Maintenance", "SELECT ... INTO makes a table with guessed column types",
         "The new table's types come from the query. CREATE TABLE with explicit types, then INSERT, keeps them stable."),
    Rule("SQ005", "Info", "Maintenance", "Table named without its schema",
         "Without a schema the name depends on the caller's default schema. Write dbo.sales, not sales."),
    Rule("SQ006", "Warning", "Performance", "CROSS JOIN, or a JOIN with no ON",
         "Every row is matched with every other row. Join on the key columns, or confirm the product is intended."),
    Rule("SQ007", "Warning", "Performance", "Cursor or WHILE loop",
         "Row-by-row loops are slow on a distributed engine. Write one set-based statement."),
    Rule("SQ008", "Info", "Reliability", "ORDER BY in a view, or TOP without ORDER BY",
         "A view's ORDER BY doesn't order its callers' results, and TOP without ORDER BY returns any rows. "
         "Order in the final query."),
    Rule("SQ009", "Info", "Maintenance", "DISTINCT with GROUP BY",
         "GROUP BY already returns one row per group, so DISTINCT only adds work."),
    Rule("SQ010", "Warning", "Reliability", "INSERT ... SELECT *",
         "Columns are matched by position, so a column added to either table puts values in the wrong place. "
         "List the columns on both sides."),
    Rule("SQ012", "Warning", "Reliability", "NOT IN with a subquery",
         "If the subquery returns one NULL, NOT IN is never true and the query returns no rows, without an error. "
         "Write NOT EXISTS, or filter the NULLs out in the subquery."),
    Rule("SQ015", "Info", "Performance", "Correlated subquery in the SELECT list",
         "The subquery may run once for every row. A JOIN, or a window function, may read the table once."),
    Rule("SQ016", "Info", "Performance", "LIKE with a leading wildcard in WHERE",
         "LIKE '%text' can't use the column's ordering or statistics to skip data, so every row is read. "
         "Match the start of the value when you can, or keep a column made for the search."),
    Rule("DM002", "Warning", "Reliability", "Surrogate key renumbered on every load",
         "ROW_NUMBER() gives each row a new number every time the load runs, so the facts that point at the old "
         "numbers point at the wrong rows. Keep keys in a key table and assign new numbers only to new business keys."),
    Rule("WH001", "Info", "Performance", "TRUNCATE and full reload",
         "The whole table is emptied and loaded again on every run. If the source has a modified date or an "
         "increasing id, loading only the rows after the last one loaded may move much less data."),
    Rule("SE001", "Error", "Security", "Password or connection string in a SQL script",
         "A secret in a script ends up in Git, history and logs. Use Microsoft Entra sign-in, or read it from "
         "Key Vault when the script runs."),
)
_BY_ID = {r.id: r for r in RULES}

# Functions that, wrapped round a column in WHERE, hide the column from data skipping.
_WRAPS = {"YEAR", "MONTH", "DAY", "DATEPART", "DATENAME", "DATEADD", "DATEDIFF", "EOMONTH", "CAST", "CONVERT",
          "TRY_CAST", "TRY_CONVERT", "UPPER", "LOWER", "LTRIM", "RTRIM", "TRIM", "SUBSTRING", "LEFT", "RIGHT",
          "LEN", "ISNULL", "COALESCE", "FORMAT", "REPLACE", "ABS", "ROUND", "FLOOR", "CEILING",
          # the same date wrapping in T-SQL 2022 (DATETRUNC) and the Spark SQL and DuckDB spellings learners bring
          "DATETRUNC", "DATE_TRUNC", "DATE_PART", "DATE_FORMAT", "STRFTIME"}
_COMPARES = {TokenType.EQ, TokenType.NEQ, TokenType.GT, TokenType.GTE, TokenType.LT, TokenType.LTE}
_COMPARE_WORDS = {"LIKE", "IN", "BETWEEN", "IS"}
_CLAUSE_END = {"GROUP", "ORDER", "HAVING", "UNION", "EXCEPT", "INTERSECT", "OPTION", "INSERT", "UPDATE", "DELETE",
               "MERGE", "SELECT", "END", "BEGIN", "IF", "ELSE", "WHILE", "RETURN", "DECLARE", "SET", "EXEC", "EXECUTE"}
# Clauses after a FROM list whose commas aren't joins: FOR JSON PATH, ROOT(...); WINDOW w AS (...), w2 ...;
# LATERAL VIEW explode(m) t AS k, v; LIMIT 5, 10; QUALIFY.
_FROM_END = {"FOR", "WINDOW", "LATERAL", "LIMIT", "QUALIFY", "OFFSET", "FETCH"}
_NAME_AFTER = {"FROM", "JOIN", "INTO", "UPDATE", "TABLE", "VIEW"}
_NOT_TABLES = {"SELECT", "VALUES", "STATISTICS", "OPENROWSET", "OPENJSON", "STRING_SPLIT", "SYS", "INFORMATION_SCHEMA"}


def rules() -> list[dict[str, Any]]:
    """Every SQL best-practice rule, as a governance template lists them."""
    return [{"id": r.id, "kind": "sql", "severity": r.severity, "category": r.category, "name": r.name,
             "description": r.description, "url": url(r.id)} for r in RULES]


def url(rule_id: str) -> str:
    """The docs section that explains a rule (open_doc opens it)."""
    return f"{DOCS}#{rule_id.lower()}"


def check(query: str, target: str = "warehouse", settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Findings for ``query`` on a T-SQL ``target``, worst first. Reads the SQL; never runs it."""
    if not isinstance(query, str):
        raise TypeError("query must be SQL text")
    if target not in TARGETS:
        raise ValueError(f"target must be one of {', '.join(TARGETS)}")
    settings = settings if isinstance(settings, dict) else {}
    stmts, _problem = split(query, profile(target)["id"])
    lines = _line_starts(query)
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for s in stmts:
        for rule_id, at in _statement(s):
            if (rule_id, at) in seen:
                continue
            seen.add((rule_id, at))
            f = _finding(rule_id, at, s.index + 1, lines, settings)
            if f:
                rows.append(f)
    for rule_id, at, statement in _reloads(stmts):
        if (rule_id, at) not in seen:
            seen.add((rule_id, at))
            f = _finding(rule_id, at, statement, lines, settings)
            if f:
                rows.append(f)
    # scan_text counts lines with splitlines(), which also breaks at \r and Unicode separators: map its line
    # numbers to offsets the same way, so the finding points at the secret's own place.
    starts = [0]
    for piece in query.splitlines(keepends=True):
        starts.append(starts[-1] + len(piece))
    for hit in scan_text(query):
        at = starts[hit["line"] - 1] if hit["line"] - 1 < len(starts) else 0
        statement = next((s.index + 1 for s in stmts if s.start <= at < s.end), 0)
        if ("SE001", at) not in seen:
            seen.add(("SE001", at))
            f = _finding("SE001", at, statement, lines, settings)
            if f:
                rows.append(f)
    rows.sort(key=lambda f: (SEVERITIES.index(f["severity"]), f["line"], f["col"], f["rule_id"]))
    return {"target": target, "statements": len(stmts),
            "counts": {s: sum(1 for f in rows if f["severity"] == s) for s in SEVERITIES}, "findings": rows}


def _finding(rule_id: str, at: int, statement: int, lines: list[int], settings: dict[str, Any]) -> dict[str, Any] | None:
    rule = _BY_ID[rule_id]
    own = settings.get(rule_id)
    own = own if isinstance(own, dict) else {}
    if own.get("enabled") is False:
        return None
    severity = own.get("severity") if own.get("severity") in SEVERITIES else rule.severity
    line, col = _pos(lines, at)
    return {"rule_id": rule_id, "severity": severity, "rule": rule.name, "category": rule.category,
            "object_type": "Statement", "object": f"statement {statement}, line {line}" if statement else f"line {line}", "statement": statement,
            "line": line, "col": col, "description": rule.description, "url": url(rule_id)}


def _statement(s: Stmt) -> Iterator[tuple[str, int]]:
    toks = s.toks
    kws = s.kws
    defines = s.first()[0] in {"CREATE", "ALTER"} and s.has(("VIEW", "PROCEDURE", "PROC", "FUNCTION"))
    is_view = s.first()[0] in {"CREATE", "ALTER"} and s.has("VIEW")
    creates_table = s.has("CREATE", "TABLE") or s.has("ALTER", "TABLE")  # ALTER TABLE ... ADD c varchar(max) too
    ctes = {toks[i - 1].kw for i in range(1, len(toks) - 1) if toks[i].kw == "AS" and toks[i + 1].type == TokenType.L_PAREN
            and _is_name(toks[i - 1])}
    for i, t in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if t.kw == "SELECT" and _star_follows(s, i) and not _in_exists(s, i):
            star = _star_at(s, i)
            if defines:
                yield "SQ001", toks[star].start
            if _insert_before(s, i):
                yield "SQ010", toks[star].start
        if t.kw in {"VARCHAR", "NVARCHAR", "VARBINARY"} and creates_table and i + 3 < len(toks) \
                and toks[i + 1].type == TokenType.L_PAREN and toks[i + 2].kw == "MAX":
            yield "SQ003", t.start
        cross = t.kw == "CROSS" and nxt is not None and nxt.kw == "JOIN"
        if cross or (t.kw == "JOIN" and (i == 0 or toks[i - 1].kw != "CROSS") and not _on_follows(s, i)):
            yield "SQ006", t.start
        if t.kw == "WHILE" or (t.kw == "CURSOR" and "DECLARE" in kws[:i]):
            yield "SQ007", t.start
        if t.kw == "WHERE":
            yield from (("SQ002", at) for at in _wrapped_columns(s, i))
        variable = i > 0 and toks[i - 1].raw.startswith("@") and toks[i - 1].end == t.start  # @from is a parameter
        # EXTRACT(year FROM d), SUBSTRING(a FROM 1), TRIM(' ' FROM a): a function's argument, not a table
        variable = variable or (t.kw == "FROM" and _function_from(s, i))
        # a IS [NOT] DISTINCT FROM b compares two values: no table follows
        variable = variable or (t.kw == "FROM" and i > 1 and toks[i - 1].kw == "DISTINCT"
                                and (toks[i - 2].kw == "IS" or (toks[i - 2].kw == "NOT" and i > 2 and toks[i - 3].kw == "IS")))
        if t.kw == "FROM" and not variable and (comma := _comma_join(s, i)) is not None:
            yield "SQ006", toks[comma].start
        if t.kw in _NAME_AFTER and nxt is not None and not variable and not (t.kw == "UPDATE" and _from_follows(s, i)):
            parts, after = _name_at(s, i + 1)
            if len(parts) == 1 and parts[0].kw not in _NOT_TABLES and parts[0].kw not in ctes \
                    and not (after < len(toks) and toks[after].type == TokenType.L_PAREN and t.kw in {"FROM", "JOIN"}) \
                    and toks[i + 1].type != TokenType.HASH and not parts[0].raw.startswith("@"):
                yield "SQ005", parts[0].start
    for i, verb in _verbs(s):
        if verb == "SELECT" and _select_into(s, i):
            yield "SQ004", toks[i].start
    for i, t in enumerate(toks):
        if t.kw == "NOT" and i + 3 < len(toks) and toks[i + 1].kw == "IN" and toks[i + 2].type == TokenType.L_PAREN \
                and toks[i + 3].kw == "SELECT" and not _drops_nulls(s, i + 2):
            yield "SQ012", t.start
        if t.kw == "SELECT" and i and toks[i - 1].type == TokenType.L_PAREN and _in_select_list(s, i - 1) \
                and _correlated(s, i - 1):
            yield "SQ015", t.start
        if t.kw == "ROW_NUMBER" and _writes(s) and _numbers_a_key(s, i):
            yield "DM002", t.start
        if t.kw == "LIKE" and i + 1 < len(toks) and toks[i + 1].type in {TokenType.STRING, TokenType.NATIONAL_STRING} \
                and toks[i + 1].text.startswith(("%", "_")) and _clause_of(s, i) == "WHERE":  # _ is a wildcard too
            yield "SQ016", t.start
    depth0 = [i for i, t in enumerate(toks) if t.depth == toks[0].depth]
    order_by = [i for i in depth0 if toks[i].kw == "ORDER" and i + 1 < len(toks) and toks[i + 1].kw == "BY"]
    if is_view and order_by:
        yield "SQ008", toks[order_by[0]].start
    for i in depth0:
        # TOP 100 PERCENT returns every row, so the order doesn't pick which ones
        bracket = int(i + 1 < len(toks) and toks[i + 1].type == TokenType.L_PAREN)  # TOP (100) PERCENT
        num, pct = i + 1 + bracket, i + 2 + 2 * bracket
        hundred = pct < len(toks) and toks[num].text == "100" and toks[pct].kw == "PERCENT"
        if toks[i].kw == "TOP" and not order_by and not hundred:
            yield "SQ008", toks[i].start
        if toks[i].kw == "DISTINCT" and any(toks[j].kw == "GROUP" for j in depth0 if j > i):
            yield "SQ009", toks[i].start


def _star_at(s: Stmt, i: int) -> int:
    """Index of the * a SELECT at ``i`` lists, past DISTINCT and TOP (n)."""
    j = i + 1
    toks = s.toks
    if j < len(toks) and toks[j].kw in {"DISTINCT", "ALL"}:
        j += 1
    if j < len(toks) and toks[j].kw == "TOP":
        j += 1
        if j < len(toks) and toks[j].type == TokenType.L_PAREN:
            j = _close(s, j) + 1
        else:
            j += 1
        if j < len(toks) and toks[j].kw == "PERCENT":
            j += 1
    return j


def _star_follows(s: Stmt, i: int) -> bool:
    """SELECT *, or SELECT t.* as the whole select list (every column of one table)."""
    j = _star_at(s, i)
    toks = s.toks
    if j + 3 < len(toks) and _is_name(toks[j]) and toks[j + 1].type == TokenType.DOT \
            and toks[j + 2].type == TokenType.STAR and toks[j + 3].kw == "FROM":
        return True
    return j < len(toks) and toks[j].type == TokenType.STAR


def _in_exists(s: Stmt, i: int) -> bool:
    """EXISTS (SELECT * ...): the * only asks whether a row exists, and reads no columns."""
    return i >= 2 and s.toks[i - 1].type == TokenType.L_PAREN and s.toks[i - 2].kw == "EXISTS"


def _insert_before(s: Stmt, i: int) -> bool:
    """Whether the SELECT at ``i`` feeds an INSERT (INSERT INTO t [(cols)] SELECT ...)."""
    for j in range(i - 1, -1, -1):
        t = s.toks[j]
        if t.depth < s.toks[i].depth:
            return False
        if t.depth == s.toks[i].depth and t.kw in {"INSERT"}:
            return True
        if t.depth == s.toks[i].depth and t.kw in {"SELECT", "FROM", "WHERE", "AS", "BEGIN", "VALUES"} | _CLAUSE_END:
            return False
    return False


def _function_from(s: Stmt, i: int) -> bool:
    """The FROM at ``i`` is inside a function's parentheses, with no SELECT before it there."""
    toks = s.toks
    d = toks[i].depth
    if d == 0:
        return False
    for k in range(i - 1, -1, -1):
        if toks[k].depth < d:
            return True
        if toks[k].depth == d and toks[k].kw in {"SELECT", "DELETE", "UPDATE"}:
            return False
    return False


def _comma_join(s: Stmt, i: int) -> int | None:
    """FROM a, b with no WHERE: an old-style join that matches every row with every row, like CROSS JOIN.
    The comma's index, or None. A WHERE after it may hold the join condition, so it isn't flagged."""
    toks = s.toks
    d = toks[i].depth
    comma = None
    for k in range(i + 1, len(toks)):
        t = toks[k]
        if t.depth < d or (t.depth == d and (t.kw in {"WHERE", "SELECT", "SET"} | _CLAUSE_END | _FROM_END
                                             or t.type == TokenType.SEMICOLON)):
            return comma if comma is not None and not (t.depth == d and t.kw == "WHERE") else None
        # a comma after a JOIN's ON starts another table too: FROM a JOIN b ON ..., c
        if t.depth == d and t.type == TokenType.COMMA and comma is None:
            comma = k
    return comma


def _on_follows(s: Stmt, i: int) -> bool:
    d = s.toks[i].depth
    for t in s.toks[i + 1:]:
        if t.depth < d:
            return False
        if t.depth == d and t.kw in {"ON", "USING"}:
            return True
        if t.depth == d and (t.kw in {"JOIN", "WHERE", "APPLY"} | _CLAUSE_END):
            return False
    return False


def _wrapped_columns(s: Stmt, where: int) -> Iterator[int]:
    toks = s.toks
    d = toks[where].depth
    end = next((j for j in range(where + 1, len(toks)) if toks[j].depth <= d and toks[j].kw in _CLAUSE_END
                or toks[j].depth < d), len(toks))
    for i, t in _calls(s):
        if not (where < i < end) or t.kw not in _WRAPS or t.depth != d:
            continue
        close = _close(s, i + 1)
        after = toks[close + 1] if close + 1 < len(toks) else None
        if after is None or not (after.type in _COMPARES or after.kw in _COMPARE_WORDS or after.kw == "NOT"):
            continue
        for k in range(i + 2, close):
            a, before = toks[k], toks[k - 1]
            variable = a.raw.startswith("@") or (before.raw.startswith("@") and before.end == a.start)
            called = k + 1 < close and toks[k + 1].type == TokenType.L_PAREN   # GETDATE(), now(): a function, not a column
            if _is_name(a) and not variable and not called and a.type != TokenType.STRING \
                    and a.kw not in _TYPE_WORDS and a.kw not in _NILADIC:
                yield t.start
                break


# keywords that name today's date or time, not a column: wrapping them hides nothing from data skipping
_NILADIC = {"CURRENT_DATE", "CURRENT_TIME", "CURRENT_TIMESTAMP", "LOCALTIMESTAMP", "LOCALTIME"}

# type names and date parts inside CAST(x AS int) / DATEPART(year, x) aren't columns
_TYPE_WORDS = {"INT", "BIGINT", "SMALLINT", "TINYINT", "BIT", "DECIMAL", "NUMERIC", "FLOAT", "REAL", "DATE", "TIME",
               "DATETIME2", "DATETIME", "VARCHAR", "NVARCHAR", "CHAR", "NCHAR", "VARBINARY", "AS", "MAX", "YEAR",
               "QUARTER", "MONTH", "DAY", "WEEK", "HOUR", "MINUTE", "SECOND", "DAYOFYEAR", "WEEKDAY", "YY", "YYYY",
               "MM", "DD", "QQ", "WK", "HH", "MI", "SS", "DW", "DY", "NULL"}


def _from_follows(s: Stmt, i: int) -> bool:
    """UPDATE alias SET ... FROM table AS alias: the name after UPDATE is an alias, not a table."""
    d = s.toks[i].depth
    for t in s.toks[i + 1:]:
        if t.depth == d and t.kw == "FROM":
            return True
        if t.depth == d and t.kw in {"WHERE"} | (_CLAUSE_END - {"SET"}):
            return False
    return False


def _select_into(s: Stmt, i: int) -> bool:
    """SELECT ... INTO name ... at the SELECT's own depth (not INSERT INTO)."""
    d = s.toks[i].depth
    for j in range(i + 1, len(s.toks)):
        t = s.toks[j]
        if t.depth < d:
            return False
        if t.depth == d and t.kw == "INTO":
            return j + 1 < len(s.toks) and s.toks[j + 1].type != TokenType.HASH  # a #temp table is fine
        if t.depth == d and t.kw in {"FROM", "WHERE"} | _CLAUSE_END:
            return False
    return False


_NULL_FALLBACK = {"ISNULL", "COALESCE", "IFNULL", "NVL"}


def _null_fallback(s: Stmt, i: int, close: int) -> bool:
    """The subquery selects ISNULL(b, 0) or COALESCE(b, c, 'x'): a literal last argument, so the column it
    gives is never NULL. Allows an alias (AS x, or x) before FROM."""
    toks = s.toks
    if i + 1 >= close or toks[i].kw not in _NULL_FALLBACK or toks[i + 1].type != TokenType.L_PAREN:
        return False
    end = _close(s, i + 1)
    literal = toks[end - 1].type in {TokenType.NUMBER, TokenType.STRING, TokenType.NATIONAL_STRING} \
        and toks[end - 2].type == TokenType.COMMA
    rest = [t.kw for t in toks[end + 1:end + 4]]
    return literal and (rest[:1] == ["FROM"] or rest[1:2] == ["FROM"] or (rest[:1] == ["AS"] and rest[2:3] == ["FROM"]))


def _drops_nulls(s: Stmt, paren: int) -> bool:
    """The NOT IN subquery filters NULLs out of the column it selects (SELECT b ... WHERE b IS NOT NULL), so it
    can't return one. An IS NOT NULL on another column doesn't count."""
    toks = s.toks
    close = _close(s, paren)
    if _null_fallback(s, paren + 2, close):
        return True
    selected, after = _name_at(s, paren + 2)  # paren + 1 is the SELECT
    if not selected or after >= close or toks[after].kw != "FROM":
        return False  # an expression, or more than one column: can't tell
    column = selected[-1].text.upper()
    for j in range(after, close - 3):
        if toks[j + 1].kw == "IS" and toks[j + 2].kw == "NOT" and toks[j + 3].kw == "NULL" \
                and _is_name(toks[j]) and toks[j].text.upper() == column:
            return True
    return False


def _clause_of(s: Stmt, i: int) -> str:
    """The clause keyword (WHERE, ON, SELECT, ...) that token ``i`` belongs to, looking out through brackets
    that only group conditions: WHERE (a LIKE '%x' OR b = 1) is still in WHERE."""
    toks = s.toks
    depth = toks[i].depth
    for j in range(i - 1, -1, -1):
        t = toks[j]
        if t.depth > depth:
            continue
        if t.depth < depth:
            if t.type == TokenType.L_PAREN and j and toks[j - 1].kw in _CALLS_BEFORE_PAREN:
                return ""  # inside IIF(...), EXISTS(...) or a subquery: decided by what's inside
            depth = t.depth
        if t.kw in {"WHERE", "ON", "HAVING", "SELECT", "FROM", "SET", "WHEN", "CASE", "THEN", "ELSE", "BY"}:
            return t.kw
    return ""


_CALLS_BEFORE_PAREN = {"IIF", "EXISTS", "IN", "CHOOSE", "COALESCE", "ISNULL", "NULLIF", "CAST", "CONVERT"}


def _in_select_list(s: Stmt, paren: int) -> bool:
    """Whether the ( at ``paren`` starts an item of a SELECT list: SELECT a, (SELECT ...) AS b FROM ..."""
    toks = s.toks
    d = toks[paren].depth
    for j in range(paren - 1, -1, -1):
        t = toks[j]
        if t.depth < d:
            return False
        if t.depth == d and t.kw == "SELECT":
            return True
        if t.depth == d and t.kw in {"FROM", "WHERE", "ON", "HAVING", "SET", "JOIN", "IN", "EXISTS", "VALUES"} | _CLAUSE_END:
            return False
    return False


def _correlated(s: Stmt, paren: int) -> bool:
    """A subquery that names a table or alias from the outer query (o.customer_id) where it doesn't define it."""
    toks = s.toks
    close = _close(s, paren)
    inner = range(paren + 1, close)
    defined: set[str] = set()
    table_names: set[int] = set()  # dbo.orders after FROM is a table, not a column of one
    for j in inner:
        if toks[j].kw in {"FROM", "JOIN"}:
            parts, after = _name_at(s, j + 1)
            table_names.update(range(j + 1, after))
            if parts:
                defined.add(parts[-1].text.upper())
                if after < close and toks[after].kw == "AS":
                    after += 1
                if after < close and _is_name(toks[after]) and toks[after].kw not in _ALIAS_STOP:
                    defined.add(toks[after].text.upper())
    for j in inner:
        if j + 2 < close and toks[j + 1].type == TokenType.DOT and _is_name(toks[j]) and _is_name(toks[j + 2]) \
                and (j == paren + 1 or toks[j - 1].type != TokenType.DOT) \
                and (j + 3 >= close or toks[j + 3].type not in {TokenType.DOT, TokenType.L_PAREN}) \
                and j not in table_names and toks[j].text.upper() not in defined:
            return True
    return False


_ALIAS_STOP = {"WHERE", "ON", "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "CROSS", "OUTER", "GROUP", "ORDER", "HAVING",
               "UNION", "WITH", "OPTION"}


def _writes(s: Stmt) -> bool:
    """INSERT, MERGE, SELECT ... INTO or CREATE TABLE ... AS: the statement stores what it selects."""
    return s.has("INSERT") or s.has("MERGE") or s.has("INTO") or (s.has("CREATE", "TABLE") and s.has("AS"))


def _numbers_a_key(s: Stmt, i: int) -> bool:
    """ROW_NUMBER() OVER (...) [AS] name, where the name ends _key or _sk."""
    toks = s.toks
    if i + 1 >= len(toks) or toks[i + 1].type != TokenType.L_PAREN:
        return False
    j = _close(s, i + 1) + 1
    if j < len(toks) and toks[j].kw == "OVER" and j + 1 < len(toks) and toks[j + 1].type == TokenType.L_PAREN:
        j = _close(s, j + 1) + 1
    j = _whole_item(s, i, j)
    if j < 0:
        return False  # k.max_key + ROW_NUMBER() OVER (...): numbering only new keys past the largest is the fix
    if j < len(toks) and toks[j].kw == "AS":
        j += 1
    column = _insert_column_for(s, i)  # INSERT INTO t (a_key, ...) SELECT ROW_NUMBER() ..., ...: the list decides
    if column is not None:
        return _key_name(column)
    return (j < len(toks) and _is_name(toks[j]) and toks[j].kw not in _ALIAS_STOP | {"FROM"}
            and _key_name(toks[j].text))


_PASCAL_KEY = re.compile(r"[a-z0-9](?:Key|SK)$")


def _key_name(name: str) -> bool:
    """A surrogate key's name: customer_key, customer_sk, sk, or PascalCase CustomerKey / CustomerSK
    (the Kimball and AdventureWorks style). Not monkey or keys."""
    low = name.lower()
    return low.endswith(("_key", "_sk")) or low == "sk" or bool(_PASCAL_KEY.search(name))


def _whole_item(s: Stmt, i: int, end: int) -> int:
    """Where the select item ends when ROW_NUMBER() at token i (ending before token ``end``) is the
    whole item, or the whole item is CAST(ROW_NUMBER() OVER (...) AS type) or CONVERT(type, ROW_NUMBER()
    OVER (...)); else -1. An expression
    around it (an offset added) isn't. SELECT [ALL | DISTINCT] [TOP n | TOP (n) [PERCENT] [WITH TIES]]
    may come before it."""
    toks = s.toks
    start = i
    if i >= 2 and toks[i - 1].type == TokenType.L_PAREN and toks[i - 2].kw in {"CAST", "TRY_CAST"}:
        close = _close(s, i - 1)
        if end >= len(toks) or toks[end].kw != "AS" or close >= len(toks):
            return -1
        start, end = i - 2, close + 1
    elif i >= 1 and toks[i - 1].type == TokenType.COMMA:  # CONVERT(INT, ROW_NUMBER() OVER (...))
        k = i - 2  # back to CONVERT's own "(", over the type's balanced parentheses: DECIMAL(18, 0)
        while k >= 0 and not (toks[k].type == TokenType.L_PAREN and toks[k].depth < toks[i].depth):
            k -= 1
        if k >= 1 and toks[k - 1].kw in {"CONVERT", "TRY_CONVERT"} and toks[k - 1].depth < toks[i].depth \
                and end < len(toks) and toks[end].type == TokenType.R_PAREN:
            start, end = k - 1, _close(s, k) + 1
    depth = toks[start].depth
    k = start - 1
    while k >= 0 and not (toks[k].depth == depth and (toks[k].kw == "SELECT" or toks[k].type == TokenType.COMMA)):
        t = toks[k]
        if t.depth == depth and not (t.kw in _SELECT_PREFIX or t.type in {TokenType.NUMBER, TokenType.L_PAREN, TokenType.R_PAREN}
                                     or t.text.startswith("@")):
            return -1
        k -= 1
    if k < 0:
        return -1
    if end >= len(toks):
        return end
    nxt = toks[end]
    ok = (nxt.type in {TokenType.COMMA, TokenType.SEMICOLON, TokenType.R_PAREN} or nxt.kw in _ALIAS_STOP | {"FROM", "AS", "INTO"}
          or _is_name(nxt))
    return end if ok else -1


_SELECT_PREFIX = {"ALL", "DISTINCT", "TOP", "PERCENT", "WITH", "TIES"}


def _insert_column_for(s: Stmt, i: int) -> str | None:
    """The INSERT column list's name at the select-list position of token i, or None when it can't be told."""
    toks = s.toks
    ins = next((k for k, t in enumerate(toks) if t.kw == "INSERT"), None)
    if ins is None:
        return None
    open_ = next((k for k in range(ins + 1, len(toks))
                  if (toks[k].type == TokenType.L_PAREN and toks[k - 1].kw != "WITH")  # WITH (TABLOCK) is a hint
                  or toks[k].kw in {"SELECT", "VALUES"}), None)
    if open_ is None or toks[open_].type != TokenType.L_PAREN:
        return None  # no column list
    close = _close(s, open_)
    inner = toks[open_].depth + 1
    columns: list[str | None] = []
    last: str | None = None
    for t in toks[open_ + 1:close]:
        if t.depth == inner and t.type == TokenType.COMMA:
            columns.append(last)
            last = None
        elif t.depth == inner and _is_name(t):
            last = t.text
    columns.append(last)
    select = next((k for k in range(close + 1, len(toks)) if toks[k].kw == "SELECT"), None)
    if select is None or select > i:
        return None
    depth = toks[select].depth
    position = 0
    for t in toks[select + 1:i]:
        if t.depth == depth and t.kw == "FROM":
            return None
        if t.depth == depth and t.type == TokenType.COMMA:
            position += 1
    return columns[position] if position < len(columns) else None


def _reloads(stmts: list[Stmt]) -> Iterator[tuple[str, int, int]]:
    """TRUNCATE TABLE t (or DELETE FROM t with no WHERE) followed later in the script by INSERT INTO t: a full
    reload (WH001)."""
    truncated: dict[str, tuple[int, int]] = {}
    for s in stmts:
        toks = s.toks
        for i, t in enumerate(toks):
            if t.kw == "TRUNCATE" and i + 1 < len(toks) and toks[i + 1].kw == "TABLE":
                parts, _after = _name_at(s, i + 2)
                if parts:
                    truncated.setdefault(".".join(p.text.lower() for p in parts), (t.start, s.index + 1))
            if t.kw == "DELETE" and i == 0:  # DELETE [FROM] t with nothing after it empties the table too
                j = 1 + (len(toks) > 1 and toks[1].kw == "FROM")
                parts, after = _name_at(s, j)
                if parts and all(x.type == TokenType.SEMICOLON for x in toks[after:]):
                    truncated.setdefault(".".join(p.text.lower() for p in parts), (t.start, s.index + 1))
            if t.kw == "INSERT" and truncated:
                j = i + 1 + (i + 1 < len(toks) and toks[i + 1].kw == "INTO")
                parts, _after = _name_at(s, j)
                name = ".".join(p.text.lower() for p in parts)
                if name in truncated:
                    at, statement = truncated.pop(name)
                    yield "WH001", at, statement
