"""SQL over the attached lakehouse's tables, run on this PC with DuckDB.

Queries are written the way Fabric's SQL query tab takes them, in Spark SQL.
sqlglot translates each statement to DuckDB SQL, and every table it names is
read from OneLake as a Delta dataset, so DuckDB fetches only the columns and
files the query needs. Queries never change the lakehouse; writing a result
is ``lakehouse.write_table``.
"""

from __future__ import annotations

import decimal
import functools
import itertools
import logging
import math
import re
from typing import Any, Callable, Iterator, cast

import duckdb
import pyarrow as pa
import sqlglot
from sqlglot import exp
from sqlglot.dialects.duckdb import DuckDB
from sqlglot.errors import ParseError, TokenError, UnsupportedError
from sqlglot.tokens import TokenType

from . import (spark_aggregates, spark_branch_types, spark_builtins_sql, spark_coercion, spark_complex, spark_datetime,
               spark_decimals, spark_float_keys, spark_hash, spark_intervals, spark_ordering, spark_sql_names, spark_strings,
               spark_time_zone, spark_windows, sql_dialects)
from .duckdb_rows import arrow_reader, duckdb_major, for_arrow, keep_try_cast, run_through

# sqlglot logs a warning when it reads a statement as a bare command ('SHOW TABLES' ...). With no
# handler of its own, Python prints that to stderr, so it showed in a notebook cell's output.
logging.getLogger("sqlglot").addHandler(logging.NullHandler())

# View names stay unique on a connection even after superseded ones are dropped (superseded).
_VIEW_NAMES = itertools.count()


def parse(query: str, dialect: str = "spark") -> list[exp.Expression]:
    """Spark SQL first; DuckDB SQL is accepted too when it isn't valid Spark.

    ``dialect="duckdb"`` reads DuckDB SQL only. T-SQL dialects don't run here (sql_dialects.py).
    A query nested too deeply to read or rewrite is a ValueError (sql_dialects.TOO_DEEP)."""
    try:
        return _parse(query, dialect)
    except RecursionError:
        raise ValueError(sql_dialects.TOO_DEEP) from None


def _reader(name: str) -> Any:
    """The dialect a person's query is read with: DuckDB's as KfDuckDB reads it, any other by its name."""
    return KfDuckDB if name == "duckdb" else name


def _parse(query: str, dialect: str) -> list[exp.Expression]:
    chosen = sql_dialects.get(dialect)
    if not chosen["runs_here"]:
        raise ValueError(f"{chosen['label']} can't run on this PC. KratosForge checks and formats "
                         "it here; run it in Fabric, or pick Spark SQL or DuckDB to run on this PC.")
    try:
        statements = _statements(sql_dialects.parse(diff_spellings(query) if chosen["id"] == "spark" else query,
                                                    read=_reader(chosen["sqlglot"])))
        if chosen["id"] == "spark":
            statements = [spark_legacy_times(spark_fixes(spark_legacy_casts(spark_builtins_sql.refuse_nested_concat_ws(s))))
                          for s in statements]
    except (ParseError, TokenError) as first_error:  # an unclosed quote is a TokenError
        if chosen["id"] == "spark" and (respelled := _spark_spellings(query)) != query:
            try:
                return _parse(respelled, dialect)
            except ValueError:
                pass  # report the error in the query as written
        if chosen["id"] == "spark" and _only_empty_structs_fail(query):
            raise ValueError(_EMPTY_STRUCT) from None
        if getattr(first_error, "too_deep", False):
            raise ValueError(sql_dialects.TOO_DEEP) from None
        if chosen["id"] != "spark" or getattr(first_error, "uneven_pairs", False) \
                or getattr(first_error, "final", False):  # DuckDB would drop an argument
            raise ValueError(f"Could not read the query: {sql_dialects.parse_problem(first_error)}") from None
        try:
            statements = _statements(sql_dialects.parse(query, read=KfDuckDB))
        except (ParseError, TokenError):
            raise ValueError(f"Could not read the query: {sql_dialects.parse_problem(first_error)}") from None
    if not statements:
        raise ValueError("The query is empty.")
    return statements


def _statements(parsed: list[Any]) -> list[exp.Expression]:
    """What sqlglot.parse read, without the empty statements (a stray ';')."""
    return [cast(exp.Expression, s) for s in parsed if s is not None]


_HEX = re.compile(r"[0-9a-fA-F]*")


def _spark_spellings(query: str) -> str:
    """``query`` with two spellings Spark reads and sqlglot doesn't written the way sqlglot reads them:
    ``X '1010'`` as ``X'1010'`` (Spark reads X and a quoted hex string as a binary literal even with
    spaces between: only a lone X, not ``t.x``, before a quote of hex digits), and ``GROUP BY
    window(...)`` as ``GROUP BY `window`(...)`` (sqlglot reads a WINDOW right after GROUP BY as the
    start of a WINDOW clause)."""
    try:
        tokens = sqlglot.tokenize(query, read="spark")
    except TokenError:
        return query
    edits: list[tuple[int, int, str]] = []
    for before, token, after in zip([None, *tokens], tokens, tokens[1:], strict=False):
        if (token.token_type == TokenType.VAR and token.text in ("x", "X") and after.token_type == TokenType.STRING
                and (before is None or before.token_type != TokenType.DOT)
                and query[token.end + 1:after.start].isspace() and _HEX.fullmatch(after.text)):
            edits.append((token.end + 1, after.start, ""))
        elif (token.token_type == TokenType.WINDOW and after.token_type == TokenType.L_PAREN
              and before is not None and before.token_type == TokenType.GROUP_BY):
            edits.append((token.start, token.end + 1, "`" + token.text + "`"))
    for start, end, text in reversed(edits):
        query = query[:start] + text + query[end:]
    return query


_DIFF_UNITS = frozenset({"MICROSECOND", "MILLISECOND", "SECOND", "MINUTE", "HOUR", "DAY", "WEEK", "MONTH",
                         "QUARTER", "YEAR"})


def _adjacent_strings(query: str, read: str) -> str:
    """``query`` with adjacent string literals written as the one literal Spark's parser makes of them:
    'yyyy-MM-dd''T''HH' is 'yyyy-MM-ddTHH' and 'it''s' is 'its' in Spark and Databricks SQL (WR-1305). sqlglot
    reads them as a concat of the parts, so date_format took the parts for an expression, not a pattern, and
    answered with the pattern's own text. Strings with anything but spaces between them are left as written."""
    try:
        tokens = sqlglot.tokenize(query, read=read)
    except TokenError:
        return query
    runs: list[list[Any]] = []
    for before, token in zip([None, *tokens], tokens, strict=False):
        if token.token_type != TokenType.STRING:
            continue
        if (before is not None and before.token_type == TokenType.STRING and runs and runs[-1][-1] is before
                and not query[before.end + 1:token.start].strip()):
            runs[-1].append(token)
        else:
            runs.append([token])
    edits = [(run[0].start, run[-1].end + 1, "'" + "".join(t.text for t in run).replace("\\", "\\\\")
              .replace("'", "\\'") + "'") for run in runs if len(run) > 1]
    for start, end, text in reversed(edits):
        query = query[:start] + text + query[end:]
    return query


def diff_spellings(query: str, databricks: bool = False) -> str:
    """``query`` with datediff(unit, start, end) and date_diff(unit, start, end), and in Databricks SQL
    timediff(unit, start, end), written as timestampdiff: Spark and Databricks read all of them as
    timestampdiff, which counts whole units elapsed. sqlglot reads the two-argument datediff(end, start)
    (days between the dates) into the same node as the three-argument DAY form, so they are told apart
    here, by their spelling."""
    query = _adjacent_strings(query, "databricks" if databricks else "spark")
    names = ("datediff", "date_diff", "timediff") if databricks else ("datediff", "date_diff")
    try:
        tokens = sqlglot.tokenize(query, read="databricks" if databricks else "spark")
    except TokenError:
        return query
    edits = [(name.start, name.end + 1)
             for i, (name, paren, unit, comma) in enumerate(zip(tokens, tokens[1:], tokens[2:], tokens[3:], strict=False))
             if name.token_type == TokenType.VAR and name.text.lower() in names and paren.token_type == TokenType.L_PAREN
             and unit.text.upper() in _DIFF_UNITS and comma.token_type == TokenType.COMMA
             and _arguments(tokens, i + 1) == 3]
    for start, end in reversed(edits):
        query = query[:start] + "timestampdiff" + query[end:]
    return query


def _arguments(tokens: list[Any], paren: int) -> int:
    """How many arguments the call whose opening bracket is ``tokens[paren]`` has (commas at its own depth)."""
    depth, count = 0, 1
    for token in tokens[paren:]:
        if token.token_type in (TokenType.L_PAREN, TokenType.L_BRACKET, TokenType.L_BRACE):
            depth += 1
        elif token.token_type in (TokenType.R_PAREN, TokenType.R_BRACKET, TokenType.R_BRACE):
            depth -= 1
            if depth == 0:
                return count
        elif token.token_type == TokenType.COMMA and depth == 1:
            count += 1
    return count


_EMPTY_STRUCT = "An empty struct<> isn't supported on this PC. Give the struct at least one field, like struct<id: int>."


def _only_empty_structs_fail(query: str) -> bool:
    """Whether the query reads once each empty struct<> is given a field: only then is struct<> the
    error to name (not a 'struct<>' inside a string, nor a query with another mistake)."""
    try:
        tokens = sqlglot.tokenize(query, read="spark")
    except TokenError:  # a query the tokenizer refuses has another error to report
        return False
    spans = []
    for i, token in enumerate(tokens[:-1]):
        after = tokens[i + 1]
        if token.token_type == TokenType.STRUCT:
            if after.token_type == TokenType.NEQ:
                spans.append((after.start, after.end))
            elif after.token_type == TokenType.LT and i + 2 < len(tokens) and tokens[i + 2].token_type == TokenType.GT:
                spans.append((after.start, tokens[i + 2].end))
    if not spans:
        return False
    filled = query
    for start, end in reversed(spans):
        filled = filled[:start] + "<x: int>" + filled[end + 1:]
    try:
        sql_dialects.parse(filled, read="spark")
    except ParseError:
        return False
    return True


# Spark's date and time unit names that DuckDB doesn't know ('MM' is minutes to DuckDB if anything).
_SPARK_UNITS = {"YYYY": "YEAR", "YY": "YEAR", "MON": "MONTH", "MM": "MONTH", "DD": "DAY"}


def spark_fixes(statement: exp.Expression, databricks: bool = False) -> exp.Expression:
    """What a Spark SQL statement read by sqlglot needs to answer on DuckDB as it does on Spark:
    Spark's column names, its date functions and substring from 0. The Spark SQL path here and
    the DuckDB engine's Databricks SQL (engines/local_sql.py) both use it, so they can't drift.
    ``databricks``: schema_of_json writes every field name in backticks, as Databricks documents it;
    Apache Spark 3.5 (Fabric) quotes only names that need it. timestampdiff counts whole units
    (_spark_timestampdiff)."""
    token = spark_builtins_sql._ANSI.set(databricks)  # Databricks SQL runs with ANSI on (a decimal's text)
    try:
        return _spark_fixes(statement, databricks)
    finally:
        spark_builtins_sql._ANSI.reset(token)


def _spark_fixes(statement: exp.Expression, databricks: bool) -> exp.Expression:
    statement = spark_aggregates.name_pivot_aggregates(spark_branch_types.mark(spark_builtins_sql.mark(statement)))
    _no_reserved_names(statement)  # on the SQL as written, before any rewrite adds its own kf_ names
    _no_out_of_range_doubles(statement)
    statement = _round_places(statement)
    spark_intervals.refuse_mixed_literals(statement)
    statement = spark_builtins_sql.check_nested_concat_ws(statement)
    statement = spark_ordering.mark(statement)  # its rewrites add kf_ lambdas too
    if databricks:
        _mark_divisions(statement)
    statement = _try_divisions(statement)
    statement = _spark_date_results(statement, ansi=databricks)
    statement = _spark_timestampdiff(spark_builtins_sql.rewrite(
        _spark_functions(databricks, _spark_json(databricks, spark_substring(_spark_dates(spark_integer_casts(_spark_concat_text(_spark_cast_functions(spark_strings.spark_text_results(spark_aggregates.spark_aggregate_results(spark_complex.mark_calls(spark_coercion.mark(_spark_names(spark_windows.check_windows(statement))))))))))))),
        ansi=databricks))
    statement = spark_aggregates.null_keeping_by(spark_windows.spark_window_results(spark_complex.spark_complex_results(statement, ansi=databricks)))
    statement = spark_aggregates.spark_pivot_counts(statement)
    if databricks:
        return spark_builtins_sql.expand_concat_ws_texts(
            _guard_concat_parts(_spark_range(spark_time_zone.fix(_ansi_divisions(statement)))))
    return spark_builtins_sql.expand_concat_ws_texts(_guard_concat_parts(
        _spark_range(spark_time_zone.fix(_spark_session_functions(_null_remainders(_not_in_spark_3_5(statement)))))))


def _spark_range(statement: exp.Expression) -> exp.Expression:
    """FROM range(...): Spark's column is ``id``, DuckDB's is ``range``. A fourth argument (Spark's number
    of partitions) changes no values, so it is left out. Written last, so the cast stays a plain cast. A
    query that reads range()'s column ``range`` (written for DuckDB's range, which Spark stops on) keeps it; a
    table's own column named range (t.range) doesn't count."""
    calls = [t for t in statement.find_all(exp.Table) if isinstance(t.this, exp.Anonymous)
             and t.this.name.upper() == "RANGE" and 1 <= len(t.this.expressions) <= 4]
    names = {(t.alias or "range").lower() for t in calls}
    if any(c.name.lower() == "range" and (not c.table or c.table.lower() in names)
           for c in statement.find_all(exp.Column)):
        return statement
    for table in calls:
        call = table.this
        args = ", ".join(duckdb_sql(a.copy()) for a in call.expressions[:3])
        alias = table.args.get("alias") or exp.TableAlias(this=exp.to_identifier("range"))
        query = sql_dialects.parse_one(f"SELECT CAST(range AS BIGINT) AS id FROM range({args})", read="duckdb")
        table.replace(exp.Subquery(this=query, alias=alias.copy()))
    return statement


# Databricks' own built-ins that Spark 3.5 (Fabric Runtime 1.3, which this path follows) doesn't have, so
# Fabric stops on them with UNRESOLVED_ROUTINE. They are refused by name here rather than left to DuckDB's
# "function does not exist" error, or answered where Fabric stops.
_DATABRICKS_ONLY = {"try_to_date": "to_date instead. With ANSI mode off, as Fabric runs it, to_date gives NULL "
                                   "for text that isn't a date"}


def _not_in_spark_3_5(statement: exp.Expression) -> exp.Expression:
    for node in statement.find_all(exp.Anonymous):
        name = node.name.lower()
        if name in _DATABRICKS_ONLY:
            raise ValueError(f"{name} isn't a Spark 3.5 function, so nothing ran. Fabric Runtime 1.3 stops on it "
                             f"too (UNRESOLVED_ROUTINE). Use {_DATABRICKS_ONLY[name]}.")
    return statement


def _null_remainders(statement: exp.Expression) -> exp.Expression:
    """a % 0 and a div 0 are NULL with ANSI mode off, as / is; DuckDB 2.0 stops on them instead."""
    # Deepest first: a template (pmod) puts copies of its arguments in several places, so an inner % or div
    # must be guarded before an outer one copies it, or the copies keep it unguarded (pmod(x, 0.0D) was NaN).
    for node in reversed(list(statement.find_all(exp.Mod, exp.IntDiv))):
        divisor = node.expression
        written = divisor.unnest()  # pmod's divisor sits in the parentheses holding its read-once mark: a literal
        # left bare keeps Spark's literal type, decimal(1,0) for 2, where NULLIF(2, 0) was typed as an int (WR-1084)
        if not (isinstance(written, exp.Literal) and written.is_number and float(written.name) != 0):
            node.set("expression", exp.Nullif(this=divisor.copy(), expression=exp.Literal.number(0)))
    return statement


# Databricks SQL runs with ANSI mode on (a SQL warehouse's ANSI_MODE, and Databricks Runtime 17.0 and
# later), so a division by zero stops the query; Spark with ANSI off, as Fabric runs it, gives NULL.
_DIVIDE_BY_ZERO = ("[DIVIDE_BY_ZERO] Division by zero. Use `try_divide` to tolerate divisor being 0 and return NULL "
                   "instead. If necessary set ansi_mode to false to bypass this error.")
_DIVISIONS = (exp.Div, exp.IntDiv, exp.Mod)
_USER_DIVISION = "kf_user_division"


def _try_divisions(statement: exp.Expression) -> exp.Expression:
    """try_divide(a, b) as a division NULL for a zero divisor, typed as ``/`` is (spark_decimals reads through
    the CASE): a decimal for decimals, as in Spark. sqlglot's own form hides the division from that typing."""
    holder = exp.Tuple(expressions=[statement])  # so the statement itself can be replaced
    for node in list(statement.find_all(exp.SafeDivide)):
        guard = _with_args("CASE WHEN fj_arg0 = 0 THEN NULL END", [node.expression.copy()])
        new = exp.Case(ifs=guard.args["ifs"], default=exp.Div(this=node.this, expression=node.expression))
        new.meta.update(spark_sql_names.kept(node))
        new.meta[spark_decimals.ZERO_GUARD] = True
        node.replace(new)
    return cast(exp.Expression, holder.expressions[0])


def _mark_divisions(statement: exp.Expression) -> None:
    """Mark the query's own /, div and %, before other rewrites write theirs (an average's sum / count)."""
    for node in statement.find_all(*_DIVISIONS):
        node.meta[_USER_DIVISION] = True


def _ansi_divisions(statement: exp.Expression) -> exp.Expression:
    """The query's own /, div and % stop on a zero divisor, as with ANSI mode on (see _DIVIDE_BY_ZERO). The
    division itself is left as it is, inside a CASE, so spark_decimals and the other passes can still type it;
    the CASE's check is a placeholder that duckdb_sql writes out last (_read_once_forms), reading the
    dividend and the divisor once each, so the SQL grows linearly however deep divisions nest."""
    holder = exp.Tuple(expressions=[statement])  # so the statement itself can be replaced
    for written in statement.find_all(exp.Case):
        # pmod's %, which _read_once_forms reads first, stops as the query's own would (pmod(7, 0) was NULL, WR-989)
        if _placeholder(written, _PMOD_CHECK) and isinstance(written.args.get("default"), exp.Mod):
            written.args["default"].meta[_USER_DIVISION] = True
    for node in list(statement.find_all(*_DIVISIONS)):
        if not node.meta.pop(_USER_DIVISION, False):
            continue
        number = next(_READ_ONCE_NUMBERS)
        # marked on a bracket around each operand, which a later rewrite of the operand itself (size of a MAP)
        # leaves in place, so _read_once_forms still finds it
        for key, operand in ((_DIVIDEND, node.this), (_DIVISOR, node.expression)):
            if not isinstance(operand, exp.Paren):
                bracket = exp.Paren()
                operand.replace(bracket)
                bracket.set("this", operand)
                operand = bracket
            operand.meta[key] = number
        new = exp.Case(ifs=[exp.If(this=exp.Anonymous(this=_ZERO_CHECK), true=exp.Null())])
        new.meta.update(spark_sql_names.kept(node))
        new.meta[spark_decimals.ZERO_GUARD] = True  # typed as the division it holds
        new.meta[_DIVISION_NUMBER] = number
        node.replace(new)
        # the division itself, not a copy: a division inside it ((i / z) / 1.0) is one find_all gave, and is
        # guarded where it stands; in a copy it went unguarded, so 7 / 0 was Infinity (WR-988)
        new.set("default", node)
    return cast(exp.Expression, holder.expressions[0])


_DIVIDEND, _DIVISOR, _PMOD_N, _PMOD_A = spark_decimals.READ_ONCE_MARKS
_DIVISION_NUMBER, _PMOD_NUMBER = "kf_division_number", "kf_pmod_number"
# The checks _ansi_divisions and _pmod leave for _read_once_forms: DuckDB has no such function, so a CASE that
# lost its mark on the way would stop with an error rather than answer without its check.
_ZERO_CHECK, _PMOD_CHECK = "KF_ZERO_DIVISOR_CHECK", "KF_PMOD_CHECK"
_READ_ONCE_NUMBERS = itertools.count()
# Each form as LIST_TRANSFORM([..], kf_.. -> ...)[1], reading what it binds once: fj_arg0 (and fj_arg1) are the
# operands it binds, the last fj_arg the operation as the passes left it, which reads them through the lambda
# variables (the mark's key, then the variable it is read as: a field of it, or the variable itself).
_READ_ONCE: dict[str, tuple[str, str, tuple[tuple[str, tuple[str, ...]], ...]]] = {
    # Databricks SQL: a NULL dividend gives NULL before the divisor is looked at (Spark's DivModLike), so an empty
    # group's sum(x) / count(*) is NULL, not a stop
    _ZERO_CHECK: (("LIST_TRANSFORM([{'n': fj_arg0, 'd': fj_arg1}], kf_z -> CASE WHEN kf_z.d = 0 AND kf_z.n IS NOT NULL "
                   "THEN ERROR(") + exp.Literal.string(_DIVIDE_BY_ZERO).sql("duckdb") + ") ELSE fj_arg2 END)[1]",
                  _DIVISION_NUMBER, ((_DIVIDEND, ("n", "kf_z")), (_DIVISOR, ("d", "kf_z")))),
    # Spark's MathUtils.pmod: the remainder r = a % n, moved by the divisor only when it's negative: (r + n) % n.
    # r is pmod's own %, as the passes typed it (a FLOAT widened, a decimal's scale); a zero divisor makes it NULL
    # with ANSI mode off, and stops with it on, as Spark's. The dividend is bound with n, outside every lambda: in
    # a lambda's body, a nested pmod made DuckDB 2.0 take memory exponentially in the depth (16 levels, ~10 GB)
    _PMOD_CHECK: (("LIST_TRANSFORM([{'a': fj_arg0, 'n': fj_arg1}], kf_p -> LIST_TRANSFORM([fj_arg2], kf_pr -> "
                   "CASE WHEN kf_pr < 0 THEN (kf_pr + kf_p.n) % NULLIF(kf_p.n, 0) ELSE kf_pr END)[1])[1]"),
                  _PMOD_NUMBER, ((_PMOD_A, ("a", "kf_p")), (_PMOD_N, ("n", "kf_p")))),
}


def _pmod(a: exp.Expression, n: exp.Expression) -> exp.Expression:
    """pmod(a, n) as a CASE holding (a) % (n), typed by spark_decimals by Spark's Remainder rule; _read_once_forms
    writes out the rest, reading a, n and the remainder once each. Its template named n five times, so nested pmod
    grew exponentially."""
    number = next(_READ_ONCE_NUMBERS)
    a, n = exp.paren(a), exp.paren(n)
    a.meta[_PMOD_A], n.meta[_PMOD_N] = number, number
    written = exp.Case(ifs=[exp.If(this=exp.Anonymous(this=_PMOD_CHECK), true=exp.Null())],
                       default=exp.Mod(this=a, expression=n))
    written.meta[SPARK_FUNCTION] = "PMOD"  # spark_decimals types pmod by Spark's Remainder rule
    written.meta[_PMOD_NUMBER] = number
    return written


def _read_once_forms(statement: exp.Expr) -> exp.Expr:
    """_ansi_divisions' and _pmod's CASEs written out (_READ_ONCE), each reading what it binds once, wherever the
    passes put it in the operation (a decimal one reads them in a template), so the SQL grows linearly however
    deep they nest. A copy: the passes that name columns by their SQL read the CASE."""
    if not isinstance(statement, exp.Expr) or not any(_placeholder(n) for n in statement.walk()):
        return statement
    statement = statement.copy()
    holder = exp.Tuple(expressions=[statement])
    # outermost first: an inner one moves, with its CASE, into the outer one's list
    for case in [n for n in statement.find_all(exp.Case) if _placeholder(n)]:
        template, number_key, fields = _READ_ONCE[cast(str, _placeholder(case))]
        keys = [key for key, _ in fields]
        number = case.meta.get(number_key)
        if number is None:  # the query's own CASE WHEN KF_PMOD_CHECK() ...: DuckDB's unknown-function error
            continue
        operation = case.args.get("default")
        reads: dict[str, list[exp.Expr]] = {key: [] for key in keys}
        for part in operation.walk() if operation is not None else []:
            for key, found in reads.items():
                if part.meta.get(key) == number:
                    found.append(part)
        if operation is None or not all(reads.values()):
            raise ValueError("This PC can't write a division or pmod here the way Databricks and Fabric run it, so "
                             "nothing ran. Rewrite that part of the query.")
        operands = [found[0] for found in reads.values()]
        for (key, name), found in zip(fields, reads.values(), strict=True):
            for part in found:
                read = exp.column(*name)
                # an inner form's marks, on an operand that is also its operand (pmod's n is its %'s divisor)
                read.meta.update({k: part.meta[k] for k in spark_decimals.READ_ONCE_MARKS if k != key and k in part.meta})
                part.replace(read)
        for operand, key in zip(operands, keys, strict=True):
            operand.meta.pop(key, None)
        new = _with_args(template, cast(list[exp.Expression], [*operands, operation.pop()]), copy=False)
        new.meta.update(spark_sql_names.kept(case))
        case.replace(new)
    return cast(exp.Expr, holder.expressions[0])


def _placeholder(node: exp.Expr, check: str | None = None) -> str | None:
    """The check (_ZERO_CHECK or _PMOD_CHECK) a CASE holds for _read_once_forms, else None."""
    ifs = (node.args.get("ifs") or []) if isinstance(node, exp.Case) else []
    name = ifs[0].this.name if len(ifs) == 1 and isinstance(ifs[0].this, exp.Anonymous) else None
    return name if name in _READ_ONCE and (check is None or name == check) else None


# Spark's date and time functions that return an int (sqlglot's DuckDB SQL gives a BIGINT).
_SPARK_INTS = (exp.Year, exp.Month, exp.Day, exp.DayOfMonth, exp.DayOfYear, exp.WeekOfYear, exp.DayOfWeek,
               exp.Quarter, exp.Hour, exp.Minute, exp.Second, exp.DateDiff, exp.UnixDate)
# The units Spark's trunc(date, unit) and date_trunc(unit, ts) take (DateTimeUtils.parseTruncLevel);
# any other is NULL, with ANSI on or off.
_TRUNC_UNITS = {"YEAR", "YYYY", "YY", "QUARTER", "MONTH", "MM", "MON", "WEEK"}
_DATE_TRUNC_UNITS = _TRUNC_UNITS | {"DAY", "DD", "HOUR", "MINUTE", "SECOND", "MILLISECOND", "MICROSECOND"}


def _abbreviated_unit(node: exp.Expression, at: int) -> bool:
    """Whether the unit of trunc or date_trunc was written as a letter sqlglot spells out for it ('Q' as
    QUARTER, 'D' as DAY, 'M' as MINUTE): Spark takes none of them, so its answer is NULL."""
    written = node.meta.get(spark_sql_names._ARGS)
    if not written or len(written) != 2:
        return False
    text = written[at].strip()
    return len(text) > 2 and text[0] == text[-1] and text[0] in "'\"" and \
        text[1:-1].upper() in exp.TimeUnit.UNABBREVIATED_UNIT_NAME
# next_day's day names, as Spark reads them (DateTimeUtils.getDayOfWeekFromString), ISO numbered.
_NEXT_DAY = ("CAST(TRY_CAST(fj_arg0 AS DATE) + TO_DAYS(CAST((((CASE UPPER(CAST(fj_arg1 AS VARCHAR)) "
             + " ".join(f"WHEN '{n[:2]}' THEN {i} WHEN '{n[:3]}' THEN {i} WHEN '{n}' THEN {i}" for i, n in enumerate(
                 ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"), 1))
             + " END) - ISODOW(TRY_CAST(fj_arg0 AS DATE)) + 6) % 7) + 1 AS INTEGER)) AS DATE)")


# make_date of a month or day that doesn't exist is NULL. The parts are checked rather than the call wrapped in
# TRY, which DuckDB 2.0 refuses around anything volatile, such as the ERROR() of a Spark cast; each part is
# read once, and the nested CASE keeps MAKE_DATE from seeing a month outside 1 to 12.
_MAKE_DATE = ("(LIST_TRANSFORM([{'y': CAST(fj_arg0 AS BIGINT), 'm': CAST(fj_arg1 AS BIGINT), 'd': CAST(fj_arg2 AS BIGINT)}], "
              "kf_md -> CASE WHEN kf_md.m BETWEEN 1 AND 12 AND kf_md.d >= 1 THEN CASE WHEN kf_md.d <= "
              "DAYOFMONTH(LAST_DAY(MAKE_DATE(kf_md.y, kf_md.m, 1))) THEN MAKE_DATE(kf_md.y, kf_md.m, kf_md.d) END END))[1]")


# Databricks SQL's make_date of a month or day that doesn't exist stops with Spark's own message, not DuckDB's
# "Date out of range". Same shape as _MAKE_DATE: each part read once, MAKE_DATE only sees a real date.
_BYPASS = "If necessary set ansi_mode to false to bypass this error."
_MONTH_NAMES = ("JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER",
                "NOVEMBER", "DECEMBER")
# LIST_EXTRACT, not [1]: a bracket is read as one the query wrote, and Databricks SQL's bounds check on it adds an
# ERROR() that DuckDB's TRY refuses. The messages are built with PRINTF, not ||, and the month's length by
# arithmetic, not DAYOFMONTH: a || part is cast to text as Spark does it and DAYOFMONTH is made a Spark int, each a
# large template.
_ANSI_MAKE_DATE = (
    "LIST_EXTRACT(LIST_TRANSFORM([{'y': CAST(fj_arg0 AS BIGINT), 'm': CAST(fj_arg1 AS BIGINT), 'd': CAST(fj_arg2 AS BIGINT)}], "
    "kf_md -> CASE WHEN kf_md.y IS NULL OR kf_md.m IS NULL OR kf_md.d IS NULL THEN NULL "
    "WHEN kf_md.m NOT BETWEEN 1 AND 12 THEN ERROR(PRINTF('[DATETIME_FIELD_OUT_OF_BOUNDS] Invalid value for "
    "MonthOfYear (valid values 1 - 12): %d. " + _BYPASS + "', kf_md.m)) "
    "WHEN kf_md.d NOT BETWEEN 1 AND 31 THEN ERROR(PRINTF('[DATETIME_FIELD_OUT_OF_BOUNDS] Invalid value for "
    "DayOfMonth (valid values 1 - 28/31): %d. " + _BYPASS + "', kf_md.d)) "
    "WHEN kf_md.d > CASE WHEN kf_md.m IN (4, 6, 9, 11) THEN 30 WHEN kf_md.m <> 2 THEN 31 WHEN kf_md.y % 4 = 0 AND "
    "(kf_md.y % 100 <> 0 OR kf_md.y % 400 = 0) THEN 29 ELSE 28 END THEN CASE WHEN kf_md.m = 2 AND kf_md.d = 29 "
    "THEN ERROR(PRINTF('[DATETIME_FIELD_OUT_OF_BOUNDS] Invalid date ''February 29'' as ''%d'' is not a leap year. "
    + _BYPASS + "', kf_md.y)) ELSE ERROR(PRINTF('[DATETIME_FIELD_OUT_OF_BOUNDS] Invalid date ''%s %d''. " + _BYPASS
    + "', CASE kf_md.m " + " ".join(f"WHEN {i} THEN '{m}'" for i, m in enumerate(_MONTH_NAMES, 1)) + " END, kf_md.d)) "
    "END ELSE MAKE_DATE(kf_md.y, kf_md.m, kf_md.d) END), 1)")


# Databricks SQL's next_day of a day name Spark doesn't know (MO, MON or MONDAY, any case) stops with Spark's
# ILLEGAL_DAY_OF_WEEK; a NULL date is NULL first, as in Spark. Each argument is read once. No cast to INTEGER: in
# Databricks SQL it is written as an ANSI cast, whose ERROR() DuckDB's TRY refuses as volatile. Inside try() the
# date is read with TRY_CAST and an unknown name is NULL (_TRY_NEXT_DAY), as Databricks gives.
def _next_day_sql(read_date: str, unknown: str) -> str:
    return ("LIST_EXTRACT(LIST_TRANSFORM([{'d': " + read_date + "(fj_arg0 AS DATE), 'w': fj_arg1}], kf_nd -> CASE WHEN kf_nd.d IS "
            "NULL OR kf_nd.w IS NULL THEN NULL ELSE CAST(kf_nd.d + TO_DAYS((((CASE UPPER(kf_nd.w) "
            + " ".join(f"WHEN '{n[:2]}' THEN {i} WHEN '{n[:3]}' THEN {i} WHEN '{n}' THEN {i}" for i, n in enumerate(
                ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"), 1))
            + f" ELSE {unknown} END) - ISODOW(kf_nd.d) + 6) % 7) + 1) AS DATE) END), 1)")


_ANSI_NEXT_DAY = _next_day_sql("CAST", "ERROR(PRINTF('[ILLEGAL_DAY_OF_WEEK] Illegal input for day of week: %s.', kf_nd.w))")
_TRY_NEXT_DAY = _next_day_sql("TRY_CAST", "NULL")


def _inside_try(node: exp.Expression) -> bool:
    """``node`` sits inside a try() (exp.Try), whose DuckDB TRY refuses a volatile function such as ERROR()."""
    parent: exp.Expr | None = node.parent
    while parent is not None:
        if isinstance(parent, exp.Try):
            return True
        parent = parent.parent
    return False


def _dated(node: exp.Expression) -> None:
    """A rewrite that gives a DATE, typed so for spark_complex_types: sqlglot can't type its lambda, and a map of it
    cast to text was refused (map('k', make_date(1, 1, 1)), WR-399)."""
    node.type = exp.DataType.build("DATE")
    node.meta[spark_complex.TYPED] = True


def _unknown_trunc_unit(node: exp.Expression, statement: exp.Expression,
                        wrap: Callable[[exp.Expression, str, list[exp.Expression]], exp.Expression]) -> None:
    """trunc(date, unit) or date_trunc(unit, ts) as NULL where Spark doesn't take the unit, or the unit was written
    as a letter sqlglot spells out ('Q'): Spark gives NULL there with ANSI on or off."""
    unit = node.args.get("unit")
    trunc = isinstance(unit, exp.Literal)  # trunc(date, 'MM'); date_trunc('MM', ts) has a Var
    allowed = _TRUNC_UNITS if trunc else _DATE_TRUNC_UNITS
    if isinstance(unit, (exp.Literal, exp.Var)) and node is not statement and (
            unit.name.upper() not in allowed or _abbreviated_unit(node, 1 if trunc else 0)):
        wrap(node, "CAST(NULL AS DATE)" if trunc else "CAST(NULL AS TIMESTAMPTZ)", [])


def _spark_date_results(statement: exp.Expression, ansi: bool) -> exp.Expression:
    """Spark's result types and NULLs for its date and time functions (WR-106). year, month, day,
    dayofyear, weekofyear, dayofweek, quarter, hour, minute, second, datediff and unix_date are an
    int, as in Spark (Databricks SQL too). With ANSI off, the Spark SQL path only: text that isn't a
    date gives NULL in date_add, date_sub, datediff, last_day and the functions above; a day name
    next_day doesn't know gives NULL; make_date of a day that doesn't exist is NULL. With ANSI on or off, a
    unit trunc or date_trunc doesn't take gives NULL."""
    def wrap(node: exp.Expression, sql_text: str, args: list[exp.Expression]) -> exp.Expression:
        new = _with_args(sql_text, args)
        new.meta.update(spark_sql_names.kept(node))
        node.replace(new)
        return new
    if not ansi:
        # Deepest first: wrap() puts copies of a call's arguments in its new SQL, so a call inside another one
        # is rewritten before it is copied (next_day(make_date(1900, -1, -1), 'MON') stopped with "Date out of
        # range", since only the original, now unused, make_date was made NULL-safe).
        for found in reversed(list(statement.find_all(exp.TsOrDsToDate, exp.TsOrDsAdd, exp.LastDay, exp.UnixDate,
                                                      exp.NextDay, exp.DateTrunc, exp.TimestampTrunc,
                                                      exp.Anonymous))):
            node = cast(exp.Expression, found)  # sqlglot's Func isn't typed as an Expression
            if isinstance(node, exp.TsOrDsToDate):
                if node.args.get("format") is None:
                    node.set("safe", True)
            elif isinstance(node, (exp.TsOrDsAdd, exp.LastDay, exp.UnixDate)):
                if not isinstance(node.this, exp.Cast):
                    node.set("this", exp.TryCast(this=node.this.copy(), to=exp.DataType.build("DATE")))
            elif isinstance(node, exp.NextDay):
                if node is not statement:
                    _dated(wrap(node, _NEXT_DAY, [node.this, node.expression]))
            elif isinstance(node, (exp.DateTrunc, exp.TimestampTrunc)):
                _unknown_trunc_unit(node, statement, wrap)
            elif node.name.upper() == "MAKE_DATE" and len(node.expressions) == 3 and node is not statement:
                _dated(wrap(node, _MAKE_DATE, list(node.expressions)))
    else:  # Databricks SQL stops on a day that doesn't exist, or a day name it doesn't know, with Spark's message
        for call in reversed(list(statement.find_all(exp.Anonymous, exp.NextDay, exp.DateTrunc, exp.TimestampTrunc))):
            held = cast(exp.Expression, call)
            if isinstance(held, (exp.DateTrunc, exp.TimestampTrunc)):
                # a unit trunc or date_trunc doesn't take is NULL with ANSI on too (WR-1211): DuckDB stopped with
                # 'extract specifier "BOGUS" not recognized', and read trunc(d, 'Q') as QUARTER
                _unknown_trunc_unit(held, statement, wrap)
            elif isinstance(held, exp.NextDay):  # WR-972
                # inside try() a day name it doesn't know is NULL, as Spark SQL's (TRY refuses an ERROR())
                _dated(held if held is statement else wrap(held, _TRY_NEXT_DAY if _inside_try(held) else _ANSI_NEXT_DAY,
                                                           [held.this, held.expression]))
            elif held.name.upper() == "MAKE_DATE" and len(held.expressions) == 3:
                # inside try() DuckDB's own MAKE_DATE stays: TRY refuses the template's ERROR() as volatile, and a
                # date that doesn't exist is NULL there anyway, as in Databricks
                _dated(held if held is statement or _inside_try(held) else wrap(held, _ANSI_MAKE_DATE,
                                                                                   list(held.expressions)))
    ints = [cast(exp.Expression, n) for n in statement.find_all(*_SPARK_INTS, exp.Anonymous)
            if not isinstance(n, exp.Anonymous) or n.name.upper() == "WEEKDAY"]
    for node in ints:
        # Databricks' dialect reads the two-argument datediff(end, start) with a DAY unit (WR-1210: it stayed a
        # BIGINT there); timestampdiff and the three-argument spellings are a TimestampDiff, not a DateDiff
        unit = node.args.get("unit") if isinstance(node, exp.DateDiff) else None
        if node is statement or (unit is not None and unit.name.upper() != "DAY"):
            continue
        if isinstance(node.parent, exp.Cast) and node.parent.to.is_type(exp.DataType.Type.INT):
            continue
        new = exp.Cast(to=exp.DataType.build("INT"))
        new.meta.update(spark_sql_names.kept(node))
        node.replace(new)
        new.set("this", node)
    return statement


_USER_REFUSED = "in Fabric it names the identity running the notebook and here it would name DuckDB"
# Spark's session functions this PC refuses by name in a Spark SQL cell: the reason, after "because "
_SESSION_REFUSED = {
    "current_user": _USER_REFUSED, "user": _USER_REFUSED, "session_user": _USER_REFUSED,
    "version": "in Fabric it gives the Spark build and git revision and here it would give DuckDB's version",
}


def _spark_session_functions(statement: exp.Expression) -> exp.Expression:
    """Spark's session functions in a Fabric notebook, where DuckDB would describe its own session
    ('memory' for its catalog). current_catalog() is spark_catalog, as in Fabric; current_timezone()
    is the session's spark.sql.session.timeZone (DuckDB's TimeZone, which spark.conf.set changes).
    current_database() and current_schema() are refused: in Fabric they name the default lakehouse,
    which a SQL cell here can't read; spark.catalog.currentDatabase() can. current_user(), user(),
    session_user() and version() are refused too: Fabric names the identity running the notebook and its
    own Spark build, where DuckDB would give 'duckdb' and its own version. Databricks SQL refuses the
    same four (databricks_builtins_sql._SESSION_REFUSED)."""
    for user in list(statement.find_all(exp.CurrentUser, exp.SessionUser, exp.Anonymous)):
        name = ("current_user" if isinstance(user, exp.CurrentUser) else "session_user"
                if isinstance(user, exp.SessionUser) else user.name.lower())
        if name in _SESSION_REFUSED:
            raise ValueError(f"{name}() can't run on this PC the way it runs in Fabric, because "
                             f"{_SESSION_REFUSED[name]}, so nothing ran. Run the cell in Fabric.")
    for node in list(statement.find_all(exp.CurrentCatalog, exp.CurrentTimezone, exp.CurrentDatabase,
                                        exp.CurrentSchema)):
        if isinstance(node, exp.CurrentCatalog):
            new: exp.Expression = exp.Literal.string("spark_catalog")
        elif isinstance(node, exp.CurrentTimezone):  # the id spark.conf set (spark_api), else DuckDB's zone
            new = cast(exp.Expression, sqlglot.parse_one(
                "COALESCE(GETVARIABLE('kf_spark_time_zone'), CURRENT_SETTING('TimeZone'))", read="duckdb"))
        else:
            name = "current_database" if isinstance(node, exp.CurrentDatabase) else "current_schema"
            raise ValueError(f"{name}() can't run on this PC the way it runs in Fabric, so nothing ran: in Fabric "
                             "it names the notebook's default lakehouse, and a SQL cell here would name DuckDB's "
                             "own database instead. Use spark.catalog.currentDatabase() in a Python cell, or run "
                             "the cell in Fabric.")
        if node is statement:
            return new
        node.replace(new)
    return statement


# The meta key naming the Spark function a template was written out from.
SPARK_FUNCTION = "kf_spark_function"
# Spark functions whose sqlglot DuckDB SQL answers differently or doesn't run, as DuckDB SQL that
# answers as Spark does ({0}, {1} are the arguments). Lambda names can't clash with a column.
_ANON_TEMPLATES = {
    "ARRAYS_OVERLAP": "CASE WHEN ({0}) IS NULL OR ({1}) IS NULL THEN NULL WHEN LIST_HAS_ANY({0}, {1}) THEN TRUE "
                      "WHEN LEN({0}) > 0 AND LEN({1}) > 0 AND (LIST_POSITION({0}, NULL) IS NOT NULL "
                      "OR LIST_POSITION({1}, NULL) IS NOT NULL) THEN NULL ELSE FALSE END",
    "ARRAY_UNION": "CASE WHEN ({0}) IS NULL OR ({1}) IS NULL THEN NULL ELSE LIST_FILTER(LIST_CONCAT({0}, {1}), "
                   "(kf_v, kf_i) -> LIST_POSITION(LIST_CONCAT({0}, {1}), kf_v) = kf_i) END",
    # Half-even rounding (bround with one argument rounds to 0 places; see _spark_functions). DuckDB
    # returns a DOUBLE where Databricks keeps a decimal input decimal; the value is the same.
    "BROUND": "ROUND_EVEN({0}, {1})",
    # conv(num, from, to), as Spark's NumberConverter: spaces trimmed, the digits up to the first invalid one, read
    # as an unsigned 64-bit number (more saturates to all ones); a negative number with a positive
    # target base is its two's complement, and a negative target base prints a signed number. The digits are
    # summed with a LIST_REDUCE that has no start value, a 0 put in front instead: on DuckDB 1.5, a LIST_REDUCE
    # with a start value reads a captured value (the base) from the wrong row once an earlier row's list was
    # empty, so a base that changed from row to row gave wrong numbers (WR-1223).
    "CONV": "(LIST_TRANSFORM([{{'s': TRIM(CAST({0} AS VARCHAR), ' '), 'f': CAST({1} AS INTEGER), 't': CAST({2} AS INTEGER)}}], "
            "kf_a -> CASE WHEN kf_a.s IS NULL OR kf_a.f IS NULL OR kf_a.t IS NULL OR kf_a.s = '' "
            "OR kf_a.f NOT BETWEEN 2 AND 36 OR ABS(kf_a.t) NOT BETWEEN 2 AND 36 THEN NULL ELSE "
            "(LIST_TRANSFORM([{{'neg': LEFT(kf_a.s, 1) = '-', 't': kf_a.t, 'u': LEAST(LIST_REDUCE(LIST_CONCAT([0::HUGEINT], "
            "CAST((LIST_TRANSFORM([LIST_TRANSFORM(STRING_SPLIT(UPPER(CASE WHEN LEFT(kf_a.s, 1) = '-' THEN SUBSTR(kf_a.s, 2) "
            "ELSE kf_a.s END), ''), kf_c -> INSTR('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ', kf_c) - 1)], "
            "kf_d -> kf_d[1:COALESCE(LIST_POSITION(LIST_TRANSFORM(kf_d, kf_x -> kf_x < 0 OR kf_x >= kf_a.f), TRUE), "
            "LEN(kf_d) + 1) - 1]))[1] AS HUGEINT[])), (kf_n, kf_x) -> LEAST(kf_n * kf_a.f + kf_x, 18446744073709551616)), "
            "18446744073709551615)}}], "
            "kf_b -> (LIST_TRANSFORM([CASE WHEN kf_b.t > 0 THEN {{'minus': FALSE, 'v': CASE WHEN NOT kf_b.neg THEN kf_b.u "
            "WHEN kf_b.u >= 9223372036854775808 THEN 18446744073709551615 "
            "ELSE (18446744073709551616 - kf_b.u) % 18446744073709551616 END}} "
            "ELSE {{'minus': kf_b.neg OR kf_b.u >= 9223372036854775808, 'v': CASE WHEN kf_b.u >= 9223372036854775808 "
            "THEN 18446744073709551616 - kf_b.u ELSE kf_b.u END}} END], "
            "kf_r -> CASE WHEN kf_r.minus THEN '-' ELSE '' END || CASE WHEN kf_r.v < 9223372036854775808 "
            "THEN TO_BASE(kf_r.v::BIGINT, ABS(kf_b.t)) ELSE TO_BASE((kf_r.v // ABS(kf_b.t))::BIGINT, ABS(kf_b.t)) || "
            "SUBSTR('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ', (kf_r.v % ABS(kf_b.t))::INTEGER + 1, 1) END))[1]))[1] END))[1]",
    # Spark's American Soundex: the first letter, then up to three codes, skipping vowels, H and W
    # (which don't break a run), and repeats; a non-letter breaks a run. Text that doesn't start
    # with a letter comes back as it is.
    "SOUNDEX": "(LIST_TRANSFORM([CAST({0} AS VARCHAR)], kf_s -> CASE WHEN kf_s IS NULL THEN NULL WHEN kf_s = '' THEN '' "
               "WHEN NOT REGEXP_MATCHES(LEFT(kf_s, 1), '^[A-Za-z]$') THEN kf_s ELSE UPPER(LEFT(kf_s, 1)) || "
               "(LIST_TRANSFORM([STRING_SPLIT(TRANSLATE(UPPER(LEFT(kf_s, 1)), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
               "'01230127022455012623017202') || REGEXP_REPLACE(REPLACE(TRANSLATE(UPPER(SUBSTR(kf_s, 2)), "
               "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', '01230127022455012623017202'), '7', ''), '[^0-9]', '0', 'g'), '')], "
               "kf_c -> RPAD(LEFT(ARRAY_TO_STRING(LIST_FILTER(kf_c[2:], (kf_v, kf_i) -> kf_v <> '0' AND kf_v <> kf_c[kf_i]), "
               "''), 3), 3, '0')))[1] END))[1]",
}
# Spark's soundex reads a character after the first that isn't a letter A to Z (a digit too) as a separator, as a
# vowel is: 'a1' is A000 (WR-1312); the template kept a digit as its own code (A100). Snowflake keeps SOUNDEX.
_SOUNDEX_REST = "TRANSLATE(UPPER(SUBSTR(kf_s, 2)),"
_SPARK_SOUNDEX = _ANON_TEMPLATES["SOUNDEX"].replace(
    _SOUNDEX_REST, "TRANSLATE(REGEXP_REPLACE(UPPER(SUBSTR(kf_s, 2)), '[^A-Z]', 'A', 'g'),")
if _SPARK_SOUNDEX == _ANON_TEMPLATES["SOUNDEX"]:  # the template changed: fail loudly rather than keep digits
    raise RuntimeError("Spark's soundex can't be built from the SOUNDEX template")
# Databricks SQL (ANSI on): a number past an unsigned 64-bit long stops, as Spark's NumberConverter does with ANSI
# on, where ANSI off saturates to all ones (WR-1217)
_CONV_OVERFLOW = ("'[ARITHMETIC_OVERFLOW] Overflow in function conv(). If necessary set ansi_mode to false to bypass "
                  "this error.'")
_ANSI_CONV = _ANON_TEMPLATES["CONV"].replace("'u': LEAST(LIST_REDUCE(", "'u': (LIST_TRANSFORM([LIST_REDUCE(").replace(
    "18446744073709551616)), 18446744073709551615)", "18446744073709551616))], kf_o -> CASE WHEN kf_o > 18446744073709551615 "
    f"THEN CAST(ERROR({_CONV_OVERFLOW.replace('{', '{{').replace('}', '}}')}) AS HUGEINT) ELSE kf_o END))[1]")
assert _ANSI_CONV.count("kf_o") == 3
_BROUND_PLACES = 400  # past this many places either way, a DOUBLE or DECIMAL rounds to itself or to 0


# What Spark doesn't fold to a constant: a column (or lambda argument), a subquery, an aggregate or window, a random value
_NOT_FOLDABLE = (exp.Column, exp.Subquery, exp.Select, exp.Rand, exp.Randn, exp.Uuid, exp.AggFunc, exp.Window)
_RANDOM_CALLS = {"RAND", "RANDN", "RANDOM", "UUID", "SHUFFLE", "MONOTONICALLY_INCREASING_ID", "SPARK_PARTITION_ID",
                 "INPUT_FILE_NAME", "RANDSTR", "UNIFORM"}


def _round_places(statement: exp.Expression) -> exp.Expression:
    """round, bround, ceil and floor with a number of places written as an expression (round(x, 1 + 1),
    round(x, CAST('2' AS INT))): Spark folds it to a constant int first, so it rounds a double's decimal text
    there as it does for round(x, 2) (spark_decimals._double_round); here the binary value was rounded, so
    round(0.285D, 1 + 1) was 0.28 where Spark gives 0.29. The expression is worked out once, as Spark's cast to
    INT reads it, and written as a literal. Spark stops on places that aren't a constant (a column, a random
    value: DATATYPE_MISMATCH.NON_FOLDABLE_INPUT), so those are refused by name."""
    for node in list(statement.find_all(exp.Round, exp.Ceil, exp.Floor, exp.Anonymous)):
        if isinstance(node, exp.Anonymous):
            if node.name.upper() != "BROUND" or len(node.expressions) != 2:
                continue
            places, name = node.expressions[1], "bround"
        else:
            places, name = node.args.get("decimals"), type(node).__name__.lower()
        if places is None:
            continue
        literal = places.this if isinstance(places, exp.Neg) else places
        if isinstance(literal, exp.Literal) and not literal.is_string and literal.this.isdigit():
            continue
        whole_only = name in ("ceil", "floor")  # Spark's ceil and floor take only a constant int
        if any(isinstance(n, _NOT_FOLDABLE) or (isinstance(n, exp.Anonymous) and n.name.upper() in _RANDOM_CALLS)
               for n in places.walk()):
            why = ("its scale must be an int literal" if whole_only else "DATATYPE_MISMATCH.NON_FOLDABLE_INPUT")
            raise ValueError(f"{name}() with a number of places read from a column, a subquery or a random value "
                             f"can't run, in Spark too ({why}), so nothing ran. Write "
                             f"the number of places in the query, for example {name}(x, 2).")
        if places.find(exp.Placeholder, exp.Parameter) is not None:
            continue
        value = _constant_int(places, name, whole_only)
        if value is None:
            folded: exp.Expression = exp.cast(exp.Null(), exp.DataType.build("INT"))
        else:
            folded = exp.Literal.number(abs(value))
            if value < 0:
                folded = exp.Neg(this=folded)
        places.replace(folded)
    return statement


def _constant_int(places: exp.Expression, name: str, whole_only: bool = False) -> int | None:
    """The constant ``places``, cast to INT as Spark's CAST reads it ('2.7' is 2), worked out in Python from the
    query's own text: nothing is run to fold it. Only numbers and number text written in the query, unary minus,
    + - * / % and div, abs, length of text, and CAST to a whole number, decimal or string type are read
    (_PlacesFold); anything else is refused by name, as Spark too folds only constants. With ``whole_only`` (ceil
    and floor) places that aren't an int, or are NULL, are refused, as Spark stops on them: ceil(x, '2') and
    ceil(x, 2L) don't run there."""
    try:
        with decimal.localcontext(prec=200):  # past the default 28 digits; _MOST_DIGITS keeps numbers far smaller
            value, kind = _PlacesFold().fold(places)
            whole = _PlacesFold.to_int(value, kind)
    except (_NotFolded, ArithmeticError, ValueError):
        raise ValueError(f"{name}()'s number of places can be worked out on this PC only from numbers written in the "
                         "query (with + - * / %, div, abs, length of text and CAST to a number or string type), so nothing "
                         f"ran. Write the number of places in the query, for example {name}(x, 2).") from None
    if whole_only and (kind != "int" or whole is None):
        raise ValueError(f"{name}() takes its number of places only as a whole number of type int, and Spark stops on "
                         f"this one too (the scale must be an int literal), so nothing ran. Write the number of places "
                         f"in the query, for example {name}(x, 2).")
    return whole


class _NotFolded(Exception):
    """Places this module doesn't fold in Python: a call, a column, a type or a size it doesn't read."""


_WHOLE_BITS = {exp.DataType.Type.TINYINT: 8, exp.DataType.Type.SMALLINT: 16, exp.DataType.Type.INT: 32,
               exp.DataType.Type.BIGINT: 64}
_WHOLE_NAMES = {8: "tinyint", 16: "smallint", 32: "int", 64: "bigint"}
_TEXT_TYPES = (exp.DataType.Type.TEXT, exp.DataType.Type.VARCHAR, exp.DataType.Type.CHAR)
_NUMBER_TEXT = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")


def _text_number(text: str) -> decimal.Decimal | None:
    """Number text as Spark reads it for a cast, or None when it isn't one. Its exponent is checked before the
    number is ever written out in full: text such as '1e999999999' would take minutes and gigabytes as an int,
    so a number past 10^60 is refused (_NotFolded), as places that big round nothing anyway."""
    text = text.strip()
    if len(text) > 60 or not _NUMBER_TEXT.fullmatch(text):
        return None
    number = decimal.Decimal(text)
    if number and abs(number.adjusted()) > 60:
        raise _NotFolded
    return number


class _PlacesFold:
    """Spark's (ANSI off) value and type of a constant number of places, worked out in Python. Values are
    int (tinyint..bigint), decimal.Decimal (decimal), float (double), str (string) or None (NULL)."""

    _MOST_DEPTH = 50  # nesting read; deeper places are refused by name
    _MOST_DIGITS = 60  # a decimal or whole number this long is refused rather than worked out

    def fold(self, node: exp.Expression, depth: int = 0) -> tuple[Any, str]:
        if depth > self._MOST_DEPTH:
            raise _NotFolded
        if isinstance(node, exp.Paren):
            return self.fold(node.this, depth + 1)
        if isinstance(node, exp.Null):
            return None, "null"
        if isinstance(node, exp.Literal):
            return self._literal(node)
        if isinstance(node, exp.Neg):
            value, kind = self._number(*self.fold(node.this, depth + 1))
            return (None if value is None else self._fits(-value, kind)), kind
        if isinstance(node, (exp.Cast, exp.TryCast)):
            return self._cast(*self.fold(node.this, depth + 1), node.to)
        if isinstance(node, exp.Abs):
            value, kind = self._number(*self.fold(node.this, depth + 1))
            return (None if value is None else self._fits(abs(value), kind)), kind
        if isinstance(node, exp.Length):
            value, kind = self.fold(node.this, depth + 1)
            if kind not in ("string", "null"):
                raise _NotFolded  # Spark's length of a number reads its text: not folded here
            return (None if value is None else len(value)), "int"
        if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod, exp.IntDiv)):
            return self._arithmetic(node, self.fold(node.this, depth + 1), self.fold(node.expression, depth + 1))
        raise _NotFolded

    def _literal(self, node: exp.Literal) -> tuple[Any, str]:
        text = node.this
        if node.is_string:
            return text, "string"
        if len(text) > self._MOST_DIGITS:
            raise _NotFolded
        if text.isdigit():
            whole = int(text)
            return (whole, "int") if whole < 2**31 else (whole, "bigint") if whole < 2**63 else (
                decimal.Decimal(whole), "decimal")
        if re.fullmatch(r"\d*\.\d*", text) and text != ".":
            return decimal.Decimal(text), "decimal"
        if _NUMBER_TEXT.fullmatch(text):
            return self._fits(float(text), "double"), "double"  # 1e999 is Infinity: refused
        raise _NotFolded

    @staticmethod
    def _number(value: Any, kind: str) -> tuple[Any, str]:
        """Text in arithmetic is read as a double, as Spark's (ANSI off) implicit cast does."""
        if kind == "string":
            number = _text_number(value) if isinstance(value, str) else None
            return (None if number is None else float(number)), "double"
        return value, kind

    @staticmethod
    def _fits(value: Any, kind: str) -> Any:
        """An int-typed result past its type's range wraps in Spark: refused here instead."""
        bits = {v: k for k, v in _WHOLE_NAMES.items()}.get(kind)
        if bits is not None and not -2**(bits - 1) <= value < 2**(bits - 1):
            raise _NotFolded
        if isinstance(value, float) and value != value or value in (float("inf"), float("-inf")):
            raise _NotFolded
        return value

    def _arithmetic(self, node: exp.Expression, left: tuple[Any, str], right: tuple[Any, str]) -> tuple[Any, str]:
        (a, ka), (b, kb) = self._number(*left), self._number(*right)
        kinds = {ka, kb} - {"null"}
        if isinstance(node, exp.IntDiv):
            kind = "bigint"
        elif "double" in kinds:
            kind = "double"
        elif isinstance(node, exp.Div):
            kind = "decimal" if "decimal" in kinds else "double"
        elif "decimal" in kinds:
            kind = "decimal"
        else:
            bits = max((b_ for b_, n in _WHOLE_NAMES.items() if n in kinds), default=32)
            kind = _WHOLE_NAMES[bits]
        if a is None or b is None:
            return None, kind
        if kind == "double":
            a, b = float(a), float(b)
        elif kind == "decimal" or isinstance(node, (exp.Div, exp.IntDiv)):
            a, b = decimal.Decimal(a), decimal.Decimal(b)
        if isinstance(node, (exp.Div, exp.Mod, exp.IntDiv)) and b == 0:
            return None, kind  # Spark (ANSI off) gives NULL
        if isinstance(node, exp.Add):
            out = a + b
        elif isinstance(node, exp.Sub):
            out = a - b
        elif isinstance(node, exp.Mul):
            out = a * b
        elif isinstance(node, exp.Div):
            out = a / b
        elif isinstance(node, exp.IntDiv):
            out = int(a / b)  # truncated toward zero, as Java's
        elif isinstance(a, float):
            out = math.fmod(a, b)  # the dividend's sign, as Java's %
        else:
            out = decimal.Decimal(a) % decimal.Decimal(b)  # Decimal's % keeps the dividend's sign too
            out = int(out) if kind not in ("decimal",) else out
        if isinstance(out, decimal.Decimal) and len(out.as_tuple().digits) > self._MOST_DIGITS:
            raise _NotFolded
        if kind == "double" and not isinstance(out, float):
            out = float(out)
        return self._fits(out, kind), kind

    def _cast(self, value: Any, kind: str, to: exp.DataType) -> tuple[Any, str]:
        bits = _WHOLE_BITS.get(to.this)
        if bits is not None:
            name = _WHOLE_NAMES[bits]
            whole = self.to_int(value, kind, bits)
            return whole, name
        if to.this == exp.DataType.Type.DECIMAL:
            sizes = [int(p.this.name) for p in to.expressions if isinstance(p.this, exp.Literal)]
            precision, scale = (sizes + [10, 0][len(sizes):])[:2]
            number = self._decimal(value, kind)
            if number is None:
                return None, "decimal"
            number = number.quantize(decimal.Decimal(1).scaleb(-scale), rounding=decimal.ROUND_HALF_UP)
            exponent = number.as_tuple().exponent
            places = -exponent if isinstance(exponent, int) and exponent < 0 else 0
            return (None if len(number.as_tuple().digits) - places > precision - scale else number), "decimal"
        if to.this in _TEXT_TYPES:
            if value is None or kind == "string":
                return value, "string"
            if kind == "double":
                raise _NotFolded  # Java's double text isn't written here
            return str(value), "string"
        raise _NotFolded

    @staticmethod
    def _decimal(value: Any, kind: str) -> decimal.Decimal | None:
        if value is None:
            return None
        if kind == "string":
            return _text_number(value)
        if isinstance(value, float):
            raise _NotFolded
        return decimal.Decimal(value)

    @staticmethod
    def to_int(value: Any, kind: str, bits: int = 32) -> int | None:
        """``value`` cast to a whole number of ``bits`` as Spark's CAST (ANSI off) reads it: truncated toward zero;
        text that isn't a number, or a number past the type's range read from text, is NULL; any other number past
        the range wraps in Spark and is refused here."""
        if value is None:
            return None
        if kind == "string":
            number = _text_number(value)
            if number is None:
                return None
            whole = int(number)
            return whole if -2**(bits - 1) <= whole < 2**(bits - 1) else None
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            raise _NotFolded
        whole = int(value)  # int() of a float or Decimal truncates toward zero
        if not -2**(bits - 1) <= whole < 2**(bits - 1):
            raise _NotFolded
        return whole


def _bround(places: int) -> str:
    """bround(x, places) with places written out: half-even, as Spark's, keeping a decimal a decimal
    (DuckDB's ROUND and TRUNC do; ROUND_EVEN returns a DOUBLE). A value exactly half way whose lower
    neighbour is even is truncated; everything else rounds half away from zero."""
    if not -2**31 <= places < 2**31:
        raise ValueError(f"bround() can't round to {places} places, because Spark takes the places as an INT and "
                         "stops on this number too. Use a number from -2147483648 to 2147483647.")
    if abs(places) > _BROUND_PLACES:  # 10 ** places took minutes to write out; no value is half way there
        return f"ROUND({{0}}, {places})"
    scaled = f"({{0}}) * {10 ** places}" if places >= 0 else f"({{0}}) / {10 ** -places}"
    return (f"CASE WHEN ABS({scaled} - TRUNC({scaled})) = 0.5 AND TRUNC({scaled}) % 2 = 0 "
            f"THEN TRUNC({{0}}, {places}) ELSE ROUND({{0}}, {places}) END")


_FORMAT_NUMBER_MOST = 18  # places: DECIMAL(38, 18) still keeps 20 whole digits


def _format_number(places: int) -> str:
    """format_number(x, d) with a whole number of places, as Java's DecimalFormat writes it for Spark. A whole
    number or a decimal keeps every digit (a BIGINT or DECIMAL(38) went through DOUBLE, so
    123456789012345678 was written 123,456,789,012,345,680); a decimal rounds half-even, as Spark's BigDecimal
    does, and keeps a - when it rounds to 0 (-0.4 is -0). Doubles are formatted as they are."""
    zeros = f" || '.{'0' * places}'" if places else ""
    # + 0.0 makes a whole number a decimal before it is scaled: DuckDB 2 works out this branch for an integer
    # constant too, and an INT64 times 10^d could overflow there.
    rounded = f"CAST(({_bround(places)}) AS DECIMAL(38, {places}))".replace("{0}", "({0} + 0.0)")
    whole = f"SPLIT_PART(CAST({rounded} AS VARCHAR), '.', 1)"
    fraction = f" || '.' || SPLIT_PART(CAST({rounded} AS VARCHAR), '.', 2)" if places else ""
    exact = (f"(CASE WHEN {{0}} < 0 AND CAST({whole} AS HUGEINT) = 0 THEN '-' ELSE '' END) || "
             f"FORMAT('{{{{:,}}}}', CAST({whole} AS HUGEINT)){fraction}")
    return (f"CASE WHEN TYPEOF({{0}}) IN ('TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'HUGEINT') "
            f"THEN FORMAT('{{{{:,}}}}', CAST({{0}} AS HUGEINT)){zeros} "
            f"WHEN TYPEOF({{0}}) LIKE 'DECIMAL%' THEN {exact} "
            f"ELSE FORMAT('{{{{:,.{places}f}}}}', CAST({{0}} AS DOUBLE)) END")
# exists(array, x -> ...): true if any is true, else NULL if any is NULL, else false (Spark's
# three-valued exists).
_EXISTS = ("(LIST_TRANSFORM([LIST_TRANSFORM({0}, {1})], kf_t -> CASE WHEN kf_t IS NULL THEN NULL "
           "WHEN LIST_BOOL_OR(kf_t) THEN TRUE WHEN LIST_POSITION(kf_t, NULL) IS NOT NULL THEN NULL ELSE FALSE END))[1]")
# A DOUBLE or FLOAT array is kept apart by each value's text, since Spark keeps 0.0 and -0.0 apart (DuckDB's
# = takes them as one); NaN is one value either way. TYPEOF folds when the query is planned.
_DISTINCT = ("CASE WHEN TYPEOF({0}) IN ('DOUBLE[]', 'FLOAT[]') THEN LIST_FILTER({0}, (kf_v, kf_i) -> "
             "LIST_POSITION(LIST_TRANSFORM({0}, kf_w -> CAST(kf_w AS VARCHAR)), CAST(kf_v AS VARCHAR)) = kf_i) "
             "ELSE LIST_FILTER({0}, (kf_v, kf_i) -> LIST_POSITION({0}, kf_v) = kf_i) END")
_ARRAY_SETS = ("ARRAY_UNION",)  # anonymous templates that name an array argument more than once
# array_intersect and array_except: first-seen order of the first array, each value once, NULL included.
_INTERSECT = ("CASE WHEN ({0}) IS NULL OR ({1}) IS NULL THEN NULL ELSE LIST_FILTER({0}, (kf_v, kf_i) -> "
              "LIST_POSITION({0}, kf_v) = kf_i AND LIST_POSITION({1}, kf_v) IS NOT NULL) END")
_EXCEPT = ("CASE WHEN ({0}) IS NULL OR ({1}) IS NULL THEN NULL ELSE LIST_FILTER({0}, (kf_v, kf_i) -> "
           "LIST_POSITION({0}, kf_v) = kf_i AND LIST_POSITION({1}, kf_v) IS NULL) END")


# zip_with, map_filter, transform_values and transform_keys (#1371). Each user lambda argument is bound
# to its value by a one-item LIST_TRANSFORM ({1} is the bound body), so the body keeps its own names.
# zip_with reads each array once, through kf_z (WR-363, Security review), pads the shorter array with NULL and is
# NULL when either array is; transform_keys refuses a
# NULL or repeated key, as Databricks does (NULL_MAP_KEY, DUPLICATED_MAP_KEY).
_ZIP_WITH = ("(LIST_TRANSFORM([{{'a': {0}, 'b': {1}}}], kf_z -> CASE WHEN kf_z.a IS NULL OR kf_z.b IS NULL THEN NULL "
             "ELSE LIST_TRANSFORM(RANGE(1, GREATEST(LEN(kf_z.a), LEN(kf_z.b)) + 1), kf_i -> "
             "(LIST_TRANSFORM([{{'a': kf_z.a[kf_i], 'b': kf_z.b[kf_i]}}], kf_p -> {2}))[1]) END))[1]")
_MAP_FILTER = "MAP_FROM_ENTRIES(LIST_FILTER(MAP_ENTRIES({0}), kf_p -> {1}))"
_TRANSFORM_VALUES = "MAP_FROM_ENTRIES(LIST_TRANSFORM(MAP_ENTRIES({0}), kf_p -> {{'key': kf_p.key, 'value': {1}}}))"
_TRANSFORM_KEYS = ("(LIST_TRANSFORM([LIST_TRANSFORM(MAP_ENTRIES({0}), kf_p -> {{'key': {1}, 'value': kf_p.value}})], "
                   "kf_l -> CASE WHEN kf_l IS NULL THEN NULL "
                   "WHEN LIST_POSITION(LIST_TRANSFORM(kf_l, kf_n -> kf_n.key), NULL) IS NOT NULL THEN "
                   "ERROR('[NULL_MAP_KEY] transform_keys made a NULL key. Databricks refuses a NULL map key.') "
                   "WHEN LIST_UNIQUE(LIST_TRANSFORM(kf_l, kf_n -> kf_n.key)) <> LEN(kf_l) THEN "
                   "ERROR('[DUPLICATED_MAP_KEY] transform_keys made the same key twice. Databricks refuses a "
                   "duplicate map key.') ELSE MAP_FROM_ENTRIES(kf_l) END))[1]")
_MAP_LAMBDAS = {"ZIP_WITH": (3, ("kf_p.a", "kf_p.b"), _ZIP_WITH),
                "MAP_FILTER": (2, ("kf_p.key", "kf_p.value"), _MAP_FILTER),
                "TRANSFORM_VALUES": (2, ("kf_p.key", "kf_p.value"), _TRANSFORM_VALUES),
                "TRANSFORM_KEYS": (2, ("kf_p.key", "kf_p.value"), _TRANSFORM_KEYS)}
# Calls whose rewrite wraps their arguments in kf_ lambdas (see _no_reserved_names).
_KF_TEMPLATED = ({name for name, template in _ANON_TEMPLATES.items() if "kf_" in template} | set(_MAP_LAMBDAS)
                 | {"FORALL"})


# Spark's limits for a double literal (BigDecimal(Double.MinValue) and MaxValue, as its parser writes them)
_DOUBLE_MAX = decimal.Decimal("1.7976931348623157E+308")


_MANTISSA = re.compile(r"\d++(?:\.\d*+)?|\.\d++")
_EXPONENT = re.compile(r"[+-]?+\d++")
_EXPONENT_DIGITS = 15  # well inside what a Decimal takes as an exponent; any longer one is past either end


def _no_out_of_range_doubles(statement: exp.Expression) -> None:
    """A number written with an exponent (1e309) is a double in Spark 3.5, and its parser refuses one past a
    double's range with [INVALID_NUMERIC_LITERAL_RANGE], where DuckDB reads it as infinity. Its digits are
    compared as a Decimal, which never expands 1e30000000 into that many digits; a longer exponent than a
    Decimal takes is past the range when positive and 0.0, inside it, when negative."""
    for literal in statement.find_all(exp.Literal):
        text = str(literal.this)
        if literal.is_string or ("e" not in text and "E" not in text):
            continue
        mantissa, _, exponent = text.lower().partition("e")
        if not (_MANTISSA.fullmatch(mantissa) and _EXPONENT.fullmatch(exponent)):
            continue
        if len(exponent.lstrip("+-").lstrip("0")) > _EXPONENT_DIGITS:
            if exponent.startswith("-"):
                continue
        elif decimal.Decimal(text) <= _DOUBLE_MAX:
            continue
        shown = text if len(text) <= 40 else f"{text[:40]}…"
        shown = f"-{shown}" if isinstance(literal.parent, exp.Neg) else shown
        raise ValueError(f"[INVALID_NUMERIC_LITERAL_RANGE] Numeric literal {shown} is outside the valid range "
                         "for double with minimum value of -1.7976931348623157E+308 and maximum value of "
                         "1.7976931348623157E+308. Please adjust the value accordingly.")


def _no_reserved_names(statement: exp.Expression) -> None:
    """The rewrites below wrap a person's SQL in lambdas whose arguments start with kf_. A name of
    theirs that starts with kf_ (a lambda argument or a column) inside a call that is rewritten that
    way would hide one of those, or be hidden by one, and fail or answer wrongly, so it is refused with
    a plain message instead (#1371). Checked once, on the statement as written, before any rewrite, so
    a rewrite's own kf_ names inside another rewritten call are never mistaken for the person's."""
    for call in statement.find_all(exp.ArrayDistinct, exp.ArrayIntersect, exp.ArrayExcept, exp.Soundex, exp.Exists,
                                   exp.Reduce, exp.ArraySort, exp.Anonymous):
        if isinstance(call, exp.Anonymous) and str(call.this).upper() not in _KF_TEMPLATED:
            continue
        if isinstance(call, exp.Exists) and not isinstance(call.expression, exp.Lambda):
            continue   # EXISTS (SELECT ...) is a subquery, not the rewritten exists(array, x -> ...)
        if isinstance(call, exp.ArraySort) and not isinstance(call.args.get("expression"), exp.Lambda):
            continue   # array_sort without a comparator isn't wrapped in lambdas
        for ident in call.find_all(exp.Identifier):
            if ident.name.lower().startswith("kf_"):
                raise ValueError(f"The name {ident.name} can't be used inside this function on this PC: names "
                                 "that start with kf_ are reserved here. Rename it (AS ... or another lambda "
                                 "argument name) and run it again.")


def _bind(func: exp.Lambda, values: tuple[str, ...]) -> str:
    """DuckDB SQL for ``func``'s body with each of its arguments bound to the DuckDB SQL in ``values``.
    The values name only the rewrite's own kf_ arguments, and a person's kf_ names were refused first
    (_no_reserved_names), so neither can hide the other."""
    func = func.copy()
    names = {param.name.lower() for param in func.expressions}
    # Quoted, so an argument named like a DuckDB keyword (left, right) still reads as a name.
    for ident in [*func.expressions, *func.this.find_all(exp.Identifier)]:
        if isinstance(ident, exp.Identifier) and ident.name.lower() in names:
            ident.set("quoted", True)
    text = duckdb_sql(func.this)
    for param, value in reversed(list(zip(func.expressions, values, strict=True))):
        text = f"(LIST_TRANSFORM([{value}], {duckdb_sql(param)} -> {text}))[1]"
    return text


def _higher_order(node: exp.Anonymous) -> exp.Expression | None:
    """zip_with, map_filter, transform_values or transform_keys as DuckDB SQL; None when the call isn't
    one of them with a lambda of two arguments."""
    name, args = str(node.this).upper(), list(node.expressions)
    if name not in _MAP_LAMBDAS:
        return None
    count, values, template = _MAP_LAMBDAS[name]
    func = args[-1] if args else None
    if len(args) != count or not isinstance(func, exp.Lambda) or len(func.expressions) != 2:
        return None
    # the person's nodes go in, not their text, so a[n] in the lambda keeps spark_complex's index mark (WR-363);
    # only the body sits inside the template's lambdas (zip_with reads its arrays once, through kf_z)
    depth = _deeper([func], _LEVEL_DEEPER if name == "ZIP_WITH" else _LEVEL)
    text = template.format(*(f"fj_arg{i}" for i in range(count - 1)), _bound(func, values, f"fj_arg{count - 1}"))
    written = _with_args(text, [*args[:-1], _bound_body(func)])
    written.meta[_REDUCE_DEPTH] = depth
    return written


# aggregate/reduce with a finish lambda. DuckDB's LIST_REDUCE keeps the accumulator in the elements'
# type, so the start rides in front of the elements as {s: start} and each step makes a new {s: ...};
# a merge that returns another type than start is refused, as Spark refuses it, rather than cast.
# the array is read once, through kf_arr, so a nested aggregate grows linearly (WR-350, Security review)
_REDUCE_FINISH = ("(LIST_TRANSFORM([{0}], kf_arr -> CASE WHEN kf_arr IS NULL THEN NULL ELSE (LIST_TRANSFORM([LIST_REDUCE("
                  "LIST_CONCAT([{{'s': {1}, 'x': NULL}}], LIST_TRANSFORM(kf_arr, kf_e -> {{'s': NULL, 'x': kf_e}})), "
                  "(kf_a, kf_b) -> {{'s': (LIST_TRANSFORM([{2}], kf_m -> CASE WHEN TYPEOF(kf_m) = TYPEOF(kf_a.s) "
                  "THEN kf_m ELSE ERROR('aggregate''s merge lambda returns another type than its start value, which "
                  "Databricks refuses. Cast the start value to the type merge returns.') END))[1], 'x': NULL}}).s], "
                  "kf_f -> {3}))[1] END))[1]")


def _reduce_finish(node: exp.Reduce) -> exp.Expression | None:
    """aggregate/reduce, whose accumulator may be another type than the elements (a struct, a string over
    numbers, a number over VARIANTs): NULL for a NULL array, as in Spark, which doesn't call finish then.
    Without a finish lambda the accumulator is the answer (WR-350: DuckDB's LIST_REDUCE keeps its accumulator
    in the elements' type, so aggregate(array(1, 2), '', ...) stopped with a binder error)."""
    merge, finish = node.args.get("merge"), node.args.get("finish")
    if not ((finish is None or isinstance(finish, exp.Lambda) and len(finish.expressions) == 1)
            and isinstance(merge, exp.Lambda) and len(merge.expressions) == 2):
        return None
    # the person's nodes themselves go in, not their text, so a[n] in merge keeps spark_complex's index mark
    # (read from 0, and out of range as each engine does), as it did before aggregate was written this way
    # the start, merge and finish all sit inside the template's lambdas (only the array is outside them)
    depth = _deeper([node.args["initial"], merge, finish])
    args = [node.this, node.args["initial"], _bound_body(merge)]
    if finish is not None:
        args.append(_bound_body(finish))
    text = _REDUCE_FINISH.format("fj_arg0", "fj_arg1", _bound(merge, ("kf_a.s", "kf_b.x"), "fj_arg2"),
                                 "kf_f" if finish is None else _bound(finish, ("kf_f",), "fj_arg3"))
    written = _with_args(text, args)
    written.meta[_REDUCE_DEPTH] = depth
    return written


_REDUCE_DEPTH = "kf_reduce_depth"
# rewrites whose template lambdas hold the person's own nodes (aggregate's start, merge and finish; the lambda bodies of
# zip_with, map_filter, transform_values, transform_keys, map_zip_with and array_sort), inside one another: 3 bind in
# 0.3 s; 4 can take GBs. One count covers a mix of them (WR-363, Security review). Counted in half levels (WR-365)
_LEVEL, _LEVEL_DEEPER = 2, 3
_REDUCE_MOST = 3 * _LEVEL


def _deeper(inside: list[exp.Expression | None], levels: int = _LEVEL) -> int:
    """How deep a rewrite whose template lambdas hold ``inside`` sits, in half levels: ``levels`` more than the
    deepest such rewrite in them. Past _REDUCE_MOST it is refused (TOO_DEEP), as DuckDB's bind of these nested
    lambdas grows past it. zip_with and array_sort's comparator hold the body a lambda deeper, so they count one and
    a half (_LEVEL_DEEPER, WR-365): three of them in one another's body took 1.2 to 1.8 GB and 3 to 4.5 s on DuckDB
    2.0, so two are the most, where three aggregates still are."""
    depth = levels + max((n.meta.get(_REDUCE_DEPTH, 0) for f in inside if f is not None for n in f.find_all(exp.Expression)),
                    default=0)
    if depth > _REDUCE_MOST:
        raise ValueError(sql_dialects.TOO_DEEP)
    return depth


def _bound_body(func: exp.Lambda) -> exp.Expression:
    """``func``'s body, its arguments quoted (as _bind does), for _bound's template to take as a node."""
    names = {param.name.lower() for param in func.expressions}
    body = func.this.copy()
    for ident in [body, *body.find_all(exp.Identifier)]:
        if isinstance(ident, exp.Identifier) and ident.name.lower() in names:
            ident.set("quoted", True)
    return body


def _bound(func: exp.Lambda, values: tuple[str, ...], body: str) -> str:
    """_bind's text, with ``body`` (a placeholder for the node from _bound_body) in place of the body's text."""
    text = body
    for param, value in reversed(list(zip(func.expressions, values, strict=True))):
        text = f"(LIST_TRANSFORM([{value}], {duckdb_sql(exp.to_identifier(param.name, quoted=True))} -> {text}))[1]"
    return text


# array_sort(a, (left, right) -> ...) as Spark's stable sort with that comparator: each element's place
# is the number of elements that compare less than it plus the earlier ones that compare equal ({1} is
# the bound comparator; an element is never compared with itself). A NULL comparison is refused, as
# Spark refuses it. Every pair is compared, so the work grows with the square of the array's length:
# fine for the arrays a row usually holds, slow past a few thousand elements (about 1.5 s for 2,000).
# DuckDB doesn't honour an interrupt inside one row's list, so an array of more than
# _ARRAY_SORT_BY_LIMIT (3,000) elements is refused, keeping a row to a few seconds (#1419).
_ARRAY_SORT_BY_LIMIT = 3_000
_ARRAY_SORT_BY = ("(LIST_TRANSFORM([{0}], kf_l -> CASE WHEN kf_l IS NULL THEN NULL WHEN LEN(kf_l) > "
                  f"{_ARRAY_SORT_BY_LIMIT} THEN ERROR('array_sort with a comparator sorts up to "
                  f"{_ARRAY_SORT_BY_LIMIT:,} elements on this PC, and this array has more, so nothing ran. Use "
                  "array_sort or sort_array without a comparator, or run it on Databricks.') "
                  "ELSE LIST_TRANSFORM(LIST_SORT("
                  "LIST_TRANSFORM(kf_l, (kf_x, kf_i) -> {{'r': LEN(LIST_FILTER(LIST_FILTER(RANGE(1, LEN(kf_l) + 1), "
                  "kf_k -> kf_k <> kf_i), kf_j -> "
                  "(LIST_TRANSFORM([{1}], kf_c -> CASE WHEN kf_c IS NULL THEN ERROR('array_sort''s comparator returned "
                  "NULL, which Databricks refuses. Make it return -1, 0 or 1 for every pair, NULLs included.') "
                  "ELSE kf_c < 0 OR (kf_c = 0 AND kf_j < kf_i) END))[1])), 'v': kf_x}})), kf_y -> kf_y.v) END))[1]")


def _array_sort_by(node: exp.Expression) -> exp.Expression | None:
    """array_sort with a comparator of two arguments as DuckDB SQL (#1413); None for any other sort."""
    func = node.args.get("expression") if isinstance(node, exp.ArraySort) else None
    if not isinstance(func, exp.Lambda) or len(func.expressions) != 2:
        return None
    # the nodes go in, not their text, so a[n] in the comparator keeps its index mark (WR-363)
    depth = _deeper([func], _LEVEL_DEEPER)
    written = _with_args(_ARRAY_SORT_BY.format("fj_arg0", _bound(func, ("kf_l[kf_j]", "kf_x"), "fj_arg1")),
                         [node.this, _bound_body(func)])
    written.meta[_REDUCE_DEPTH] = depth
    return written


def _arity(template: str) -> int:
    return len(set(re.findall(r"(?<!\{)\{(\d)\}", template)))


def _from_template(template: str, args: list[exp.Expression]) -> exp.Expression:
    """``template`` ({0}, {1}, ... for the arguments) with the argument nodes themselves put in, not
    their text: a call inside one that spark_builtins_sql marked keeps its mark, so it is still written
    as Spark's (pmod(hash(x), 7) is Spark's hash, not DuckDB's)."""
    return _with_args(template.format(*(f"fj_arg{i}" for i in range(len(args)))), args)


def _from_template_once(template: str, args: list[exp.Expression]) -> exp.Expression:
    """_from_template, with an argument the template names more than once (and that isn't a column or a
    literal) read once, through a lambda (spark_builtins_sql._read_once). array_distinct names its array five
    times, so array_distinct(array_distinct(...)) wrote its innermost argument 5^depth times (WR-644)."""
    return spark_builtins_sql._read_once(template.format(*(f"fj_arg{i}" for i in range(len(args)))), args)


# sqlglot 30.24 folded SortArray into ArraySort, which then carries asc and nulls_first itself.
_SORTS = tuple(c for c in (getattr(exp, "SortArray", None), exp.ArraySort) if c is not None)


def _sort_nulls_first(node: exp.Expression) -> bool | None:
    """Where Spark puts NULL for this sort: sort_array first when ascending and last when descending,
    array_sort last. None for an array_sort with a comparator, which keeps sqlglot's translation."""
    asc = node.args.get("asc")
    if asc is not None and not isinstance(asc, exp.Boolean):
        return None
    up = asc is None or asc.this
    if "nulls_first" in node.args:  # 30.24 and later: sqlglot already says which Spark function it was
        if isinstance(node, exp.ArraySort) and node.expression is not None:
            return None
        flag = node.args.get("nulls_first")
        return bool(flag.this) if isinstance(flag, exp.Boolean) else False
    if isinstance(node, exp.ArraySort):
        return None if node.expression is not None else False
    return up  # SortArray before 30.24


def _spark_functions(databricks: bool, statement: exp.Expression) -> exp.Expression:
    """Spark functions DuckDB answers differently, rewritten to answer as Spark does (#1105):
    dayofweek counts Sunday as 1, sort_array puts NULL first ascending and last descending,
    array_sort puts NULL last, percentile interpolates, array_distinct, array_union, array_intersect
    and array_except keep first-seen order and one NULL, arrays_overlap is NULL when only a NULL could match, last_day and
    next_day take text, pmod moves a negative remainder by the divisor, and bround, conv, soundex,
    format_number and exists (with a lambda) are written in DuckDB SQL (#1168), as are zip_with,
    map_filter, transform_keys, transform_values and aggregate/reduce with a finish lambda (#1371). Deepest first, so a rewritten argument is
    written out already rewritten."""
    _spark_json_paths(statement, databricks)
    _spark_lambdas(statement)
    found = list(statement.find_all(exp.DayOfWeek, *_SORTS, exp.Quantile, exp.ArrayDistinct,
                                    exp.ArrayIntersect, exp.ArrayExcept, exp.LastDay, exp.NextDay, exp.Soundex, exp.Exists,
                                    exp.MapContainsKey, exp.Reduce, exp.Anonymous))
    for node in reversed(found):
        if isinstance(node, exp.MapContainsKey):
            # Spark's map_contains_key is array_contains(map_keys(m), k), NULL key included; sqlglot
            # writes the map and the key the other way round (#1325). A NULL key is NULL even for an empty
            # map, where DuckDB 2.0.1's list_contains says false. The map is still read first, so a NULL key
            # inside it stops the query as in Spark.
            node.replace(_from_template_once(
                "(ARRAY_CONTAINS(MAP_KEYS({0}), {1}) OR CASE WHEN {1} IS NULL THEN NULL ELSE FALSE END)",
                [node.this, node.args["key"]]))
        elif isinstance(node, exp.DayOfWeek):
            node.replace(exp.paren(exp.Add(this=node.copy(), expression=exp.Literal.number(1))))
        elif isinstance(node, _SORTS) and (sorted_by := _array_sort_by(node)) is not None:
            node.replace(sorted_by)
        elif isinstance(node, _SORTS):
            nulls_first = _sort_nulls_first(node)
            if nulls_first is not None:
                asc = node.args.get("asc")
                up = asc is None or asc.this
                sorted_call = exp.Anonymous(this="LIST_SORT", expressions=[
                    node.this, exp.Literal.string("ASC" if up else "DESC"),
                    exp.Literal.string("NULLS FIRST" if nulls_first else "NULLS LAST")])
                # spark_ordering's marks, for when the sort is itself compared or sorted
                sorted_call.meta.update({k: v for k, v in node.meta.items() if k.startswith("kf_order")})
                node.replace(sorted_call)
        elif isinstance(node, exp.Quantile) and not isinstance(node, exp.ApproxQuantile):
            node.replace(exp.Anonymous(this="QUANTILE_CONT", expressions=[node.this, node.args["quantile"]]))
        elif isinstance(node, exp.ArrayDistinct):
            node.replace(_from_template_once(_DISTINCT, [node.this]))
        elif isinstance(node, exp.ArrayIntersect) and len(node.expressions) == 2:
            node.replace(_from_template_once(_INTERSECT, list(node.expressions)))
        elif isinstance(node, exp.ArrayExcept):
            node.replace(_from_template_once(_EXCEPT, [node.this, node.expression]))
        elif isinstance(node, (exp.LastDay, exp.NextDay)):
            node.set("this", exp.cast(node.this, exp.DataType.Type.DATE))
        elif isinstance(node, exp.Soundex):
            node.replace(_from_template(_SPARK_SOUNDEX, [node.this]))
        elif isinstance(node, exp.Exists) and isinstance(node.expression, exp.Lambda):
            node.replace(_from_template(_EXISTS, [node.this, node.expression]))
        elif isinstance(node, exp.Reduce):
            finished = _reduce_finish(node)
            if finished is not None:
                node.replace(finished)
        elif isinstance(node, exp.Anonymous):
            name, args = str(node.this).upper(), list(node.expressions)
            rewritten = _higher_order(node)
            if rewritten is not None:
                if node.meta.get("kf_complex_arg"):  # spark_complex._ARG: a text cast's map stays its argument (WR-392)
                    rewritten.meta["kf_complex_arg"] = True
                node.replace(rewritten)
                continue
            if name == "BROUND" and len(args) == 1:
                args.append(exp.Literal.number(0))
            places = args[1] if name == "BROUND" and len(args) == 2 else None
            if places is not None and (places.is_int or (isinstance(places, exp.Neg) and places.this.is_int)):
                written = _from_template(_bround(int(places.sql())), [args[0]])
                written.meta[SPARK_FUNCTION] = name  # spark_decimals types it as Spark's round
                node.replace(written)
                continue
            if name == "FORMAT_NUMBER" and len(args) == 2:
                places = args[1]
                if isinstance(places, exp.Neg) and places.this.is_int:  # a negative count is NULL text in Spark
                    node.replace(exp.Cast(this=exp.Null(), to=exp.DataType.build("VARCHAR")))
                elif places.is_int or (isinstance(places, exp.Literal) and not places.is_string and places.name.isdigit()):
                    # isdigit first: sqlglot's is_int is False past Python's 4,300 digits
                    if len(places.name.lstrip("0")) > 2 or int(places.name.lstrip("0") or "0") > _FORMAT_NUMBER_MOST:
                        raise ValueError(f"This Spark SQL can't be run on this PC: format_number with more than "
                                         f"{_FORMAT_NUMBER_MOST} decimal places isn't written here. Spark writes "
                                         "them, but a decimal here keeps at most 38 digits in all.")
                    node.replace(_from_template(_format_number(int(places.name.lstrip("0") or "0")), [args[0]]))
                elif isinstance(places, exp.Literal) and places.is_string:
                    raise ValueError("format_number() with a pattern can't run on this PC the way it runs in Fabric, "
                                     "so nothing ran: Java's DecimalFormat patterns aren't written here. Give the number "
                                     "of decimal places, or run the cell in Fabric.")
            elif name == "FORALL" and len(args) == 2 and isinstance(args[1], exp.Lambda):
                # forall(a, x -> p) is NOT exists(a, x -> NOT p): FALSE on any FALSE, else NULL on any NULL.
                negated = exp.Lambda(this=exp.Not(this=exp.paren(args[1].this.copy())),
                                     expressions=[e.copy() for e in args[1].expressions])
                node.replace(exp.Not(this=exp.paren(_from_template(_EXISTS, [args[0], negated]))))
            elif name == "PMOD" and len(args) == 2:
                node.replace(_pmod(args[0], args[1]))
            elif name == "CONV" and databricks and len(args) == 3:
                written = _from_template(_ANSI_CONV, args)
                written.meta[SPARK_FUNCTION] = name
                node.replace(written)
            elif name in _ANON_TEMPLATES and len(args) == _arity(_ANON_TEMPLATES[name]):
                written = (_from_template_once if name in _ARRAY_SETS else _from_template)(_ANON_TEMPLATES[name], args)
                written.meta[SPARK_FUNCTION] = name  # spark_decimals types pmod by Spark's Remainder rule
                node.replace(written)
    return statement


# get_json_object's path as Spark's JsonPathParser reads it: $, then .name (up to the next . or [), [n],
# ['name'], or ["name"] in Databricks (Spark 3.5 answers NULL for it); [*] and .* are its wildcards (one [*] is read by _JSON_WILDCARD, the rest refused in
# _spark_lambdas). Any other path is NULL in Spark.
_SPARK_JSON_STEP = re.compile(r"(?P<wildcard>\[\*\]|\.\*(?=[.\[]|$))|\.(?P<name>[^.\[]+)|\[(?P<index>\d+)\]"
                              r"|\['(?P<quoted>[^']+)'\]|\[\"(?P<double_quoted>[^\"]+)\"\]")


def spark_json_path(path: str, databricks: bool = False) -> str | None:
    """Spark's get_json_object ``path`` as a DuckDB JSON path, or None where Spark answers NULL for it.
    A wildcard is kept as it is, for the refusal. ["name"] is read only for Databricks."""
    if not path.startswith("$"):
        return None
    out, at = "$", 1
    while at < len(path):
        step = _SPARK_JSON_STEP.match(path, at)
        if step is None:
            return None
        name, index, quoted, double_quoted, wildcard = (
            step.group(g) for g in ("name", "index", "quoted", "double_quoted", "wildcard"))
        if double_quoted is not None and not databricks:
            return None
        if wildcard:
            out += "[*]" if wildcard == "[*]" else ".*"
        elif index is not None:
            out += f"[{int(index)}]"
        else:
            key = next(k for k in (name, quoted, double_quoted) if k is not None)
            if '"' in key or "\\" in key:
                raise ValueError(f"get_json_object can't read the key {key!r} on this PC (a key with a quote or "
                                 "backslash), so nothing ran. Read the value with from_json instead.")
            out += f'."{key}"'
        at = step.end()
    return out


def _written_text(arg: str) -> str | None:
    """The value of a Spark string constant as written (adjacent constants run together, as Spark reads
    them), or None when ``arg`` isn't one."""
    try:
        node = sqlglot.parse_one(arg, read="spark")
    except (ParseError, TokenError):
        return None
    parts = node.expressions if isinstance(node, exp.Concat) else [node]
    if not all(isinstance(p, exp.Literal) and p.is_string for p in parts):
        return None
    return "".join(p.name for p in parts)


# Text that isn't one JSON document is read as Spark's Jackson reads it: its first value (an object or
# array ending at the earliest closing bracket that makes it valid), any text after that ignored; text with
# no such value is NULL.
# The text is read once (kf_fj), so get_json_object of get_json_object grows linearly (WR-1308).
_FIRST_JSON = ("(LIST_TRANSFORM([fj_arg0], kf_fj -> CASE WHEN JSON_VALID(kf_fj) THEN kf_fj ELSE (LIST_TRANSFORM("
               "LIST_FILTER(RANGE(1, LENGTH(kf_fj) + 1), fj_i -> SUBSTRING(kf_fj, fj_i, 1) IN ('}', ']') "
               "AND JSON_VALID(LEFT(kf_fj, fj_i)) AND REGEXP_MATCHES(kf_fj, '^\\s*[\\{\\[]')), "
               "fj_i -> LEFT(kf_fj, fj_i)))[1] END))[1]")


# get_json_object with one [*] in its path, as Spark's JsonPathParser writes what it matches: nothing is NULL,
# one match is that value's JSON text, and more are a JSON array of them. Where Spark's answer for one string
# or a null among the matches isn't sure, it is refused.
_JSON_WILDCARD_STOP = ("'get_json_object can''t run on this PC the way it runs in Fabric, because its [*] path "
                       "matched a string on its own, or a null, which Spark writes its own way, so nothing ran. Read "
                       "the values with from_json, or use a path to one element.'")
_JSON_WILDCARD = ("(LIST_TRANSFORM([json_extract(fj_arg0, kf_path)], kf_m -> CASE WHEN LEN(kf_m) = 0 THEN NULL "
                  "WHEN LIST_CONTAINS(LIST_TRANSFORM(kf_m, kf_x -> json_type(kf_x)), 'NULL') "
                  f"OR (LEN(kf_m) = 1 AND json_type(kf_m[1]) = 'VARCHAR') THEN ERROR({_JSON_WILDCARD_STOP}) "
                  "WHEN LEN(kf_m) = 1 THEN CAST(kf_m[1] AS VARCHAR) "
                  "ELSE '[' || ARRAY_TO_STRING(LIST_TRANSFORM(kf_m, kf_x -> CAST(kf_x AS VARCHAR)), ',') || ']' END))[1]")


# A JSON null that is the whole document, or an array's element, is the text 'null' in Spark's get_json_object
# (an object's null field is NULL); DuckDB's ->> gives NULL for each (WR-1308). The text is read once.
_JSON_NULL_AS_TEXT = ("(LIST_TRANSFORM([fj_arg0], kf_gj -> CASE WHEN json_type(kf_gj, kf_path) = 'NULL' THEN 'null' "
                      "ELSE kf_gj ->> kf_path END))[1]")


def _spark_json_paths(statement: exp.Expression, databricks: bool = False) -> None:
    """get_json_object(json, path) with a path written as text, as Spark reads both: the path by Spark's
    rules (one Spark doesn't read, such as 'a' or '', is NULL, where DuckDB reads its own way), and the
    text through _FIRST_JSON (DuckDB stops on text that isn't JSON; Spark gives NULL)."""
    # innermost first: an outer call copies its argument, so an inner call must be rewritten before (WR-1308)
    for node in reversed(list(statement.find_all(exp.JSONExtractScalar))):
        args = node.meta.get("fd_spark_args")
        if node.meta.get("fd_spark_name") != "get_json_object" or not args or len(args) != 2:
            continue
        written = _written_text(args[1])
        if written is None:
            continue
        path = spark_json_path(written, databricks)
        if path is not None and (path.count("[*]") > 1 or ".*" in path):
            continue
        text = _with_args(_FIRST_JSON, [node.this])
        new: exp.Expression
        if path is not None and "[*]" in path:
            new = _with_args(_JSON_WILDCARD.replace("kf_path", _sql_string(path)), [text])
        elif path is None:
            new = exp.Cast(this=exp.Null(), to=exp.DataType.build("VARCHAR"))
        elif path == "$" or path.endswith("]"):
            new = _with_args(_JSON_NULL_AS_TEXT.replace("kf_path", _sql_string(path)), [text])
        else:
            new = exp.JSONExtractScalar(this=text, expression=exp.Literal.string(path))
        new.meta.update(spark_sql_names.kept(node))
        node.replace(new)


# Where an Identifier named like the index is a name, not a use of the index.
_NOT_A_REFERENCE = {("expression", exp.Dot), ("expressions", exp.Lambda), ("alias", exp.Alias),
                    ("this", exp.TableAlias), ("columns", exp.TableAlias), ("this", exp.PropertyEQ)}


def _spark_lambdas(statement: exp.Expression) -> None:
    """transform and filter with an index lambda count the index from 0 in Spark and from 1 in DuckDB,
    so the index becomes (i - 1) in the lambda's body; a nested lambda that reuses the name is refused
    rather than guessed. get_json_object with a [*] path returns JSON text in Spark and a list here,
    so it is refused (#1325)."""
    for node in list(statement.find_all(exp.JSONExtractScalar)):
        path = node.expression
        if isinstance(path, exp.JSONPath) and any(
                isinstance(p, exp.JSONPathWildcard) or isinstance(p.args.get("this"), exp.JSONPathWildcard)
                for p in path.expressions):
            raise ValueError("get_json_object with a [*] or .* path can't run on this PC the way it runs in "
                             "Databricks (it returns JSON text there), so nothing ran. Run it on the warehouse, or "
                             "read the values with from_json or a path to one element.")
    for call in list(statement.find_all(exp.Transform, exp.ArrayFilter)):
        func = call.expression
        if not isinstance(func, exp.Lambda) or len(func.expressions) != 2:
            continue
        index = func.expressions[1].name.lower()
        body = func.this
        if any(isinstance(inner, exp.Lambda) and any(e.name.lower() == index for e in inner.expressions)
               for inner in body.find_all(exp.Lambda)):
            raise ValueError("A lambda inside transform or filter reuses the index name, so the index can't be "
                             "counted from 0 here as Databricks counts it. Give the inner lambda's argument another "
                             "name.")
        for ident in list(body.find_all(exp.Identifier)):
            parent = ident.parent
            if ident.name.lower() != index or (isinstance(parent, exp.Column) and parent.table):
                continue
            if isinstance(parent, exp.Column):
                if parent.this is not ident:
                    continue
                target = parent
            elif (ident.arg_key, type(parent)) in _NOT_A_REFERENCE:
                continue   # a struct field (x.i), a lambda's own argument, an alias or a struct key
            else:
                target = ident
            # an int in Spark (DuckDB's index is a BIGINT): typeof(transform(a, (x, i) -> i)) is array<int>
            target.replace(exp.cast(exp.Sub(this=ident.copy(), expression=exp.Literal.number(1)), "INTEGER"))


_T = exp.DataType.Type
_JSON_INTS = {_T.TINYINT: "TINYINT", _T.SMALLINT: "SMALLINT", _T.INT: "INTEGER", _T.BIGINT: "BIGINT"}
_JSON_NUMBER = "json_type({v}) IN ('BIGINT', 'UBIGINT', 'DOUBLE')"


def _from_json_value(v: str, dtype: exp.DataType, depth: int) -> str:
    """DuckDB SQL reading the JSON value ``v`` into ``dtype`` as Spark's JSON reader does: a whole
    number for an integer type, any number for DOUBLE and DECIMAL, true/false for BOOLEAN, a string
    for DATE and TIMESTAMP, anything for STRING (an object or array as its JSON text); a value
    that doesn't fit is NULL. A type it can't read is refused."""
    t = dtype.this
    if t in _JSON_INTS:
        return f"CASE WHEN json_type({v}) IN ('BIGINT', 'UBIGINT') THEN TRY_CAST(({v})::VARCHAR AS {_JSON_INTS[t]}) END"
    if t in (_T.DOUBLE, _T.FLOAT):
        # Spark's allowNonNumericNumbers (on by default) also reads these strings.
        name = "DOUBLE" if t == _T.DOUBLE else "FLOAT"
        return (f"CASE WHEN {_JSON_NUMBER.format(v=v)} THEN TRY_CAST(({v})::VARCHAR AS {name}) "
                f"WHEN json_type({v}) = 'VARCHAR' THEN CASE ({v}) ->> '$' WHEN 'NaN' THEN 'NaN'::{name} "
                f"WHEN '+INF' THEN 'Infinity'::{name} WHEN '+Infinity' THEN 'Infinity'::{name} "
                f"WHEN 'Infinity' THEN 'Infinity'::{name} WHEN '-INF' THEN '-Infinity'::{name} "
                f"WHEN '-Infinity' THEN '-Infinity'::{name} END END")
    if t == _T.DECIMAL:
        # A number, or a string read as Spark's en-US decimal parser reads it (commas dropped);
        # either rounds half-up to the scale, and too many digits is NULL.
        params = [int(p.name) for p in dtype.expressions] or [10]
        precision, scale = params[0], (params[1] if len(params) > 1 else 0)
        return (f"CASE WHEN {_JSON_NUMBER.format(v=v)} THEN "
                f"TRY_CAST(({v})::VARCHAR AS DECIMAL({precision}, {scale})) "
                f"WHEN json_type({v}) = 'VARCHAR' AND ({v}) ->> '$' <> '' THEN "
                f"TRY_CAST(REPLACE(({v}) ->> '$', ',', '') AS DECIMAL({precision}, {scale})) END")
    if t in (_T.TEXT, _T.VARCHAR):
        return f"CASE json_type({v}) WHEN 'VARCHAR' THEN ({v}) ->> '$' WHEN 'NULL' THEN NULL ELSE ({v})::VARCHAR END"
    if t == _T.BOOLEAN:
        return f"CASE WHEN json_type({v}) = 'BOOLEAN' THEN ({v})::VARCHAR = 'true' END"
    if t == _T.DATE:
        return f"CASE WHEN json_type({v}) = 'VARCHAR' THEN TRY_CAST(({v}) ->> '$' AS DATE) END"
    if t == _T.TIMESTAMPTZ:  # Databricks' TIMESTAMP
        # An offset in the text is honoured, as Spark does; text without one is read in the
        # session time zone.
        # A whole number is seconds since 1970-01-01 UTC, as Spark reads it.
        return (f"CASE WHEN json_type({v}) = 'VARCHAR' THEN TRY_CAST(({v}) ->> '$' AS TIMESTAMPTZ) "
                f"WHEN json_type({v}) IN ('BIGINT', 'UBIGINT') THEN TRY(TO_TIMESTAMP(({v})::VARCHAR::BIGINT)) END")
    if t == _T.ARRAY and len(dtype.expressions) == 1:
        # An element that fails to read makes the whole array NULL, as Spark's reader does (WR-1215): [1, {"a": 3}]
        # as ARRAY<INT> is NULL, not [1, NULL]. The same form as _spark_json_value's.
        e, x, items = f"fj_e{depth}", f"fj_x{depth}", f"fj_l{depth}"
        inner = _from_json_value(e, dtype.expressions[0], depth + 1)
        read = f"LIST_TRANSFORM(CAST({v} AS JSON[]), {e} -> {{'j': {e}, 'v': {inner}}})"
        return (f"CASE WHEN json_type({v}) = 'ARRAY' THEN (LIST_TRANSFORM([{read}], {items} -> CASE WHEN "
                f"LIST_BOOL_OR(LIST_TRANSFORM({items}, {x} -> {_failed(f'{x}.j', f'{x}.v')})) THEN NULL "
                f"ELSE LIST_TRANSFORM({items}, {x} -> {x}.v) END))[1] END")
    if t == _T.STRUCT:
        return f"CASE WHEN json_type({v}) = 'OBJECT' THEN {_from_json_struct(v, dtype, depth)} END"
    raise ValueError(f"from_json can't read a {dtype.sql('databricks')} field on this PC, so nothing ran. "
                     "Read it as STRING and convert it, or run the query on Databricks.")


def _json_fields(dtype: exp.DataType) -> list[tuple[str, exp.DataType]]:
    fields = []
    for field in dtype.expressions:
        if not isinstance(field, exp.ColumnDef) or not isinstance(field.args.get("kind"), exp.DataType):
            raise ValueError("from_json's schema here must name each field with its type, so nothing ran.")
        name = field.name
        if not name or '"' in name or "\\" in name:
            raise ValueError(f"from_json can't read the field {name!r} on this PC (a field name with a quote "
                             "or backslash), so nothing ran.")
        fields.append((name, field.args["kind"]))
    if not fields:
        raise ValueError("from_json's schema has no fields, so nothing ran.")
    return fields


def _sql_string(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _from_json_struct(v: str, dtype: exp.DataType, depth: int) -> str:
    """A struct with Spark's field names; each key is matched case-sensitively, as Spark does. Spark
    keeps the last of a repeated key and DuckDB's json_extract the first, so an object that repeats
    one of the schema's keys stops with a message rather than answering differently."""
    names = "[" + ", ".join(_sql_string(name) for name, _ in _json_fields(dtype)) + "]"
    keys = f"LIST_FILTER(json_keys({v}), fj_k{depth} -> LIST_CONTAINS({names}, fj_k{depth}))"
    return (f"CASE WHEN LEN({keys}) <> LIST_UNIQUE({keys}) THEN ERROR('from_json was given a JSON object that "
            "repeats a key of its schema; Databricks keeps the last value and this PC can''t, so nothing ran. "
            f"Remove the repeated key.') ELSE " + _from_json_fields(v, dtype, depth) + " END")


def _from_json_fields(v: str, dtype: exp.DataType, depth: int) -> str:
    return "{" + ", ".join(
        f"{_sql_string(name)}: " + _from_json_value(f"json_extract({v}, {_sql_string(chr(36) + '.' + chr(34) + name + chr(34))})",
                                                    kind, depth)
        for name, kind in _json_fields(dtype)) + "}"


def _from_json_schema(schema: exp.Expression) -> exp.DataType:
    """from_json's schema, written out as text: a type, or a struct's fields ('a INT, b STRING')."""
    if not (isinstance(schema, exp.Literal) and schema.is_string):
        raise ValueError("from_json's schema must be written out as text (such as 'a INT, b STRING') to run on "
                         "this PC, so nothing ran.")
    ddl = schema.name.strip()
    error: Exception | None = None
    dtype, whole = None, False
    # A type ('ARRAY<INT>') first, then a field list ('a INT'): 'map INT' reads as a type only in part (a field
    # named map), so the field list is tried whenever the type doesn't take the whole text.
    for text in (ddl, f"STRUCT<{ddl}>"):
        try:
            built = exp.DataType.build(text, dialect="databricks")
        except (ParseError, TokenError, ValueError) as exc:
            error = error or exc
            continue
        dtype = dtype or built
        if _ddl_signature(text) == _ddl_signature(built.sql("databricks")) and (
                text == ddl or not _top_level_colon(ddl)):  # Spark's field list is 'a INT', not 'a: INT'
            dtype, whole = built, True
            break
    if dtype is None:
        raise ValueError(f"from_json's schema {ddl!r} couldn't be read here, so nothing ran.") from error
    if not whole and (dtype.this != _T.STRUCT or dtype.expressions):  # struct<> is refused for having no fields
        # sqlglot reads a struct's fields leniently: 'a INT, b' and 'a INT b INT' came back as just a, and the
        # rest was dropped without a word. Spark stops on such a schema (ParseException).
        raise ValueError(f"from_json's schema {ddl!r} isn't a schema Spark reads. Spark stops on it, so nothing "
                         "ran here either. Write each field as a name and a type, with commas between them, "
                         "such as 'a INT, b STRING'.")
    for field in dtype.find_all(exp.ColumnDef):  # a field named map or struct reads back only when quoted
        if isinstance(field.this, exp.Identifier):
            field.this.set("quoted", True)
    return dtype


def _top_level_colon(ddl: str) -> bool:
    """A ':' outside any <> or () in a field list ('a: INT, b: STRING'), which Spark's from_json refuses."""
    from sqlglot.dialects.databricks import Databricks

    depth = 0
    for token in Databricks().tokenize(ddl):
        if token.token_type in (TokenType.LT, TokenType.L_PAREN):
            depth += 1
        elif token.token_type in (TokenType.GT, TokenType.R_PAREN):
            depth -= 1
        elif token.token_type == TokenType.COLON and depth == 0:
            return True
    return False


def _ddl_signature(text: str) -> list[tuple[Any, str | None]]:
    """The tokens of a type written in Spark's DDL, without the optional ':' after a field's name, so a schema
    and sqlglot's text of what it read compare equal only when every part of it was read."""
    from sqlglot.dialects.databricks import Databricks

    named = (TokenType.VAR, TokenType.IDENTIFIER, TokenType.STRING, TokenType.NUMBER)
    return [(t.token_type, t.text.lower() if t.token_type in named else None)
            for t in Databricks().tokenize(text) if t.token_type != TokenType.COLON]


def _from_json_template(schema: exp.Expression) -> str:
    """DuckDB SQL for Spark's from_json(text, schema) with ``fj_arg0`` standing for the text. NULL or
    blank text gives NULL; text that isn't JSON gives a struct of NULLs (Spark's PERMISSIVE mode)."""
    dtype = _from_json_schema(schema)
    if dtype.this == _T.STRUCT:
        nulls = "{" + ", ".join(f"{_sql_string(name)}: CAST(NULL AS {duckdb_sql(kind)})"
                                for name, kind in _json_fields(dtype)) + "}"
        body = (f"CASE WHEN fj_j IS NULL THEN {nulls} "
                "WHEN json_type(fj_j) = 'ARRAY' THEN error('from_json with a struct schema was given a JSON array, "
                "which this PC does not read the way Databricks does. Use an ARRAY<STRUCT<...>> schema.') "
                f"WHEN json_type(fj_j) = 'OBJECT' THEN {_from_json_struct('fj_j', dtype, 0)} ELSE {nulls} END")
    elif dtype.this == _T.ARRAY:
        body = _from_json_value("fj_j", dtype, 0)
    else:
        raise ValueError(f"from_json reads a STRUCT or ARRAY schema on this PC, not {dtype.sql('databricks')}, "
                         "so nothing ran.")
    # cast to the schema's type, so what reads it (to_json, WR-1214) can tell its type through the error() branches
    return ("CAST((LIST_TRANSFORM([CAST(fj_arg0 AS VARCHAR)], fj_t -> CASE WHEN fj_t IS NULL OR TRIM(fj_t) = '' THEN NULL "
            f"ELSE (LIST_TRANSFORM([TRY_CAST(fj_t AS JSON)], fj_j -> {body}))[1] END))[1] AS {duckdb_sql(dtype)})")


# Spark 3.5's from_json (JsonToStructs over JacksonParser and FailureSafeParser), for spark.sql and %%sql
# cells in Spark SQL. Databricks SQL keeps _from_json_template, which refuses options.
_FROM_JSON_MODES = ("PERMISSIVE", "FAILFAST")
# Options that change how text is read: taken only at Spark's default, refused by name otherwise
_FROM_JSON_DEFAULTS = {"allowComments": "false", "allowUnquotedFieldNames": "false",
                       "allowNumericLeadingZeros": "false", "allowBackslashEscapingAnyCharacter": "false",
                       "allowNonNumericNumbers": "true", "allowUnquotedControlChars": "false"}
# Options that only steer schema inference, which from_json doesn't do: read, and change nothing
_FROM_JSON_INFERENCE = ("prefersDecimal", "primitivesAsString", "dropFieldIfAllNull", "samplingRatio")
# Text in single quotes isn't JSON here, whichever way allowSingleQuotes is set (WR-118: listed in the docs)
_FROM_JSON_IGNORED = ("allowSingleQuotes",)
_FROM_JSON_TAKEN = ("mode", "columnNameOfCorruptRecord", "dateFormat", "timestampFormat")
_FAILFAST = ("[MALFORMED_RECORD_IN_PARSING] from_json found a record it couldn't read, and with mode FAILFAST "
             "Spark stops on it too. Use mode PERMISSIVE to get NULLs instead.")


def _from_json_options(node: exp.Expression) -> dict[str, str]:
    """from_json's options map, as Spark reads it: names in any case, the mode in any case, and an unknown
    mode read as PERMISSIVE. An option that changes how text is read away from Spark's default is refused."""
    given = node.args.get("options")
    if given is None:
        return {"mode": "PERMISSIVE"}
    keys, values = given.args.get("keys"), given.args.get("values")
    pairs = list(zip(keys.expressions, values.expressions, strict=True)) \
        if isinstance(keys, exp.Array) and isinstance(values, exp.Array) else None
    if pairs is None or not all(isinstance(p, exp.Literal) and p.is_string for pair in pairs for p in pair):
        raise ValueError("from_json's options must be written out as map('name', 'value', ...) to run on this PC, "
                         "so nothing ran. Write each option as text, such as map('mode', 'FAILFAST').")
    out: dict[str, str] = {}
    known = (*_FROM_JSON_TAKEN, *_FROM_JSON_INFERENCE, *_FROM_JSON_IGNORED, *_FROM_JSON_DEFAULTS)
    for key, value in pairs:
        name = next((o for o in known if o.lower() == key.name.lower()), None)
        if name is None or (name in _FROM_JSON_DEFAULTS and value.name.strip().lower() != _FROM_JSON_DEFAULTS[name]):
            raise ValueError(f"from_json's {key.name!r} option isn't read on this PC, so nothing ran. Leave it out, "
                             "or run the cell in Fabric.")
        out[name] = value.name
    mode = out.get("mode", "PERMISSIVE").upper()
    if mode == "DROPMALFORMED":
        raise ValueError("from_json doesn't take the DROPMALFORMED mode, as in Spark (it takes PERMISSIVE and "
                         "FAILFAST), so nothing ran. Use mode PERMISSIVE or FAILFAST.")
    out["mode"] = mode if mode in _FROM_JSON_MODES else "PERMISSIVE"
    return out


def _failed(j: str, value: str) -> str:
    """Whether the JSON value ``j`` failed to read: it isn't null, and what it read as is."""
    return f"(json_type({j}) <> 'NULL' AND {value} IS NULL)"


_NEW_PARSER = ("'[INCONSISTENT_BEHAVIOR_CROSS_VERSION.PARSE_DATETIME_BY_NEW_PARSER] You may get a different "
               "result due to the upgrading to Spark >= 3.0: Fail to parse ''' || {s} || ''' in the new parser. "
               "You can set \"spark.sql.legacy.timeParserPolicy\" to \"LEGACY\" to restore the behavior before "
               "Spark 3.0, or set to \"CORRECTED\" and treat it as an invalid datetime string.'")


def _spark_json_date(v: str, options: dict[str, str], depth: int, timestamp: bool) -> str:
    """A date or timestamp as Spark reads one from JSON text. With no dateFormat, text Spark's own date
    reading takes (spark_text_date); text that isn't a date but that Spark 2's parser reads as one (a day or
    month past its range, as 2024-02-30) stops with Spark's INCONSISTENT_BEHAVIOR error. With a format, text
    that doesn't match is NULL when it has no digit and the pattern only numbers, and otherwise refused, since
    whether Spark gives NULL or stops depends on Spark 2's parser."""
    s = f"fj_s{depth}"
    option = "timestampFormat" if timestamp else "dateFormat"
    pattern = options.get(option)
    if pattern is None and timestamp:
        return _from_json_value(v, exp.DataType.build("TIMESTAMPTZ"), depth)
    if pattern is None:
        read = spark_builtins_sql.spark_text_date(s)
        legacy = f"REGEXP_MATCHES({s}, '^[+-]?[0-9]+-[+-]?[0-9]+-[+-]?[0-9]+')"
        body = f"CASE WHEN {read} IS NOT NULL THEN {read} WHEN {legacy} THEN ERROR({_NEW_PARSER.format(s=s)}) END"
    else:
        fn = "to_timestamp" if timestamp else "to_date"
        read = spark_datetime.parse_sql(pattern, fn).replace("fj_arg0", s)
        if not timestamp:
            read = f"CAST({read} AS DATE)"
        stop = exp.Literal.string(f"from_json was given text that its {option} {pattern!r} doesn't match. Spark "
                                  "gives NULL or stops on such text depending on how its older parser reads it, and "
                                  "this PC can't tell which, so nothing ran. Make the text match the format, or run "
                                  "the cell in Fabric.").sql("duckdb")
        # Spark 2's parser reads no text without a digit when every field of the pattern is a number, so
        # Spark gives NULL for that text; other text that doesn't match is refused.
        letters = re.sub(r"'[^']*'", "", pattern)
        numeric = re.fullmatch(r"(?:[yuMdHhKkmsSD]|[^A-Za-z])*", letters) is not None and "MMM" not in letters
        null = f"NOT REGEXP_MATCHES({s}, '[0-9]') OR " if numeric else ""
        body = f"CASE WHEN {read} IS NOT NULL THEN {read} WHEN {null}{s} = '' THEN NULL ELSE ERROR({stop}) END"
    return f"CASE WHEN json_type({v}) = 'VARCHAR' THEN (LIST_TRANSFORM([({v}) ->> '$'], {s} -> {body}))[1] END"


def _spark_json_value(v: str, dtype: exp.DataType, options: dict[str, str], depth: int) -> str:
    """DuckDB SQL reading the JSON value ``v`` into ``dtype`` as Spark 3.5 does: NULL for null, and for a
    value that fails to read. An array or a map with an element that fails is NULL as a whole; a struct
    keeps its other fields (Spark's partial results)."""
    t = dtype.this
    if t == _T.DATE:
        return _spark_json_date(v, options, depth, timestamp=False)
    if t == _T.TIMESTAMPTZ:
        return _spark_json_date(v, options, depth, timestamp=True)
    if t == _T.ARRAY and len(dtype.expressions) == 1:
        e, x, items = f"fj_e{depth}", f"fj_x{depth}", f"fj_l{depth}"
        inner = _spark_json_value(e, dtype.expressions[0], options, depth + 1)
        read = f"LIST_TRANSFORM(CAST({v} AS JSON[]), {e} -> {{'j': {e}, 'v': {inner}}})"
        return (f"CASE WHEN json_type({v}) = 'ARRAY' THEN (LIST_TRANSFORM([{read}], {items} -> CASE WHEN "
                f"LIST_BOOL_OR(LIST_TRANSFORM({items}, {x} -> {_failed(f'{x}.j', f'{x}.v')})) THEN NULL "
                f"ELSE LIST_TRANSFORM({items}, {x} -> {x}.v) END))[1] END")
    if t == _T.MAP and len(dtype.expressions) == 2:
        key, value = dtype.expressions
        if key.this not in (_T.TEXT, _T.VARCHAR):
            raise ValueError(f"from_json reads a MAP with STRING keys, as Spark does, not {dtype.sql('spark')}, "
                             "so nothing ran. Use MAP<STRING, ...>.")
        m, e, x, items = f"fj_m{depth}", f"fj_e{depth}", f"fj_x{depth}", f"fj_l{depth}"
        inner = _spark_json_value(e, value, options, depth + 1)
        read = f"LIST_TRANSFORM({m}.j, {e} -> {{'j': {e}, 'v': {inner}}})"
        # A key the object repeats keeps its last value, as Spark's map builder does: entry i is kept when
        # no later entry has its key.
        i = f"fj_i{depth}"
        last = (f"LIST_FILTER(RANGE(1, LEN({m}.k) + 1), {i} -> NOT LIST_CONTAINS("
                f"LIST_SLICE({m}.k, {i} + 1, LEN({m}.k)), LIST_EXTRACT({m}.k, {i})))")
        body = (f"(LIST_TRANSFORM([{read}], {items} -> CASE WHEN LIST_BOOL_OR(LIST_TRANSFORM({items}, "
                f"{x} -> {_failed(f'{x}.j', f'{x}.v')})) THEN NULL ELSE MAP("
                f"LIST_TRANSFORM({last}, {i} -> LIST_EXTRACT({m}.k, {i})), "
                f"LIST_TRANSFORM({last}, {i} -> LIST_EXTRACT({items}, {i}).v)) END))[1]")
        return (f"CASE WHEN json_type({v}) = 'OBJECT' THEN (LIST_TRANSFORM([{{'k': json_keys({v}), "
                f"'j': json_extract({v}, '$.*')}}], {m} -> {body}))[1] END")
    if t == _T.STRUCT:
        return f"CASE WHEN json_type({v}) = 'OBJECT' THEN {_spark_json_struct(v, dtype, options, depth)} END"
    return _from_json_value(v, dtype, depth)


def _field(v: str, name: str) -> str:
    return f"json_extract({v}, {_sql_string(chr(36) + '.' + chr(34) + name + chr(34))})"


def _spark_json_struct(v: str, dtype: exp.DataType, options: dict[str, str], depth: int,
                       corrupt: tuple[str, str] | None = None) -> str:
    """A struct read from the object ``v``, keys matched case-sensitively; one that repeats a key of the
    schema stops (_from_json_struct). ``corrupt``: (the corrupt-record field, the SQL it holds)."""
    fields = _json_fields(dtype)
    names = "[" + ", ".join(_sql_string(name) for name, _ in fields) + "]"
    keys = f"LIST_FILTER(json_keys({v}), fj_k{depth} -> LIST_CONTAINS({names}, fj_k{depth}))"
    parts = [f"{_sql_string(name)}: " + (corrupt[1] if corrupt and name == corrupt[0]
                                         else _spark_json_value(_field(v, name), kind, options, depth))
             for name, kind in fields]
    return (f"CASE WHEN LEN({keys}) <> LIST_UNIQUE({keys}) THEN ERROR('from_json was given a JSON object that "
            "repeats a key of its schema, which this PC can''t read as Spark does, so nothing ran. Remove the "
            "repeated key.') ELSE {" + ", ".join(parts) + "} END")


def _spark_json_clean(v: str, dtype: exp.DataType, options: dict[str, str], depth: int, skip: str = "") -> str:
    """Whether every part of the JSON value ``v`` reads into ``dtype``: what makes a record corrupt in Spark,
    and what FAILFAST stops on. ``skip``: the corrupt-record field, which isn't read."""
    t = dtype.this
    e = f"fj_c{depth}"
    if t == _T.ARRAY and len(dtype.expressions) == 1:
        each = _spark_json_clean(e, dtype.expressions[0], options, depth + 1)
        whole = f"json_type({v}) = 'ARRAY' AND COALESCE(LIST_BOOL_AND(LIST_TRANSFORM(CAST({v} AS JSON[]), {e} -> {each})), TRUE)"
    elif t == _T.MAP and len(dtype.expressions) == 2:
        each = _spark_json_clean(e, dtype.expressions[1], options, depth + 1)
        whole = (f"json_type({v}) = 'OBJECT' AND COALESCE(LIST_BOOL_AND(LIST_TRANSFORM(CAST(json_extract({v}, '$.*') AS JSON[]), "
                 f"{e} -> {each})), TRUE)")
    elif t == _T.STRUCT:
        whole = " AND ".join([f"json_type({v}) = 'OBJECT'"] + [
            _spark_json_clean(_field(v, name), kind, options, depth + 1)
            for name, kind in _json_fields(dtype) if name != skip])
    else:
        whole = f"NOT {_failed(v, _spark_json_value(v, dtype, options, depth))}"
    return f"({v} IS NULL OR json_type({v}) = 'NULL' OR ({whole}))"


def _spark_from_json_template(schema: exp.Expression, node: exp.Expression) -> tuple[str, exp.DataType]:
    """DuckDB SQL for Spark 3.5's from_json(text, schema, options), ``fj_arg0`` standing for the text, and
    its type. NULL or blank text gives NULL. In PERMISSIVE mode a record that doesn't read (text that isn't
    JSON, or not the schema's kind, or a part that fails) gives a struct of NULLs, or what parts read, with the
    whole text in the corrupt-record field when the schema has one; for an array or map schema it gives NULL.
    FAILFAST stops on such a record."""
    options = _from_json_options(node)
    dtype = _from_json_schema(schema)
    failfast = options["mode"] == "FAILFAST"
    j = "fj_j"
    if dtype.this == _T.STRUCT:
        fields = _json_fields(dtype)
        name = options.get("columnNameOfCorruptRecord", "_corrupt_record")
        corrupt = next((kind for field, kind in fields if field == name), None)
        if corrupt is not None and corrupt.this not in (_T.TEXT, _T.VARCHAR):
            raise ValueError(f"from_json's {name} field holds the records it can't read, and Spark requires it to be "
                             f"a STRING, so nothing ran. Declare {name} as STRING.")
        clean = _spark_json_clean(j, dtype, options, 0, skip=name) if corrupt is not None or failfast else "TRUE"
        nulls = "{" + ", ".join(f"{_sql_string(field)}: " + ("fj_t" if field == name else f"CAST(NULL AS {duckdb_sql(kind)})")
                                for field, kind in fields) + "}"
        record = _spark_json_struct(j, dtype, options, 0,
                                    (name, f"CASE WHEN {clean} THEN NULL ELSE fj_t END") if corrupt is not None else None)
        body = f"CASE WHEN json_type({j}) = 'OBJECT' THEN {record} ELSE {nulls} END"
        bad = f"{j} IS NULL OR json_type({j}) <> 'OBJECT' OR NOT {clean}"
    elif dtype.this in (_T.ARRAY, _T.MAP):
        if dtype.this == _T.ARRAY and dtype.expressions and dtype.expressions[0].this == _T.STRUCT:
            # Spark reads an object on its own as an array of that one struct
            j = "(CASE WHEN json_type(fj_j) = 'OBJECT' THEN CAST('[' || CAST(fj_j AS VARCHAR) || ']' AS JSON) ELSE fj_j END)"
        body = _spark_json_value(j, dtype, options, 0)
        kind = "ARRAY" if dtype.this == _T.ARRAY else "OBJECT"
        bad = f"{j} IS NULL OR json_type({j}) <> '{kind}' OR NOT {_spark_json_clean(j, dtype, options, 0)}"
    else:
        raise ValueError(f"from_json reads a STRUCT, ARRAY or MAP schema, as Spark does, not {dtype.sql('spark')}, "
                         "so nothing ran. Use a STRUCT, ARRAY or MAP schema, such as STRUCT<v: INT>.")
    if failfast:
        body = f"CASE WHEN {bad} THEN ERROR({_sql_string(_FAILFAST)}) ELSE {body} END"
    template = ("(LIST_TRANSFORM([CAST(fj_arg0 AS VARCHAR)], fj_t -> CASE WHEN fj_t IS NULL OR TRIM(fj_t) = '' THEN NULL "
                f"ELSE (LIST_TRANSFORM([TRY_CAST(fj_t AS JSON)], fj_j -> {body}))[1] END))[1]")
    return f"CAST({template} AS {duckdb_sql(dtype)})", dtype


# str_to_map(text, pairDelim, keyValueDelim): both delimiters are regular expressions, as in Spark;
# each pair splits at its first key-value delimiter, and a pair without one is a key with NULL.
_STR_TO_MAP = ("(LIST_TRANSFORM([{'s': CAST(fj_arg0 AS VARCHAR), 'p': CAST(fj_arg1 AS VARCHAR), "
               "'k': CAST(fj_arg2 AS VARCHAR)}], fj_m -> CASE WHEN fj_m.s IS NULL OR fj_m.p IS NULL OR fj_m.k IS NULL "
               "THEN NULL ELSE MAP_FROM_ENTRIES(LIST_TRANSFORM(STRING_SPLIT_REGEX(fj_m.s, fj_m.p), fj_q -> "
               "{'k': CASE WHEN REGEXP_MATCHES(fj_q, fj_m.k) THEN REGEXP_EXTRACT(fj_q, '(?s)^(.*?)(?:' || fj_m.k || ')', 1) "
               "ELSE fj_q END, 'v': CASE WHEN REGEXP_MATCHES(fj_q, fj_m.k) "
               "THEN REGEXP_REPLACE(fj_q, '(?s)^.*?(?:' || fj_m.k || ')', '') END})) END))[1]")


def _with_args(template: str, args: list[exp.Expression], copy: bool = True) -> exp.Expression:
    """``template`` read as DuckDB SQL, with the person's own argument nodes put in place of fj_arg0,
    fj_arg1... Each argument sits outside every lambda in the template, so no name in it can be taken
    for one of the template's, and it is still rewritten by the later passes. ``copy`` False: each
    argument's first place takes the node itself, for a caller that drops the node it came from."""
    tree = cast(exp.Expression, sqlglot.parse_one(template, read="duckdb"))
    placed: set[int] = set()
    for column in list(tree.find_all(exp.Column)):
        if column.name.startswith("fj_arg") and not column.table:
            i = int(column.name[6:])
            column.replace(args[i] if not copy and i not in placed else args[i].copy())
            placed.add(i)
    return tree


# Casts to a whole-number type (EA-003). DuckDB rounds a fraction (3.7 -> 4) where Spark truncates (3), and
# reads text such as '1.9' and '1e2' that Spark reads differently, so these casts are written out:
# whole-number values cast as they are; a DOUBLE or FLOAT is truncated; text is read as Spark reads it (spaces trimmed, then digits, and
# with Spark's CAST with ANSI off a fraction that is dropped; anything else is NULL, or an error for
# Databricks SQL's ANSI CAST); a number DuckDB writes in plain digits keeps its whole part; anything else
# (a number in exponent form, which is whole or below 0.0001, or a boolean) is DuckDB's own cast.
_INT_CASTS = {exp.DataType.Type.TINYINT: ("TINYINT", "TINYINT"), exp.DataType.Type.SMALLINT: ("SMALLINT", "SMALLINT"),
              exp.DataType.Type.INT: ("INTEGER", "INT"), exp.DataType.Type.BIGINT: ("BIGINT", "BIGINT")}
_WHOLE_TYPES = ("'TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'HUGEINT', 'UTINYINT', 'USMALLINT', 'UINTEGER', "
                "'UBIGINT', 'UHUGEINT'")
_TIMESTAMP_TYPES = "'TIMESTAMP', 'TIMESTAMP WITH TIME ZONE', 'TIMESTAMP_S', 'TIMESTAMP_MS', 'TIMESTAMP_NS'"
_EPOCH_LIMIT = "9.2e12"  # about the seconds a DuckDB timestamp reaches either side of 1970 (year 294247)
_TIMESTAMP_CASTS = (exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.TIMESTAMPLTZ,
                    exp.DataType.Type.TIMESTAMPNTZ)
_TEXT_CASTS = (exp.DataType.Type.TEXT, exp.DataType.Type.VARCHAR)
_PLAIN_NUMBER = r"^\s*([+-]?[0-9]+)(\.[0-9]*)?\s*$"
_WHOLE_NUMBER = r"^\s*([+-]?[0-9]+)\s*$"
_BD = "'BD'"  # Spark's suffix for a decimal literal
_WHOLE_PART = r"^\s*([+-]?[0-9]+)"  # a decimal's digits before its point, as DuckDB writes it


def spark_integer_cast(value: str, duck_type: str, spark_type: str, mode: str) -> str:
    """DuckDB SQL casting ``value`` (DuckDB SQL) to a whole-number type as Spark does. ``mode`` is
    "legacy" (Spark's CAST with ANSI off), "try" (try_cast: ANSI rules, NULL when it can't) or "ansi"
    (Databricks SQL's CAST, which stops on text that isn't a whole number)."""
    text = f"CAST({value} AS VARCHAR)"
    cast_ = "CAST" if mode == "ansi" else "TRY_CAST"
    if mode == "ansi":
        message = (f"'[CAST_INVALID_INPUT] The value ''' || left({text}, 200) || ''' of the type \"STRING\" cannot be cast to "
                   f"\"{spark_type}\" because it is malformed. Use try_cast to tolerate malformed input and return "
                   "NULL instead.'")
        string = (f"CASE WHEN regexp_matches({text}, '{_WHOLE_NUMBER}') THEN CAST(regexp_extract({text}, "
                  f"'{_WHOLE_NUMBER}', 1) AS {duck_type}) ELSE ERROR({message}) END")
    else:
        if mode == "legacy":  # '.5' and '-.5' are 0 too, as Spark's UTF8String.toInt reads them
            from .spark_text_compare import whole_text
            string = whole_text(value, duck_type)
        else:
            string = f"TRY_CAST(NULLIF(regexp_extract({text}, '{_WHOLE_NUMBER}', 1), '') AS {duck_type})"
    # A timestamp is its seconds since 1970 (UTC), rounded down, as in Spark (EA-014); DuckDB has no such
    # cast. It is read through text, so the CASE binds whatever the value's type.
    seconds = f"floor(epoch(TRY_CAST({text} AS TIMESTAMPTZ)))"
    if mode == "legacy":  # a number that doesn't fit wraps around or saturates, as Java's casts do (_java_narrowed)
        whole = _java_narrowed(f"TRY_CAST({value} AS HUGEINT)", duck_type)
        stamp = _java_narrowed(f"TRY_CAST({seconds} AS HUGEINT)", duck_type)
        double = _java_narrowed(f"TRY_CAST({value} AS DOUBLE)", duck_type, from_double=True)
        whole_part = f"TRY_CAST(regexp_extract({text}, '{_WHOLE_PART}', 1) AS HUGEINT)"
        decimal = (f"WHEN typeof({value}) LIKE 'DECIMAL%' THEN "
                   f"{_java_narrowed(whole_part, duck_type)} ")
    else:
        whole = f"{cast_}({value} AS {duck_type})"
        stamp = f"{cast_}({seconds} AS {duck_type})"
        double = f"{cast_}(trunc(TRY_CAST({value} AS DOUBLE)) AS {duck_type})"
        # a decimal is cut toward zero, as Spark's Decimal.toLong does, where DuckDB's cast rounds (WR-193)
        whole_part = f"TRY_CAST(regexp_extract({text}, '{_WHOLE_PART}', 1) AS HUGEINT)"
        decimal = f"WHEN typeof({value}) LIKE 'DECIMAL%' THEN TRY_CAST({whole_part} AS {duck_type}) "
        if mode == "ansi":
            double, decimal = _ansi_overflow(value, whole_part, duck_type, spark_type)
    return (f"CASE WHEN typeof({value}) IN ({_WHOLE_TYPES}) THEN {whole} "
            f"WHEN typeof({value}) IN ({_TIMESTAMP_TYPES}) THEN {stamp} "
            f"WHEN typeof({value}) IN ('DOUBLE', 'FLOAT') THEN {double} "
            f"{decimal}"
            f"WHEN typeof({value}) = 'VARCHAR' THEN {string} "
            f"WHEN regexp_matches({text}, '{_PLAIN_NUMBER}') THEN {cast_}(regexp_extract({text}, '{_PLAIN_NUMBER}', 1) "
            f"AS {duck_type}) ELSE {cast_}({value} AS {duck_type}) END")


def _ansi_overflow(value: str, whole_part: str, duck_type: str, spark_type: str) -> tuple[str, str]:
    """DuckDB SQL for Databricks SQL's CAST (ANSI on) of a DOUBLE or FLOAT ``value``, and the WHEN branch for a
    DECIMAL one (its ``whole_part``, a HUGEINT), to a whole-number type (WR-193). Each is cut toward zero; one past
    the type's range stops with Spark's CAST_OVERFLOW, naming the value as Spark's toSQLValue does (checked against
    Spark 3.5.3 and 4.0.1): 1.0E20D, NaN, -Infinity, 1.0E10 (a float), 99999.5BD. DuckDB's own error named only the cut (for a decimal,
    rounded) value, and no class. A double is in range as Spark checks it, floor(x) <= max and ceil(x) >= min in
    doubles, so a BIGINT takes up to 2^63, which Java's d2l saturates to its largest value. Inside the range each
    TRY_CAST can't fail; it is TRY_ because DuckDB may work out a constant's branch before its CASE picks one."""
    bits = _WIDTHS[duck_type]
    high, low = 2 ** (bits - 1) - 1, -(2 ** (bits - 1))

    def stop(shown: str) -> str:
        return (f"ERROR('[CAST_OVERFLOW] The value ' || {shown} || ' of the type \"' || typeof({value}) || '\" cannot "
                f"be cast to \"{spark_type}\" due to an overflow. Use try_cast to tolerate overflow and return NULL "
                "instead.')")
    number = f"TRY_CAST({value} AS DOUBLE)"
    # one Java text for both: a float's shortest digits that read back as the same float (Float.toString: 1.5E10,
    # where DuckDB writes 15000000512.0), read as a double, whose Java text is those digits
    shortest = ", ".join(f"printf('%.{n}e', CAST(kf_f AS DOUBLE))" for n in range(9))
    digits = (f"CASE WHEN typeof({value}) = 'FLOAT' THEN TRY_CAST((LIST_TRANSFORM([TRY_CAST({value} AS FLOAT)], "
              f"lambda kf_f: list_filter([{shortest}], lambda kf_t: TRY_CAST(kf_t AS FLOAT) = kf_f)[1]))[1] AS "
              f"DOUBLE) ELSE {number} END")
    as_java = f"(LIST_TRANSFORM([{digits}], lambda kf_j: {spark_builtins_sql.java_double_text('kf_j', kind='DOUBLE')}))[1]"
    # Java's text once (it is long): a finite double's is followed by D; a float's, NaN and an infinity are bare
    shown = (f"{as_java} || CASE WHEN typeof({value}) = 'FLOAT' OR isnan({number}) OR isinf({number}) THEN '' "
             "ELSE 'D' END")
    whole = (f"CASE WHEN {number} >= {float(high)!r} THEN {high} ELSE TRY_CAST(trunc({number}) AS {duck_type}) END"
             if bits == 64 else f"TRY_CAST(trunc({number}) AS {duck_type})")
    # floor(x) <= max and ceil(x) >= min, without floor and ceil (a rewrite read again takes them as Spark's, which
    # give a BIGINT), and with bounds written as doubles (2147483648.0 is a DECIMAL, which a double is compared
    # with as a decimal). NaN is past both, as DuckDB orders it; a double just under 2^63 + 1 is 2^63.
    below, above = (float(high + 1), float(low - 1)) if bits < 64 else (float(2 ** 63), float(-(2 ** 63)))
    inside = (f"{number} < {below!r} AND {number} > {above!r}" if bits < 64
              else f"{number} <= {below!r} AND {number} >= {above!r}")
    double = f"CASE WHEN {inside} THEN {whole} ELSE {stop(shown)} END"
    decimal = (f"WHEN typeof({value}) LIKE 'DECIMAL%' THEN CASE WHEN {whole_part} BETWEEN {low} AND {high} "
               f"THEN TRY_CAST({whole_part} AS {duck_type}) ELSE {stop(f'CAST({value} AS VARCHAR) || {_BD}')} END ")
    return double, decimal


# Text written with an exponent (6E-7, -1.50e3), as Java's BigDecimal reads it: sign, whole digits, fraction
# digits and the power of ten, spaces around it trimmed.
_EXPONENT_NUMBER = r"^\s*([+-]?)([0-9]*)\.?([0-9]*)[eE]([+-]?[0-9]+)\s*$"
_EXPONENT_PARTS = "['sign', 'whole', 'fraction', 'power']"
# Any number Java's BigDecimal reads: digits with a point anywhere (5., .5), then an optional exponent.
_ANY_NUMBER = r"^\s*[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?\s*$"
# Java's BigDecimal keeps its scale (minus the power of ten) in an int; past it, the text can't be read
_SCALE_PAST_INT = "NOT ({power} BETWEEN -2147483647 AND 2147483648)"


def _plain_digits(parts: str, scale: int) -> str:
    """DuckDB SQL for the number ``parts`` (a struct from _EXPONENT_PARTS) as plain digits, which DuckDB's
    cast reads exactly. NULL with no digits, a power past an INT or a scale past one (Java's BigDecimal stops:
    '1e-2147483648'), or more than 38 whole digits (Spark's fromString gives NULL past 38, counting a zero's
    as precision minus scale: '0e39' has 40). A value whose first digit comes after ``scale`` + 1 places rounds
    to 0, half up, so it is written as 0, which keeps the zeros written to at most 39."""
    digits = f"ltrim({parts}.whole || {parts}.fraction, '0')"
    power = f"(TRY_CAST({parts}.power AS INTEGER) - length({parts}.fraction))"
    after = f"(-{power})"  # digits after the point
    return (f"CASE WHEN {parts}.whole || {parts}.fraction = '' OR {power} IS NULL OR {_SCALE_PAST_INT.format(power=power)} "
            f"THEN NULL WHEN {digits} = '' THEN CASE WHEN {power} > 37 THEN NULL ELSE '0' END "
            f"WHEN length({digits}) + {power} > 38 THEN NULL "
            f"WHEN {power} >= 0 THEN {parts}.sign || {digits} || repeat('0', LEAST({power}, 38)) "
            f"WHEN {after} - length({digits}) > {scale} THEN '0' "
            f"WHEN {after} >= length({digits}) THEN {parts}.sign || '0.' "
            f"|| repeat('0', LEAST({after} - length({digits}), 39)) || {digits} "
            f"ELSE {parts}.sign || left({digits}, length({digits}) - {after}) || '.' || right({digits}, {after}) END")


def _stamp_seconds(value: str) -> str:
    """DuckDB SQL for the timestamp ``value``'s seconds since 1970 (UTC) as a DOUBLE, with the microseconds as a
    fraction, as Spark's Cast reads a timestamp as a number. Read through text, so a CASE arm binds whatever the
    value's type."""
    return f"(CAST(epoch_us(TRY_CAST(CAST({value} AS VARCHAR) AS TIMESTAMPTZ)) AS DOUBLE) / 1000000.0)"


def spark_decimal_cast(value: str, precision: int, scale: int, mode: str) -> str:
    """DuckDB SQL casting ``value`` to DECIMAL(precision, scale) as Spark does (WR-158). Text with an
    exponent is read exactly, as Java's BigDecimal reads it, then rounded half up: DuckDB's own cast gave
    NULL for '6E-7' as DECIMAL(7,7) and 0.01 for '6e-7' as DECIMAL(10,2), where Spark gives 0.0000006 and
    0.00. Text that doesn't fit is NULL ("legacy", "try"); with "ansi" (Databricks SQL's CAST) it stops with
    Spark's NUMERIC_VALUE_OUT_OF_RANGE, and text that isn't a number with CAST_INVALID_INPUT. A double or
    float is read the same way from its Double.toString text, as Spark's Cast does (BigDecimal.valueOf,
    WR-162): 1.005D as DECIMAL(10,2) is 1.01, where DuckDB's cast of the binary value gave 1.00; NaN and
    Infinity are NULL. Any other value is DuckDB's own cast. ``value`` is written several times: callers
    pass a column, a literal or a lambda's name."""
    duck = f"DECIMAL({precision}, {scale})"
    string = _decimal_text_read(f"CAST({value} AS VARCHAR)", precision, scale, mode, number=False)
    java = spark_builtins_sql.java_double_text(f"TRY_CAST({value} AS DOUBLE)", kind="DOUBLE")
    # the double's text is bound once: the read names it many times
    double = (f"CASE WHEN NOT isfinite(TRY_CAST({value} AS DOUBLE)) THEN NULL ELSE (LIST_TRANSFORM([{java}], "
              f"lambda kf_dt: {_decimal_text_read('kf_dt', precision, scale, mode, number=True)}))[1] END")
    other = f"CAST({value} AS {duck})" if mode == "ansi" else f"TRY_CAST({value} AS {duck})"
    # a timestamp is its seconds as a double, read as that double is (Spark's Cast; DuckDB gave NULL, WR-1059)
    stamp = (f"(LIST_TRANSFORM([{_stamp_seconds(value)}], lambda kf_ts: "
             f"{_decimal_text_read(spark_builtins_sql.java_double_text('kf_ts', kind='DOUBLE'), precision, scale, mode, number=True)}))[1]")
    return (f"CASE WHEN typeof({value}) = 'VARCHAR' THEN {string} "
            f"WHEN typeof({value}) IN ('DOUBLE', 'FLOAT') THEN {double} "
            f"WHEN typeof({value}) IN ({_TIMESTAMP_TYPES}) THEN {stamp} ELSE {other} END")


def _decimal_text_read(text: str, precision: int, scale: int, mode: str, number: bool) -> str:
    """DuckDB SQL reading the VARCHAR ``text`` as Java's BigDecimal, cast to DECIMAL(precision, scale) as
    spark_decimal_cast describes. ``number``: the text is a double's, which Spark doesn't read through
    Decimal.fromString, so with "ansi" a value that doesn't fit is NUMERIC_VALUE_OUT_OF_RANGE whatever
    its digits (changePrecision), shown as toPlainString, its whole digits written out past 38."""
    duck = f"DECIMAL({precision}, {scale})"
    plain = (f"(LIST_TRANSFORM([regexp_extract({text}, '{_EXPONENT_NUMBER}', {_EXPONENT_PARTS})], "
             f"lambda kf_e: CASE WHEN regexp_matches({text}, '{_EXPONENT_NUMBER}') THEN {_plain_digits('kf_e', scale)} "
             f"ELSE {text} END))[1]")
    if mode != "ansi":
        return f"TRY_CAST({plain} AS {duck})"
    shown = f"left({text}, 200)"
    # Spark shows the value it read as Java's toPlainString: no '+', no leading zeros, 0 before a point
    plain_shown = (r"regexp_replace(regexp_replace(regexp_replace(trim(kf_n.p), '^\+', ''), "
                   r"'^(-?)0+([0-9])', '\1\2'), '^(-?)\.', '\10.')")
    if number:
        # past 38 whole digits a double's text has an exponent (1.0E39): its digits, then zeros to the point
        mantissa = f"split_part({text}, 'E', 1)"
        whole = (f"replace({mantissa}, '.', '') || repeat('0', TRY_CAST(split_part({text}, 'E', 2) AS INTEGER) "
                 f"- length(split_part({mantissa}, '.', 2)))")
        plain_shown = f"COALESCE({plain_shown}, {whole})"
    out_of_range = ("'[NUMERIC_VALUE_OUT_OF_RANGE] ' || left(" + plain_shown + ", 200) || ' cannot be represented "
                    f"as Decimal({precision}, {scale}). If necessary set \"spark.sql.ansi.enabled\" to \"false\" to "
                    "bypass this error, and return NULL instead.'")
    if number:
        return (f"(LIST_TRANSFORM([{{'p': {plain}, 'n': TRY_CAST({plain} AS {duck})}}], lambda kf_n: CASE "
                f"WHEN kf_n.n IS NOT NULL THEN kf_n.n ELSE ERROR({out_of_range}) END))[1]")
    too_long = ("'[NUMERIC_OUT_OF_SUPPORTED_RANGE] The value ' || " + shown + " || ' cannot be interpreted as a "
                "numeric since it has more than 38 digits.'")
    malformed = ("'[CAST_INVALID_INPUT] The value ''' || " + shown + " || ''' of the type \"STRING\" cannot be "
                 f"cast to \"DECIMAL({precision},{scale})\" because it is malformed. Use try_cast to tolerate "
                 "malformed input and return NULL instead.'")
    exponent = f"regexp_matches({text}, '{_EXPONENT_NUMBER}')"
    power = f"TRY_CAST(regexp_extract({text}, '{_EXPONENT_NUMBER}', 4) AS INTEGER)"
    fraction = f"length(regexp_extract({text}, '{_EXPONENT_NUMBER}', 3))"
    whole = rf"ltrim(regexp_extract({text}, '^\s*[+-]?([0-9]*)', 1), '0')"
    # fromStringANSI: Java's BigDecimal can't read it (a power or scale past an INT too) -> CAST_INVALID_INPUT; more
    # than 38 whole digits -> NUMERIC_OUT_OF_SUPPORTED_RANGE; read but not fitting the type -> NUMERIC_VALUE_OUT_OF_RANGE
    return (f"(LIST_TRANSFORM([{{'p': {plain}, 'n': TRY_CAST({plain} AS {duck})}}], lambda kf_n: CASE "
            f"WHEN kf_n.n IS NOT NULL THEN kf_n.n "
            f"WHEN NOT regexp_matches({text}, '{_ANY_NUMBER}') OR ({exponent} AND ({power} IS NULL OR "
            f"{_SCALE_PAST_INT.format(power=f'({power} - {fraction})')})) "
            f"THEN ERROR({malformed}) "
            f"WHEN kf_n.p IS NULL OR (NOT {exponent} AND length({whole}) > 38) THEN ERROR({too_long}) "
            f"ELSE ERROR({out_of_range}) END))[1]")


def _decimal_target(to: exp.DataType) -> tuple[int, int] | None:
    """(precision, scale) of a DECIMAL cast's type, as Spark reads DECIMAL, DECIMAL(p) and DECIMAL(p, s)."""
    params = [str(p.this.this) if isinstance(p.this, exp.Literal) else "" for p in to.expressions]
    if len(params) > 2 or not all(p.isdigit() for p in params):
        return None
    precision, scale = (int(params[0]) if params else 10), (int(params[1]) if len(params) == 2 else 0)
    return (precision, scale) if 0 < precision <= 38 and scale <= precision else None


def _may_be_text(node: exp.Expr) -> bool:
    """Not plainly a decimal or whole number: text, a double or float (Spark reads both as Java's BigDecimal
    reads their text, WR-158 and WR-162), or a value whose type isn't plain here. A number literal without
    an exponent, or a cast to anything but text or a double, can't be either."""
    node = node.unnest()
    if isinstance(node, exp.Literal):
        return node.is_string or "e" in node.this.lower()  # 1e3 is a DOUBLE in Spark
    if isinstance(node, exp.Neg):
        return _may_be_text(node.this)
    if isinstance(node, (exp.Cast, exp.TryCast)) and isinstance(node.to, exp.DataType):
        return node.to.this in _TEXT_CASTS + _FLOAT_CASTS
    return True


_WIDTHS = {"TINYINT": 8, "SMALLINT": 16, "INTEGER": 32, "BIGINT": 64}


_DOUBLE_CASTS = {exp.DataType.Type.DOUBLE: "DOUBLE", exp.DataType.Type.FLOAT: "FLOAT"}


# Spark trims the bytes up to space and DEL from both ends of text it casts to a boolean (UTF8String.trimAll),
# so ' true' is true; DuckDB's cast reads it as no boolean (WR-975). RE2's [:cntrl:] is 0x00-0x1F and 0x7F.
_SPARK_BOOLEAN_PAD = re.compile(r"^[\x00-\x20\x7f]+|[\x00-\x20\x7f]+$")
_BOOLEAN_WORDS = ("true", "t", "yes", "y", "1", "false", "f", "no", "n", "0")


_BINARY_BOOLEAN = ("'[DATATYPE_MISMATCH.CAST_WITHOUT_SUGGESTION] A binary value cannot be cast to a boolean, in Spark "
                   "too, so nothing ran. Compare its bytes instead, for example b = X''01''.'")  # BINARY_BOOLEAN in SQL


def spark_boolean_cast(value: str, mode: str, refuse_binary: bool = True) -> str:
    """CAST(value AS BOOLEAN) as Spark casts text: trimmed first. Text that is still no boolean goes to the
    cast as written, so an error names the value as Spark does; binary is refused by name, as Spark refuses it
    in every mode (WR-977), except inside try(), where DuckDB 2 refuses an ERROR(); anything else is DuckDB's
    cast."""
    cast = "CAST" if mode == "ansi" else "TRY_CAST"
    binary = f"WHEN typeof({value}) = 'BLOB' THEN ERROR({_BINARY_BOOLEAN}) " if refuse_binary else ""
    # a timestamp is true unless it is 1970-01-01 00:00:00 UTC, as Spark's Cast with ANSI off gives (WR-1059)
    stamp = (f"WHEN typeof({value}) IN ({_TIMESTAMP_TYPES}) THEN "
             f"epoch_us(TRY_CAST(CAST({value} AS VARCHAR) AS TIMESTAMPTZ)) <> 0 ")
    return (f"CASE WHEN typeof({value}) = 'VARCHAR' THEN COALESCE(TRY_CAST(regexp_replace(CAST({value} AS VARCHAR), "
            f"'^[[:cntrl:] ]+|[[:cntrl:] ]+$', '', 'g') AS BOOLEAN), {cast}({value} AS BOOLEAN)) "
            f"{binary}{stamp}ELSE {cast}({value} AS BOOLEAN) END")


def _text_to_boolean(source: Any, to: Any, kinds: tuple[Any, ...] | None = None) -> bool:
    """Whether a cast from ``source`` (a type) to ``to`` reads text (or a type of ``kinds``) as a boolean somewhere
    inside an array, map or struct, with the two shapes alike (Spark casts a struct field by field, in order)."""
    if not isinstance(source, exp.DataType) or not isinstance(to, exp.DataType):
        return False
    if to.this == exp.DataType.Type.BOOLEAN:
        return source.this in (kinds or _TEXT_CASTS)
    if to.this != source.this or to.this not in _NESTED_CASTS or len(to.expressions) != len(source.expressions):
        return False
    return any(_text_to_boolean(_part_type(s), _part_type(t), kinds)
               for s, t in zip(source.expressions, to.expressions, strict=True))


def text_key_to_boolean(source: Any, to: Any) -> bool:
    """Whether a cast from ``source`` to ``to`` reads a map's text keys as booleans, at any depth: Spark refuses it
    with ANSI off and in try_cast, since a key that isn't a boolean would be NULL (Cast.canCast's forceNullable,
    WR-977). Only a key that is text itself: forceNullable is false for an array or a struct of text, so
    MAP<ARRAY<STRING>, INT> to MAP<ARRAY<BOOLEAN>, INT> casts (WR-979)."""
    if not isinstance(source, exp.DataType) or not isinstance(to, exp.DataType) or to.this != source.this \
            or to.this not in _NESTED_CASTS or len(to.expressions) != len(source.expressions):
        return False
    key, to_key = source.expressions[0], to.expressions[0]
    if to.this == exp.DataType.Type.MAP and isinstance(key, exp.DataType) and isinstance(to_key, exp.DataType) \
            and to_key.this == exp.DataType.Type.BOOLEAN and key.this in _TEXT_CASTS:
        return True
    return any(text_key_to_boolean(_part_type(s), _part_type(t))
               for s, t in zip(source.expressions, to.expressions, strict=True))


BINARY_BOOLEAN = ("[DATATYPE_MISMATCH.CAST_WITHOUT_SUGGESTION] A binary value cannot be cast to a boolean, in Spark "
                  "too, so nothing ran. Compare its bytes instead, for example b = X'01'.")
TEXT_KEY_BOOLEAN = ("[DATATYPE_MISMATCH.CAST_WITHOUT_SUGGESTION] A map's text keys cannot be cast to booleans here, "
                    "in Spark too, since a key that isn't a boolean would be NULL, so nothing ran. Cast the keys with "
                    "map_from_arrays(transform(map_keys(m), k -> CAST(k AS BOOLEAN)), map_values(m)).")


_NESTED_CASTS = (exp.DataType.Type.ARRAY, exp.DataType.Type.MAP, exp.DataType.Type.STRUCT)


def _part_type(part: Any) -> Any:
    """An element's, key's or value's type, or a struct field's (a ColumnDef's kind)."""
    return part.args.get("kind") if isinstance(part, exp.ColumnDef) else part


def spark_nested_boolean_cast(value: str, source: exp.DataType, to: exp.DataType, mode: str, depth: int = 0,
                              refuse_binary: bool = True) -> str:
    """CAST(value AS ARRAY<BOOLEAN>), a map's or a struct's, as Spark casts each text part: trimmed first
    (spark_boolean_cast, WR-977). Parts that read no text as a boolean keep DuckDB's cast; a struct is read
    field by field in order and takes the target's field names."""
    if to.this == exp.DataType.Type.BOOLEAN:
        return spark_boolean_cast(value, mode, refuse_binary)
    if not _text_to_boolean(source, to):
        return f"CAST({value} AS {duckdb_sql(to)})"
    x = f"kf_bool{depth}"
    if to.this == exp.DataType.Type.ARRAY:
        body = spark_nested_boolean_cast(x, source.expressions[0], to.expressions[0], mode, depth + 1, refuse_binary)
        return f"LIST_TRANSFORM({value}, {x} -> {body})"
    if to.this == exp.DataType.Type.MAP:
        key = spark_nested_boolean_cast(f"{x}.key", source.expressions[0], to.expressions[0], mode, depth + 1, refuse_binary)
        held = spark_nested_boolean_cast(f"{x}.value", source.expressions[1], to.expressions[1], mode, depth + 1, refuse_binary)
        return f"MAP_FROM_ENTRIES(LIST_TRANSFORM(MAP_ENTRIES({value}), {x} -> {{'key': {key}, 'value': {held}}}))"
    fields = []
    for s, t in zip(source.expressions, to.expressions, strict=True):
        name = s.name.replace("'", "''")
        part = spark_nested_boolean_cast(f"struct_extract({x}, '{name}')", _part_type(s), _part_type(t), mode,
                                         depth + 1, refuse_binary)
        fields.append(f"'{t.name.replace(chr(39), chr(39) * 2)}': {part}")
    # the struct is read once, through a one-element list, so a struct inside a struct doesn't repeat its path
    return (f"LIST_EXTRACT(LIST_TRANSFORM([{value}], {x} -> CASE WHEN {x} IS NULL THEN NULL "
            f"ELSE {{{', '.join(fields)}}} END), 1)")


_JAVA_DOUBLE = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_JAVA_HEX_DOUBLE = re.compile(r"[+-]?0[xX](?:[0-9a-fA-F]+\.?[0-9a-fA-F]*|\.[0-9a-fA-F]+)[pP][+-]?[0-9]+")


def java_double_literal(text: str) -> str | None:
    """Text written in the query, read as spark_double_cast reads it: the text DuckDB's cast reads as the same
    number, None for text that isn't a number, or "" for a hexadecimal double past what this PC reads (left to
    spark_double_cast, which refuses it by name as the query runs)."""
    trimmed = re.sub(r"^[\x00-\x20]+|[\x00-\x20]+$", "", text)
    lowered = trimmed.lower()
    if lowered in ("inf", "+inf", "infinity", "+infinity"):
        return "Infinity"
    if lowered in ("-inf", "-infinity"):
        return "-Infinity"
    if lowered == "nan" or trimmed in ("+NaN", "-NaN"):
        return "NaN"
    number = trimmed[:-1] if trimmed[-1:] in ("d", "D", "f", "F") else trimmed
    if _JAVA_DOUBLE.fullmatch(number):
        return number
    if _JAVA_HEX_DOUBLE.fullmatch(number):
        return ""  # its digits and exponent are checked where the SQL reads it
    return None


def spark_double_cast(value: str, duck_type: str, mode: str, float_from_double: bool = False) -> str:
    """DuckDB SQL casting ``value`` to a DOUBLE or FLOAT as Spark does: text as Java's Double.parseDouble reads it
    (spark_text_compare.double_text), so '1.5d', ' 1.5 ' and '0x1p3' are numbers and '1_000' is NULL; DuckDB gave
    NULL for '1.5d' and 1000 for '1_000'. ``mode`` is as for spark_integer_cast: text that isn't a number is NULL,
    or with "ansi" (Databricks SQL's CAST) an error. Any other type keeps DuckDB's own cast, but with
    ``float_from_double`` a DOUBLE cast to a FLOAT is +-Infinity past FLOAT's range, as Java's d2f gives (WR-931)."""
    from .spark_text_compare import double_text
    invalid = "NULL"
    if mode == "ansi":
        invalid = ("CAST(ERROR('[CAST_INVALID_INPUT] The value ''' || left(kf_dbl, 200) || ''' of the type \"STRING\" "
                   f"cannot be cast to \"{duck_type}\" because it is malformed. Use try_cast to tolerate malformed "
                   f"input and return NULL instead.') AS {duck_type})")
    cast_ = "CAST" if mode == "ansi" else "TRY_CAST"
    other = spark_float_cast(value, mode) if float_from_double else f"{cast_}({value} AS {duck_type})"
    # a timestamp is its seconds since 1970 (WR-1059; the SQL path writes it in _timestamp_seconds)
    stamp = f"WHEN typeof({value}) IN ({_TIMESTAMP_TYPES}) THEN CAST({_stamp_seconds(value)} AS {duck_type}) "
    return (f"CASE WHEN typeof({value}) = 'VARCHAR' THEN {double_text(value, duck_type, invalid)} "
            f"{stamp}ELSE {other} END")


def _java_narrowed(number: str, duck_type: str, from_double: bool = False) -> str:
    """DuckDB SQL for ``number`` (a HUGEINT, or a DOUBLE with ``from_double``) cast to ``duck_type`` as
    Spark's CAST does with ANSI mode off, which is Java's: a whole number keeps its low bits, so
    CAST(2147483648L AS INT) is -2147483648 (Spark's ANSI compliance page); a double is cut to a whole
    number, NaN is 0, and one past the range is the nearest end (Java's d2i and d2l), and for a
    tinyint or smallint that int then keeps its low bits."""
    bits = _WIDTHS[duck_type]
    if from_double:
        top = 64 if bits == 64 else 32
        high, low = f"{2 ** (top - 1) - 1}", f"-{2 ** (top - 1)}"
        # the double bound once, so a nested floor or ceil grows linearly (each was written four times)
        number = (f"(LIST_TRANSFORM([{number}], lambda kf_jd: CASE WHEN isnan(kf_jd) THEN 0 WHEN kf_jd >= {high}.0 "
                  f"THEN {high} WHEN kf_jd <= {low}.0 THEN {low} ELSE CAST(trunc(kf_jd) AS HUGEINT) END))[1]")
    half, size = 2 ** (bits - 1), 2 ** bits
    return f"CAST(((CAST({number} AS HUGEINT) + {half}) % {size} + {size}) % {size} - {half} AS {duck_type})"


# Text Spark reads as a timestamp that DuckDB's cast doesn't (DateTimeUtils.stringToTimestamp, WR-939): a year or a
# year and month alone ('2024', '2024-02' is its first day), an hour with no minutes ('2024-02-01 10'), a leading
# '+' on the year, and spaces or control characters around it
_TEXT_YEAR_MONTH = re.compile(r"\+?([0-9]{4})(?:-([0-9]{1,2}))?")
_TEXT_HOUR = re.compile(r"\+?([0-9]{4}-[0-9]{1,2}-[0-9]{1,2})[ T]([0-9]{1,2})")
_TEXT_EDGES = r"^[\x00-\x20]+|[\x00-\x20]+$"
# 'infinity', '-infinity' and 'epoch' are dates and timestamps to DuckDB's cast (9999-12-31, 0001-01-01, 1970-01-01),
# where Spark's cast of a column's text gives NULL (WR-1315; a literal 'epoch' is folded to 1970-01-01 in Spark too)
_INFINITY_WORDS = "'infinity', '-infinity', 'epoch'"


def spark_stamp_text(text: str) -> str | None:
    """``text`` written the way DuckDB's cast reads the timestamp Spark reads in it, or None when DuckDB already
    reads it as Spark does (or neither reads it)."""
    trimmed = re.sub(_TEXT_EDGES, "", text)
    if m := _TEXT_YEAR_MONTH.fullmatch(trimmed):
        return f"{m[1]}-{int(m[2] or 1):02d}-01"
    if m := _TEXT_HOUR.fullmatch(trimmed):
        return f"{m[1]} {m[2]}:00"
    trimmed = trimmed[1:] if re.match(r"\+[0-9]{4}-", trimmed) else trimmed
    return trimmed if trimmed != text else None


def spark_date_text(text: str) -> str | None:
    """``text`` written the way DuckDB's cast reads the date Spark reads in it (a year or a year and month alone,
    spaces around it, a '+' before the year), or None when it needs no change."""
    trimmed = re.sub(_TEXT_EDGES, "", text)
    if m := _TEXT_YEAR_MONTH.fullmatch(trimmed):
        return f"{m[1]}-{int(m[2] or 1):02d}-01"
    trimmed = trimmed[1:] if re.match(r"\+[0-9]{4}-", trimmed) else trimmed
    return trimmed if trimmed != text else None


def spark_stamp_text_sql(value: str) -> str:
    """spark_stamp_text in DuckDB SQL, for text that is only known as the query runs."""
    trimmed = f"regexp_replace(CAST({value} AS VARCHAR), '{_TEXT_EDGES}', '', 'g')"
    year_month = _TEXT_YEAR_MONTH.pattern
    hour = _TEXT_HOUR.pattern
    return (f"(LIST_TRANSFORM([{trimmed}], lambda kf_tt: CASE "
            f"WHEN lower(kf_tt) IN ({_INFINITY_WORDS}) THEN NULL "  # DuckDB's own words, not Spark's (WR-1315)
            f"WHEN regexp_full_match(kf_tt, '{year_month}') THEN regexp_extract(kf_tt, '{year_month}', 1) || '-' || "
            f"lpad(COALESCE(NULLIF(regexp_extract(kf_tt, '{year_month}', 2), ''), '1'), 2, '0') || '-01' "
            f"WHEN regexp_full_match(kf_tt, '{hour}') THEN regexp_extract(kf_tt, '{hour}', 1) || ' ' || "
            f"regexp_extract(kf_tt, '{hour}', 2) || ':00' "
            f"WHEN regexp_matches(kf_tt, '^\\+[0-9]{{4}}-') THEN substr(kf_tt, 2) ELSE kf_tt END))[1]")


def spark_ansi_date_cast(value: str, stop: bool = True) -> str:
    """Databricks SQL's CAST(value AS DATE): text read as Spark reads a date (spark_builtins_sql.spark_text_date), and
    text that isn't one stops with Spark's CAST_INVALID_INPUT; any other type keeps DuckDB's cast. Without ``stop``
    (inside try(), whose DuckDB TRY refuses ERROR() as volatile) such text is NULL, as try() gives."""
    read = spark_builtins_sql.spark_text_date(value)
    if not stop:
        return f"CASE WHEN typeof({value}) = 'VARCHAR' THEN {read} ELSE TRY_CAST({value} AS DATE) END"
    return (f"CASE WHEN typeof({value}) = 'VARCHAR' THEN (LIST_TRANSFORM([{{'t': {value}, 'd': {read}}}], kf_a -> "
            f"CASE WHEN kf_a.t IS NOT NULL AND kf_a.d IS NULL THEN CAST(ERROR({spark_builtins_sql._DATE_MALFORMED}) "
            f"AS DATE) ELSE kf_a.d END))[1] ELSE CAST({value} AS DATE) END")


def spark_timestamp_cast(value: str, duck_type: str, mode: str) -> str:
    """DuckDB SQL casting ``value`` to a timestamp as Spark does (EA-014): a number is seconds since 1970
    (UTC), fractions kept; anything else is DuckDB's own cast. DuckDB can't cast a number to a timestamp,
    and its TRY_CAST gives NULL. ``mode`` as in spark_integer_cast. ``value`` is written several times, so
    callers pass a column, a literal or a lambda's name.

    Past the microsecond Spark truncates toward zero (WR-258): a decimal's exact digits
    (decimalToTimestamp), a double's product with a million cast to a whole number (doubleToTimestamp), so
    CAST(1.23456789 AS TIMESTAMP) is ...01.234567, where DuckDB's to_timestamp rounded to ...01.234568."""
    cast_ = "CAST" if mode == "ansi" else "TRY_CAST"
    seconds = f"TRY_CAST(CAST({value} AS VARCHAR) AS DOUBLE)"
    exact = f"typeof({value}) IN ({_WHOLE_TYPES}) OR typeof({value}) LIKE 'DECIMAL%'"
    digits = f"TRY_CAST({value} AS DECIMAL(38, 18))"  # TRY_: the branch is bound for text too
    micros = (f"CASE WHEN {exact} THEN CAST(trunc({digits}) AS BIGINT) * 1000000 "
              f"+ CAST(trunc(({digits} - trunc({digits})) * 1000000) AS BIGINT) "
              f"ELSE CAST(trunc(TRY_CAST({value} AS DOUBLE) * 1000000.0) AS BIGINT) END")
    inside = f"{seconds} BETWEEN -{_EPOCH_LIMIT} AND {_EPOCH_LIMIT}"
    stamp = f"TIMEZONE('UTC', make_timestamp({micros}))"
    if mode == "ansi":  # out of a timestamp's range stops the query, as Spark's ANSI cast does
        number = f"CASE WHEN {inside} THEN {stamp} ELSE to_timestamp({seconds}) END"
    else:  # out of range, NaN or infinite is NULL
        number = f"CASE WHEN {inside} THEN {stamp} END"
    return (f"CASE WHEN typeof({value}) IN ({_WHOLE_TYPES}, 'DOUBLE', 'FLOAT') OR typeof({value}) LIKE 'DECIMAL%' "
            f"THEN CAST({number} AS {duck_type}) "
            f"WHEN typeof({value}) = 'VARCHAR' THEN {cast_}({spark_stamp_text_sql(value)} AS {duck_type}) "
            f"ELSE {cast_}({value} AS {duck_type}) END")


def _whole_number(node: exp.Expression) -> bool:
    """Plainly a whole number already: an integer literal or a cast to a whole-number type."""
    if isinstance(node, exp.Paren):
        return _whole_number(node.this)
    if isinstance(node, exp.Neg) and isinstance(node.this, exp.Literal):  # -2147483648 (_negative_literals)
        return node.this.is_int
    if isinstance(node, exp.Literal):
        return node.is_int
    if isinstance(node, exp.Window):  # row_number, rank, dense_rank and ntile count whole rows
        return isinstance(node.this, (exp.RowNumber, exp.Rank, exp.DenseRank, exp.Ntile))
    return isinstance(node, (exp.Cast, exp.TryCast)) and node.to.this in _INT_CASTS


# Spark's cast functions (int(x), bigint(x), double(x), ...) are CAST(x AS type) in Spark. sqlglot reads
# int(), double() and most others as a Cast, and bigint, smallint, tinyint, decimal and binary as plain calls,
# which spark_fixes makes casts so the casts below give Spark's value. binary(text) is its UTF-8 bytes
# (DuckDB's cast reads escapes and refuses non-ASCII). decimal(x) is DECIMAL(10, 0).
_CAST_FUNCTIONS = {"BIGINT": "BIGINT", "SMALLINT": "SMALLINT", "TINYINT": "TINYINT", "DECIMAL": "DECIMAL(10, 0)"}
_BINARY_FUNCTION = ("CASE WHEN typeof(fj_arg0) = 'VARCHAR' THEN ENCODE(CAST(fj_arg0 AS VARCHAR)) "
                    "WHEN typeof(fj_arg0) IN ('BLOB', '\"NULL\"') THEN TRY_CAST(fj_arg0 AS BLOB) "
                    "ELSE ERROR('binary() of type ' || typeof(fj_arg0) || ' can''t run on this PC the way it runs in "
                    "Fabric, so nothing ran: Spark writes its bytes. Run the cell in Fabric, or pass text.') END")


def _spark_cast_functions(statement: exp.Expression, legacy: bool = False) -> exp.Expression:
    """The cast functions as casts: Databricks SQL's CAST (ANSI, a Cast), or with ``legacy`` Spark's CAST
    with ANSI off (a TryCast, as sqlglot reads Spark's CAST), as spark_legacy_casts uses it. binary() is
    written inside spark_fixes only, after spark_builtins_sql.mark(), so its typeof stays DuckDB's."""
    kind = exp.TryCast if legacy else exp.Cast
    for call in list(statement.find_all(exp.Anonymous)):
        name = call.name.upper()
        if name == "BINARY" and len(call.expressions) == 1 and not legacy:  # inside spark_fixes, after mark()
            call.replace(exp.paren(_with_args(_BINARY_FUNCTION, [call.expressions[0]])))
        elif name in _CAST_FUNCTIONS and len(call.expressions) == 1:
            call.replace(kind(this=call.expressions[0].copy(),
                              to=exp.DataType.build(_CAST_FUNCTIONS[name], dialect="spark")))
    return statement


def spark_legacy_casts(statement: exp.Expression) -> exp.Expression:
    """Spark SQL and the DataFrame API only (ANSI off, as Fabric runs): int('1.9') is Spark's CAST, which
    gives 1. sqlglot reads Spark's CAST and :: as a TryCast, so a plain Cast came from a cast function
    (int(x), double(x), ...) or is a typed literal; a cast function's becomes a TryCast before spark_fixes. Databricks SQL is ANSI and
    doesn't use this. Casts to a timestamp are left to spark_legacy_times."""
    for node in list(statement.find_all(exp.Cast)):
        # A typed literal (DATE '2026-13-01') is a Cast too, but Spark refuses a bad one even with ANSI off,
        # so it stays a Cast. sqlglot tells them apart only by position: a cast function's Cast carries
        # its name's place in the query (tests/test_spark_builtins_sql.py pins it).
        if type(node) is exp.Cast and node.to.this not in _TIMESTAMPS and "start" in node.meta:
            replacement = exp.TryCast(this=node.this, to=node.to)
            replacement.meta.update(spark_sql_names.kept(node))  # double(x) keeps the name Spark gives it
            if node is statement:
                return _mark_date_casts(replacement)
            node.replace(replacement)
    return _mark_date_casts(_spark_cast_functions(statement, legacy=True))


def _mark_date_casts(statement: exp.Expression) -> exp.Expression:
    """Mark the casts to DATE the person wrote (CAST, ::, date()), so spark_legacy_times reads their text as
    Spark does; the rewrites in between write casts to DATE of their own, which keep DuckDB's cast."""
    for date_cast in statement.find_all(exp.TryCast):
        if date_cast.to.this == exp.DataType.Type.DATE:
            date_cast.meta[_SPARK_DATE_CAST] = True
    return statement


def spark_timestamp_text(value: str) -> str:
    """CAST(value AS VARCHAR), with a timestamp written as Spark writes it: the session zone's wall time
    with no offset. No lambdas, so the SQL reads back through sqlglot (Column.cast); ``value`` is
    evaluated once, since typeof is settled when DuckDB binds the query."""
    return (f"CASE WHEN typeof({value}) = 'TIMESTAMP WITH TIME ZONE' THEN "
            f"regexp_replace(CAST({value} AS VARCHAR), '[+-][0-9][0-9](:[0-9][0-9])?$', '') "
            f"ELSE CAST({value} AS VARCHAR) END")


_NOT_UTF8 = ("'A cast of binary to string can''t run on this PC the way it runs in Fabric, because the bytes "
             "aren''t UTF-8 text, which Spark reads with replacement characters, so nothing ran. Use hex() or "
             "base64() instead.'")


_INTERVAL_TEXT = ("'An interval cast to string isn''t written here as Spark writes it (INTERVAL ''0 00:00:00.2'' DAY "
                  "TO SECOND), so nothing ran on this PC. Write its parts with extract(), or run the cell in Fabric.'")

_NESTED_DECIMAL_TEXT = ("'A cast to string of an array, map or struct holding a decimal isn''t written here as Spark "
                        "writes it (its type couldn''t be worked out), so nothing ran on this PC. Register the "
                        "DataFrame as a temp view and cast it in spark.sql, or run the cell in Fabric.'")


def spark_text_cast(value: str, difference: bool = False, plain: bool | None = None, in_concat: bool = False) -> str:
    """CAST(value AS STRING) as Spark writes it: a timestamp as the session zone's wall time with no
    offset ('2026-01-02 03:04:05', where DuckDB writes '+00' after it), a double or float as Java
    writes it ('1.0E20', where DuckDB writes '1e+20'), a decimal as Java's BigDecimal writes it
    (spark_builtins_sql.java_decimal_text: '0.5' where DuckDB writes '.5', and '-6E-7' with ANSI off; ``plain``,
    by default with ANSI on, writes '-0.0000006'; WR-159), and binary as its UTF-8 text (bytes that aren't UTF-8
    are refused). With ``difference`` (``value`` is a subtraction), an interval is refused by name (WR-258):
    Spark writes the difference of two timestamps as INTERVAL '0 00:00:00.2' DAY TO SECOND, which DuckDB's
    interval doesn't carry, and DuckDB wrote 00:00:00.2. An array, map or struct is written by spark_complex_types
    from its type (WR-163, WR-165); one holding a decimal that it couldn't type is refused by name, and any other
    is DuckDB's text. Any other interval is refused by name too: its text needs its fields, which
    spark_integer_casts reads from the query where it can (spark_intervals.text_sql). With ``in_concat`` (a part
    of concat or || with text, _spark_concat_text) an array, map or struct is refused, as Spark stops on it there
    (DATATYPE_MISMATCH). Every other type casts as DuckDB casts it."""
    java = spark_builtins_sql.java_double_text
    return (f"CASE WHEN typeof({value}) = 'TIMESTAMP WITH TIME ZONE' THEN "
            f"regexp_replace(CAST({value} AS VARCHAR), '[+-][0-9][0-9](:[0-9][0-9])?$', '') "
            f"WHEN typeof({value}) = 'DOUBLE' THEN {java(f'TRY_CAST({value} AS DOUBLE)', kind='DOUBLE')} "
            f"WHEN typeof({value}) = 'FLOAT' THEN {java(f'TRY_CAST({value} AS FLOAT)', kind='FLOAT')} "
            f"WHEN typeof({value}) LIKE 'DECIMAL(%)' THEN "
            f"{spark_builtins_sql.java_decimal_text(value, spark_builtins_sql._ANSI.get() if plain is None else plain)} "
            + f"WHEN typeof({value}) = 'INTERVAL' THEN CAST(ERROR({_INTERVAL_TEXT if difference else "'" + spark_intervals.REFUSED + "'"}) AS VARCHAR) "
            + (f"WHEN typeof({value}) LIKE '%]' OR typeof({value}) LIKE 'STRUCT(%' OR typeof({value}) LIKE 'MAP(%' "
               f"THEN CAST(ERROR({_CONCAT_NESTED}) AS VARCHAR) " if in_concat else "")
            # one spark_complex_types couldn't type (WR-163): only an array, map or struct holds a decimal
            + f"WHEN typeof({value}) LIKE '%DECIMAL(%' THEN CAST(ERROR({_NESTED_DECIMAL_TEXT}) AS VARCHAR) "
            # or an interval: DuckDB wrote [1 day, '02:00:00'] for concat of a DAY and an HOUR array (WR-986)
            + f"WHEN regexp_matches(typeof({value}), '(^|[ (,])INTERVAL($|[][,)])') THEN "
            f"CAST(ERROR('{spark_intervals.REFUSED}') AS VARCHAR) "
            + f"WHEN typeof({value}) = 'BLOB' THEN (LIST_TRANSFORM([TRY_CAST({value} AS BLOB)], lambda kf_bin: CASE WHEN kf_bin "
            f"IS NULL THEN NULL ELSE COALESCE(TRY(DECODE(kf_bin)), ERROR({_NOT_UTF8})) END))[1] "
            f"ELSE CAST({value} AS VARCHAR) END")


_CONCAT_NESTED = ("'concat and || with text can''t take an array, a map or a struct, in Spark too (DATATYPE_MISMATCH), "
                  "so nothing ran. Cast it to string first, for example concat(''x'', CAST(arr AS STRING)).'")
_CONCAT_PART = ("'A part of concat or || is a double, decimal, timestamp or interval that this PC writes as other text "
                "than Spark does (such as 1e+20, where Spark writes 1.0E20), so nothing ran. Cast that part to string "
                "first, for example concat(CAST(x AS STRING), y), or run the cell in Fabric.'")


def concat_part(value: str) -> str:
    """DuckDB SQL for ``value`` as a part of concat or || with no text literal among its parts (and of the
    DataFrame API's concat), whose parts may be arrays: its type is kept, and a double, float, decimal,
    timestamp or interval whose DuckDB text isn't Spark's text of it (1e+20, 0.00000001, a +00 offset) stops by
    name, where it was joined as DuckDB writes it. ``value`` is read once; typeof folds as the query is planned,
    so other types pass at no cost."""
    v = "kf_cpart"
    kind = f"typeof({v})"
    java = spark_builtins_sql.java_double_text('TRY_CAST(kf_ctext AS DOUBLE)', text='kf_ctext')
    text = (f"(LIST_TRANSFORM([CAST({v} AS VARCHAR)], lambda kf_ctext: CASE WHEN {kind} IN ('DOUBLE', 'FLOAT') THEN "
            f"{java} ELSE {spark_builtins_sql.java_decimal_text('kf_ctext', plain=False)} END = kf_ctext))[1]")
    return (f"(LIST_TRANSFORM([{value}], lambda {v}: CASE WHEN {v} IS NOT NULL AND ({kind} IN ('INTERVAL', "
            f"'TIMESTAMP WITH TIME ZONE') OR (({kind} IN ('DOUBLE', 'FLOAT') OR ({kind} LIKE 'DECIMAL(%' AND {kind} "
            f"NOT LIKE '%]')) AND NOT {text})) THEN ERROR({_CONCAT_PART}) "
            f"ELSE {v} END))[1]")


DAYS_AS_TEXT = "kf_days_as_text"


def _time_difference_text(source: exp.Expression) -> exp.Expression | None:
    """CAST(a - b AS STRING) of timestamps or dates, as Spark writes the interval it is: a timestamp minus a
    timestamp or a date is DAY TO SECOND (INTERVAL '1 03:04:05' DAY TO SECOND), a date minus a date is DAY
    (INTERVAL '1' DAY, where DuckDB's difference is a BIGINT of days). An operand the query shows is a date or a
    timestamp counts as one; a column's type is read as the query runs (its typeof, which reads nothing). None
    when ``source`` isn't such a subtraction; any other subtraction is cast by spark_text_cast as the query runs."""
    while isinstance(source, exp.Paren):
        source = source.this
    if not isinstance(source, exp.Sub):
        return None
    source.meta[DAYS_AS_TEXT] = True  # its days are written out here, so spark_decimals leaves them a number
    operands = [source.this, source.expression]
    found = [spark_intervals.time_operand(o) for o in operands]
    if "other" in found:
        return None
    columns: list[exp.Expression] = []

    def test(i: int, types: str, static: bool) -> str:
        if found[i] != "column":
            return "TRUE" if static else "FALSE"
        columns.append(operands[i])
        return f"typeof(fj_arg{len(columns)}) IN ({types})"

    times = " AND ".join(test(i, _TIME_TYPES, True) for i in range(2))
    dates = " AND ".join(test(i, "'DATE'", found[i] == "date") for i in range(2))
    text = (f"(LIST_TRANSFORM([fj_arg0], lambda kf_cast: CASE WHEN typeof(kf_cast) = 'INTERVAL' AND {times} THEN "
            f"{spark_intervals.text_sql('kf_cast', ('dt', 'DAY', 'SECOND'))} "
            f"WHEN typeof(kf_cast) = 'BIGINT' AND {dates} THEN {spark_intervals.days_text_sql('kf_cast')} "
            f"ELSE {spark_text_cast('kf_cast')} END))[1]")
    return _with_args(text, [source, *columns])


_IN_CONCAT = "kf_in_concat"
_CONCAT_GUARD = "kf_concat_guard"


def _guard_concat_parts(statement: exp.Expression) -> exp.Expression:
    """The parts _spark_concat_text marked, each read through concat_part. Written after every other rewrite,
    so none of them rewrites the casts concat_part's SQL is made of (its own are Spark's already)."""
    holder = exp.Tuple(expressions=[statement])
    for part in [n for n in statement.walk() if n.meta.pop(_CONCAT_GUARD, False)]:
        guard = sql_dialects.parse_one(concat_part("fj_arg0"), read="duckdb")
        hole = next(c for c in guard.find_all(exp.Column) if c.name == "fj_arg0")
        part.replace(guard)
        hole.replace(part)
    return cast(exp.Expression, holder.expressions[0])


# Calls whose result is always an array (or NULL), beside spark_complex._array_shaped's
_SET_RESULTS = tuple(c for c in (getattr(exp, n, None) for n in ("ArrayExcept", "ArrayIntersect", "ArrayRemove",
                                                                  "ArrayUnion")) if c is not None)


def _spark_concat_text(statement: exp.Expression) -> exp.Expression:
    """concat(...) and ||, when a part is a string literal, with each other part cast to STRING as
    Spark casts it (spark_text_cast): 'at ' || ts is 'at 2026-01-02 03:04:05', where DuckDB writes
    '+00' after the timestamp, and a double is '1.0E20', not '1e+20'. Only a concat with a string
    literal in it is surely of strings; there an array, map or struct part stops, as in Spark. One of columns
    alone may join arrays, so its parts keep their types, and a part whose text here isn't Spark's stops by name
    (concat_part). concat_ws may take an array, so it is left as it is."""
    def parts(node: exp.Expression, joins: set[int]) -> list[exp.Expression]:
        """The parts joined, through nested || and concat and their parentheses: 'a' || (b || t). The
        joins it reads through go in ``joins``; a join inside a function call is a part of its own."""
        if isinstance(node, (exp.DPipe, exp.Concat)):
            joins.add(id(node))
            inner = [node.this, node.expression] if isinstance(node, exp.DPipe) else node.expressions
            return [p for e in inner for p in parts(e, joins)]
        if isinstance(node, exp.Paren) and isinstance(node.this, (exp.DPipe, exp.Concat, exp.Paren)):
            return parts(node.this, joins)
        return [node]

    def literal(node: exp.Expression) -> bool:
        return isinstance(node, exp.Literal) and node.is_string

    done: set[int] = set()
    for node in list(statement.find_all(exp.Concat, exp.DPipe)):
        if id(node) in done:
            continue
        joins: set[int] = set()
        found = parts(node, joins)
        done |= joins  # the joins read through here are handled here
        if not any(literal(p) for p in found):
            # parts that may be arrays: each is kept, and one whose text here isn't Spark's stops (concat_part)
            for part in found:
                if isinstance(part, (exp.Null, exp.Literal)) or (
                        isinstance(part, (exp.Cast, exp.TryCast)) and isinstance(part.to, exp.DataType)
                        and part.to.this in _TEXT_CASTS):
                    continue
                if spark_complex._array_shaped(part) or isinstance(part, _SET_RESULTS):
                    continue  # an array keeps its type here; the guard read inside nested ones grew each level
                part.meta[_CONCAT_GUARD] = True  # wrapped last, by _guard_concat_parts
            continue
        for part in found:
            already = isinstance(part, (exp.Cast, exp.TryCast)) and isinstance(part.to, exp.DataType) \
                and part.to.this in _TEXT_CASTS
            if not literal(part) and not already and not isinstance(part, exp.Null):
                cast = exp.Cast(to=exp.DataType.build("TEXT"))
                cast.meta[_IN_CONCAT] = True  # an array here stops, as in Spark (spark_text_cast)
                part.replace(cast)
                cast.set("this", part)  # the part itself, so a join inside it is still found and rewritten
    return statement


def _to_timestamp_call(node: exp.Expression) -> bool:
    """``node`` is sqlglot's reading of to_timestamp(x), a Cast to TIMESTAMP: Spark's timestamp has a
    time zone (text is read in the session's zone), where DuckDB's TIMESTAMP has none."""
    return (type(node) is exp.Cast and node.to.this == exp.DataType.Type.TIMESTAMP
            and node.meta.get(spark_sql_names._NAME) == "to_timestamp")


def _past(source: exp.Expression, kind: Any) -> bool:
    """Whether the whole number ``source`` (see _whole_number) can be past the range of the integer type
    ``kind``: a literal that is, or a cast to a wider type."""
    bits = _WIDTHS[_INT_CASTS[kind][0]]
    while isinstance(source, exp.Paren):
        source = source.this
    if isinstance(source, exp.Literal) or (isinstance(source, exp.Neg) and isinstance(source.this, exp.Literal)):
        value = int(source.this) if isinstance(source, exp.Literal) else -int(source.this.this)
        return not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1)
    if isinstance(source, exp.Window):  # row_number, rank, dense_rank and ntile are ints (_whole_number)
        return _WIDTHS["INTEGER"] > bits
    if isinstance(source, (exp.Cast, exp.TryCast)) and source.to.this in _INT_CASTS:
        return _WIDTHS[_INT_CASTS[source.to.this][0]] > bits
    return False


_BINARY_CASTS = (exp.DataType.Type.BINARY, exp.DataType.Type.VARBINARY)
_BINARY_WIDTHS = {"TINYINT": 1, "SMALLINT": 2, "INTEGER": 4, "BIGINT": 8}


def spark_float_cast(value: str, mode: str) -> str:
    """DuckDB SQL casting ``value`` to FLOAT as Spark does (WR-194): a DOUBLE past FLOAT's range is Infinity (or
    -Infinity), as Java's d2f gives, with ANSI on or off (Spark's cast to FLOAT doesn't check the range). DuckDB's
    CAST stopped on it and its TRY_CAST gave NULL. Any other value keeps the cast it had. ``mode`` as in
    spark_integer_cast."""
    cast_ = "CAST" if mode == "ansi" else "TRY_CAST"
    return f"CASE WHEN typeof({value}) = 'DOUBLE' THEN {_float_from_double(value)} ELSE {cast_}({value} AS FLOAT) END"


def _float_from_double(value: str) -> str:
    """DuckDB SQL for the DOUBLE ``value`` as a FLOAT, as Java's d2f gives it: +-Infinity past FLOAT's range."""
    number = f"TRY_CAST({value} AS DOUBLE)"  # TRY_: the branch is bound for any type
    return (f"coalesce(TRY_CAST({value} AS FLOAT), CASE WHEN {number} > 0 THEN CAST('Infinity' AS FLOAT) "
            f"WHEN {number} < 0 THEN CAST('-Infinity' AS FLOAT) END)")


def _past_float(node: exp.Expression) -> bool:
    """Whether ``node`` is a number literal that a FLOAT can't hold: Java's d2f rounds to the nearest float, ties to
    even, so from halfway between the largest float and 2**128 (3.4028235677973366e38) it is Infinity, and
    3.40282356e38 rounds down to the largest float."""
    if not (isinstance(node, exp.Literal) and not node.is_string):
        return False
    try:
        number = float(str(node.this))
    except ValueError:  # silent-ok: not a number Python reads; the cast is left as it was
        return False
    return math.isfinite(number) and abs(number) >= _FLOAT_HALFWAY_PAST


_FLOAT_HALFWAY_PAST = math.ldexp(2 - 2 ** -24, 127)


def spark_binary_cast(value: str) -> str:
    """CAST(value AS BINARY) as Spark casts it: a whole number as its big-endian bytes (4 for an int, 8 for a
    long), text as its UTF-8 bytes."""
    whole = " ".join(f"WHEN '{t}' THEN UNHEX(RIGHT(LPAD(HEX(TRY_CAST({value} AS BIGINT)), 16, '0'), {2 * w}))"
                     for t, w in _BINARY_WIDTHS.items())
    return (f"CASE typeof({value}) {whole} WHEN 'VARCHAR' THEN ENCODE(TRY_CAST({value} AS VARCHAR)) "
            f"ELSE TRY_CAST({value} AS BLOB) END")


def _negative_literals(statement: exp.Expression) -> None:
    """-9223372036854775808L, -2147483648 and the like: Spark reads the minus as part of the literal, so the
    literal's type holds it, where negating 9223372036854775808 would be past a long. Negating a whole number wraps in
    Spark with ANSI off, as the cast of the negative literal does, so every such literal is read this way."""
    for neg in list(statement.find_all(exp.Neg)):
        cast_ = neg.this
        if isinstance(cast_, exp.Literal) and not cast_.is_string and cast_.name.isdigit():
            negative: exp.Expression = exp.Literal.number(f"-{cast_.name}")
            # an int, as in Spark: DuckDB reads it as minus a bigint. Compared as text, since a literal
            # may have more digits than Python's int() reads
            if cast_.name.lstrip("0") == str(2 ** 31):
                negative = exp.Cast(this=negative, to=exp.DataType.build("INT"))
            neg.replace(negative)
            continue
        if isinstance(cast_, (exp.Cast, exp.TryCast)) and isinstance(cast_.to, exp.DataType) \
                and cast_.to.this in _INT_CASTS and isinstance(cast_.this, exp.Literal) \
                and not cast_.this.is_string and cast_.this.name.isdigit():
            cast_.set("this", exp.Literal.number(f"-{cast_.this.name}"))
            neg.replace(cast_)


_FLOAT_CASTS = (exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT)


def _may_be_a_timestamp(source: exp.Expression) -> bool:
    """``source`` isn't plainly something other than a timestamp: a literal, or a cast to another type."""
    inner = source.unnest()
    if isinstance(inner, (exp.Literal, exp.Null, exp.Boolean)):
        return False
    return not (isinstance(inner, (exp.Cast, exp.TryCast)) and isinstance(inner.to, exp.DataType)
                and inner.to.this not in _TIMESTAMP_CASTS)


def _plainly_timestamp(source: exp.Expression) -> bool:
    """``source`` is a timestamp as written: TIMESTAMP '...', a cast to one, or typed one. Its cast to a boolean or
    decimal reads its seconds (WR-1059); a column is already read that way, as it may be text."""
    inner = source.unnest()
    if isinstance(inner, (exp.Cast, exp.TryCast)) and isinstance(inner.to, exp.DataType):
        return inner.to.this in _TIMESTAMP_CASTS
    return isinstance(inner.type, exp.DataType) and inner.type.this in _TIMESTAMP_CASTS


def _timestamp_seconds(node: exp.Expression, mode: str = "legacy") -> None:
    """CAST(a_timestamp AS DOUBLE) (or FLOAT) as Spark casts it: its seconds since 1970 with the microseconds
    as a fraction (WR-258). DuckDB has no such cast, and Spark's CAST with ANSI off (a TRY_CAST) gave NULL.
    Text is read as Java's Double.parseDouble reads it (spark_double_cast: '1.5d' is 1.5). Any other source is the
    cast as written, which later passes still see. The source is read once."""
    source = node.this
    node.set("this", exp.column("kf_cast"))  # the source is moved, not copied: it may hold inner rewrites
    other = node.copy()
    kind = duckdb_sql(node.args["to"])
    # a DOUBLE past FLOAT's range is Infinity, as Spark casts it (WR-194, spark_float_cast)
    past = (f"WHEN typeof(kf_cast) = 'DOUBLE' THEN {_float_from_double('kf_cast')} "
            if node.args["to"].this == exp.DataType.Type.FLOAT else "")
    body = _with_args_tree(_timestamp_seconds_template(kind, past, mode, not (_never_text(source) or node.meta.get(
        spark_aggregates.IMPLICIT))), [other])
    lam = exp.Lambda(this=body, expressions=[exp.to_identifier("kf_cast")])
    call = exp.Bracket(this=exp.Paren(this=exp.Anonymous(this="LIST_TRANSFORM",
                                                         expressions=[exp.Array(expressions=[source]), lam])),
                       expressions=[exp.Literal.number(1)], offset=1)
    # the cast's own type, for spark_complex_types: a struct field or map value of it is written as Spark writes a
    # double, where sqlglot can't type the lambda and the struct fell to DuckDB's text ({'a': 1.5}, WR-399)
    call.type = node.args["to"].copy()
    call.meta[spark_complex.TYPED] = True
    node.replace(call)


_NUMBER_RESULTS = (exp.Median, exp.Avg, exp.Sum, exp.Count, exp.Stddev, exp.StddevPop, exp.StddevSamp, exp.Variance,
                   exp.VariancePop, exp.Quantile, exp.PercentileCont, exp.PercentileDisc, exp.ApproxQuantile,
                   exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod, exp.Neg)


def _never_text(source: exp.Expression) -> bool:
    """``source`` is a number in Spark whatever it reads: a numeric aggregate (FILTER too) or arithmetic (text in
    arithmetic is read as a double). Its cast needs no arm for text."""
    inner = source.unnest()
    while isinstance(inner, exp.Filter):
        inner = inner.this.unnest()
    return isinstance(inner, _NUMBER_RESULTS)


@functools.lru_cache(maxsize=32)
def _timestamp_seconds_template(kind: str, past: str, mode: str, text: bool = True) -> exp.Expression:
    """_timestamp_seconds' CASE, read once for each target type: its text arm (spark_double_cast) is long, and
    reading it again for each cast took most of a nested query's translate time."""
    return cast(exp.Expression, sqlglot.parse_one(
        f"CASE WHEN typeof(kf_cast) = 'TIMESTAMP WITH TIME ZONE' "
        f"THEN CAST(CAST(EPOCH_US(TRY_CAST(kf_cast AS TIMESTAMPTZ)) AS DOUBLE) / 1000000.0 AS {kind}) "
        + (f"{past}WHEN typeof(kf_cast) = 'VARCHAR' THEN {spark_double_cast('kf_cast', kind, mode)} " if text
           else past) + "ELSE fj_arg0 END", read="duckdb"))


def _with_args_tree(template: exp.Expression, args: list[exp.Expression]) -> exp.Expression:
    """_with_args for a template already read: a copy of it, with each fj_argN column replaced by a copy of the
    argument."""
    tree = template.copy()
    for column in list(tree.find_all(exp.Column)):
        if column.name.startswith("fj_arg") and not column.table:
            column.replace(args[int(column.name[6:])].copy())
    return tree


def spark_integer_casts(statement: exp.Expression) -> exp.Expression:
    """Casts to TINYINT, SMALLINT, INT or BIGINT written out as Spark casts (EA-003, and EA-014 for a
    timestamp): see spark_integer_cast. Casts to a timestamp read a number as seconds (spark_timestamp_cast).
    sqlglot reads Spark's CAST as a TryCast, try_cast as a TryCast marked safe, and Databricks SQL's
    CAST as a Cast."""
    done: set[int] = set()
    _negative_literals(statement)
    for node in reversed(list(statement.find_all(exp.Cast, exp.TryCast))):
        kind = node.to.this if isinstance(node.to, exp.DataType) else None
        source = node.this
        rewritten_text = isinstance(source.type, exp.DataType) and source.type.this in _TEXT_CASTS
        # a decimal or double written here is read again by a cast to a whole number, which DuckDB's cast rounds (WR-193)
        rewritten_number = kind in _INT_CASTS and isinstance(source.type, exp.DataType) and (
            source.type.this in _FLOAT_CASTS or source.type.this == exp.DataType.Type.DECIMAL)
        if (id(source) in done and not rewritten_number
                and (kind not in _BINARY_CASTS + _TEXT_CASTS or (kind in _TEXT_CASTS and rewritten_text))) \
                or isinstance(source, exp.Null):
            # A cast already written here is a value of its type; only a cast to binary or text reads it again
            # (CAST(CAST(1.5 AS TIMESTAMP) AS STRING) had DuckDB's '+00' after it).
            continue
        if isinstance(node, exp.TryCast):
            mode = "try" if node.args.get("safe") else "legacy"
        else:
            mode = "ansi"
        if kind in _INT_CASTS and mode == "legacy" and _whole_number(source) and _past(source, kind):
            write = functools.partial(_java_narrowed, duck_type=_INT_CASTS[kind][0])
        elif kind in _INT_CASTS and not _whole_number(source):
            write = functools.partial(spark_integer_cast, duck_type=_INT_CASTS[kind][0],
                                      spark_type=_INT_CASTS[kind][1], mode=mode)
        elif kind == exp.DataType.Type.DECIMAL and (target := _decimal_target(node.to)) and (
                _may_be_text(source) or _plainly_timestamp(source)):
            write = functools.partial(spark_decimal_cast, precision=target[0], scale=target[1], mode=mode)
        elif kind in _TIMESTAMP_CASTS and isinstance(source, exp.Literal) and source.is_string:
            if mode != "ansi" and re.sub(_TEXT_EDGES, "", source.this).lower() in ("infinity", "-infinity"):
                node.set("this", exp.Null())  # NULL in Spark; DuckDB's cast reads it as its own infinity (WR-1315)
            elif (written := spark_stamp_text(source.this)) is not None:  # CAST('2024-02' AS TIMESTAMP) (WR-939)
                node.set("this", exp.Literal.string(written))
            continue
        elif kind in _TIMESTAMP_CASTS:
            to = "TIMESTAMPTZ" if _to_timestamp_call(node) else duckdb_sql(node.to)
            write = functools.partial(spark_timestamp_cast, duck_type=to, mode=mode)
        elif kind in _FLOAT_CASTS and _may_be_a_timestamp(source):
            _timestamp_seconds(node, mode)
            continue
        elif kind == exp.DataType.Type.FLOAT and _past_float(source.unnest()):
            # a number literal past FLOAT's range (4.67936e38, a DOUBLE in Spark) is Infinity, as Java's d2f gives
            # (WR-931): its plain cast stopped in Databricks SQL, and its TRY_CAST was NULL in a notebook
            node.set("this", exp.Literal.string("-Infinity" if str(source.unnest().this).startswith("-") else "Infinity"))
            continue
        elif kind == exp.DataType.Type.FLOAT and not isinstance(source.unnest(), exp.Literal):
            # a literal (0.1F is CAST(0.1 AS FLOAT)) is never a DOUBLE past the range, and stays a plain cast that
            # later passes read as a float (a decimal cast through its text, a CASE's type)
            write = functools.partial(spark_float_cast, mode=mode)
        elif kind in _TEXT_CASTS and not (isinstance(source, exp.Literal) and source.is_string) and not node.to.expressions:
            if isinstance(source, exp.Anonymous) and source.name.upper() == "TRY_MAKE_INTERVAL":
                continue  # Databricks' own: its reference shows DuckDB's text of it (test_databricks_coverage.py)
            interval = spark_intervals.kind_of(source)
            spark_intervals.refuse_mixed(interval)
            subtracted = _time_difference_text(source) if interval is None else None
            if subtracted is not None:
                replacement = exp.paren(subtracted)
                replacement.type = node.to.copy()
                replacement.meta[spark_complex.TYPED] = True
                done.add(id(replacement))
                if node is statement:
                    return replacement
                node.replace(replacement)
                continue
            # try_cast writes a decimal plainly (Spark's Cast.ansiEnabled is true for it), as ANSI on does
            plain = spark_builtins_sql._ANSI.get() or mode == "try"
            write = (functools.partial(spark_intervals.text_sql, kind=interval) if interval else
                     functools.partial(spark_text_cast, difference=isinstance(source.unnest(), exp.Sub), plain=plain,
                                       in_concat=bool(node.meta.get(_IN_CONCAT))))
        elif kind == exp.DataType.Type.DATE and mode == "ansi" and isinstance(source, exp.Literal) and source.is_string:
            # text written in the query, DATE '2024' and Databricks SQL's CAST('2024-02' AS DATE), is read as Spark
            # reads it here once (WR-939); the cast stays, so DATE '...' + INTERVAL 1 MONTH is still a date
            if (written := spark_date_text(source.this)) is not None:
                node.set("this", exp.Literal.string(written))
            continue
        elif kind == exp.DataType.Type.DATE and mode == "ansi" and spark_builtins_sql._ANSI.get() and _may_be_text(source):
            # Databricks SQL reads a column's text as a date by Spark's rules too (WR-939), and text that isn't one
            # stops with CAST_INVALID_INPUT; DuckDB's cast stopped with its own message
            write = functools.partial(spark_ansi_date_cast, stop=not _inside_try(node))
        elif kind in _BINARY_CASTS and not (isinstance(source, exp.Literal) and source.is_string):
            write = functools.partial(spark_binary_cast)
        elif kind in _DOUBLE_CASTS and not (isinstance(source, exp.Literal) and not source.is_string):
            read = java_double_literal(source.this) if isinstance(source, exp.Literal) else ""
            if (read is not None and read != "") or (read is None and mode != "ansi"):
                # text written in the query is read here once, not by the SQL on every row
                folded = exp.Cast(this=exp.Literal.string(read) if read else exp.Null(), to=node.to.copy())
                if node is statement:
                    return folded
                node.replace(folded)
                continue
            write = functools.partial(spark_double_cast, duck_type=_DOUBLE_CASTS[kind], mode=mode)
        elif kind == exp.DataType.Type.BOOLEAN and isinstance(source, exp.Literal):
            trimmed = _SPARK_BOOLEAN_PAD.sub("", source.this) if source.is_string else source.this
            if trimmed != source.this and trimmed.lower() in _BOOLEAN_WORDS:
                node.set("this", exp.Literal.string(trimmed))  # text written in the query is trimmed here once
            continue
        elif kind == exp.DataType.Type.BOOLEAN and (_may_be_text(source) or _plainly_timestamp(source)):
            write = functools.partial(spark_boolean_cast, mode=mode, refuse_binary=not _inside_try(node))
        elif kind in _NESTED_CASTS and any(t.this == exp.DataType.Type.BOOLEAN for t in node.to.find_all(exp.DataType)):
            # text inside an array, map or struct cast to a boolean is trimmed too, once its type is worked out
            # (spark_complex, spark_nested_boolean_cast; WR-977)
            spark_complex.mark_boolean_cast(node, source, mode, refuse_binary=not _inside_try(node))
            continue
        else:
            continue
        # a decimal cast names its value some 20 to 32 times: a literal (which may be long text) is bound once too
        if isinstance(source, exp.Column) or (isinstance(source, exp.Literal) and write.func is not spark_decimal_cast):
            text = write("fj_arg0")
        else:
            # Read once through a lambda argument, so nested casts don't multiply the SQL with each level
            # and a source such as rand() is evaluated once. The source sits outside the lambda.
            text = f"(LIST_TRANSFORM([fj_arg0], kf_cast -> {write('kf_cast')}))[1]"
        # the source moves into its replacement: copying it at each of n nested casts took time growing as n * n
        replacement = exp.paren(_with_args(text, [source], copy=False), copy=False)
        if kind in _DOUBLE_CASTS:  # a plain cast outside, so sqlglot still types it (spark_decimals' double rounding)
            replacement = exp.paren(exp.Cast(this=replacement, to=node.to.copy()))
        replacement.type = exp.DataType.build("TIMESTAMPTZ") if _to_timestamp_call(node) else node.to.copy()
        replacement.meta[spark_complex.TYPED] = True  # for spark_complex_types: the cast's own type
        if kind in _TEXT_CASTS and write.func is spark_text_cast and not write.keywords.get("in_concat"):
            # an array, map or struct: written by its type (in concat with text one stops, spark_text_cast)
            spark_complex.mark_text(replacement, source, plain=bool(write.keywords["plain"]))
        if kind not in _DOUBLE_CASTS:  # a double cast to a whole number still narrows as Java does
            done.add(id(replacement))
        if node is statement:
            return replacement
        node.replace(replacement)
    return statement

class _JsonNull:
    """Spark's NullType while inferring: merges into anything, and is STRING when it stays alone."""


def _json_decimal(digits: int, scale: int) -> Any:
    """Spark's type for a number it reads as a decimal: DECIMAL(max(precision, scale), max(scale, 0)), or
    DOUBLE past 38 digits."""
    precision = max(digits, scale)
    return ("DECIMAL", precision, max(scale, 0)) if precision <= 38 else "DOUBLE"


def _infer_json_type(value: Any, prefers_decimal: bool = False, primitives_as_string: bool = False) -> Any:
    """Spark's JsonInferSchema.inferField over a value json.loads gave (floats as Decimal): "BIGINT",
    "DOUBLE", ("DECIMAL", p, s), "BOOLEAN", "STRING", _JsonNull, ("ARRAY", element) or ("STRUCT", {name: type}).
    A whole number past BIGINT is a DECIMAL of its digits; with prefersDecimal a decimal number is one too."""
    import decimal
    if value is None or value == "":
        return _JsonNull   # Spark infers an empty string as NullType too
    if isinstance(value, (bool, int, decimal.Decimal)) and primitives_as_string:
        return "STRING"
    if isinstance(value, bool):
        return "BOOLEAN"
    if isinstance(value, int):
        return "BIGINT" if -2**63 <= value < 2**63 else _json_decimal(len(str(abs(value))), 0)
    if isinstance(value, float):  # NaN and Infinity, which Spark reads as numbers (allowNonNumericNumbers)
        return "STRING" if primitives_as_string else "DOUBLE"
    if isinstance(value, decimal.Decimal):
        if not prefers_decimal or not value.is_finite():
            return "DOUBLE"
        sign, digits, exponent = value.as_tuple()
        if int(exponent) > 0:  # Spark's DecimalType stops on the negative scale of 1e5 (DECIMAL(1,-5))
            raise ValueError(f"schema_of_json with prefersDecimal stops in Spark on {value}, a number whose "
                             "exponent leaves it no decimal places, so nothing ran. Leave out prefersDecimal, or "
                             "write the number without an exponent.")
        return _json_decimal(len(digits), -int(exponent))
    if isinstance(value, str):
        return "STRING"
    if isinstance(value, list):
        element: Any = _JsonNull
        for item in value:
            element = _merge_json_types(element, _infer_json_type(item, prefers_decimal, primitives_as_string))
        return ("ARRAY", element)
    return ("STRUCT", {name: _infer_json_type(item, prefers_decimal, primitives_as_string)
                       for name, item in sorted(value.items())})


def _as_json_decimal(t: Any) -> tuple[str, int, int] | None:
    """A DECIMAL as it is, BIGINT as DECIMAL(20,0) (Spark's DecimalType.forType), anything else None."""
    if isinstance(t, tuple) and t[0] == "DECIMAL":
        return t
    return ("DECIMAL", 20, 0) if t == "BIGINT" else None


def _merge_json_types(a: Any, b: Any) -> Any:
    """Spark's JsonInferSchema.compatibleType: BIGINT with DOUBLE is DOUBLE, a DECIMAL with a DOUBLE is
    DOUBLE, a DECIMAL with BIGINT (as DECIMAL(20,0)) or another DECIMAL widens to hold both (DOUBLE past 38
    digits), structs merge field by field, arrays merge their elements, NullType takes the other type, and any
    other mix is STRING."""
    if a == b:
        return a
    if a is _JsonNull:
        return b
    if b is _JsonNull:
        return a
    if (a, b) in (("BIGINT", "DOUBLE"), ("DOUBLE", "BIGINT")):
        return "DOUBLE"
    da, db = _as_json_decimal(a), _as_json_decimal(b)
    if da is not None and db is not None:  # not both BIGINT: a == b took that
        (_, p1, s1), (_, p2, s2) = da, db
        scale, whole = max(s1, s2), max(p1 - s1, p2 - s2)
        return ("DECIMAL", whole + scale, scale) if whole + scale <= 38 else "DOUBLE"
    if "DOUBLE" in (a, b) and any(isinstance(t, tuple) and t[0] == "DECIMAL" for t in (a, b)):
        return "DOUBLE"
    if isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0] == "ARRAY":
        return ("ARRAY", _merge_json_types(a[1], b[1]))
    if isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0] == "STRUCT":
        names = sorted(set(a[1]) | set(b[1]))
        return ("STRUCT", {n: _merge_json_types(a[1].get(n, _JsonNull), b[1].get(n, _JsonNull)) for n in names})
    return "STRING"


def _canonical_json_type(t: Any) -> Any:
    """Spark's canonicalizeType: NullType becomes STRING and a struct with no fields is dropped (None)."""
    if t is _JsonNull:
        return "STRING"
    if isinstance(t, tuple) and t[0] == "DECIMAL":
        return t
    if isinstance(t, tuple) and t[0] == "ARRAY":
        element = _canonical_json_type(t[1])
        return None if element is None else ("ARRAY", element)
    if isinstance(t, tuple):
        fields = {n: c for n, f in t[1].items() if n and (c := _canonical_json_type(f)) is not None}
        return ("STRUCT", fields) if fields else None
    return t


def _json_type_sql(t: Any, quote_all: bool = False) -> str:
    """DataType.sql as Spark writes it: STRUCT<name: TYPE, ...>, a name in backticks (doubled inside)
    only when it needs them (QuotingUtils.quoteIfNeeded: anything but letters, digits and _, or all digits),
    or always with ``quote_all`` (Databricks)."""
    if isinstance(t, str):
        return t
    if t[0] == "DECIMAL":
        return f"DECIMAL({t[1]},{t[2]})"
    if t[0] == "ARRAY":
        return f"ARRAY<{_json_type_sql(t[1], quote_all)}>"
    return "STRUCT<" + ", ".join(_quote_if_needed(n, quote_all) + ": " + _json_type_sql(f, quote_all)
                                 for n, f in t[1].items()) + ">"


def _quote_if_needed(name: str, quote_all: bool) -> str:
    if not quote_all and re.fullmatch(r"[a-zA-Z0-9_]+", name) and not name.isdigit():
        return name
    return "`" + name.replace("`", "``") + "`"


def schema_of_json(text: str, quote_all: bool = False, options: dict[str, str] | None = None) -> str:
    """Spark's schema_of_json for ``text``, worked out here (#1447): its SchemaOfJson keeps a top-level
    struct (or an array of structs) whose fields all drop as STRUCT<>, and anything else that drops as
    STRING."""
    import json

    def no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError("schema_of_json was given a JSON object that repeats a key, so nothing ran. Remove "
                             "the repeated key.")
        return dict(pairs)

    import decimal
    try:
        value = json.loads(text, object_pairs_hook=no_repeats, parse_float=decimal.Decimal)
    except json.JSONDecodeError as exc:
        raise ValueError(f"schema_of_json was given text that isn't JSON ({exc.msg}), so nothing ran.") from exc
    given = options or {}
    inferred = _infer_json_type(value, given.get("prefersDecimal", "").strip().lower() == "true",
                                given.get("primitivesAsString", "").strip().lower() == "true")
    result: Any
    if isinstance(inferred, tuple) and inferred[0] == "STRUCT":
        result = _canonical_json_type(inferred) or ("STRUCT", {})
    elif isinstance(inferred, tuple) and inferred[0] == "ARRAY" and isinstance(inferred[1], tuple) \
            and inferred[1][0] == "STRUCT":
        result = ("ARRAY", _canonical_json_type(inferred[1]) or ("STRUCT", {}))
    else:
        result = _canonical_json_type(inferred) or "STRING"
    return _json_type_sql(result, quote_all)


def _schema_of_json_options(given: exp.Expression) -> dict[str, str]:
    """schema_of_json's options in Spark SQL: prefersDecimal and primitivesAsString are read; another option
    is taken only at Spark's default (one that reads text another way is refused by name)."""
    keys, values = given.args.get("keys"), given.args.get("values")
    pairs = list(zip(keys.expressions, values.expressions, strict=True)) \
        if isinstance(given, exp.VarMap) and isinstance(keys, exp.Array) and isinstance(values, exp.Array) else None
    if pairs is None or not all(isinstance(p, exp.Literal) and p.is_string for pair in pairs for p in pair):
        raise ValueError("schema_of_json's options must be written out as map('name', 'value', ...) to run on this "
                         "PC, so nothing ran. Write each option as text, such as map('prefersDecimal', 'true').")
    out: dict[str, str] = {}
    for key, value in pairs:
        name = next((o for o in ("prefersDecimal", "primitivesAsString", *_FROM_JSON_DEFAULTS)
                     if o.lower() == key.name.lower()), None)
        if name is None or (name in _FROM_JSON_DEFAULTS and value.name.strip().lower() != _FROM_JSON_DEFAULTS[name]):
            raise ValueError(f"schema_of_json's {key.name!r} option isn't read on this PC, so nothing ran. Leave it "
                             "out, or run the cell in Fabric.")
        out[name] = value.name
    return out


def _spark_json(databricks: bool, statement: exp.Expression) -> exp.Expression:
    """from_json with a written-out schema and str_to_map, which DuckDB doesn't have, written in DuckDB
    SQL that answers as Spark does (#1404), and schema_of_json of a literal, worked out here as its
    schema text (#1447) before from_json reads it. Anything this can't read exactly is refused."""
    for call in list(statement.find_all(exp.Anonymous)):
        if str(call.this).upper() != "SCHEMA_OF_JSON":
            continue
        args = list(call.expressions)
        options: dict[str, str] = {}
        if len(args) == 2 and not databricks:
            options = _schema_of_json_options(args.pop())
        if len(args) != 1:
            raise ValueError("schema_of_json options (the second argument) aren't read on this PC, so nothing ran. "
                             "Run the query on Databricks, or leave the options out.")
        if not (isinstance(args[0], exp.Literal) and args[0].is_string):
            raise ValueError("schema_of_json takes JSON written out as text, as Databricks requires, so nothing ran.")
        literal = exp.Literal.string(schema_of_json(args[0].name, quote_all=databricks, options=options))
        if call is statement:
            return literal
        call.replace(literal)
    for node in reversed(list(statement.find_all(exp.FromJson, exp.StrToMap))):
        if isinstance(node, exp.FromJson) and not databricks:
            text, dtype = _spark_from_json_template(node.expression, node)
            replacement = _with_args(text, [node.this])
        elif isinstance(node, exp.FromJson):
            if node.args.get("options") is not None:
                raise ValueError("from_json options (the third argument) aren't read on this PC, so nothing ran. "
                                 "Run the query on Databricks, or leave the options out.")
            replacement = _with_args(_from_json_template(node.expression), [node.this])
        else:
            replacement = _with_args(_STR_TO_MAP, [node.this, node.args.get("pair_delim") or exp.Literal.string(","),
                                                   node.args.get("key_value_delim") or exp.Literal.string(":")])
        if cast(Any, node) is statement:  # sqlglot's Func isn't typed as an Expression
            return replacement
        node.replace(replacement)
    return statement


_TIMESTAMPS = (exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.TIMESTAMPLTZ,
               exp.DataType.Type.TIMESTAMPNTZ)


# Marks a CAST to DATE the person wrote (spark_legacy_casts), for spark_legacy_times.
_SPARK_DATE_CAST = "kf_spark_date_cast"


def _typed_literal(node: exp.Expression) -> bool:
    """``node`` is a typed literal, TIMESTAMP '...': a Cast of text with no function name's place in the
    query (see spark_legacy_casts). Spark refuses a bad one ([INVALID_TYPED_LITERAL]) even with ANSI off,
    so it stays a Cast, and DuckDB stops on it, as on DATE '2026-13-01'."""
    return isinstance(node.this, exp.Literal) and node.this.is_string and "start" not in node.meta


def spark_legacy_times(statement: exp.Expression) -> exp.Expression:
    """Spark's to_timestamp with ANSI off, as Fabric runs it: text that isn't a timestamp gives NULL
    (EA-015). sqlglot reads to_timestamp(x) as a CAST and to_timestamp(x, format) as a strptime,
    and both stop the query on DuckDB. For Spark SQL and the DataFrame API only: there a CAST the
    person wrote is read as a TryCast, so a plain Cast to a timestamp came from to_timestamp.
    Databricks SQL is ANSI, so its path (engines/local_sql.py) doesn't use this."""
    for node in list(statement.find_all(exp.StrToTime, exp.Cast)):
        if isinstance(node, exp.TryCast) and node.meta.get(_SPARK_DATE_CAST):
            # Spark reads text as a date by its own rules: '24-02-29' and '-7-7-7-7-7' are NULL, where DuckDB
            # reads the year 24, or a date before year 1 that can't be fetched.
            read: exp.Expression = exp.paren(spark_builtins_sql.text_date(node.this))
            if node is statement:
                return read
            node.replace(read)
        elif isinstance(node, exp.StrToTime):
            node.set("safe", True)
        elif type(node) is exp.Cast and node.to.this in _TIMESTAMPS and not _typed_literal(node):
            # to_timestamp gives Spark's timestamp: with time zone, text read in the session's zone
            to = exp.DataType.build("TIMESTAMPTZ") if _to_timestamp_call(node) else node.to
            replacement = exp.TryCast(this=node.this, to=to)
            replacement.meta.update(spark_sql_names.kept(node))  # double(x) keeps the name Spark gives it
            if node is statement:
                return replacement
            node.replace(replacement)
    return statement


# Spark's date plus an interval of years, months, weeks or days is a date (DateAddYMInterval, DateAdd,
# DateAddInterval); DuckDB's is a timestamp. An interval with hours or less is a timestamp in both.
_DATE_UNITS = frozenset({"YEAR", "YEARS", "MONTH", "MONTHS", "WEEK", "WEEKS", "DAY", "DAYS"})
_DATES = (exp.CurrentDate, exp.TsOrDsToDate, exp.LastDay, exp.DateFromParts)


def _whole_days(node: exp.Expression) -> bool:
    """An interval of years, months, weeks or days only (INTERVAL 1 MONTH 2 DAY is read as a sum)."""
    if isinstance(node, exp.Interval):
        unit = node.args.get("unit")
        return isinstance(unit, exp.Var) and unit.name.upper() in _DATE_UNITS
    return isinstance(node, exp.Add) and _whole_days(node.this) and _whole_days(node.expression)


def _known_date(node: exp.Expression) -> bool:
    """Whether ``node`` is a date as written: DATE'...', a cast to DATE, current_date(), to_date..."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, (exp.Cast, exp.TryCast)):
        return node.to.is_type(exp.DataType.Type.DATE)
    return isinstance(node, _DATES)


def _date_plus_days(node: exp.Add | exp.Sub) -> bool:
    """date + INTERVAL 1 MONTH, INTERVAL 2 DAY + date, date - INTERVAL 1 YEAR: a date in Spark. A column's
    type isn't known here; spark_decimals.spark_decimal_types gives a DATE column's sum its type."""
    left, right = node.this, node.expression
    if _whole_days(right) and _known_date(left):
        return True
    return isinstance(node, exp.Add) and _whole_days(left) and _known_date(right)


def _spark_dates(statement: exp.Expression) -> exp.Expression:
    """Keep Spark's date results where sqlglot's DuckDB SQL differs: date_add and date_sub return
    a date (DuckDB's date + INTERVAL is a timestamp), as does a date plus an interval of whole days
    or months; trunc(date, 'MM') returns a date, and Spark's unit spellings ('MM', 'YYYY') become
    ones DuckDB reads."""
    # Deepest first: a node is replaced by a cast of its copy, so a trunc inside a trunc must have its unit
    # spelled for DuckDB before the outer one copies it (trunc(trunc(d, 'MM'), 'MONTH') kept 'MM' and stopped).
    for node in reversed(list(statement.find_all(exp.TsOrDsAdd, exp.DateTrunc, exp.TimestampTrunc, exp.Add, exp.Sub))):
        if isinstance(node, (exp.Add, exp.Sub)):
            if node is statement or not _date_plus_days(node):
                continue
        elif isinstance(node, (exp.DateTrunc, exp.TimestampTrunc)):
            unit = node.args.get("unit")
            spark_trunc = isinstance(unit, exp.Literal)  # trunc(date, 'MM'); date_trunc('MM', ts) has a Var
            name = unit.name.upper() if unit is not None else ""
            if name in _SPARK_UNITS:
                node.set("unit", exp.Literal.string(_SPARK_UNITS[name]) if spark_trunc else exp.var(_SPARK_UNITS[name]))
            if not spark_trunc:
                continue
        node.replace(exp.cast(node.copy(), exp.DataType.Type.DATE))
    return statement


# timestampdiff(unit, start, end) counts whole units elapsed, as Java's ChronoUnit.between does for Spark:
# up to WEEK by the microseconds between the two (a DAY is 86400 seconds, in the session's UTC), rounded
# toward zero; MONTH, QUARTER and YEAR by whole months, where a month has elapsed once the calendar day
# and time reach the start's. sqlglot writes DuckDB's date_diff, which counts the boundaries crossed
# instead: timestampdiff(MONTH, '2021-02-28 12:00:00', '2021-03-28 11:59:59') is 1 there, 0 in Spark.
_DIFF_MICROS = {"MICROSECOND": 1, "MILLISECOND": 1_000, "SECOND": 1_000_000, "MINUTE": 60_000_000,
                "HOUR": 3_600_000_000, "DAY": 86_400_000_000, "WEEK": 604_800_000_000}
_DIFF_MONTHS = {"MONTH": 1, "QUARTER": 3, "YEAR": 12}
_MICROS_BETWEEN = "CAST((epoch_us(CAST(_e AS TIMESTAMP)) - epoch_us(CAST(_s AS TIMESTAMP))) // {n} AS BIGINT)"
# Java's LocalDateTime.until: the end date moves a day toward the start when its time of day hasn't
# reached the start's, then whole months are (month * 32 + day) apart, divided by 32 rounding toward zero
_END_DAY = ("CASE WHEN CAST(_e AS DATE) > CAST(_s AS DATE) AND CAST(CAST(_e AS TIMESTAMP) AS TIME) < "
            "CAST(CAST(_s AS TIMESTAMP) AS TIME) THEN CAST(_e AS DATE) - 1 WHEN CAST(_e AS DATE) < CAST(_s AS DATE) "
            "AND CAST(CAST(_e AS TIMESTAMP) AS TIME) > CAST(CAST(_s AS TIMESTAMP) AS TIME) THEN CAST(_e AS DATE) + 1 "
            "ELSE CAST(_e AS DATE) END")
_PACKED = "((year({d}) * 12 + month({d})) * 32 + day({d}))"
_MONTHS_BETWEEN = f"CAST((({_PACKED.format(d='_end_day')} - {_PACKED.format(d='CAST(_s AS DATE)')}) // 32) // {{n}} AS BIGINT)"


def _diff_template(sql_text: str, **args: exp.Expression) -> exp.Expression:
    def put(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Column) and not node.table and node.name.startswith("_") and node.name[1:] in args:
            return exp.paren(args[node.name[1:]].copy(), copy=False)
        return node
    return sqlglot.parse_one(sql_text, read="duckdb").transform(put)


def _spark_timestampdiff(statement: exp.Expression) -> exp.Expression:
    """timestampdiff (and the datediff, date_diff and timediff spellings of it) counting whole units, as Spark does."""
    # innermost first, so one inside another's arguments is written before the outer one copies them
    for node in reversed(list(statement.find_all(exp.TimestampDiff, bfs=False))):
        unit = node.text("unit").upper()
        start, end = node.expression, node.this
        if unit in _DIFF_MICROS:
            new = _diff_template(_MICROS_BETWEEN.format(n=_DIFF_MICROS[unit]), s=start, e=end)
        elif unit in _DIFF_MONTHS:
            end_day = _diff_template(_END_DAY, s=start, e=end)
            new = _diff_template(_MONTHS_BETWEEN.format(n=_DIFF_MONTHS[unit]), s=start, end_day=end_day)
        else:
            continue
        if node is statement:
            return new
        node.replace(new)
    return statement


_TIME_TYPES = "'DATE', 'TIMESTAMP', 'TIMESTAMP WITH TIME ZONE', 'TIMESTAMP_S', 'TIMESTAMP_MS', 'TIMESTAMP_NS'"
_NTZ_TYPES = "'TIMESTAMP', 'TIMESTAMP_S', 'TIMESTAMP_MS', 'TIMESTAMP_NS'"


def _strptime_format(node: exp.Expression) -> tuple[str, bool]:
    """The DuckDB strptime format, as SQL, for a Spark datetime pattern sqlglot has read into ``node``,
    and whether the pattern has a year. S, SS and SSS (fractions of a second) become %g, and quoted
    text ('T', 'Z') stays literal; anything else sqlglot leaves untranslated is refused, since
    strptime would quietly match nothing."""
    from sqlglot.dialects.duckdb import DuckDB
    from sqlglot.dialects.spark import Spark
    # sqlglot has already turned pattern letters into its own %-codes, inside quotes too: turn
    # those back into the letters they came from (the shortest spelling of each).
    letters: dict[str, str] = {}
    for spark, code in sorted(Spark.TIME_MAPPING.items(), key=lambda kv: -len(kv[0])):
        letters[code] = spark
    codes = re.compile("|".join(re.escape(c) for c in sorted(letters, key=len, reverse=True)))
    generator = DuckDB().generator()
    out = []
    for i, piece in enumerate(re.split(r"('(?:[^']|'')*')", node.args["format"].name)):
        if i % 2:  # 'quoted text', as Spark writes a literal ('' is a quote)
            text = "'" if piece == "''" else codes.sub(lambda m: letters[m.group()], piece[1:-1]).replace("''", "'")
            out.append(text.replace("%", "%%"))
            continue
        piece = generator.format_time(exp.StrToUnix(format=exp.Literal.string(piece))) or "''"
        piece = re.sub(r"(?<![%S])S{1,3}(?!S)", "%g", sqlglot.parse_one(piece, read="duckdb").name)
        if re.search(r"[A-Za-z']", re.sub(r"%-?[A-Za-z%]", "", piece)):
            raise ValueError(f"unix_timestamp can't read part of its format ({piece}) on this PC. Use pattern "
                             "letters such as yyyy, MM, dd, HH, mm, ss and SSS.")
        out.append(piece)
    fmt = "".join(out)
    return exp.Literal.string(fmt).sql("duckdb"), bool(re.search(r"%-?[Yy]", fmt.replace("%%", "")))


def _as_timestamp(value: exp.Expression) -> str:
    """A date, timestamp or text as a timestamp, as Spark reads one (text that isn't one is NULL)."""
    return f"TRY_CAST({duckdb_sql(value)} AS TIMESTAMP)"


# Spark's hash is Murmur3 (32-bit, seed 42) and xxhash64 is XXH64 (seed 42); DuckDB's hash is
# neither. spark_fixes gives Spark's value (spark_hash.py); paths without it refuse them (EA-017).
_SPARK_HASHES = ("HASH", "XXHASH64")
_SPARK_HASH = ("{name}() can't run on this PC the way it runs in Fabric, so nothing ran: Spark's {name} gives "
               "a different number from the hash this PC has. Run it in Fabric, or use md5() or sha2(x, 256) "
               "if any stable hash will do.")
_SLICE_INDEX_0 = ("The index 0 is invalid. An index shall be either < 0 or > 0 "
                  "(the first element has index 1).")
_SLICE_LENGTH = "Unexpected value for length in function slice: length must be greater than or equal to 0."


# Functions this module rewrites into longer DuckDB SQL; a select of one keeps the name Spark gives it.
_REWRITTEN = (exp.IgnoreNulls, exp.AddMonths, exp.StrToUnix, exp.Substring, exp.ArraySlice, exp.MonthsBetween,
              exp.TsOrDsAdd, exp.DateTrunc, exp.TimestampTrunc, exp.DayOfWeek, *_SORTS,
              exp.Quantile, exp.ArrayDistinct, exp.ArrayIntersect, exp.ArrayExcept, exp.LastDay, exp.NextDay)


# Operators Spark writes in parentheses in a column's name: "(a + 1)", "(a = b)".
_SPARK_PARENTHESISED = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod, exp.IntDiv, exp.EQ, exp.NEQ, exp.NullSafeEQ,
                        exp.GT, exp.GTE, exp.LT, exp.LTE, exp.And, exp.Or, exp.Not, exp.Is)


def spark_name(column: exp.Expression) -> str:
    """The name Spark gives an unnamed selected expression: functions in lower case, each operator in
    parentheses ("(a + 1)", "(NOT a)", "(a IS NULL)", "(- a)") and a decimal's parameters without a space ("DECIMAL(10,2)")."""
    copy = column.copy()
    for call in list(copy.find_all(exp.ToChar)):   # sqlglot writes to_char(n, fmt) as a CAST for Spark
        named = exp.Anonymous(this="to_char", expressions=[a for a in (call.this, call.args.get("format")) if a])
        if call is copy:
            copy = named
        else:
            call.replace(named)
    # Spark writes these its own way: UnaryMinus as "(- x)" and IsNotNull as "(x IS NOT NULL)", which
    # sqlglot reads as NOT (x IS NULL). Innermost first, each operand formatted the same way.
    for unary in reversed(list(copy.find_all(exp.Neg, exp.Not))):
        if unary.find_ancestor(exp.Lambda):
            continue
        inner = unary.this.unnest() if isinstance(unary, exp.Not) else unary.this
        if isinstance(unary, exp.Neg) and not isinstance(unary.this, exp.Literal):  # -1 is the literal -1
            text = f"(- {spark_name(unary.this)})"
        elif isinstance(unary, exp.Not) and isinstance(inner, exp.Is) and isinstance(inner.expression, exp.Null):
            text = f"({spark_name(inner.this)} IS NOT NULL)"
        else:
            continue
        if unary is copy:
            return text
        unary.replace(exp.Var(this=text))
    for node in reversed(list(copy.find_all(*_SPARK_PARENTHESISED))):
        if isinstance(node.parent, exp.Paren) or node.find_ancestor(exp.Lambda):
            continue  # a lambda's body keeps the form it was written in (Spark names it lambdafunction(...))
        wrapper = exp.Paren()
        if cast(Any, node) is copy:  # sqlglot's Condition isn't typed as an Expression
            wrapper.set("this", node)
            copy = wrapper
        else:
            node.replace(wrapper)
            wrapper.set("this", node)
    for kind in list(copy.find_all(exp.DataType)):
        if kind.this == exp.DataType.Type.DECIMAL and kind.expressions:  # Spark's DecimalType.sql
            kind.replace(exp.Var(this=kind.sql("spark").replace(" ", "")))
    return copy.sql("spark", normalize_functions="lower")


_BUILTIN_NAMES = spark_builtins_sql.names()


def _no_nul(name: str) -> str:
    """A column name Spark gives with a NUL in it ('a\\0b' is named a, U+0000, b), with U+FFFD in its place: a
    name on this PC can't hold one (KfDuckDB), and the value itself is kept."""
    return name.replace("\x00", "\ufffd")


def _spark_names(statement: exp.Expression) -> exp.Expression:
    """Name each selected expression without AS as Spark names it ("upper(a)", "locate(b, s, 1)"), not after
    the DuckDB SQL it becomes (spark_sql_names); one that module can't name keeps the older rule: named
    by spark_name when this module rewrites it."""
    qualifiers = spark_sql_names.qualifiers_of(statement)  # once: per column, a wide select took quadratic time
    for select in statement.find_all(exp.Select):
        for i, column in enumerate(select.expressions):
            if isinstance(column, (exp.Alias, exp.Column, exp.Star)):
                continue
            named = spark_sql_names.column_name(column, statement, qualifiers)
            if named is not None:
                select.expressions[i] = exp.alias_(column, _no_nul(named), quoted=True)
                select.expressions[i].parent = select
                continue
            if not (
                    column.find(*_REWRITTEN, *spark_builtins_sql.typed_classes())
                    or any(str(a.this).upper() in _ANON_TEMPLATES or str(a.this).upper() in _MAP_LAMBDAS
                           or str(a.this).upper() == "PMOD"
                           or str(a.this).upper() in _BUILTIN_NAMES
                                                    for a in column.find_all(exp.Anonymous))
                    or any(r.args.get("finish") is not None for r in column.find_all(exp.Reduce))
                    # Spark's CAST is DuckDB's TRY_CAST, and casts to whole numbers and timestamps are written out.
                    or column.find(exp.Cast, exp.TryCast)):
                continue
            name = spark_name(column)
            select.expressions[i] = exp.alias_(column, _no_nul(name), quoted=True)
            select.expressions[i].parent = select
    return statement


def refuse_spark_hashes(node: exp.Expr) -> None:
    """ValueError if Spark SQL ``node`` calls hash or xxhash64 (_SPARK_HASH). The Local data engine's
    Spark SQL calls it: it doesn't go through spark_fixes, where spark_builtins_sql gives Spark's value."""
    for call in node.find_all(exp.Anonymous):
        if str(call.this).upper() in _SPARK_HASHES:
            raise ValueError(_SPARK_HASH.format(name=str(call.this).lower()))


def spark_substring(node: exp.Expression) -> exp.Expression:
    """Spark's substring counts position 0 as 1 (substring('hello', 0, 2) is 'he'); DuckDB starts
    before the first character and returns 'h'.

    unix_timestamp also takes a date or timestamp (DuckDB's strptime takes only text), reads its
    value in the session time zone, is NULL for text that doesn't match the format, and is a whole
    number of seconds, as in Spark.

    add_months is a date, as in Spark, also for text or a timestamp (text that isn't a date is NULL).

    slice refuses index 0 and a negative length, and element_at an array's index 0, as in Spark.

    months_between counts the time of day in whole seconds and rounds to 8 digits, as in Spark.

    first(x, true) and last(x, true) skip NULLs as aggregates too (DuckDB takes IGNORE NULLS only
    in a window).

    hash and xxhash64 aren't DuckDB's hash: spark_builtins_sql writes them as Spark computes them."""
    for ignore in list(node.find_all(exp.IgnoreNulls)):
        agg = ignore.this
        if not isinstance(agg, (exp.First, exp.Last, exp.FirstValue, exp.LastValue)):
            continue
        name = "first" if isinstance(agg, (exp.First, exp.FirstValue)) else "last"
        # the value goes back in as the node it is, not as DuckDB text read again: d / 3 read back is
        # d / NULLIF(3, 0), which spark_decimals types as a division by an int column (decimal(21,13), not
        # Spark's decimal(14,6) for the literal 3) and which no longer stops on 0 with ANSI on (WR-924)
        value = "__fd_ignored_value__"
        if isinstance(ignore.parent, exp.Window):  # sqlglot drops the IGNORE NULLS DuckDB's windows take
            window = ignore.parent.copy()
            window.set("this", exp.column("__fd_ignoring__"))
            text = duckdb_sql(window).replace("__fd_ignoring__", f"{name}_value({value} IGNORE NULLS)", 1)
            target: exp.Expression = ignore.parent
        else:
            text, target = f"{name}({value}) FILTER (WHERE {value} IS NOT NULL)", ignore
        written = cast(exp.Expression, sqlglot.parse_one(text, read="duckdb"))
        # only inside the function: the window's PARTITION BY and ORDER BY are the user's text, where a column of
        # the placeholder's name is their own column
        scope = written.this if isinstance(written, exp.Window) else written
        for n, place in enumerate([c for c in scope.find_all(exp.Column) if c.name == value]):
            place.replace(agg.this if n == 0 else agg.this.copy())
        swapped = target.replace(written)
        node = swapped if target is node else node
    for months in list(node.find_all(exp.AddMonths)):  # Spark's add_months is a date, whatever it's given
        months.set("this", exp.TryCast(this=exp.TryCast(this=months.this, to=exp.DataType.build("TIMESTAMP")),
                                       to=exp.DataType.build("DATE")))
        swapped = months.replace(exp.cast(months.copy(), exp.DataType.Type.DATE))
        node = swapped if months is node else node
    for kind in node.find_all(exp.DataType):  # struct< > reads as a struct with no fields
        if kind.this == exp.DataType.Type.STRUCT and not kind.expressions:
            raise ValueError(_EMPTY_STRUCT)
    for constraint in list(node.find_all(exp.NotNullColumnConstraint)):  # DuckDB has no NOT NULL in a struct
        holder = constraint.parent
        column = holder.parent if holder else None
        if holder is not None and isinstance(column, exp.ColumnDef) and isinstance(column.parent, exp.DataType):
            holder.pop()
    for part in list(node.find_all(exp.ArraySlice)):  # Spark refuses index 0 and a negative length
        if not part.args.get("is_length"):
            continue
        for key, refused, message in (("start", lambda n: n == 0, _SLICE_INDEX_0),
                                      ("end", lambda n: n < 0, _SLICE_LENGTH)):
            bound = part.args.get(key)
            if bound is None:
                continue
            v = duckdb_sql(bound)
            try:
                if not refused(int(v)):
                    continue  # a whole number Spark takes
            except ValueError:
                pass
            test = "= 0" if key == "start" else "< 0"
            part.set(key, sqlglot.parse_one(
                f"CASE WHEN {v} {test} THEN error({exp.Literal.string(message).sql('duckdb')}) ELSE {v} END",
                read="duckdb"))
    for item in list(node.find_all(exp.Bracket)):  # element_at: an array's index 0 is refused, try_element_at's too
        if item.args.get("offset") != 1 or len(item.expressions) != 1:  # (WR-377: Spark refuses both)
            continue
        v = duckdb_sql(item.expressions[0])
        try:
            if int(v) != 0:
                continue
        except ValueError:
            pass
        # The index goes in as its node (_with_args): written from text, a rewrite inside it was lost, so
        # element_at(m, a[k]) read a[k] from 1 and element_at(m, get(a, 0)) called DuckDB's get (WR-373). It is
        # read once, through a one-element list, so nested element_at calls grow the SQL linearly.
        index = item.expressions[0]
        item.set("expressions", [_with_args(
            "(LIST_TRANSFORM([{'kf_i': fj_arg0, 'kf_a': typeof(fj_arg1) LIKE '%[]'}], kf_e -> "
            f"CASE WHEN kf_e.kf_a AND TRY_CAST(kf_e.kf_i AS BIGINT) = 0 "
            f"THEN error({exp.Literal.string(_SLICE_INDEX_0).sql('duckdb')}) ELSE kf_e.kf_i END))[1]",
            [index, item.this.copy()], copy=False)])
    for between in list(node.find_all(exp.MonthsBetween)):
        later, earlier = (_as_timestamp(between.this), _as_timestamp(between.expression))
        month_count = (f"((year({later}) * 12 + month({later})) - (year({earlier}) * 12 + month({earlier})))")
        same = (f"day({later}) = day({earlier}) OR (day({later}) = day(last_day({later})) "
                f"AND day({earlier}) = day(last_day({earlier})))")
        # each time of day in whole seconds, as Spark's MICROSECONDS.toSeconds cuts it (WR-937: .9 s counted)
        seconds = (f"((epoch_us({later}) - epoch_us(date_trunc('day', {later}))) // 1000000 "
                   f"- (epoch_us({earlier}) - epoch_us(date_trunc('day', {earlier}))) // 1000000)")
        value = (f"CASE WHEN {same} THEN CAST({month_count} AS DOUBLE) ELSE {month_count} + "
                 f"((day({later}) - day({earlier})) * 86400 + {seconds}) / 2678400.0 END")
        roundoff = between.args.get("roundoff")
        if not (isinstance(roundoff, exp.Boolean) and roundoff.this is False):
            value = f"round({value}, 8)"
        swapped = between.replace(cast(exp.Expression, sqlglot.parse_one(value, read="duckdb")))
        node = swapped if between is node else node
    for unix in list(node.find_all(exp.StrToUnix)):
        # The argument goes in as its node (_with_args), so a call in it is still rewritten by the later passes.
        value = "fj_arg0"
        pattern = spark_builtins_sql.written_pattern(unix) if unix.args.get("format") else None
        if pattern is not None:  # read as Spark reads its pattern (spark_datetime)
            name = unix.meta.get(spark_sql_names._NAME) or "unix_timestamp"
            parsed = spark_datetime.parse_sql(pattern, name).replace("fj_arg0", f"({value})")
        else:
            fmt, has_year = _strptime_format(unix) if unix.args.get("format") else ("'%Y-%m-%d %H:%M:%S'", True)
            # Without a year Spark reads the date as 1970-01-01; strptime starts from 1900-01-01.
            parsed = f"try_strptime(CAST({value} AS VARCHAR), {fmt})" + ("" if has_year else " + INTERVAL 70 YEAR")
        # A timestamp_ntz (DuckDB's TIMESTAMP) is read as UTC, as Spark reads it; a date and text are read in
        # the session's time zone. The seconds are truncated toward zero, as Spark divides its microseconds
        # (WR-258): 1969-12-31 23:59:59.9995 is 0, where floor gave -1.
        swapped = unix.replace(_with_args(
            f"CAST(trunc(CASE WHEN typeof({value}) IN ({_NTZ_TYPES}) THEN epoch(TRY_CAST({value} AS TIMESTAMP)) "
            f"WHEN typeof({value}) IN ({_TIME_TYPES}) THEN epoch(TRY_CAST({value} AS TIMESTAMPTZ)) "
            f"ELSE epoch(CAST({parsed} AS TIMESTAMPTZ)) END) AS BIGINT)", [unix.this]))
        node = swapped if unix is node else node
    for sub in list(node.find_all(exp.Substring)):
        start = sub.args.get("start")
        if start is None:
            continue
        if isinstance(start, exp.Literal) and not start.is_string:
            if start.this == "0":
                sub.set("start", exp.Literal.number(1))
        elif not isinstance(start, (exp.Literal, exp.Neg)):  # -3 counts from the end in both
            sub.set("start", exp.Case(ifs=[exp.If(this=exp.EQ(this=start.copy(), expression=exp.Literal.number(0)),
                                                  true=exp.Literal.number(1))], default=start.copy()))
        if sub.args.get("length") is None:
            # Spark's substring(s, pos) is substringSQL(pos, Int.MaxValue), whose end is pos + that length: from
            # pos -2147483648 it ends one before the end ('hell' of 'hello'), where DuckDB's two-argument
            # substring kept the whole text. DuckDB's three-argument substring counts the end the same way.
            sub.set("length", exp.Literal.number(2147483647))
        _spark_negative_length(sub)
    return node


def _spark_negative_length(sub: exp.Substring) -> None:
    """substring(s, pos, len) with a len below 0 is empty in Spark (UTF8String.substringSQL: the end is pos + len,
    before the start), and NULL when s or pos is NULL. DuckDB counts len back from pos instead:
    substring('Hello World', -1, -6) was 'o Worl'. A len written as 0 or more needs nothing."""
    length = sub.args.get("length")
    if length is None or sub.meta.get("kf_negative_length") or (
            isinstance(length, exp.Literal) and not length.is_string):
        return
    empty = exp.Substring(this=sub.this.copy(), start=exp.Add(
        this=exp.Mul(this=exp.paren(sub.args["start"].copy()), expression=exp.Literal.number(0)),
        expression=exp.Literal.number(1)), length=exp.Literal.number(0))  # '' of s's type, NULL for a NULL s or pos
    empty.meta.update(sub.meta)  # spark_builtins_sql's mark: s is read as text there too, as Spark reads it
    kept = sub.copy()
    kept.meta["kf_negative_length"] = True
    sub.replace(exp.Case(ifs=[exp.If(this=exp.LT(this=exp.paren(length.copy()), expression=exp.Literal.number(0)),
                                     true=empty)], default=kept))


def _lakehouse() -> Any:
    """The lakehouse module, imported only when a statement reads a lakehouse table, so this module's
    translation functions load without it (Academy's learner process has no lakehouse; DBA-003)."""
    from . import lakehouse
    return lakehouse


def bind_tables(statement: exp.Expression, con: duckdb.DuckDBPyConnection, views: dict[str, str],
                is_local: Callable[[str], bool] = lambda _name: False) -> None:
    """Point every lakehouse table ``statement`` names at a Delta dataset registered on ``con``.

    ``is_local(name)`` says a name is already a view or table on ``con`` (like a Spark temp
    view), so it is left alone."""
    ctes = {c.alias_or_name.lower() for c in statement.find_all(exp.CTE)}
    # CREATE ... v AS ...: v is what the statement makes, not a lakehouse table to read.
    made = statement.this if isinstance(statement, exp.Create) else None
    made = made.this if isinstance(made, exp.Schema) else made
    for table in list(statement.find_all(exp.Table)):
        if not isinstance(table.this, exp.Identifier):
            continue  # a table function such as range(10)
        if table is made:
            continue
        if not table.db and (table.name.lower() in ctes or is_local(table.name) or table.name in views.values()):
            continue
        # lakehouse.table_ref checks the parts: a catalog is only allowed as the lakehouse's own name.
        name = table_name(table)
        point = _time_travel(table)  # VERSION AS OF n, TIMESTAMP AS OF '...', or Databricks' sales@v3
        opened, at = None, {}
        if point is None:
            # The latest version is looked up each time, so a table written since an earlier statement
            # on a long-lived connection (spark on this PC) is read as it is now, as Spark does. Its
            # location is part of the key: in a proof, a table it wrote is read from the proof's copy.
            opened = _lakehouse().open_table(name)
            key = f"{name.lower()}@{opened.table_uri}#{opened.version()}"
        else:
            key, at = f"{name.lower()}@{point}", point_args(point)
        if key not in views:
            views[key] = f"__lakehouse_table_{next(_VIEW_NAMES)}"
            opened = opened or _lakehouse().open_table(name, **at)
            con.register(views[key], _lakehouse().table_dataset(opened))
        # Keep the name the query used as the alias, so sales.Country still resolves.
        alias = table.args.get("alias") or exp.TableAlias(this=exp.to_identifier(table.name))
        table.replace(exp.Table(this=exp.to_identifier(views[key]), alias=alias))


def table_name(table: exp.Table) -> str:
    """``table``'s name as lakehouse.table_ref reads it: catalog, schema and name, each in backticks when
    it holds a dot or a backtick (`` `dbo.sales` `` stays one name), so no part is dropped or split."""
    def part(p: str) -> str:
        return "`" + p.replace("`", "``") + "`" if "." in p or "`" in p else p
    return ".".join(part(p) for p in (table.catalog, table.db, table.name) if p)


def is_local(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    """Whether ``name`` is a view or table already on ``con`` (a temp view an earlier statement made),
    for bind_tables. Case is ignored, as identifiers are in Spark SQL and DuckDB."""
    return bool(con.execute("SELECT 1 FROM duckdb_views() WHERE lower(view_name) = lower(?) "
                            "UNION ALL SELECT 1 FROM duckdb_tables() WHERE lower(table_name) = lower(?)",
                            [name, name]).fetchall())


def superseded(views: dict[str, str]) -> list[str]:
    """Keys in ``views`` (from bind_tables) for a table's latest version that a newer version of the
    same table, registered later, replaced. A time travel point is never superseded."""
    newest: dict[str, str] = {}
    old = []
    for key in views:  # in the order they were registered
        if "#" not in key:
            continue
        table = key.rpartition("#")[0]
        if table in newest:
            old.append(newest[table])
        newest[table] = key
    return old


def _time_travel(table: exp.Table) -> str | None:
    """A table's time travel point as "v<n>" or "t<time>", taken off the table so DuckDB never
    sees it; None to read the latest version."""
    version = table.args.get("version")
    if isinstance(version, exp.Version):
        if str(version.args.get("kind", "")).upper() != "AS OF":
            raise ValueError("Only VERSION AS OF and TIMESTAMP AS OF can be read on this PC.")
        value = version.expression.name if isinstance(version.expression, exp.Literal) else version.expression.sql("spark")
        table.set("version", None)
        return f"v{value}" if str(version.this).upper() == "VERSION" else f"t{value}"
    alias = table.args.get("alias")
    if isinstance(alias, exp.TableAlias) and isinstance(alias.this, exp.Parameter):  # sales@v3 (Databricks)
        value = alias.this.name
        table.set("alias", None)
        if re.fullmatch(r"[vV]\d+", value):
            return f"v{value[1:]}"
        if re.fullmatch(r"\d{14,17}", value):  # yyyyMMddHHmmssSSS
            return f"t{value[:4]}-{value[4:6]}-{value[6:8]} {value[8:10]}:{value[10:12]}:{value[12:14]}"
        raise ValueError(f"{table.name}@{value} isn't a version (@v3) or a time (@20261020130000000).")
    return None


def point_args(point: str) -> dict[str, str]:
    return {"version": point[1:]} if point.startswith("v") else {"timestamp": point[1:]}


def history_query(statement: exp.Expression, con: duckdb.DuckDBPyConnection,
                  views: dict[str, str]) -> exp.Expression:
    """DESCRIBE HISTORY t becomes a query over the table's Delta log; any other statement is
    returned as it is."""
    if not (isinstance(statement, exp.Describe) and str(statement.args.get("style") or "").upper() == "HISTORY"):
        return statement
    table = statement.this
    name = table_name(table)  # `dbo.sales` stays one name, so it's refused rather than read as dbo.sales
    view = f"__lakehouse_history_{len(views)}"
    views[f"history:{name.lower()}:{len(views)}"] = view
    con.register(view, _lakehouse().table_history(name).to_arrow())
    return cast(exp.Expression, sqlglot.parse_one(f"SELECT * FROM {view} ORDER BY version DESC", read="duckdb"))


READ_ONLY = (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)


def check_read_only(statements: list[exp.Expression]) -> exp.Expression:
    """The one statement of a sandboxed query, if it only reads (SELECT, WITH ... SELECT, UNION)."""
    if len(statements) != 1:
        raise ValueError("Send one statement at a time.")
    statement = statements[0]
    if not isinstance(statement, READ_ONLY) or any(
            isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
                              exp.Command, exp.Copy)) for node in statement.walk()):
        raise PermissionError("Only queries that read (SELECT) can run here.")
    return statement


class KfDuckDB(DuckDB):
    """DuckDB's dialect, reading a query that starts ``SELECT :name`` and with every lambda written as ``LAMBDA x : body``. DuckDB 2.0 refuses the old
    ``x -> body`` ("Deprecated lambda arrow"); DuckDB 1.3 and later read both. sqlglot before 30.25
    writes the arrow, including in lambdas it makes itself (initcap), unless a lambda is marked
    ``colon`` (#1341)."""

    class Parser(DuckDB.Parser):  # type: ignore[misc,valid-type]  # as Generator below
        def _parse_expression(self) -> exp.Expr | None:
            """sqlglot's DuckDB parser reads ``word :`` as DuckDB's prefix alias (``SELECT v: 1``), and it
            tries that on a statement's first token too, so ``SELECT :n + 1`` stopped with "Required keyword:
            'this' missing" while ``SELECT 1 + :n`` was read. A prefix alias is only a name, so a keyword such
            as SELECT before the colon is read as it would be without one, and ``:n`` stays a parameter."""
            if self._next and self._next.token_type == TokenType.COLON and self._curr \
                    and self._curr.token_type not in self.ALIAS_TOKENS:
                return sqlglot.parser.Parser._parse_expression(self)  # the base reading, without the prefix alias
            return super()._parse_expression()

    class Generator(DuckDB.Generator):  # type: ignore[misc,valid-type]  # sqlglot sets Generator per dialect at run time
        TRANSFORMS = {**DuckDB.Generator.TRANSFORMS, exp.Lateral: lambda self, e: self.kf_lateral_sql(e)}

        def kf_lateral_sql(self, expression: exp.Lateral) -> str:
            """LATERAL VIEW [OUTER] posexplode(array) t AS pos, col: the position is Spark's int, and OUTER is a LEFT
            JOIN, so an empty or NULL array gives one row with the position NULL too, as in Spark (WR-1301).
            sqlglot's own form numbers that row 0 and types the position as a bigint."""
            this, alias = expression.this, expression.args.get("alias")
            if not (expression.args.get("view") and type(this) is exp.Posexplode and alias is not None
                    and len(alias.columns) == 2):
                base = DuckDB.Generator.TRANSFORMS.get(exp.Lateral)  # sqlglot's own LATERAL VIEW forms
                return base(self, expression) if base else super().lateral_sql(expression)
            pos, col = alias.columns
            rows = exp.select(exp.alias_(exp.cast(exp.column(pos.copy()) - 1, "INT"), pos.copy()), exp.column(col.copy())) \
                .from_(exp.Unnest(expressions=[this.this], offset=True,
                                  alias=exp.TableAlias(this=exp.to_identifier("kf_px"), columns=[col.copy(), pos.copy()])))
            joined = exp.Lateral(this=rows.subquery(alias.this.copy() if alias.this else None))  # v.pos reads it
            if expression.args.get("outer"):
                return self.sql(exp.Join(this=joined, side="LEFT", on=exp.true()))
            return self.sql(exp.Join(this=joined, kind="CROSS"))

        def lambda_sql(self, expression: exp.Lambda, arrow_sep: str = "->", wrap: bool = True) -> str:
            if not expression.args.get("colon"):
                expression = expression.copy()
                expression.set("colon", True)
            return super().lambda_sql(expression, arrow_sep=arrow_sep, wrap=wrap)

        # DuckDB 1.x reads a query's text only up to a NUL (U+0000): one in a quoted string stopped a valid
        # query with "unterminated quoted string", and one in a name ran the text before it alone, so
        # DELETE FROM t<NUL> WHERE k = 2 emptied t. A string holding one is written as its pieces joined by
        # CHR(0), the same value; a comment loses it; anywhere else the query is refused.
        def literal_sql(self, expression: exp.Literal) -> str:
            if not (expression.is_string and "\x00" in expression.this):
                return super().literal_sql(expression)
            parts: list[str] = []
            for i, piece in enumerate(expression.this.split("\x00")):
                parts += ["CHR(0)"] * bool(i) + [super().literal_sql(exp.Literal.string(piece))] * bool(piece)
            return "(" + " || ".join(parts) + ")"

        def sanitize_comment(self, comment: str) -> str:
            return super().sanitize_comment(comment.replace("\x00", " "))

        def generate(self, expression: exp.Expr, copy: bool = True) -> str:
            sql = super().generate(expression, copy=copy)
            if "\x00" in sql and self.unsupported_level == sqlglot.ErrorLevel.RAISE:
                raise UnsupportedError("a name or word outside quotes holds a NUL character (U+0000), which "
                                       "DuckDB on this PC can't read there.")
            return sql

        def ordered_sql(self, expression: exp.Ordered) -> str:
            """sqlglot leaves out an ascending sort's NULLS LAST, as DuckDB's own default; the Spark
            session's default puts NULLs first, so ``ORDER BY g NULLS LAST`` would sort them first."""
            # the sort key is written once, in place of a stand-in: writing it here and again in super() doubled
            # the work at every level of a nest of ORDER BYs (5 nested ARRAY_AGG ... WITHIN GROUP took minutes)
            this = expression.this
            if this is None:
                return super().ordered_sql(expression)
            expression.set("this", exp.var(_ORDERED_STAND_IN))
            try:
                sql = super().ordered_sql(expression)
            finally:
                expression.set("this", this)
            if not (expression.args.get("desc") or expression.args.get("nulls_first") is not False):
                head = _ORDERED_STAND_IN + (" ASC" if expression.args.get("desc") is False else "")
                if sql.startswith(head) and not sql[len(head):].startswith(" NULLS"):
                    sql = f"{head} NULLS LAST{sql[len(head):]}"
            if sql.count(_ORDERED_STAND_IN) != 1:  # super() read the key itself: write it its own way
                return super().ordered_sql(expression) if expression.args.get("desc") or \
                    expression.args.get("nulls_first") is not False else self._ordered_nulls_last(expression)
            return sql.replace(_ORDERED_STAND_IN, self.sql(this), 1)

        def _ordered_nulls_last(self, expression: exp.Ordered) -> str:
            sql = super().ordered_sql(expression)
            head = self.sql(expression, "this") + (" ASC" if expression.args.get("desc") is False else "")
            if sql.startswith(head) and not sql[len(head):].startswith(" NULLS"):
                sql = f"{head} NULLS LAST{sql[len(head):]}"
            return sql


_ORDERED_STAND_IN = "kf_ordered_key_9f3a"  # a name no query writes, stood in for an ORDER BY key while it is written


def _is_error(node: exp.Expr) -> bool:
    return isinstance(node, exp.Anonymous) and str(node.this).upper() == "ERROR"


def _stopping_keys(window: exp.Window, named: bool = False) -> list[exp.Expr]:
    """``window``'s PARTITION BY and ORDER BY keys holding an ERROR(); ``named``: of a WINDOW clause's window."""
    function = window.this
    while isinstance(function, (exp.IgnoreNulls, exp.RespectNulls, exp.Filter)):
        function = function.this
    if isinstance(function, exp.Func) == named:  # a WINDOW clause's window has a name in place of a function
        return []
    order = window.args.get("order")
    keys = [*(window.args.get("partition_by") or []), *(o.this for o in (order.expressions if order else []))]
    return [key for key in keys if any(_is_error(node) for node in key.find_all(exp.Anonymous))]


def _write_in(window: exp.Window, base: exp.Window) -> bool:
    """``base``'s PARTITION BY, ORDER BY and frame written into ``window``, which names it (its own ORDER BY or
    frame kept); False, with ``window`` left as it is, where SQL refuses the pair and DuckDB says so as it binds."""
    if window.args.get("partition_by") or (window.args.get("order") and base.args.get("order")) \
            or ((window.args.get("spec") or window.args.get("order")) and base.args.get("spec")):
        return False
    window.set("alias", None)
    window.set("partition_by", [k.copy() for k in base.args.get("partition_by") or []] or None)
    if base.args.get("order"):
        window.set("order", base.args["order"].copy())
    if base.args.get("spec"):
        window.set("spec", base.args["spec"].copy())
    return True


def _resolve_chains(select: exp.Select) -> dict[str, exp.Window] | None:
    """``select``'s WINDOW clause with each window naming another (w2 AS (w1 ORDER BY g)) written in, by name, so
    none names another; None, with nothing changed, where the clause gives a name twice, which SQL refuses and
    DuckDB says so as it binds. A chain w3 AS (w2), w2 AS (w1) resolves in as many rounds as it is long."""
    definitions = [d for d in select.args.get("windows") or [] if isinstance(d.this, exp.Identifier)]
    names = [str(d.this.name).lower() for d in definitions]
    if len(set(names)) < len(names):
        return None
    plain = {str(d.this.name).lower(): d for d in definitions if not d.args.get("alias")}
    for _ in definitions:
        grew = False
        for definition in definitions:
            alias = definition.args.get("alias")
            base = plain.get(alias.name.lower()) if isinstance(alias, exp.Identifier) else None
            if base is not None and base is not definition and _write_in(definition, base):
                plain[str(definition.this.name).lower()] = definition
                grew = True
        if not grew:
            break
    return plain


def _window_chains_resolved(statement: exp.Expr) -> exp.Expr:
    """DuckDB 1.5 loses a WINDOW clause window's PARTITION BY when a window adds a frame to a window that names it
    (WINDOW w1 AS (PARTITION BY p), w2 AS (w1 ORDER BY g) and OVER (w2 ROWS ...)), and an ANSI cast in that
    PARTITION BY with it: each clause window naming another has it written in, so every window names at most a
    plain one, which DuckDB 1.5 reads right (WR-170). DuckDB 2.0 refuses a window naming one written after it
    (WINDOW w2 AS (w1 ORDER BY g), w1 AS (...)), which Spark takes in any order: written in, none names another
    (WR-176)."""
    if not any(isinstance(d.this, exp.Identifier) and isinstance(d.args.get("alias"), exp.Identifier)
               for select in statement.find_all(exp.Select) for d in select.args.get("windows") or []):
        return statement
    statement = statement.copy()
    for select in list(statement.find_all(exp.Select)):
        _resolve_chains(select)
    return statement


def _inline_named_windows(select: exp.Select) -> None:
    """Each window of ``select`` naming one of its WINDOW clause's windows with a key holding an ERROR() (WINDOW w
    AS (ORDER BY CAST(x AS INT))) with that window's PARTITION BY, ORDER BY and frame written in it (a frame of
    its own kept); the clause's window dropped once nothing names it. A clause window naming such a window (w2 AS
    (w1 ORDER BY g)) has it written in first (WR-168)."""
    plain = _resolve_chains(select)
    if plain is None:
        return
    # a key holding an ERROR() from any step of a chain (w2 AS (w1 ORDER BY CAST(x AS INT)))
    named = {name: d for name, d in plain.items() if _stopping_keys(d, named=True)}
    if not named:
        return
    for window in list(select.find_all(exp.Window)):
        alias = window.args.get("alias")
        if window.parent_select is not select or not isinstance(window.this, exp.Expr) \
                or isinstance(window.this, exp.Identifier) or not isinstance(alias, exp.Identifier) \
                or (base := named.get(alias.name.lower())) is None:
            continue
        _write_in(window, base)
    # named by a window of the select, or by a clause window left as it is
    still = {str(w.args["alias"].name).lower() for w in select.find_all(exp.Window)
             if w.parent_select is select and isinstance(w.args.get("alias"), exp.Identifier)}
    kept = [d for d in select.args.get("windows") or [] if str(d.this.name).lower() not in named
            or str(d.this.name).lower() in still]
    select.set("windows", kept or None)


def _window_keys_without_error(statement: exp.Expr) -> exp.Expr:
    """DuckDB 2.0 binds no volatile PARTITION BY or ORDER BY key of a window, and ERROR() is volatile, so an ANSI
    cast in a key (rank() OVER (ORDER BY CAST(x AS INT))) failed to bind there. Each key keeps its value with the
    ERROR()s as NULL, and a count of the keys as written, over the same partitions, still stops on every row a
    key stops on, as Spark does when it sorts. A window named in a WINDOW clause with such a key is first written
    out in each window that names it (WR-167)."""
    if not any(_stopping_keys(window) or _stopping_keys(window, named=True) for window in statement.find_all(exp.Window)):
        return statement
    statement = statement.copy()
    for select in list(statement.find_all(exp.Select)):
        _inline_named_windows(select)
    for window in list(statement.find_all(exp.Window)):
        stopping = _stopping_keys(window)
        if not stopping:
            continue
        checks = [key.copy() for key in stopping]
        for key in stopping:
            for node in [n for n in key.find_all(exp.Anonymous) if _is_error(n)]:
                node.replace(exp.Null())
        # One count over the window's own partitions (so a filter on them still runs first, as in Spark) reads
        # every key as written through HASH, which reads all its arguments: a count per key, each with a copy of
        # the partitions, grew the SQL with the square of the keys. A count is never below 0; the comparison keeps
        # DuckDB from dropping a count whose keys it would otherwise not read.
        partition = [key.copy() for key in window.args.get("partition_by") or []]
        count = exp.Window(this=exp.Count(this=exp.Anonymous(this="HASH", expressions=checks)), partition_by=partition)
        never = exp.LT(this=count, expression=exp.Literal.number(0))
        replacement = exp.Case(ifs=[exp.If(this=never, true=exp.Null())])
        window.replace(exp.Paren(this=replacement))
        replacement.set("default", window)
    return statement


def duckdb_sql(statement: exp.Expr) -> str:
    """``statement`` as DuckDB SQL. sqlglot leaves out what DuckDB has no way to say (such as
    array_sort's comparator) and only logs it, so the query would answer differently from Fabric;
    here that is a ValueError instead, and nothing runs (#1253)."""
    try:
        statement = _window_chains_resolved(statement)
        statement = spark_complex.own_lambda_fields_in_having(_read_once_forms(statement))
        _bracketed_concats(statement)
        _own_lambda_names(statement)
        if duckdb_major() >= 2:  # DuckDB 1.5 binds a volatile key, and sorts by the key as written
            statement = _window_keys_without_error(statement)
        return statement.sql(KfDuckDB, unsupported_level=sqlglot.ErrorLevel.RAISE)
    except RecursionError:
        raise ValueError(sql_dialects.TOO_DEEP) from None
    except UnsupportedError as exc:
        reason = str(exc).splitlines()[0] if str(exc) else "sqlglot can't write part of it in DuckDB SQL."
        raise ValueError(f"Part of this query can't run on this PC the way it runs in Fabric, so nothing ran: "
                         f"{reason} Run it in Fabric, or rewrite that part.") from None


# This PC's own lambda variables (kf_once, kf_p, __kf_i): a table column of the same name won over them, so a
# column named kf_once broke every read-once rewrite with a binder error, and kf_p.key could read the column's
# field silently (WR-385)
_OWN_LAMBDA = re.compile(r"_*kf_\w*", re.IGNORECASE)
# where an identifier names something other than a lambda variable
_NOT_A_VARIABLE = (exp.Column, exp.Table, exp.TableAlias, exp.Alias)


def _own_name(name: str) -> str:
    """This PC's lambda variable ``name`` as _own_lambda_names writes it: kf_once as "=once", __kf_i as "__=i". It is as
    long as the name, quotes and all, so the SQL grows no longer. A column can only have such a name when it is quoted
    (`=once`), which a notebook seldom writes: those few names still clash, as kf_ ones did before (WR-385)."""
    return name.replace("kf_", "=", 1)


def _own_lambda_names(statement: exp.Expr) -> None:
    """Each of this PC's lambda variables renamed in quotes, as "=once" for kf_once (_own_name), a name a Spark
    column can have only when quoted (`=once`), which still clashes (WR-385). DuckDB binds a table column before a lambda variable of the
    same name in kf_once.kf_a and in a struct literal, so a column named kf_once stopped every read-once rewrite,
    and one named kf_p was read in place of map_filter's entries. Only a name inside the lambda that binds it is
    renamed, so a user's column of that name elsewhere keeps it. One walk, so the time grows linearly."""
    if not any(_OWN_LAMBDA.fullmatch(param.name) for lam in statement.find_all(exp.Lambda)
               for param in lam.expressions if isinstance(param, exp.Identifier)):
        return
    renamed: list[tuple[exp.Expr, frozenset[str]]] = []
    stack: list[tuple[exp.Expr, frozenset[str]]] = [(statement, frozenset())]
    while stack:
        node, bound = stack.pop()
        if isinstance(node, exp.Lambda):
            own = {p.name for p in node.expressions if isinstance(p, exp.Identifier) and _OWN_LAMBDA.fullmatch(p.name)}
            for param in node.expressions:
                if param.name in own:
                    param.set("this", _own_name(param.name))
                    param.set("quoted", True)
            if node.this is not None:
                stack.append((node.this, bound | own))
            continue
        if bound:
            renamed.append((node, bound))
        stack.extend((child, bound) for child in node.iter_expressions())
    for node, bound in renamed:
        if isinstance(node, exp.Column) and node.parts[0].name in bound:  # kf_once.kf_a, read as a table's column
            node.parts[0].set("this", _own_name(node.parts[0].name))
            node.parts[0].set("quoted", True)
        elif (isinstance(node, exp.Identifier) and node.name in bound
              and not isinstance(node.parent, _NOT_A_VARIABLE)
              and not (isinstance(node.parent, exp.PropertyEQ) and node.arg_key == "this")  # a struct key
              and not (isinstance(node.parent, exp.Dot) and node.arg_key == "expression")):  # a field's name
            node.set("this", _own_name(node.name))
            node.set("quoted", True)


def _bracketed_concats(statement: exp.Expr) -> None:
    """A subscript of a concat, or of another operator, in parentheses: sqlglot writes get(concat(a, b), 1) and
    element_at(concat(a, b), 2) as a || b[...], which DuckDB reads as a || (b[...]) and refuses (cannot concatenate
    INTEGER[] and INTEGER), or answers wrongly for text (WR-378). spark_complex._index_offsets did this for a[i]
    only (WR-363)."""
    for node in list(statement.find_all(exp.Bracket)):
        if isinstance(node.this, (exp.Binary, exp.Concat)):
            node.set("this", exp.Paren(this=node.this))


def _connect() -> duckdb.DuckDBPyConnection:
    # UTC like Fabric's Spark sessions; otherwise year() and date_format() follow this PC's time zone.
    # SET, not connect's config: config makes DuckDB try to download ICU, which fails offline.
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    spark_hash.register(con)  # sha2 at 224, 384 and 512 bits
    return keep_try_cast(con)


def _arrow(result: duckdb.DuckDBPyConnection | None) -> pa.Table:
    if result is None or not result.description:
        return pa.table({})
    return (getattr(result, "to_arrow_table", None) or result.fetch_arrow_table)()


def prepare_sandboxed(query: str, dialect: str = "spark", memory_mb: int | None = None,
                      threads: int | None = None) -> tuple[duckdb.DuckDBPyConnection, str]:
    """A connection with ``query``'s lakehouse tables registered and its configuration locked, and
    the one read-only statement to run on it (``execute_sandboxed``).

    The tables need the attached lakehouse only while they are registered here (each dataset keeps
    its own storage token), so a caller can run the statement after letting the lakehouse go.
    ``memory_mb`` and ``threads`` are set before the configuration is locked."""
    con = _connect()
    try:
        views: dict[str, str] = {}
        statement = check_read_only([history_query(s, con, views) for s in parse(query, dialect)])
        bind_tables(statement, con, views)
        if memory_mb:
            con.execute(f"SET memory_limit = '{int(memory_mb)}MB'")
        if threads:
            con.execute(f"SET threads = {int(threads)}")
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
        statement = _decimal_types(statement, con, dialect)  # only once the connection is locked
    except BaseException:
        con.close()
        raise
    return con, duckdb_sql(statement)


def execute_sandboxed(con: duckdb.DuckDBPyConnection, statement: str) -> pa.Table:
    """Run a statement from ``prepare_sandboxed``. ``con.interrupt()`` from another thread stops it
    (duckdb.InterruptException); an interrupt sent before DuckDB starts the statement is lost."""
    return _arrow(for_arrow(con, statement))


def _decimal_types(statement: exp.Expression, con: duckdb.DuckDBPyConnection, dialect: str) -> exp.Expression:
    """Spark SQL's decimal result types and div (spark_decimals), as a notebook's spark.sql gives them: without
    them floor(-1.25) div 7 was DuckDB's double division, -0.2857..., where Spark gives 0. And to_json,
written from its argument's type as Spark writes it (spark_json), and a shift of an int typed as an int."""
    if sql_dialects.get(dialect)["id"] != "spark":
        return statement
    from . import spark_text_compare
    statement = cast(exp.Expression, spark_branch_types.spark_branch_types(statement, con))
    statement = cast(exp.Expression, spark_coercion.spark_coercions(statement, con))
    statement = cast(exp.Expression, spark_float_keys.spark_float_keys(statement, con))
    statement = cast(exp.Expression, spark_text_compare.spark_text_comparisons(statement, con))
    statement = cast(exp.Expression, spark_text_compare.spark_concat_decimals(statement, con))
    statement = cast(exp.Expression, spark_decimals.spark_decimal_types(statement, con))
    return cast(exp.Expression, spark_complex.spark_complex_types(statement, con, kinds=("to_json", "int_shift", "text")))


def _execute(query: str, dialect: str, sandbox: bool) -> tuple[duckdb.DuckDBPyConnection, Any]:
    """Run every statement in ``query``; the connection and the last one's result (None for none).

    ``sandbox``: one read-only statement, and DuckDB's external access is turned off (and locked)
    once the lakehouse tables are registered, so the query can't read local files, load
    extensions or reach the network (external AI tools, integrations/executions.py)."""
    if sandbox:
        con, text = prepare_sandboxed(query, dialect)
        return con, for_arrow(con, text)
    con = _connect()
    views: dict[str, str] = {}
    result = None
    statements = parse(query, dialect)
    for i, statement in enumerate(statements):
        statement = history_query(statement, con, views)
        bind_tables(statement, con, views, lambda name: is_local(con, name))
        text = duckdb_sql(_decimal_types(statement, con, dialect))
        if i == len(statements) - 1:
            result = for_arrow(con, text)
        else:
            run_through(con, text)
    return con, result


def run(query: str, dialect: str = "spark", sandbox: bool = False) -> pa.Table:
    """Run every statement in ``query`` and return the last one's whole result (see _execute)."""
    _con, result = _execute(query, dialect, sandbox)
    return _arrow(result)


BATCH_ROWS = 50_000  # rows held in memory at a time when a result is streamed


class Stream:
    """The last statement's result, read in batches of at most ``batch_rows`` rows so a large
    result is never held whole on this side (see _execute). ``schema`` is None when the last
    statement returns no result set. Use it as a context manager so the connection is closed."""

    def __init__(self, query: str, dialect: str = "spark", sandbox: bool = False, batch_rows: int = BATCH_ROWS):
        self._con, result = _execute(query, dialect, sandbox)
        reader = None
        if result is not None and result.description:
            reader = arrow_reader(result, batch_rows)
        self._reader = reader
        self.schema: pa.Schema | None = self._reader.schema if self._reader is not None else None

    def __iter__(self) -> Iterator[pa.RecordBatch]:
        return iter(self._reader) if self._reader is not None else iter(())

    def __enter__(self) -> "Stream":
        return self

    def __exit__(self, *exc: Any) -> None:
        self._con.close()


def head(query: str, dialect: str = "spark", sandbox: bool = False, limit: int = 1000) -> tuple[pa.Table, int]:
    """The first ``limit`` rows and the result's full row count. Later rows are counted as they
    stream past and dropped, so memory holds the first rows and one batch."""
    with Stream(query, dialect, sandbox) as result:
        if result.schema is None:
            return pa.table({}), 0
        kept: list[pa.RecordBatch] = []
        have = total = 0
        for batch in result:
            total += batch.num_rows
            if have < limit:
                kept.append(batch.slice(0, limit - have))
                have += kept[-1].num_rows
        return pa.Table.from_batches(kept, schema=result.schema), total
