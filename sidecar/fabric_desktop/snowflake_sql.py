"""Snowflake SQL on this PC (SF-04): rewritten for DuckDB, with an honest label on every statement.

DuckDB is not Snowflake. ``translate(code)`` reads Snowflake SQL with sqlglot, applies KratosForge's
rewrite rules (SFX-*) and says, statement by statement, one of:

    translated        no known difference applies: it matches Snowflake's documented behaviour as far
                      as is known. Nothing here has been compared with a Snowflake account.
    difference        it runs, but a known difference applies (SFD-*); the note says what and what to do
    not_translatable  it runs only in Snowflake (streams, tasks, dynamic tables, Snowflake Scripting,
                      time travel, clones, stages...); the note says why

A cell runs only when every statement is translated or difference: never part of a cell. The rules
and differences come from the transpile probe of story #853 (29 statements on the pinned sqlglot and
DuckDB) and tests/test_snowflake_sql.py keeps one test per probe row.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import uuid
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any, NamedTuple, cast

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, SqlglotError, TokenError

from . import sql_dialects

RULES_VERSION = "2026.12.20"
_DOCS = "https://docs.snowflake.com/en/sql-reference"

VERDICTS = ("translated", "difference", "not_translatable")


@dataclass(frozen=True)
class Note:
    id: str
    title: str
    reason: str
    action: str
    source: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"id": self.id, "title": self.title, "reason": self.reason, "action": self.action,
                "source": self.source}


@dataclass(frozen=True)
class StatementReport:
    statement: int                       # 1-based
    verdict: str                         # VERDICTS
    duckdb_sql: str | None               # None when not_translatable
    notes: tuple[Note, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"statement": self.statement, "verdict": self.verdict, "duckdb_sql": self.duckdb_sql,
                "notes": [n.as_dict() for n in self.notes]}


# What a cell knows of the session's tables, for SFX-074: (schema, table), both lower case, to each column's name
# (lower case) and kind, in the table's order. A kind is TIMESTAMP_TZ or TIMESTAMP_LTZ for a column a Snowflake
# cell made with that type, ZONED for a DuckDB TIMESTAMPTZ column whose Snowflake type isn't known, or OTHER.
Tables = Mapping[tuple[str, str], tuple[tuple[str, str], ...]]


@dataclass(frozen=True)
class Translation:
    statements: tuple[StatementReport, ...]
    rules_version: str = RULES_VERSION
    # the tables as they are after the cell, if every statement runs (SFX-074); not part of the label
    tables: tuple[tuple[tuple[str, str], tuple[tuple[str, str], ...]], ...] = dataclass_field(default=(), compare=False)

    @property
    def runnable(self) -> bool:
        return bool(self.statements) and all(s.verdict != "not_translatable" for s in self.statements)

    @property
    def duckdb_sql(self) -> str:
        """Every statement for DuckDB, joined; only for a runnable translation."""
        if not self.runnable:
            raise ValueError(self.first_refusal())
        return ";\n".join(s.duckdb_sql or "" for s in self.statements)

    def first_refusal(self) -> str:
        for s in self.statements:
            if s.verdict == "not_translatable":
                note = s.notes[0] if s.notes else None
                why = f"{note.title}. {note.reason}" if note else "It can't be rewritten for DuckDB."
                return f"Statement {s.statement} runs only in Snowflake: {why}"
        return ""

    def summary(self) -> str:
        """One line per statement and note, for a cell's output and for exports."""
        words = {"translated": "translated (matches Snowflake's documented behaviour as far as known)",
                 "difference": "runs with a known difference", "not_translatable": "runs only in Snowflake"}
        lines = [(f"Snowflake SQL rewritten for DuckDB on this PC (rules {self.rules_version}). "
                 "Not checked against a Snowflake account.")]
        for s in self.statements:
            lines.append(f"Statement {s.statement}: {words[s.verdict]}.")
            lines += [f"  {n.id} {n.title}: {n.reason} {n.action}".rstrip() for n in s.notes]
        return "\n".join(lines)

    def as_output(self) -> dict[str, Any]:
        """The cell output that comes before the result, so a run keeps its label."""
        return {"type": "translation", "dialect": "snowflake", "rules_version": self.rules_version,
                "runnable": self.runnable, "statements": [s.as_dict() for s in self.statements],
                "text": self.summary()}


# ---------------------------------------------------------------- notes

def _n(id: str, title: str, reason: str, action: str, source: str = "") -> Note:
    return Note(id, title, reason, action, source)


SFD_OVERWRITE = _n("SFD-015", "INSERT OVERWRITE counts the rows it removed too",
                   "Snowflake's INSERT OVERWRITE gives the number of rows it inserted. Here it runs as one MERGE "
                   "that empties the table and inserts the rows together (SFX-090), and DuckDB counts the rows it "
                   "removed as well as the rows it inserted.",
                   "Count the table's rows after it, if you need the number.",
                   f"{_DOCS}/sql/insert")


SFD_CASE = _n("SFD-001", "A column made by an expression keeps DuckDB's name",
              "Snowflake stores and resolves an unquoted name in upper case, and so does this PC (SFX-072, SFX-073). "
              "A column made by an expression with no alias (a + 1) gets a name Snowflake writes its own way, and "
              "here it keeps DuckDB's. It's raised for CREATE TABLE ... AS and CREATE VIEW, where the name is "
              "stored. A query's result shows such a column under DuckDB's name too.",
              "Give such a column an alias.",
              f"{_DOCS}/identifiers-syntax")
SFD_TZ = _n("SFD-002", "TIMESTAMP_TZ loses its offset",
            "DuckDB stores TIMESTAMP_TZ as TIMESTAMPTZ, an instant, so the offset Snowflake keeps with each value "
            "is lost. Raised for a TIMESTAMP_TZ column, a TIMESTAMP_TZ made from a number, and an INSERT, UPDATE "
            "or MERGE that writes a value other than text to a TIMESTAMP_TZ column (or to a timestamp column "
            "with a time zone that no Snowflake cell in this session made). TO_TIMESTAMP_TZ, TRY_TO_TIMESTAMP_TZ, "
            "a cast to TIMESTAMP_TZ and text written to a TIMESTAMP_TZ column check the offset instead (SFX-071, "
            "SFX-074, SFN-071).",
            "Compare instants, not offsets.", f"{_DOCS}/data-types-datetime")
SFD_DIV = _n("SFD-003", "Division returns DOUBLE",
             "DuckDB returns DOUBLE for / of a value whose type the statement doesn't show (a function's result, "
             "or a column of a table this session didn't make or can't see), where Snowflake returns NUMBER with "
             "its own scale rules. Division of numbers written in the query, of casts to NUMBER and of NUMBER "
             "columns of tables the session knows gives Snowflake's NUMBER (SFX-035).",
             "Round or cast the result where scale matters; use DIV0 where a zero divisor is expected.",
             f"{_DOCS}/operators-arithmetic")
SFD_LTZ = _n("SFD-004", "Local time zone is this PC's",
             "TIMESTAMP_LTZ and CURRENT_TIMESTAMP use the session's time zone. ALTER SESSION SET TIMEZONE sets it "
             "here as in Snowflake; until a cell sets it, it is this PC's zone, where Snowflake uses the account's "
             "TIMEZONE parameter (America/Los_Angeles unless the account changes it). SYSDATE is UTC in both.",
             "Set the same time zone with ALTER SESSION SET TIMEZONE, or compare in UTC.",
             f"{_DOCS}/parameters#timezone")
SFD_DATE = _n("SFD-006", "Date arithmetic on a DATE returns a TIMESTAMP",
              "DATEADD and TIMESTAMPADD by a date unit (day and longer), and DATE_TRUNC, of a value whose type "
              "isn't known here keep a DATE as a DATE in Snowflake; here the result is a TIMESTAMP at "
              "midnight. The date is the same. Raised when the value may be a DATE (a column's type isn't "
              "known here); a value that is plainly a DATE (a cast, TO_DATE, CURRENT_DATE) is cast back to "
              "DATE instead, and a TIMESTAMP cast or function raises nothing.",
              "Cast the result to DATE where its type matters, such as a join or a written table.",
              f"{_DOCS}/functions/date_trunc")
SFD_BRACKET = _n("SFD-009", "[i] on a value whose type isn't known",
                 "[i] is 0-based in Snowflake. Here [i] on a table's column whose type the statement doesn't show "
                 "is taken for an ARRAY: a literal index such as [0] is moved to DuckDB's 1-based lists, and an "
                 "integer column or expression as the index isn't. On a JSON (VARIANT) column [0] then reads the "
                 "second element, and v['a']::string keeps the JSON quotes ('\"Pine\"', not 'Pine').",
                 "Cast the column in the query (v::variant, PARSE_JSON(v), or l::array) so its type is known, "
                 "or check the result.", f"{_DOCS}/data-types-semistructured")
SFD_TYPEOF = _n("SFD-007", "TYPEOF can't always name Snowflake's type",
                "TYPEOF gives Snowflake's type names here (SFX-009). A JSON number with a fraction or an "
                "exponent that isn't read from PARSE_JSON of text written in the query stops the query (SFN-072), "
                "and so does a timestamp with a time zone whose Snowflake type isn't known (SFN-073). A type with "
                "no Snowflake name keeps DuckDB's name (INTERVAL, UUID, STRUCT, MAP). Raised when the value's type "
                "isn't known here: a column, a path or a computed value.",
                "Don't branch on TYPEOF's text for those values in code meant for both; TYPEOF(PARSE_JSON(...)) "
                "and TYPEOF of a cast are named as in Snowflake.", f"{_DOCS}/functions/typeof")

SFD_APPROX = _n("SFD-010", "Approximate answers use DuckDB's estimators",
                 "APPROX_COUNT_DISTINCT, HLL and DATASKETCHES_HLL run as DuckDB's approx_count_distinct, and "
                 "APPROX_PERCENTILE as approx_quantile. Snowflake uses its own estimators, so an estimate can be "
                 "a little different: APPROX_PERCENTILE(c1, 0.5) over 0 to 10 is 5.5 in Snowflake and 5.0 here, "
                 "and DATASKETCHES_HLL gives 2.000000005 there where 2.0 is given here. DuckDB's distinct "
                 "estimate can be off even for a few values: 11 distinct values can count as 12.",
                 "Use COUNT(DISTINCT ...) or PERCENTILE_CONT where an exact answer matters.",
                 f"{_DOCS}/functions/approx_percentile")
SFD_LINEAR = _n("SFD-011", "INTERPOLATE_LINEAR gives a DOUBLE",
                "Snowflake's INTERPOLATE_LINEAR returns the input's type; here the filled value is a DOUBLE, "
                "because the input's type isn't known when the SQL is rewritten. Snowflake's docs don't say how "
                "it rounds a filled value for a whole-number column, so no rounding is done here.",
                "Cast the result (ROUND, or ::NUMBER) where a whole number is needed.",
                f"{_DOCS}/functions/interpolate_bfill")
SFD_MOMENTS = _n("SFD-013", "SKEW and STDDEV_POP can differ from the seventh digit",
                 "SKEW and STDDEV_POP give the exact sample skewness and population standard deviation here. "
                 "Snowflake's reference shows values that differ from about the seventh significant digit: "
                 "STDDEV_POP of 6, 10 and 14 is 3.265986375 there and 3.265986324 (the square root of 32/3) here; "
                 "SKEW of 1, 2, 2, 2, 2 is -2.236069766 there and -2.236067977 here. No Snowflake account was "
                 "used, so which digits Snowflake returns today isn't known.",
                 "Round SKEW and STDDEV_POP to six significant digits where results are compared with Snowflake's.",
                 f"{_DOCS}/functions/stddev_pop")

def _scalar_kind(node: exp.Expression | None) -> str:
    """The kind of a value written in the query (or cast to a type): text, number, null, or other."""
    while isinstance(node, (exp.Paren, exp.Neg)):
        node = node.this
    if isinstance(node, exp.Null):
        return "null"
    if isinstance(node, exp.Literal):
        return "text" if node.is_string else "number"
    if isinstance(node, (exp.Cast, exp.TryCast)) and _scalar_kind(node.this) in ("text", "number"):
        if node.to.this in exp.DataType.TEXT_TYPES:
            return "text"
        if node.to.this in exp.DataType.NUMERIC_TYPES:
            return "number"
    return "other"


def _array_values(node: object) -> list[Any] | None:
    if isinstance(node, (exp.Array, exp.ArrayConstructCompact)):
        return list(node.expressions)
    if isinstance(node, (exp.ArrayInsert, exp.ArrayPrepend, exp.ArrayAppend)) and isinstance(node.this, exp.Array):
        return [*node.this.expressions, node.args.get("expression")]
    return None


def _mixed_array(node: object) -> bool:
    """SFX-075: an array written in the query with two of text, numbers and booleans in it (ARRAY_CONSTRUCT,
    ARRAY_CONSTRUCT_COMPACT, or an ARRAY_INSERT, ARRAY_PREPEND or ARRAY_APPEND of the other kind to one).
    So is one that holds such an array (made a list of VARIANT values first) beside any other value, which
    a DuckDB list can't hold either: ARRAY_CONSTRUCT(1, ARRAY_CONSTRUCT('a', 2))."""
    values = _array_values(node)
    if values is None:
        return False
    kinds = {"boolean" if isinstance(v, exp.Boolean) else _scalar_kind(v) for v in values} - {"null"}
    if len(kinds - {"other"}) > 1:  # WR-1078: booleans too, ARRAY_CONSTRUCT(1, 2.5, TRUE) ([1, TRUE] gave [1, 1])
        return True
    # WR-1079: whole and fractional numbers written side by side (ARRAY_CONSTRUCT(1, 2.5)): a DuckDB list makes
    # them all DECIMAL, so 1 read back as 1.0 (ARRAY_TO_STRING gave '1.0,2.5'; Snowflake keeps each as written)
    if len({_number_shape(v) for v in values} - {None}) > 1:
        return True
    if any(_is_variant_list(v) for v in values) and not all(_is_variant_list(v) or _scalar_kind(v) == "null"
                                                         for v in values):
        return True
    # an array written beside text or a number (ARRAY_CONSTRUCT(ARRAY_CONSTRUCT(1), 7)): a DuckDB list can't
    # hold both, and Snowflake's array holds each as it is
    return any(_is_written_list(v) for v in values) and any(_scalar_kind(v) in ("text", "number") for v in values)


def _number_shape(node: object) -> str | None:
    """'whole' or 'fraction' for a number literal written in the query (a minus sign allowed), else None."""
    if isinstance(node, exp.Neg):
        node = node.this
    if not isinstance(node, exp.Literal) or node.is_string:
        return None
    return "fraction" if any(c in node.this for c in ".eE") else "whole"


def _is_written_list(node: object) -> bool:
    return isinstance(node, (exp.Array, exp.ArrayConstructCompact)) or _is_variant_list(node)


def _is_variant_list(node: object) -> bool:
    """A VARIANT[] cast, as _variant_arrays writes an array of text and numbers."""
    return (isinstance(node, exp.Cast) and node.to.this == exp.DataType.Type.ARRAY
            and bool(node.to.expressions) and node.to.expressions[0].this == exp.DataType.Type.VARIANT)


def _set_leaves(node: exp.Expr) -> list[exp.Select]:
    if isinstance(node, exp.Subquery):
        return _set_leaves(node.this)
    if isinstance(node, exp.SetOperation):
        return _set_leaves(node.left) + _set_leaves(node.right)
    return [node] if isinstance(node, exp.Select) else []


def _mixed_set_column(node: object) -> bool:
    """SFN-032: a UNION, INTERSECT or MINUS whose column has text written in one SELECT and a number in
    another. Snowflake converts the text to a number (operators-query: a VARCHAR and an INTEGER column give
    "Numeric value 'Smith, Jane' is not recognized"); DuckDB makes the column text, so '10' sorted before 9."""
    if not isinstance(node, exp.SetOperation) or isinstance(node.parent, exp.SetOperation):
        return False
    leaves = _set_leaves(node)
    if len({len(leaf.expressions) for leaf in leaves}) != 1:
        return False
    for i in range(len(leaves[0].expressions)):
        values = [leaf.expressions[i] for leaf in leaves]
        if {_scalar_kind(v.this if isinstance(v, exp.Alias) else v) for v in values} - {"null"} >= {"text", "number"}:
            return True
    return False


_ONLY_IN_SNOWFLAKE = "Runs only in Snowflake"


def _refuse(id: str, title: str, reason: str, source: str = "") -> Note:
    return _n(id, title, reason, _ONLY_IN_SNOWFLAKE + ".", source)


def _stop_sql(note: Note) -> str:
    """DuckDB SQL that stops the query with ``note``'s refusal, for a value this PC can tell only when the
    query runs: the statement runs, and stops at the first row that would answer differently."""
    text = f"{note.id} {note.title}: {note.reason} {note.action}"
    return "error(" + "'" + text.replace("'", "''") + "')"


def stopped_by_name(exc: BaseException) -> bool:
    """Whether DuckDB's error is a refusal _stop_sql wrote into the query, so it reads as one, not as a failure."""
    return bool(re.search(r"\bSFN-\d{3} .*" + _ONLY_IN_SNOWFLAKE + r"\.", str(exc)))


# SFN-070, SFN-071 and SFN-072 (2026.11.23): values that ran with another answer and only a label (SFD-012, SFD-014,
# SFD-008; SFD-002 and SFD-007 in part) now answer as Snowflake does or stop by name.
_JARO_REFUSED = _refuse(
    "SFN-070", "JAROWINKLER_SIMILARITY", "Snowflake doesn't document how it works out its score, and DuckDB's "
    "Jaro-Winkler gives other scores for pairs in Snowflake's own example: 'Gute nacht' and 'Ich weis nicht' score "
    "56 there and 57 here, 'Ich weiß nicht' and 'Ich weiss nicht' 97 there and 94 here, 'święta' and 'swieta' 77 "
    "there and 72 here. A threshold tuned on Snowflake's scores would match other rows. EDITDISTANCE runs here.",
    f"{_DOCS}/functions/jarowinkler_similarity")
_TZ_OFFSET = _refuse(
    "SFN-071", "TIMESTAMP_TZ with another UTC offset", "Snowflake keeps the UTC offset written in the text "
    "(2024-01-01T10:00:00+05:00) with the value. DuckDB keeps only the instant and shows it in the session's time "
    "zone, so its hour, date and text would differ. A text with no offset, or with the session zone's own "
    "offset, runs. Use TO_TIMESTAMP_LTZ, or set the session's time zone to one with that offset.",
    f"{_DOCS}/data-types-datetime")
_JSON_FRACTION = _refuse(
    "SFN-072", "The type of a JSON number with a fraction", "Snowflake's PARSE_JSON keeps a number written with a "
    "fraction (123.12) as DECIMAL and one written with an exponent (1.912e2) as DOUBLE. DuckDB's JSON keeps neither "
    "way of writing it once the value is stored or read from a path, so TYPEOF, IS_DECIMAL, AS_DECIMAL and AS_NUMBER "
    "of such a value stop. Of PARSE_JSON(text) itself, of a path into PARSE_JSON of text in the query, or of a "
    "TO_VARIANT value, they run.", f"{_DOCS}/functions/is_decimal")

# SFN-073 (2026.11.23): TYPEOF of a timestamp with a time zone gave DuckDB's name (SFD-007 in part).
_ZONED_TYPEOF = _refuse(
    "SFN-073", "TYPEOF of a timestamp with a time zone", "Snowflake's TYPEOF names TIMESTAMP_TZ and TIMESTAMP_LTZ "
    "apart. DuckDB keeps both as one type, so TYPEOF of such a value from a column or a computed value stops the query. "
    "TYPEOF of TO_TIMESTAMP_TZ, TO_TIMESTAMP_LTZ, a cast to either, or CURRENT_TIMESTAMP runs.",
    f"{_DOCS}/functions/is_timestamp")


# ---------------------------------------------------------------- reading


from sqlglot.dialects.snowflake import Snowflake as _Snowflake  # noqa: E402  (beside the reader it extends)

# sqlglot builds DIV0, DIV0NULL, ZEROIFNULL and NULLIFZERO as an IF that repeats its arguments (DIV0(a, b) is
# IF(b = 0 AND NOT a IS NULL, 0, a / b)), so each level of nesting doubled the tree and the SQL. Here each
# argument that isn't a plain name or literal is worked out once, as it is read, in a LIST_TRANSFORM.
_CHEAP = (exp.Column, exp.Literal, exp.Null, exp.Boolean, exp.Placeholder, exp.Parameter, exp.Star)
_CONSTANT = (exp.Literal, exp.Null, exp.Boolean, exp.Cast, exp.Neg, exp.Paren, exp.DataType, exp.DataTypeParam)


def _cheap(arg: exp.Expression) -> bool:
    """Read as often as it's written at no cost and with one answer: a column, or a constant such as
    5.4027::NUMBER(20, 4), whose type SFX-035's division scale reads from the call itself."""
    return isinstance(arg, _CHEAP) or all(isinstance(n, _CONSTANT) for n in arg.walk())


def _once(build: Any) -> Any:
    def built(args: list[Any]) -> Any:
        bound = [i for i, arg in enumerate(args) if arg is not None and not _cheap(arg)]
        if not bound:
            return build(args)
        # One LIST_TRANSFORM over a list of one ROW of every bound value, so each is worked out outside any
        # lambda (DuckDB refuses a subquery inside one). A list and an unnamed ROW, not a struct literal,
        # which _rewrite_object_construct would read as OBJECT_CONSTRUCT. The name goes by height, so a
        # nested call's differs.
        name = f"__sf_once{_height(args[bound[0]])}"
        reads: dict[int, exp.Expr]
        if len(bound) == 1:
            reads = {bound[0]: exp.column(name)}
            listed = "__sf_value0"

        else:
            reads = {i: exp.func("struct_extract", exp.column(name), exp.Literal.number(j + 1))
                     for j, i in enumerate(bound)}
            listed = "ROW(" + ", ".join(f"__sf_value{j}" for j in range(len(bound))) + ")"
        for i, read in reads.items():
            shape = _fixed(args[i])
            if shape is not None:  # WR-1177: DIV0(a, b) of NUMBERs still divides as a NUMBER (SFX-035)
                read.meta[_NUMBER_SHAPE] = shape
        for read in reads.values():  # this PC's own names, not the person's (_refuse_lambda_clashes)
            for ident in read.find_all(exp.Identifier):
                ident.meta[_OWN_LAMBDA] = True
        body = build([reads.get(i, arg) for i, arg in enumerate(args)])
        once = cast(exp.Expression, sqlglot.parse_one(f"(LIST_TRANSFORM([{listed}], {name} -> __sf_body))[1]",
                                                      read="duckdb"))
        for ident in once.find_all(exp.Identifier):
            ident.meta[_OWN_LAMBDA] = True
        _swap(once, "__sf_body", body)
        for lambda_ in once.find_all(exp.Lambda):
            lambda_.meta[_OWN_LAMBDA] = True  # this PC's own, not the person's (_refuse_written_lambda_names)
        for j, i in enumerate(bound):
            _swap(once, f"__sf_value{j}", args[i])
        return once
    return built


class _KfSnowflake(_Snowflake):
    class Parser(_Snowflake.Parser):  # type: ignore[misc,valid-type]  # sqlglot sets Parser per dialect at run time
        FUNCTIONS = {**_Snowflake.Parser.FUNCTIONS,
                     **{name: _once(_Snowflake.Parser.FUNCTIONS[name])
                        for name in ("DIV0", "DIV0NULL", "ZEROIFNULL", "NULLIFZERO")}}


def _height(node: exp.Expression) -> int:
    return 1 + max((_height(child) for child in node.iter_expressions()), default=0)


def _swap(tree: exp.Expression, name: str, value: exp.Expression) -> None:
    """The column ``name`` in ``tree`` replaced by ``value`` itself (once; the template has one place)."""
    for column in list(tree.find_all(exp.Column)):
        if column.name == name and not column.table:
            column.replace(value)
            return


def _length_once(tree: exp.Expression) -> None:
    """LENGTH of a value that may be BINARY, which DuckDB's writer spells out as CASE TYPEOF(x) ... x ... x,
    with the value worked out once, so LENGTH(LENGTH(...)) doesn't triple the SQL at each level."""
    for node in reversed(list(tree.find_all(exp.Length))):
        value = node.this
        if not node.args.get("binary") or value is None or isinstance(value, _CHEAP):
            continue
        name = f"__sf_len{_height(node)}"
        body = (f"CASE TYPEOF({name}) WHEN 'BLOB' THEN OCTET_LENGTH(CAST({name} AS BLOB)) "
                f"ELSE LENGTH(CAST({name} AS TEXT)) END")
        once = cast(exp.Expression, sqlglot.parse_one(f"(LIST_TRANSFORM([__sf_value], {name} -> {body}))[1]",
                                                     read="duckdb"))
        _swap(once, "__sf_value", value.copy())
        node.replace(once)


# WR-1073: functions DuckDB's writer spells out with an argument written more than once. SPLIT(x, s) is
# CASE WHEN s IS NULL ... [x] ... STR_SPLIT(x, s), and ARRAY_CONTAINS(v, a) names the array three times and the
# value twice, so nesting doubled or tripled the SQL at each level.
_REPEATED_SLOTS: dict[type[exp.Expression], tuple[str, ...]] = {
    exp.Split: ("this", "expression"), exp.ArrayContains: ("this", "expression"),
    exp.ArrayOverlaps: ("this", "expression"),  # WR-1162: && and an ARRAY_LENGTH/LIST_COUNT check of each
    exp.AddMonths: ("this", "expression"),  # WR-1170: a CASE that names the date four times and the months twice
}


def _type_for_writer(value: exp.Expression) -> exp.DataType:
    """``value``'s type as DuckDB's writer works it out for ADD_MONTHS (DATE stays DATE, a number of months
    that isn't whole is rounded), so the name a read-once lambda gives it writes the same SQL."""
    from sqlglot.optimizer.annotate_types import annotate_types
    if value.type is None or value.type.this == exp.DataType.Type.UNKNOWN:
        annotate_types(value, dialect="duckdb")
    return value.type or exp.DataType.build("UNKNOWN")


def _repeated_args_once(tree: exp.Expression) -> None:
    """WR-1073: the arguments of a _REPEATED_SLOTS function that aren't cheap are worked out once, in one
    LIST_TRANSFORM over a list of them, and the function reads them by name, so its SQL grows by a fixed amount
    at each nesting level (as _length_once does for LENGTH). Innermost first, so each level wraps the level
    below once. The values sit outside the lambda, where DuckDB allows a subquery or an aggregate."""
    # each lambda is named by its place in this walk, not by _height, which walks the whole subtree at each
    # level and made the rewrite time grow with the square of the depth
    for place, node in enumerate(reversed(list(tree.find_all(*_REPEATED_SLOTS)))):  # _cheap ones stay as written
        slots = [slot for slot in _REPEATED_SLOTS[type(node)]
                 if isinstance(node.args.get(slot), exp.Expression) and not _cheap(node.args[slot])]
        if not slots:
            continue
        name = f"__sf_rep{place}"
        values = [node.args[slot] for slot in slots]
        if len(slots) == 1:
            listed = "__sf_value0"
            reads: list[exp.Expr] = [exp.column(name)]
            if isinstance(node, exp.AddMonths):  # DuckDB's writer keeps a DATE a DATE by the argument's type
                reads[0].type = _type_for_writer(values[0])
        else:
            listed = "ROW(" + ", ".join(f"__sf_value{j}" for j in range(len(slots))) + ")"
            reads = [exp.func("struct_extract", exp.column(name), exp.Literal.number(j + 1))
                     for j in range(len(slots))]
            if isinstance(node, exp.AddMonths):
                for read, value in zip(reads, values, strict=True):
                    read.type = _type_for_writer(value)
        once = cast(exp.Expression, sqlglot.parse_one(f"(LIST_TRANSFORM([{listed}], {name} -> __sf_body))[1]",
                                                      read="duckdb"))
        holder = exp.Null()
        node.replace(holder)
        for slot, read in zip(slots, reads, strict=True):
            node.set(slot, read)
        # marked while ``once`` is only the template: after the swaps it holds every level below, and walking
        # that at each level made the rewrite time grow with the square of the depth
        for ident in once.find_all(exp.Identifier):
            if ident.name == name:
                ident.meta[_OWN_LAMBDA] = True  # this PC's own, not the person's (_refuse_lambda_clashes)
        for lambda_ in once.find_all(exp.Lambda):
            if lambda_.expressions and lambda_.expressions[0].name == name:
                lambda_.meta[_OWN_LAMBDA] = True
        _swap(once, "__sf_body", node)
        for j, value in enumerate(values):
            _swap(once, f"__sf_value{j}", value)
        holder.replace(once)


def _parenthesize_date_adds(tree: exp.Expression) -> None:
    """WR-1074: sqlglot writes DATEADD(unit, n, x) for DuckDB as x + INTERVAL n unit with no parentheses, so
    inside another operator it changed the answer: a - DATEADD(hour, 1, b) ran as (a - b) + 1 hour."""
    for node in list(tree.find_all(exp.DateAdd, exp.TimeAdd, exp.TimestampAdd, exp.DateSub, exp.TsOrDsAdd)):
        if isinstance(node.parent, (exp.Binary, exp.Unary)) and not isinstance(node.parent, exp.Paren):
            node.replace(exp.Paren(this=node.copy()))


def parse(code: str) -> list[exp.Expression]:
    """Snowflake SQL statements as sqlglot reads them; ValueError when it can't be read."""
    try:
        statements = [cast(exp.Expression, s) for s in sql_dialects.parse(code, read=_KfSnowflake) if s is not None]
    except (ParseError, TokenError) as exc:  # TokenError: an unclosed quote or comment
        first = str(exc).splitlines()[0] if str(exc) else "it isn't valid Snowflake SQL"
        raise ValueError(f"Could not read the query: {first}") from None
    if not statements:
        raise ValueError("The query is empty.")
    for statement in statements:
        # sqlglot builds some calls without their arguments (DIV0NULL(a, ) is IF(? = 0 ..., a / ?)), and a
        # rewrite then stopped on the missing one with an AttributeError
        if any(isinstance(node, (exp.Func, exp.Binary)) and node.error_messages() for node in statement.walk()):
            raise ValueError("Could not read the query, because a call or operator in it is missing an argument "
                             "Snowflake needs. Add the missing argument.")
    return statements


# Statements sqlglot keeps only as a command, by their first words.
_COMMANDS = {
    "CREATE STREAM": ("SFN-001", "Streams", "A stream tracks changes inside Snowflake; DuckDB has no equivalent."),
    "CREATE OR REPLACE STREAM": ("SFN-001", "Streams", ("A stream tracks changes inside Snowflake; DuckDB has no "
                                                       "equivalent.")),
    "CREATE TASK": ("SFN-002", "Tasks", "A task is scheduled by Snowflake; DuckDB has no scheduler."),
    "CREATE OR REPLACE TASK": ("SFN-002", "Tasks", "A task is scheduled by Snowflake; DuckDB has no scheduler."),
    "EXECUTE IMMEDIATE": ("SFN-005", "EXECUTE IMMEDIATE", "Dynamic SQL runs in Snowflake Scripting."),
    "BEGIN": ("SFN-004", "Snowflake Scripting", "Scripting blocks run only in Snowflake."),
    "DECLARE": ("SFN-004", "Snowflake Scripting", "Scripting blocks run only in Snowflake."),
    "CALL": ("SFN-004", "Stored procedures", "Procedures run only in Snowflake."),
    "GET": ("SFN-008", "Stages", "Files in stages live in Snowflake; a session on this PC reads no files."),
    "REMOVE": ("SFN-008", "Stages", "Files in stages live in Snowflake; a session on this PC reads no files."),
    "LIST": ("SFN-008", "Stages", "Files in stages live in Snowflake; a session on this PC reads no files."),
    "GRANT": ("SFN-010", "Access control", "Roles and grants exist only in Snowflake."),
    "REVOKE": ("SFN-010", "Access control", "Roles and grants exist only in Snowflake."),
}


# Context functions that describe the Snowflake account, session or client (SFN-014).
_ACCOUNT_FUNCTIONS = frozenset({
    "CURRENT_ACCOUNT", "CURRENT_ACCOUNT_NAME", "CURRENT_AVAILABLE_ROLES", "CURRENT_CLIENT", "CURRENT_IP_ADDRESS",
    "CURRENT_ORGANIZATION_NAME", "CURRENT_REGION", "CURRENT_ROLE_TYPE", "CURRENT_SECONDARY_ROLES", "CURRENT_SESSION",
    "CURRENT_STATEMENT", "CURRENT_TRANSACTION", "CURRENT_WAREHOUSE", "LAST_QUERY_ID",
    # WR-329: DuckDB would name its own session here ('duckdb', 'memory', 'main'), not Snowflake's user, role,
    # database or schema (PUBLIC by default)
    "CURRENT_USER", "CURRENT_ROLE", "CURRENT_DATABASE", "CURRENT_SCHEMA"})


# Functions that build, merge or read a sketch or bitmap state in Snowflake's own format (SFN-016).
# Text search, collation, Snowflake's own hash and XML: features DuckDB doesn't have (SFN-017).
_TEXT_FEATURES = {
    "SEARCH": "SEARCH and SEARCH_IP match with Snowflake's search analyzers, which DuckDB doesn't have.",
    "SEARCH_IP": "SEARCH and SEARCH_IP match with Snowflake's search analyzers, which DuckDB doesn't have.",
    "COLLATE": "Snowflake's collation specifications ('en-ci', for example) have no DuckDB equivalent.",
    "HASH": "HASH uses Snowflake's own hash, which DuckDB's hash doesn't reproduce.",
    "HASH_AGG": "HASH_AGG uses Snowflake's own hash, which DuckDB's hash doesn't reproduce.",
    "CHECK_XML": "DuckDB has no XML type.", "PARSE_XML": "DuckDB has no XML type.",
    "XMLGET": "DuckDB has no XML type.", "TO_XML": "DuckDB has no XML type."}


_SKETCH_FUNCTIONS = frozenset({
    "HLL_ACCUMULATE", "HLL_COMBINE", "HLL_ESTIMATE", "HLL_EXPORT", "HLL_IMPORT", "DATASKETCHES_HLL_ACCUMULATE",
    "DATASKETCHES_HLL_COMBINE", "DATASKETCHES_HLL_ESTIMATE", "APPROX_TOP_K", "APPROX_TOP_K_ACCUMULATE",
    "APPROX_TOP_K_COMBINE", "APPROX_TOP_K_ESTIMATE", "APPROX_PERCENTILE_ACCUMULATE", "APPROX_PERCENTILE_COMBINE",
    "APPROX_PERCENTILE_ESTIMATE", "MINHASH", "MINHASH_COMBINE", "APPROXIMATE_SIMILARITY",
    "APPROXIMATE_JACCARD_INDEX", "BITMAP_CONSTRUCT_AGG", "BITMAP_COUNT", "BITMAP_OR_AGG"})


_VARIANT_TIME_ZONES = frozenset({"IS_TIMESTAMP_LTZ", "IS_TIMESTAMP_TZ", "AS_TIMESTAMP_LTZ", "AS_TIMESTAMP_TZ"})


def _function_name(node: exp.Func) -> str:
    """The name Snowflake SQL calls ``node`` by."""
    return (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).upper()


def _pivot_any(pivot: exp.Pivot) -> exp.PivotAny | None:
    """The ANY of PIVOT ... FOR c IN (ANY [ORDER BY ...]), or None."""
    fields = pivot.args.get("fields") or []
    if len(fields) == 1 and len(fields[0].expressions) == 1 and isinstance(fields[0].expressions[0], exp.PivotAny):
        return fields[0].expressions[0]
    return None


def _pivot_refusal(pivot: exp.Pivot) -> tuple[str, str] | None:
    """SFN-024: the title and reason a PIVOT runs only in Snowflake, or None. A subquery in IN still does; ANY
    runs (SFX-094) except in a view, mixed with values, or ordered by anything but the pivot column, ascending."""
    if pivot.args.get("unpivot"):
        return None
    values = [v for field in pivot.args.get("fields") or [] for v in field.expressions]
    if any(isinstance(v, (exp.Select, exp.Subquery)) for v in values):
        return ("PIVOT on a subquery", ("DuckDB's PIVOT ... FOR ... IN takes a list of values. Write the values out, "
                "or use IN (ANY ORDER BY the column) to pivot on every value the column holds."))
    if not any(isinstance(v, exp.PivotAny) for v in values):
        return None
    any_ = _pivot_any(pivot)
    if any_ is None or len(pivot.expressions) != 1:
        return ("PIVOT on ANY beside other values", ("IN (ANY ...) is rewritten only on its own, with one "
                "aggregate."))
    create = pivot.find_ancestor(exp.Create)
    if create is not None and (create.args.get("kind") or "").upper() == "VIEW":
        return ("PIVOT on ANY in a view", ("A DuckDB view keeps its columns, and ANY's columns come from the data "
                "each time it runs. Write the values out in the view, or pivot in the query that reads it."))
    order = any_.this
    column = pivot.args["fields"][0].this
    if isinstance(order, exp.Order) and not (
            len(order.expressions) == 1 and not order.expressions[0].args.get("desc")
            and isinstance(order.expressions[0].this, exp.Column) and isinstance(column, exp.Column)
            and order.expressions[0].this.name.lower() == column.name.lower()):
        return ("PIVOT on ANY with this ORDER BY", ("DuckDB puts the new columns in ascending order of the pivot "
                "column's values. ANY ORDER BY that column, ascending, runs, and so does ANY on its own."))
    return None


def _not_translatable(statement: exp.Expression) -> Note | None:
    """Why ``statement`` runs only in Snowflake, or None."""
    if isinstance(statement, exp.Command):
        rest = statement.expression
        rest = rest.name if isinstance(rest, exp.Expression) else str(rest or "")
        words = " ".join(f"{statement.name} {rest}".upper().split())
        for start, (id, title, reason) in _COMMANDS.items():
            if words == start or words.startswith(start + " "):
                return _refuse(id, title, reason)
        return _refuse("SFN-099", "Not a statement DuckDB can run", f"{words.split(' ')[0] or 'It'} is a Snowflake "
                       "command KratosForge doesn't rewrite.")
    if isinstance(statement, exp.Create):
        kind = (statement.args.get("kind") or "").upper()
        props = statement.args.get("properties")
        names = {type(p).__name__ for p in (props.expressions if props else [])}
        if "DynamicProperty" in names or any("TARGET_LAG" in p.sql("snowflake").upper()
                                             for p in (props.expressions if props else [])):
            return _refuse("SFN-003", "Dynamic tables", "Snowflake keeps a dynamic table up to date itself. Its "
                           "SELECT can be tried here on its own.", f"{_DOCS}/sql/create-dynamic-table")
        if kind in ("PROCEDURE", "FUNCTION"):
            return _refuse("SFN-004", "Procedures and functions", "Snowflake procedures and user-defined functions "
                           "(SQL, Python, Java, JavaScript, Snowflake Scripting) run only in Snowflake.")
        if statement.args.get("clone"):
            return _refuse("SFN-007", "Clones", "A zero-copy clone exists only in Snowflake.")
        if kind in ("STAGE", "PIPE", "WAREHOUSE", "ROLE", "USER", "SHARE", "STREAM", "TASK", "INTEGRATION",
                    "FILE FORMAT", "MASKING POLICY", "ROW ACCESS POLICY", "TAG"):
            return _refuse("SFN-011", f"{kind.title()} objects", f"A {kind.lower()} exists only in Snowflake.")
    if isinstance(statement, (exp.Grant, exp.Revoke)):
        return _refuse("SFN-010", "Access control", "Roles and grants exist only in Snowflake.")
    if isinstance(statement, exp.MultitableInserts):
        return _refuse("SFN-026", f"INSERT {(statement.args.get('kind') or 'ALL').upper()}",
                       "DuckDB has no multi-table INSERT, and separate INSERT statements written here wouldn't be "
                       "one statement. Write one INSERT ... SELECT for each table, with a WHERE that picks the "
                       "rows it takes.", f"{_DOCS}/sql/insert-multi-table")
    if isinstance(statement, exp.Create) and any(
            isinstance(p, exp.LikeProperty) for p in (statement.args.get("properties") or exp.Properties()).expressions):
        return _refuse("SFN-027", "CREATE TABLE ... LIKE", "Snowflake copies the other table's column names, types, "
                       "defaults and constraints, and the rewrite can't see that table's definition. Write the "
                       "column definitions out in CREATE TABLE.", f"{_DOCS}/sql/create-table")
    if isinstance(statement, exp.TruncateTable) and statement.args.get("exists"):
        return _refuse("SFN-028", "TRUNCATE TABLE IF EXISTS", "DuckDB's TRUNCATE has no IF EXISTS, and the "
                       "rewrite can't tell whether the table is there. Leave out IF EXISTS when you know the table is there.",
                       f"{_DOCS}/sql/truncate-table")
    if isinstance(statement, exp.Alter) and (statement.args.get("kind") or "").upper() == "TABLE":
        actions = statement.args.get("actions") or []
        if any(isinstance(a, exp.SwapTable) for a in actions):
            return _refuse("SFN-029", "ALTER TABLE ... SWAP WITH", "DuckDB has no SWAP WITH. Rename the two "
                           "tables one at a time with ALTER TABLE ... RENAME TO.", f"{_DOCS}/sql/alter-table")
        if len(actions) > 1 or any(isinstance(a, exp.Drop) and len(a.args.get("tables") or []) > 1
                                   for a in actions):
            return _refuse("SFN-029", "ALTER TABLE with more than one column", "DuckDB's ALTER TABLE changes one "
                           "column at a time, and separate statements written here wouldn't change the table in "
                           "one step. Write one ALTER TABLE for each column.", f"{_DOCS}/sql/alter-table")
    if isinstance(statement, exp.Undrop):
        return _refuse("SFN-007", "UNDROP", "Restoring a dropped object uses Snowflake's Time Travel.")
    if isinstance(statement, (exp.Copy, exp.Put)):
        return _refuse("SFN-008", "Stages", "COPY INTO and PUT move files through Snowflake stages; a session on "
                       "this PC reads no files.")
    if isinstance(statement, exp.Use):
        return _refuse("SFN-009", "USE", "Warehouses, roles, databases and schemas are chosen in Snowflake; the "
                       "session on this PC has one database.")
    if isinstance(statement, (exp.Show, exp.Describe)):
        return _refuse("SFN-009", "SHOW and DESCRIBE", "These list Snowflake's own objects, in columns DuckDB's "
                       "SHOW and DESCRIBE don't give. To see a table this session made, query "
                       "information_schema.columns or information_schema.tables.")
    if isinstance(statement, exp.Alter) and (statement.args.get("kind") or "").upper() == "SESSION" \
            and _session_time_zone(statement) is None:
        return _refuse("SFN-022", "Session parameters", "Only ALTER SESSION SET TIMEZONE = '...' is rewritten "
                       "(to DuckDB's SET TimeZone). Other session parameters, and UNSET, change how Snowflake "
                       "itself reads or prints values.", f"{_DOCS}/sql/alter-session")
    if isinstance(statement, exp.Alter):
        text = statement.sql("snowflake").upper()
        if any(k in text for k in (" SET MASKING POLICY", " ROW ACCESS POLICY", " SET TAG", " SUSPEND", " RESUME")) \
                or (statement.args.get("kind") or "").upper() in ("WAREHOUSE", "STAGE", "TASK", "PIPE", "STREAM"):
            return _refuse("SFN-010", "Snowflake settings", "This changes something that exists only in Snowflake.")
    for node in statement.walk():
        if isinstance(node, exp.HistoricalData):
            return _refuse("SFN-006", "Time travel", "AT and BEFORE read an earlier version kept by Snowflake.",
                           f"{_DOCS}/constructs/at-before")
        if isinstance(node, exp.Var) and str(node.name).startswith("@"):
            return _refuse("SFN-008", "Stages", "A stage is a Snowflake file location; a session on this PC reads "
                           "no files.")
        if isinstance(node, exp.Func) and _function_name(node) in _VARIANT_TIME_ZONES:
            return _refuse("SFN-015", f"{_function_name(node)}: VARIANT timestamps with a time zone",
                           "DuckDB keeps one kind of timestamp with a time zone, so a VARIANT here can't tell "
                           "TIMESTAMP_LTZ from TIMESTAMP_TZ.", f"{_DOCS}/functions/is")
        if isinstance(node, (exp.Func, exp.Collate)) and _function_name(node) in _TEXT_FEATURES:
            return _refuse("SFN-017", f"{_function_name(node)}: a Snowflake feature DuckDB lacks",
                           _TEXT_FEATURES[_function_name(node)], f"{_DOCS}/functions/{_function_name(node).lower()}")
        if isinstance(node, exp.DynamicIdentifier):
            return _refuse("SFN-023", "IDENTIFIER() of a variable this cell doesn't set",
                           "IDENTIFIER($name) is rewritten only when the same cell sets the variable to a string "
                           "first (SET name = '...'); here its value isn't known. Set it in this cell, or write the name out.",
                           f"{_DOCS}/identifier-literal")
        if isinstance(node, exp.Pivot) and (why := _pivot_refusal(node)):
            return _refuse("SFN-024", why[0], why[1], f"{_DOCS}/constructs/pivot")
        if isinstance(node, exp.JarowinklerSimilarity):
            return _JARO_REFUSED
        if isinstance(node, exp.StrToTime) and isinstance(node.args.get("target_type"), exp.DataType) \
                and node.args["target_type"].this == exp.DataType.Type.TIMESTAMPTZ \
                and isinstance(node.args.get("format"), exp.Literal) and "%" in node.args["format"].name \
                and re.search(r"%:?z|%Z", node.args["format"].name):
            return _TZ_OFFSET  # TZH:TZM in the format reads an offset, which DuckDB doesn't keep
        if isinstance(node, exp.Uniform) and not (isinstance(node.args.get("gen"), exp.Rand)
                                                  and node.args["gen"].this is None):
            return _refuse("SFN-021", "UNIFORM with a generator other than RANDOM()",
                           "Snowflake turns any other generator (a number, a column or a seeded RANDOM) into its own series, "
                           "which this PC can't reproduce. UNIFORM(min, max, RANDOM()) runs here.",
                           f"{_DOCS}/functions/uniform")
        if isinstance(node, (exp.ToDecfloat, exp.TryToDecfloat)) or (
                isinstance(node, exp.DataType) and node.this == exp.DataType.Type.DECFLOAT):
            return _refuse("SFN-018", "DECFLOAT", "DuckDB has no decimal floating-point type to hold Snowflake's "
                           "DECFLOAT (38 significant digits with an exponent).", f"{_DOCS}/functions/to_decfloat")
        if _mixed_set_column(node):
            return _refuse("SFN-032", "Text and numbers in one column of a UNION, INTERSECT or MINUS",
                           "Snowflake converts the text to a number (and stops on text that isn't one), and DuckDB "
                           "makes the column text, so the rows would sort and compare differently. Cast the column "
                           "to one type in every SELECT (for example ::NUMBER or ::VARCHAR).",
                           f"{_DOCS}/operators-query")
        if isinstance(node, exp.MatchRecognize):
            return _refuse("SFN-019", "MATCH_RECOGNIZE", "DuckDB has no row pattern matching.",
                           f"{_DOCS}/constructs/match_recognize")
        if isinstance(node, exp.Func) and _function_name(node) in _SKETCH_FUNCTIONS:
            return _refuse("SFN-016", f"{_function_name(node)}: Snowflake sketch and bitmap states",
                           "It builds, merges or reads a sketch or bitmap in Snowflake's own format, which DuckDB "
                           "can't make or read. HLL, DATASKETCHES_HLL, APPROX_COUNT_DISTINCT and APPROX_PERCENTILE "
                           "run here; COUNT(DISTINCT ...) gives what BITMAP_COUNT(BITMAP_CONSTRUCT_AGG(...)) "
                           "counts.", f"{_DOCS}/functions-aggregation")
        if isinstance(node, exp.CurrentVersion):
            return _refuse("SFN-074", "CURRENT_VERSION", "It gives the version of Snowflake running the query "
                           "(10.15.100 in Snowflake's example); this PC runs DuckDB, whose own version "
                           "would come back in its place.", f"{_DOCS}/functions/current_version")
        if isinstance(node, exp.CurrentSchemas):
            return _refuse("SFN-075", "CURRENT_SCHEMAS", "It gives the schemas Snowflake's session searches, as "
                           "JSON text of database.schema names ([\"TEST_DB1.BILLING\", \"TEST_DB1.PUBLIC\"] in "
                           "Snowflake's example); DuckDB's gives a list of its own search path, with pg_catalog "
                           "and the same schema more than once.",
                           f"{_DOCS}/functions/current_schemas")
        if isinstance(node, exp.Rand) and node.this is not None:
            return _refuse("SFN-076", "RANDOM with a seed", "Snowflake's RANDOM(seed) gives the same series for a "
                           "seed from its own generator (MT19937-64), which DuckDB's random() doesn't reproduce, "
                           "so a seeded query would give other numbers here. RANDOM() runs.",
                           f"{_DOCS}/functions/random")
        if isinstance(node, exp.Func) and _function_name(node) in _ACCOUNT_FUNCTIONS:
            return _refuse("SFN-014", f"{_function_name(node)}: Snowflake account and session",
                           "It reads the Snowflake account, session or client running the query; this PC has none.",
                           f"{_DOCS}/functions-context")
        if isinstance(node, exp.Dot) and node.sql("snowflake").upper().startswith("SNOWFLAKE.CORTEX."):
            return _refuse("SFN-012", "Cortex AI functions", "Cortex runs models in Snowflake.")
        if isinstance(node, exp.Cast) and node.to.this == exp.DataType.Type.TIMESTAMPTZ \
                and isinstance(node.this, exp.Literal) and node.this.is_string \
                and _SPACED_OFFSET_TEXT.search(node.this.name) and not _typeof_argument(node):
            return _SPACED_OFFSET
    return None


_SPACED_OFFSET_TEXT = re.compile(r"\s([+-]\d{2}:?\d{2})$")


def _typeof_argument(node: exp.Expression) -> bool:
    """Whether ``node`` is what TYPEOF names (inside TO_VARIANT or a cast to VARIANT): SFX-009 needs only its
    type, so an offset DuckDB can't read in it doesn't matter."""
    parent = node.parent
    while isinstance(parent, exp.ToVariant) or (isinstance(parent, (exp.Cast, exp.TryCast))
                                                and parent.to.is_type(exp.DataType.Type.VARIANT)):
        parent = parent.parent
    return isinstance(parent, exp.Typeof)


def _offset_in_range(offset: str) -> bool:
    """An offset of at most 14 hours and 59 minutes ('+05:30', '-1200'), as a real UTC offset is."""
    digits = offset[1:].replace(":", "")
    return int(digits[:2]) <= 14 and int(digits[2:]) <= 59


def _offset_unspaced(value: exp.Expression) -> None:
    """Text with an offset after a space ('2024-01-02 16:00:00 +00:00') written as DuckDB reads it, with no space.
    An offset out of range ('+99:99') is left as written, so it stops (or gives NULL in a TRY_) as before: without
    the space DuckDB would read it as a shift of days."""
    for literal in value.find_all(exp.Literal):
        found = _SPACED_OFFSET_TEXT.search(literal.name) if literal.is_string else None
        if found and _offset_in_range(found.group(1)):
            literal.set("this", _SPACED_OFFSET_TEXT.sub(r"\1", literal.name))


def _ltz_text_unspaced(statement: exp.Expression) -> None:
    """TO_TIMESTAMP_LTZ, TRY_TO_TIMESTAMP_LTZ or ::TIMESTAMP_LTZ of text with an offset after a space
    ('2024-01-02 16:00:00 +00:00'): Snowflake reads the offset and keeps the instant, as DuckDB does once the
    space is gone. DuckDB stopped on it, taking the offset for a time zone name."""
    for node in statement.find_all(exp.Cast, exp.TryCast):
        if node.to.is_type(exp.DataType.Type.TIMESTAMPLTZ) and isinstance(node.this, exp.Literal) \
                and node.this.is_string:
            _offset_unspaced(node.this)
    # a TIMESTAMP_LTZ cast to TIME is its wall time in the session's zone, as Snowflake gives it; DuckDB has no
    # TIMESTAMPTZ to TIME cast, but its TIMESTAMPTZ to TIMESTAMP cast is that wall time
    for node in list(statement.find_all(exp.Cast, exp.TryCast)):
        value = node.this
        local = (isinstance(value, exp.CurrentTimestamp) and not value.args.get("sysdate")) or (
            isinstance(value, (exp.Cast, exp.TryCast)) and value.to.is_type(exp.DataType.Type.TIMESTAMPLTZ))
        if node.to.is_type(exp.DataType.Type.TIME) and local:
            value.replace(exp.cast(value.copy(), exp.DataType.Type.TIMESTAMPNTZ))


_SPACED_OFFSET = _refuse("SFN-013", "TIMESTAMP_TZ text with an offset", "DuckDB can't read an offset written "
                         "after a space ('2026-01-01 10:00:00 +05:00'): it takes it for a time zone name.",
                         f"{_DOCS}/data-types-datetime")


# ---------------------------------------------------------------- rewrites (SFX-*)


class _Untranslatable(Exception):
    def __init__(self, note: Note):
        super().__init__(note.title)
        self.note = note


def _duck(node: exp.Expression) -> str:
    from .sql import KfDuckDB  # DuckDB 2.0 refuses "x -> body" lambdas (#1341)
    return node.sql(dialect=KfDuckDB, unsupported_level=sqlglot.ErrorLevel.RAISE)


_FLATTEN_PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\[[0-9]+\])*(\.[A-Za-z_][A-Za-z0-9_]*(\[[0-9]+\])*)*")


class _FlattenArgs(NamedTuple):
    source: exp.Expression
    outer: bool
    path: str
    recursive: bool
    mode: str  # BOTH, OBJECT or ARRAY


def _flatten_parts(node: exp.Expression) -> _FlattenArgs | None:
    """The INPUT, OUTER, PATH, RECURSIVE and MODE of a FLATTEN call sqlglot read as Explode, or None for another
    table."""
    explode = node.this if isinstance(node, (exp.Lateral, exp.TableFromRows)) else None
    if not isinstance(explode, exp.Explode):
        return None
    source, outer, path = None, bool(node.args.get("outer")), ""
    recursive, mode = False, "BOTH"
    for arg in [explode.this, *explode.expressions]:
        if isinstance(arg, exp.Kwarg):
            key = arg.this.name.lower()
            if key == "input":
                source = arg.expression
            elif key == "outer":
                outer = isinstance(arg.expression, exp.Boolean) and bool(arg.expression.this)
            elif key == "path":
                given = arg.expression
                if not (isinstance(given, exp.Literal) and given.is_string and _FLATTEN_PATH.fullmatch(given.this)):
                    raise _Untranslatable(_refuse("SFX-001", "FLATTEN with this PATH",
                                                  "Only a PATH of plain names and [n] (b, c.d, b[0]) is rewritten.",
                                                  f"{_DOCS}/functions/flatten"))
                path = given.this
            elif key == "recursive":
                if not isinstance(arg.expression, exp.Boolean):
                    raise _Untranslatable(_refuse("SFX-001", "FLATTEN with this RECURSIVE",
                                                  "Only RECURSIVE => TRUE or FALSE, written in the query, is rewritten.",
                                                  f"{_DOCS}/functions/flatten"))
                recursive = bool(arg.expression.this)
            elif key == "mode":
                given = arg.expression
                if not (isinstance(given, exp.Literal) and given.is_string
                        and given.this.upper() in ("BOTH", "OBJECT", "ARRAY")):
                    raise _Untranslatable(_refuse("SFX-001", "FLATTEN with this MODE",
                                                  "Only MODE => 'OBJECT', 'ARRAY' or 'BOTH', written in the query, "
                                                  "is rewritten.", f"{_DOCS}/functions/flatten"))
                mode = given.this.upper()
            else:
                raise _Untranslatable(_refuse("SFX-001", f"FLATTEN with {key.upper()}",
                                              f"FLATTEN's {key.upper()} argument has no DuckDB equivalent.",
                                              f"{_DOCS}/functions/flatten"))
        elif source is None:
            source = arg
    if recursive and mode != "BOTH":
        raise _Untranslatable(_refuse("SFN-091", "FLATTEN with RECURSIVE and a MODE other than BOTH", (
            "Snowflake then skips the values of the other kind at every level, with all they hold. This PC "
            "rewrites RECURSIVE => TRUE only with MODE => 'BOTH' (SFX-001). Leave MODE out, and filter the rows "
            "with IS_ARRAY(f.this) or IS_OBJECT(f.this)."), f"{_DOCS}/functions/flatten"))
    return _FlattenArgs(source, outer, path, recursive, mode) if source is not None else None


def _flattened(source: exp.Expression, path: str, outer: bool, recursive: bool = False,
               mode: str = "BOTH") -> exp.Expression:
    """FLATTEN's rows as a subquery over json_each, with Snowflake's columns (KEY, PATH, INDEX, VALUE, THIS):
    KEY is NULL for an array element and INDEX for an object field, and PATH is written as Snowflake
    writes it. Only these columns come out, so json_each's own (id, type, parent...) can't clash with the
    person's. A scalar has nothing to flatten. With OUTER, a value with nothing to flatten gives one row: NULL KEY, INDEX and VALUE, and the
    value as THIS. MODE 'OBJECT' or 'ARRAY' flattens only that kind of value. RECURSIVE reads json_tree instead:
    a row for every value at every level, under its parent, with that parent as THIS and the PATH from the
    input (c.d, b[0], [1][0])."""
    from .sql import _with_args
    # a VARIANT column goes through JSON, which json_each reads (it reads a VARIANT as text that isn't JSON)
    this = source.copy()
    if path:
        this = _with_args(f"json_extract(CAST(fj_arg0 AS JSON), '{'$' if path.startswith('[') else '$.'}{path}')",
                          [this])
    array = "json_type(CAST(fj_arg0 AS JSON)) = 'ARRAY'"
    # only an array or an object has entries: a scalar, JSON null or a missing PATH gives no rows (json_each
    # would give a scalar one row), and one row of NULLs with OUTER
    kinds = "('ARRAY', 'OBJECT')" if mode == "BOTH" else f"('{mode}')"
    compound = f"coalesce(json_type(CAST(fj_arg0 AS JSON)) IN {kinds}, FALSE)"
    field = "__sf_e.key" if not path else f"'{path}.' || __sf_e.key"
    outer_row = (f" UNION ALL SELECT NULL, '{path}', NULL, NULL, CAST(fj_arg0 AS JSON) WHERE NOT {compound} "
                 "OR NOT EXISTS (SELECT 1 FROM json_each(CAST(fj_arg0 AS JSON)))" if outer else "")
    if recursive:
        # json_tree's fullkey is $ then the keys and [n]s from the input (keys as written, unquoted); the tree is
        # read once (MATERIALIZED), for the rows and for each row's parent
        place = ("regexp_replace(__sf_c.fullkey, '^[$][.]?', '')" if not path
                 else f"'{path}' || regexp_replace(__sf_c.fullkey, '^[$]', '')")
        return _with_args(
            "(WITH __sf_t AS MATERIALIZED (SELECT * FROM json_tree(CAST(fj_arg0 AS JSON))) "
            "SELECT CASE WHEN __sf_p.type = 'ARRAY' THEN NULL ELSE __sf_c.key END AS \"KEY\", "
            f"{place} AS \"PATH\", "
            "CASE WHEN __sf_p.type = 'ARRAY' THEN CAST(__sf_c.key AS INT) END AS \"INDEX\", "
            "CAST(__sf_c.value AS JSON) AS \"VALUE\", CAST(__sf_p.value AS JSON) AS \"THIS\" "
            f"FROM __sf_t AS __sf_c JOIN __sf_t AS __sf_p ON __sf_p.id = __sf_c.parent WHERE {compound}"
            + outer_row + ")", [this])
    # the columns are named in upper case, as Snowflake names them (SFX-073)
    return _with_args(f"(SELECT CASE WHEN {array} THEN NULL ELSE __sf_e.key END AS \"KEY\", "
                      f"CASE WHEN {array} THEN '{path}[' || __sf_e.key || ']' ELSE {field} END AS \"PATH\", "
                      f"CASE WHEN {array} THEN CAST(__sf_e.key AS INT) END AS \"INDEX\", "
                      "CAST(__sf_e.value AS JSON) AS \"VALUE\", "
                      f"CAST(fj_arg0 AS JSON) AS \"THIS\" FROM json_each(CAST(fj_arg0 AS JSON)) AS __sf_e WHERE {compound}"
                      + outer_row + ")",
                      [this])


# SFX-089: the ARRAY functions take an ARRAY, and Snowflake casts a VARIANT given to one to ARRAY (v:tags in
# ARRAY_CONTAINS('vip'::VARIANT, v:tags)); DuckDB stopped on JSON with a binder error, or ARRAY_SLICE cut the JSON
# text ('['). The slots that hold an array, by function. ARRAY_SIZE reads JSON itself (NULL for a non-array).
_ARRAY_SLOTS: dict[type[exp.Expression], tuple[str, ...]] = {
    exp.ArrayContains: ("this",), exp.ArrayPosition: ("this",), exp.ArrayOverlaps: ("this", "expression"),
    exp.ArrayToString: ("this",), exp.ArraySlice: ("this",), exp.ArrayDistinct: ("this",),
    exp.ArrayExcept: ("this", "expression"), exp.ArrayAppend: ("this",), exp.ArrayPrepend: ("this",),
    exp.ArrayConcat: ("this", "expressions"), exp.ArrayIntersect: ("expressions",), exp.ArrayCompact: ("this",),
    exp.ArrayMax: ("this",), exp.ArrayMin: ("this",), exp.ArrayInsert: ("this",),
    exp.ArrayRemove: ("this",), exp.ArrayRemoveAt: ("this",), exp.ArrayReverse: ("this",), exp.ArraySum: ("this",),
    exp.ArraysZip: ("expressions",), exp.Transform: ("this",), exp.ArrayFilter: ("this",), exp.Reduce: ("this",),
}
# ARRAY_SORT: sqlglot 30.23 reads it as SortArray, 30.27 as ArraySort
_ARRAY_SLOTS.update({kind: ("this",) for name in ("SortArray", "ArraySort")
                     if isinstance(kind := getattr(exp, name, None), type)})
_NOT_AN_ARRAY = _refuse("SFN-088", "A VARIANT that isn't an array given to an ARRAY function", (
    "Snowflake casts a VARIANT given to an ARRAY function to ARRAY, and that cast fails for an object, string, "
    "number or boolean. Check the value first (IS_ARRAY(v)), or give the function the array inside it."))


_MIXED_ORDER = _refuse("SFN-092", "ARRAY_SORT, ARRAY_MIN or ARRAY_MAX of a VARIANT array that mixes types", (
    "This PC orders the numbers, the text or the booleans of a VARIANT array the way Snowflake does, but not "
    "values of different types, JSON nulls, nested arrays, objects or dates, whose order in Snowflake may differ. "
    "Cast the elements to one type first, for example with TRANSFORM(a, x -> x::NUMBER)."))
# WR-1076: a VARIANT element's order key. DuckDB orders VARIANT values by their bytes, so [-1, 0, 7, 1] sorted to
# [0, 1, 7, -1]. An unnamed ROW (a struct literal would be read as OBJECT_CONSTRUCT), ordered field by field: the
# element's family (1 numbers, 2 booleans, 3 text, 0 any other), its number, its text, and the element itself.
_ORDER_KEY = ("CASE WHEN kf_e IS NULL THEN NULL ELSE ROW(CASE "
              "WHEN regexp_matches(variant_typeof(CAST(kf_e AS VARIANT)), '^(U?INT|DECIMAL|DOUBLE|FLOAT)') THEN 1 "
              "WHEN variant_typeof(CAST(kf_e AS VARIANT)) LIKE 'BOOL%' THEN 2 "
              "WHEN variant_typeof(CAST(kf_e AS VARIANT)) = 'VARCHAR' THEN 3 ELSE 0 END, "
              "TRY_CAST(CAST(kf_e AS VARIANT) AS DOUBLE), CAST(kf_e AS VARCHAR), kf_e) END")
_ORDER_FUNCTIONS: tuple[type[exp.Expression], ...] = tuple(
    kind for name in ("SortArray", "ArraySort", "ArrayMin", "ArrayMax")
    if isinstance(kind := getattr(exp, name, None), type))


def _variant_list(node: exp.Expression) -> bool:
    """``node`` is a list of VARIANT values: an ARRAY column, a cast to ARRAY, or an ARRAY function of one that
    gives the same elements back (ARRAY_DISTINCT(a), ARRAY_SORT(a), ARRAY_SLICE(a, 0, 2) ...)."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.Column):
        return node.meta.get(_COLUMN_KIND) == _ARRAY_KIND
    if isinstance(node, (exp.Cast, exp.TryCast)):
        return node.to.this == exp.DataType.Type.ARRAY and not node.to.expressions
    if isinstance(node, (exp.ArrayDistinct, exp.ArrayCompact, exp.ArraySlice, exp.ArrayReverse, exp.ArrayRemove,
                         exp.ArrayRemoveAt, exp.ArrayExcept, exp.ArrayIntersect, exp.ArrayConcat, *_ORDER_FUNCTIONS)):
        inner = node.this if node.this is not None else (node.expressions or [None])[0]
        return isinstance(inner, exp.Expression) and _variant_list(inner)
    return False


def _variant_array_order(statement: exp.Expression) -> None:
    """WR-1076: ARRAY_SORT, ARRAY_MIN and ARRAY_MAX of a VARIANT array (an ARRAY column, a cast to ARRAY, or a
    VARIANT SFX-089 cast) order its elements by value, as Snowflake does, through _ORDER_KEY: the function runs
    on the keys and gives back the values. One that mixes families stops (SFN-092). The array is read once."""
    for node in list(statement.find_all(*_ORDER_FUNCTIONS)):  # the outermost first, while each reads as written
        array = node.this
        if not isinstance(array, exp.Expression) or not _variant_list(array):
            continue
        holder = exp.Null()
        node.replace(holder)
        node.set("this", exp.column("kf_keys"))
        # list_aggregate, not LIST_MIN or LIST_DISTINCT, which other passes read as Snowflake's (NULL kept)
        families = "list_transform(kf_keys, kf_k -> struct_extract(kf_k, 1))"
        mixed = (f"list_aggregate({families}, 'min') <> list_aggregate({families}, 'max') "
                 f"OR list_aggregate({families}, 'min') = 0")
        sorts = type(node).__name__ in ("SortArray", "ArraySort")
        answer = ("list_transform(kf_ordered, kf_k -> struct_extract(kf_k, 4))" if sorts
                  else "struct_extract(kf_ordered, 4)")
        tree = _from_duckdb(f"(list_transform([list_transform(fj_arg0, kf_e -> {_ORDER_KEY})], kf_keys -> CASE "
                            f"WHEN {mixed} THEN {_stop_sql(_MIXED_ORDER)} ELSE "
                            f"(list_transform([fj_arg1], kf_ordered -> {answer}))[1] END))[1]", [array, node],
                            copy=False)
        holder.replace(tree)


def _plainly_variant(node: exp.Expression) -> bool:
    """A VARIANT as written in Snowflake, before the rewrites: a path (v:a, v['a'], v:a[0]), PARSE_JSON or
    TRY_PARSE_JSON, GET with a key, or a cast to VARIANT, maybe in parentheses."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, (exp.JSONExtract, exp.ParseJSON)):
        return True
    if isinstance(node, exp.GetExtract) and isinstance(node.expression, exp.Literal) and node.expression.is_string:
        return True
    if isinstance(node, (exp.Cast, exp.TryCast)) and node.to.this == exp.DataType.Type.VARIANT:
        return True
    if isinstance(node, exp.Bracket) and len(node.expressions) == 1 and isinstance(node.expressions[0], exp.Literal) \
            and node.expressions[0].is_string:
        return True  # v['key'] reads an OBJECT or VARIANT by its key, and gives a VARIANT
    return isinstance(node, (exp.Bracket, exp.Dot)) and _plainly_variant(node.this)


# SFX-095: the text slots of Snowflake's string functions. Snowflake casts a VARIANT given there to VARCHAR, so
# UPPER(v:a) of "pine" is PINE and LENGTH(v:a) 4; DuckDB read the JSON text, quotes and all ("PINE", 6).
_TEXT_SLOTS: dict[type[exp.Expression], tuple[str, ...]] = {
    exp.Upper: ("this",), exp.Lower: ("this",), exp.Initcap: ("this",), exp.Length: ("this",),
    exp.Trim: ("this", "expression"), exp.Substring: ("this",), exp.Replace: ("this", "expression", "replacement"),
    exp.Left: ("this",), exp.Right: ("this",), exp.SplitPart: ("this", "delimiter"),
    exp.StartsWith: ("this", "expression"), exp.EndsWith: ("this", "expression"),
    exp.StrPosition: ("this", "substr"), exp.Pad: ("this", "fill_pattern"), exp.Contains: ("this", "expression"),
    exp.RegexpLike: ("this",), exp.RegexpReplace: ("this", "replacement"), exp.RegexpExtract: ("this",),
    exp.Repeat: ("this",), exp.Reverse: ("this",), exp.Ascii: ("this",), exp.Soundex: ("this",),
    exp.Translate: ("this", "from_", "to"),
}


def _flatten_value_columns(statement: exp.Expression) -> set[int]:
    """The ids of FLATTEN's VALUE and THIS columns in ``statement`` (JSON values, SFX-001), before the rewrite."""
    found: set[int] = set()
    for select in statement.find_all(exp.Select):
        source_node = select.args.get("from_")
        items = ([source_node.this] if source_node is not None else []) + [j.this for j in select.args.get("joins") or []]
        aliases = []
        for item in items:
            if isinstance(item, (exp.Lateral, exp.TableFromRows)) and isinstance(item.this, exp.Explode):
                alias_node = item.args.get("alias")
                aliases.append((alias_node.name if alias_node is not None and alias_node.name else "flatten").lower())
        if not aliases:
            continue
        for col in select.find_all(exp.Column):
            table = col.table.lower()
            if col.name.lower() in ("value", "this") and (table in aliases or (not table and len(items) == 1)):
                found.add(id(col))
    return found


def _variant_text_arguments(statement: exp.Expression) -> None:
    """SFX-095: a VARIANT given to a string function where it takes text is cast to VARCHAR, as Snowflake casts it:
    a path (v:a), PARSE_JSON, a cast to VARIANT, or FLATTEN's VALUE or THIS. SFX-012 and SFX-088 then read that
    cast as Snowflake does (a string without its quotes, JSON null as NULL). A table's column whose type the
    statement doesn't show is left as it is (SFD-009)."""
    flattened = _flatten_value_columns(statement)
    for node in list(statement.find_all(*_TEXT_SLOTS)):
        for slot in _TEXT_SLOTS[type(node)]:
            arg = node.args.get(slot)
            if isinstance(arg, exp.Expression) and (id(arg) in flattened or _plainly_variant(arg)):
                arg.replace(exp.Cast(this=arg.copy(), to=exp.DataType.build("VARCHAR")))


def _initcap_once(statement: exp.Expression) -> None:
    """Last: sqlglot writes DuckDB's INITCAP as a CASE that repeats its argument and reads the argument's SQL
    text again, which stopped on a rewritten argument (INITCAP(v::string), INITCAP(f.value)) and doubled the SQL
    for each INITCAP nested in another. An argument that isn't a name or a literal is read once, in a
    LIST_TRANSFORM, and INITCAP is given the name."""
    for node in reversed(list(statement.find_all(exp.Initcap))):  # the innermost first
        if isinstance(node.this, (exp.Column, exp.Literal)) or node.this is None:
            continue
        once = cast(exp.Expression, sqlglot.parse_one("(LIST_TRANSFORM([kf_ic_arg], lambda kf_ic: INITCAP(kf_ic)))[1]",
                                                      read="duckdb"))
        inner = once.find(exp.Initcap)
        assert inner is not None
        for arg in [a for a in node.args if a != "this" and node.args.get(a) is not None]:
            inner.set(arg, node.args[arg].copy())
        next(c for c in once.find_all(exp.Column) if c.name == "kf_ic_arg").replace(node.this.copy())
        node.replace(once)  # named by DuckDB, as INITCAP(name) is: writing its name here would read it again
def _as_array(value: exp.Expression) -> exp.Expression:
    """SFX-089: ``value``, a VARIANT, cast to ARRAY as Snowflake casts it, or the query stops (SFN-088)."""
    from .sql import _with_args
    guard = ("(list_transform([fj_arg0], lambda kf_a: CASE WHEN json_type(CAST(kf_a AS JSON)) NOT IN ('ARRAY', 'NULL') "
             f"THEN CAST({_stop_sql(_NOT_AN_ARRAY)} AS JSON) ELSE CAST(kf_a AS JSON) END))[1]")
    return exp.Cast(this=_with_args(guard, [value]), to=exp.DataType.build("ARRAY"))


def _variant_cast(node: exp.Expression) -> bool:
    """``node`` is a VARIANT cast to ARRAY: SFX-089's (_as_array) or v:n::ARRAY as written."""
    return isinstance(node, (exp.Cast, exp.TryCast)) and node.to.this == exp.DataType.Type.ARRAY \
        and not node.to.expressions and (_plainly_variant(node.this) or isinstance(node.this, exp.Bracket))


def _variant_array_arguments(statement: exp.Expression) -> None:
    """SFX-089: a VARIANT given to an ARRAY function where it takes an array is cast to ARRAY, as Snowflake casts
    it (SFX-024 then makes it a list of VARIANT values). One that holds an object, string, number or boolean stops
    by name (SFN-088), where Snowflake's cast fails. The value is read once. ARRAY_CONTAINS and ARRAY_POSITION
    compare such a list's elements, which come from JSON, with the value made a VARIANT the same way (through
    JSON), so 2 finds the JSON 2 (DuckDB compared an INTEGER VARIANT with a UBIGINT one, and found nothing)."""
    for node in list(statement.find_all(*_ARRAY_SLOTS)):
        cast_any = False
        for slot in _ARRAY_SLOTS[type(node)]:
            given = node.args.get(slot)
            for arg in (given if isinstance(given, list) else [given]):
                if isinstance(arg, exp.Expression) and (_plainly_variant(arg) or (
                        isinstance(arg, exp.Column) and arg.meta.get(_COLUMN_KIND) == _VARIANT_KIND)):
                    arg.replace(_as_array(arg.copy()))
                    cast_any = True
                elif isinstance(arg, (exp.Cast, exp.TryCast)) and arg.to.this == exp.DataType.Type.ARRAY \
                        and not arg.to.expressions and _plainly_variant(arg.this):
                    cast_any = True  # v:n::ARRAY, written
        if cast_any and isinstance(node, exp.ArrayOverlaps):
            # WR-1162: the other array's elements made VARIANT the same way (through JSON), so 2 finds the JSON 2
            for slot in ("this", "expression"):
                other = node.args.get(slot)
                if isinstance(other, exp.Expression) and not _variant_cast(other):
                    other.replace(_as_array(exp.Cast(this=other.copy(), to=exp.DataType.build("JSON"))))
        value = node.args.get("expression")
        if cast_any and isinstance(node, (exp.ArrayContains, exp.ArrayPosition)) and isinstance(value, exp.Expression):
            value.replace(exp.Cast(this=exp.Cast(this=value.copy(), to=exp.DataType.build("JSON")),
                                   to=exp.DataType.build("VARIANT")))


# SFX-094: PIVOT ... IN (ANY) pivots on every value the column holds. DuckDB's own PIVOT statement does that when
# it runs, in a subquery; the column is named as Snowflake names one written out ('a' with its quotes for text).
_PIVOT_ORDER_STOP = _refuse("SFN-024", "PIVOT on ANY ORDER BY a column that isn't text", (
    "DuckDB orders the new columns by their names, so 10 would come before 2. ANY ORDER BY runs on a text "
    "column, and ANY on its own (whose order Snowflake doesn't fix) runs on any column."), f"{_DOCS}/constructs/pivot")
_PIVOT_NULL_STOP = _refuse("SFN-024", "PIVOT on ANY of a column that holds NULL", (
    "Snowflake makes NULL a pivot value too, with its own column, and DuckDB's PIVOT gives NULL no column. "
    "Filter the NULLs out first (WHERE c IS NOT NULL in a subquery), or COALESCE them to a value."),
    f"{_DOCS}/constructs/pivot")


def _pivot_name(ordered: bool) -> str:
    """ANY's column name for a value of fj_arg0, as Snowflake names one written out: text with its quotes. A NULL
    stops by name (_PIVOT_NULL_STOP), and so, with ORDER BY, does a value that isn't text (_PIVOT_ORDER_STOP)."""
    other = _stop_sql(_PIVOT_ORDER_STOP) if ordered else "CAST(fj_arg0 AS VARCHAR)"
    return (f"CASE WHEN fj_arg0 IS NULL THEN {_stop_sql(_PIVOT_NULL_STOP)} "
            f"WHEN typeof(fj_arg0) = 'VARCHAR' THEN chr(39) || fj_arg0 || chr(39) ELSE {other} END")


def _pivot_on_any(pivot: exp.Pivot) -> None:
    """SFX-094: FROM t PIVOT (agg FOR c IN (ANY [ORDER BY c])) [AS p] becomes
    FROM (PIVOT (SELECT * FROM t) ON <c's column name> USING agg) [AS p]. The rest of t's columns group the rows,
    as Snowflake groups them. With ORDER BY, a value that isn't text stops by name (_PIVOT_ORDER_STOP)."""
    from .sql import _with_args
    source = pivot.parent
    if not isinstance(source, (exp.Table, exp.Subquery)):
        raise _Untranslatable(_refuse("SFN-024", "PIVOT on ANY here", "IN (ANY) is rewritten on a table or a "
                                      "subquery in FROM.", f"{_DOCS}/constructs/pivot"))
    alias = pivot.args.get("alias") or source.args.get("alias")
    inner = source.copy()
    inner.set("pivots", None)
    any_ = _pivot_any(pivot)
    column = pivot.args["fields"][0].this.copy()
    for col in [column, *[c for a in pivot.expressions for c in a.find_all(exp.Column)]]:
        col.set("table", None)  # the source's columns, read inside the PIVOT's own SELECT
    name = _pivot_name(any_ is not None and isinstance(any_.this, exp.Order))
    aggregate = pivot.expressions[0]  # kept with its alias: Snowflake and DuckDB both name '2023_Q1'_alias
    for col in aggregate.find_all(exp.Column):
        col.set("table", None)
    rows = cast(exp.Expression, sqlglot.parse_one("SELECT * FROM (PIVOT (SELECT * FROM _x) ON _y USING _z)",
                                                  read="duckdb")).args["from_"].this
    duck_pivot = rows.this
    duck_pivot.this.this.args["from_"].set("this", inner)
    on = _with_args(name, [column])
    for typeof in list(on.find_all(exp.Typeof)):  # DuckDB's own type name, not SFX-009's Snowflake one
        typeof.replace(exp.Anonymous(this="typeof", expressions=[typeof.this]))
    duck_pivot.set("expressions", [on])
    duck_pivot.set("using", [aggregate.copy()])
    if alias is not None:
        rows.set("alias", alias.copy())
    source.replace(rows)


def _rewrite_flatten(statement: exp.Expression) -> None:
    """SFX-001: LATERAL FLATTEN and TABLE(FLATTEN(...)) become a lateral subquery over DuckDB's json_each
    with Snowflake's columns and OUTER rule (see _flattened)."""
    for select in list(statement.find_all(exp.Select)):
        source_node = select.args.get("from_")
        joins = select.args.get("joins") or []
        aliases: list[str] = []
        items: list[tuple[int | None, exp.Expression]] = [(None, source_node.this)] if source_node is not None else []
        items += [(i, j.this) for i, j in enumerate(joins)]
        for i, item in items:
            parts = _flatten_parts(item)
            if parts is None:
                continue
            source = parts.source
            alias_node = item.args.get("alias")
            alias = alias_node.name if alias_node is not None and alias_node.name else "flatten"
            _duck(source)  # refused here when DuckDB can't take the input
            rows = exp.Subquery(this=_flattened(source, parts.path, parts.outer, parts.recursive, parts.mode).unnest(),
                                alias=exp.TableAlias(this=exp.to_identifier(alias)))
            if i is None:
                if source_node is not None:
                    source_node.set("this", rows)
            else:
                joins[i] = sqlglot.parse_one("SELECT 1 FROM _y CROSS JOIN LATERAL (SELECT 1) AS _x",
                                             read="duckdb").args["joins"][0]
                lateral = joins[i].this
                lateral.set("this", exp.Subquery(this=rows.this))
                lateral.set("alias", rows.args["alias"])
            aliases.append(alias.lower())
        if not aliases:
            continue
        for col in list(select.find_all(exp.Column)):
            table = col.table.lower()
            if col.name.lower() == "seq" and (table in aliases or (not table and len(aliases) == 1)):
                raise _Untranslatable(_refuse("SFX-001", "FLATTEN's SEQ column", "json_each has no SEQ column.",
                                              f"{_DOCS}/functions/flatten"))


# Snowflake date and time format elements -> strftime, longest first. Matched without case.
_FORMAT = [("YYYY", "%Y"), ("MMMM", "%B"), ("HH24", "%H"), ("HH12", "%I"), ("FF9", "%n"), ("FF6", "%f"),
           ("FF3", "%g"), ("MON", "%b"), ("YY", "%y"), ("MM", "%m"), ("DD", "%d"), ("DY", "%a"), ("HH", "%H"),
           ("MI", "%M"), ("SS", "%S"), ("AM", "%p"), ("PM", "%p")]
_FORMAT_KEEP = set(" -/:.,_T")


def _strftime(model: str) -> str | None:
    """A Snowflake date/time format model as strftime, or None when part of it has no equivalent."""
    out, i = [], 0
    while i < len(model):
        if model[i] == '"':
            end = model.find('"', i + 1)
            if end < 0:
                return None
            out.append(model[i + 1:end].replace("%", "%%"))
            i = end + 1
            continue
        for element, directive in _FORMAT:
            if model[i:i + len(element)].upper() == element:
                out.append(directive)
                i += len(element)
                break
        else:
            if model[i] not in _FORMAT_KEEP:
                return None
            out.append(model[i])
            i += 1
    return "".join(out)


def _plainly_a_date(value: exp.Expression | None) -> bool:
    if isinstance(value, exp.AddMonths) or (isinstance(value, (exp.DateTrunc, exp.TimestampTrunc, exp.DateAdd))
                                            and str(getattr(value.args.get("unit"), "name", "") or "").upper()
                                            in _DATE_UNITS):
        return _plainly_a_date(value.this)  # WR-1074: ADD_MONTHS, DATEADD by days or more, of a DATE is a DATE
    return value is not None and (value.is_type(exp.DataType.Type.DATE) or isinstance(value, exp.CurrentDate))


def _date_trunc_of_a_date(node: exp.Expr) -> bool:
    """DATE_TRUNC, DATEADD or TIMESTAMPADD by a unit of a day or longer on a value that is plainly a DATE:
    Snowflake gives a DATE back."""
    return (isinstance(node, (exp.DateTrunc, exp.TimestampTrunc, exp.DateAdd)) and _plainly_a_date(node.this)
            and str(getattr(node.args.get("unit"), "name", "") or "").upper() in _DATE_UNITS)


def _rewrite_date_trunc(statement: exp.Expression) -> None:
    """DATE_TRUNC and DATEADD of a DATE by a date unit stay a DATE, as in Snowflake (DuckDB gives a
    TIMESTAMP at midnight for DATE + INTERVAL; sqlglot 30.25 keeps DATE_TRUNC a DATE itself, earlier
    versions don't). Here every version gives a DATE (#1252, #1319)."""
    # TimestampTrunc: sqlglot reads DATE_TRUNC of a column so, and a DATE column of a known table is a DATE (WR-1074)
    for node in [n for n in statement.find_all(exp.DateTrunc, exp.TimestampTrunc, exp.DateAdd)
                 if _date_trunc_of_a_date(n)]:
        if isinstance(node.parent, exp.Cast) and node.parent.to.is_type(exp.DataType.Type.DATE):
            continue
        kept = node.copy()
        if isinstance(kept, exp.DateTrunc):
            kept.set("input_type_preserved", None)
        node.replace(exp.cast(kept, exp.DataType.Type.DATE))


def _rewrite_to_char(statement: exp.Expression) -> None:
    """SFX-002 and SFX-003: TO_VARCHAR / TO_CHAR with a format model."""
    ours: list[exp.Expression] = []   # rewritten here, so quoted text in them is meant
    for node in reversed(list(statement.find_all(exp.ToChar))):  # the innermost first, as each is copied
        fmt = node.args.get("format")
        if fmt is None:
            continue
        if not (isinstance(fmt, exp.Literal) and fmt.is_string):
            raise _Untranslatable(_refuse("SFX-002", "TO_VARCHAR with a computed format",
                                          "Only a format written in the query can be rewritten."))
        model = fmt.name
        if re.search(r"[90]|TM|EE", model.upper()) or re.fullmatch(r"[\s$,.SMIXGDLB]*", model.upper()):
            from .sql import _from_template
            ours.append(_from_template(_number_format_sql(_number_model(model)), [node.this]))  # SFX-033
            node.replace(ours[-1])
            continue
        directive = _strftime(model)
        if directive is None:
            raise _Untranslatable(_refuse("SFX-002", "Date or time format",
                                          f"Part of the format '{model}' has no DuckDB equivalent.",
                                          f"{_DOCS}/functions-conversion#date-and-time-formats-in-conversion-functions"))
        ours.append(exp.TimeToStr(this=exp.cast(node.this, exp.DataType.Type.TIMESTAMP),
                                  format=exp.Literal.string(directive)))
        node.replace(ours[-1])
    # sqlglot rewrites a format itself when it knows the argument is a date or time; whatever it
    # couldn't map stays as letters (Q for the quarter, quoted text), so those are refused, not printed.
    for t2s in list(statement.find_all(exp.TimeToStr)):
        fmt = t2s.args.get("format")
        if any(t2s is mine for mine in ours):
            continue
        if isinstance(fmt, exp.Literal) and re.search(r"(?<!%)[A-Za-z]", re.sub(r"%[A-Za-z%]", "", fmt.name)):
            raise _Untranslatable(_refuse("SFX-002", "Date or time format",
                                          "Part of the format has no DuckDB equivalent.",
                                          f"{_DOCS}/functions-conversion#date-and-time-formats-in-conversion-functions"))


# SFN-033: Snowflake's timestamps and times keep nanoseconds (precision 9 by default); DuckDB's keep microseconds,
# so a 7th to 9th digit of a second would be cut off here without a word.
_NANO_TEXT = re.compile(r"\.\d{6}\d*[1-9]")
_TIME_TYPES = (exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPNTZ, exp.DataType.Type.TIMESTAMPLTZ,
               exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.DATETIME, exp.DataType.Type.TIME)


def _nano_refusal(what: str) -> _Untranslatable:
    return _Untranslatable(_refuse("SFN-033", "Nanoseconds", f"{what} Snowflake keeps a timestamp or time to the "
                                   "nanosecond, and the local engine keeps it to the microsecond, so nothing ran. "
                                   "Keep to whole microseconds (at most 6 digits of a second), or run it in Snowflake.",
                                   f"{_DOCS}/data-types-datetime"))


def _refuse_nested_aggregates(statement: exp.Expression) -> None:
    """An aggregate called inside another (ARRAY_AGG(ARRAY_AGG(x))) is refused by name before anything is
    rewritten: Snowflake and DuckDB both refuse it, and each level would copy the one inside. An aggregate
    over an aggregate's window (SUM(SUM(x)) OVER ()) runs, and one in a subquery is that query's own."""
    for inner in statement.find_all(exp.AggFunc):
        node = inner.parent
        while node is not None and not isinstance(node, (exp.Select, exp.Subquery, exp.SetOperation)):
            if isinstance(node, exp.AggFunc) and not isinstance(node.parent, exp.Window):
                raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", (
                    f"{_function_name(inner)} inside {_function_name(node)}: an aggregate can't be called inside "
                    "another one. Aggregate in a subquery first, then aggregate its result.")))
            node = node.parent


_OWN_LAMBDA = "kf_sf_own_lambda"
_WRITTEN_LAMBDA = re.compile(r"(?:_*kf_|fj_|__sf_)\w*", re.IGNORECASE)


def _refuse_written_lambda_names(statement: exp.Expression) -> None:
    """WR-353: a lambda variable of the person's own named as this PC's rewrites name theirs (__sf_once3, kf_x,
    fj_arg0) is refused by name, as it would be taken for one of them and give a wrong answer (TRANSFORM([4, 6],
    __sf_once3 -> DIV0(__sf_once3, ABS(-2))) read the inner value for the outer one). DIV0 and its kind are
    rewritten as they are read, so those lambdas are marked as this PC's own and are passed over."""
    for lambda_ in statement.find_all(exp.Lambda):
        if lambda_.meta.get(_OWN_LAMBDA):
            continue
        for variable in lambda_.expressions:
            if _WRITTEN_LAMBDA.fullmatch(variable.name):
                raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", (
                    f"The lambda variable {variable.name} can't be used on this PC. Names that start with kf_, "
                    "fj_ or __sf_ are kept for this PC's own rewrites. Rename it, for example to x, and run it "
                    "again.")))


def _refuse_lambda_clashes(statement: exp.Expression, written: list[exp.Expression], tables: Tables) -> None:
    """WR-353: a column of the person's named as a lambda variable this PC's rewrites wrote (MAP_INSERT's kf_a,
    DIV0's __sf_once3) is refused by name: DuckDB reads a column of that name before the lambda's own, which
    stops the query or changes its answer. Names the query writes and the columns of the session's tables are
    both checked, as SELECT * or a view can bring one in."""
    own = {v.name.lower() for tree in written for lambda_ in tree.find_all(exp.Lambda) for v in lambda_.expressions
           if _WRITTEN_LAMBDA.fullmatch(v.name)}
    if not own:
        return
    names = {i.name.lower() for i in statement.find_all(exp.Identifier) if not i.meta.get(_OWN_LAMBDA)}
    names.update(str(column).lower() for columns in tables.values() for column, _ in columns)
    clash = sorted(own & names)
    if clash:
        raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", (
            f"The column {clash[0]} can't be read in this query on this PC. Names that start with kf_, fj_ or "
            "__sf_ are kept for this PC's own rewrites, and this query needs that name for one. Rename the column, "
            "or select it AS another name in a view, and run it again.")))


def _whole_microseconds(nanos: exp.Expression | None) -> bool:
    """``nanos`` is written in the query as a whole number of microseconds (a multiple of 1000)."""
    if isinstance(nanos, exp.Neg):
        return _whole_microseconds(nanos.this)
    return isinstance(nanos, exp.Literal) and nanos.is_int and int(nanos.name) % 1000 == 0


def _refuse_nanoseconds(statement: exp.Expression) -> None:
    """SFN-033: what would need a digit of a second past the microsecond, refused by name."""
    for conversion in statement.find_all(exp.Cast, exp.TryCast):
        to, text = conversion.args.get("to"), conversion.this
        if not (isinstance(to, exp.DataType) and to.this in _TIME_TYPES and isinstance(text, exp.Literal)
                and text.is_string and _NANO_TEXT.search(text.name)):
            continue
        size = to.expressions[0].this if to.expressions and isinstance(to.expressions[0], exp.DataTypeParam) else None
        if size is None or not (isinstance(size, exp.Literal) and size.is_int and int(size.name) <= 6):
            raise _nano_refusal(f"The text '{text.name}' has a digit of a second past the sixth.")
    for add in statement.find_all(exp.DateAdd, exp.TimeAdd, exp.TimestampAdd):
        unit = add.args.get("unit")
        if isinstance(unit, (exp.Var, exp.Literal)) and unit.name.upper() == "NANOSECOND" \
                and not _whole_microseconds(add.expression):
            raise _nano_refusal("DATEADD, TIMEADD or TIMESTAMPADD by nanoseconds that aren't a written whole "
                                "number of microseconds.")
    for parts in statement.find_all(exp.TimestampFromParts, exp.TimeFromParts):
        nano = parts.args.get("nano")
        if nano is not None and not _whole_microseconds(nano):
            raise _nano_refusal(f"{_function_name(parts)} with a nanosecond part that isn't a written whole "
                                "number of microseconds.")
    for unix in statement.find_all(exp.UnixToTime):
        scale = unix.args.get("scale")
        if isinstance(scale, exp.Literal) and scale.is_int and int(scale.name) > 6 \
                and not _whole_microseconds(unix.this if int(scale.name) == 9 else None):
            raise _nano_refusal(f"TO_TIMESTAMP with scale {scale.name}.")


# SFX-029: a timestamp or time written as text in Snowflake's default output formats (TIMESTAMP_NTZ_OUTPUT_FORMAT
# YYYY-MM-DD HH24:MI:SS.FF3, TIMESTAMP_OUTPUT_FORMAT with TZHTZM for TIMESTAMP_LTZ and TIMESTAMP_TZ,
# TIME_OUTPUT_FORMAT HH24:MI:SS). DuckDB wrote its own ('2024-01-02 03:04:05.123456', '... +00'). ALTER SESSION
# of these formats is refused (SFN-022), so the defaults hold. TYPEOF folds when the query is planned.
_PLAIN_STAMPS = "'TIMESTAMP', 'TIMESTAMP_S', 'TIMESTAMP_MS', 'TIMESTAMP_NS'"
_TIME_TEXT = (
    "CASE WHEN TYPEOF(kf_v) IN (" + _PLAIN_STAMPS + ") THEN STRFTIME(TRY_CAST(kf_v AS TIMESTAMP), '%Y-%m-%d %H:%M:%S.%g') "
    "WHEN TYPEOF(kf_v) = 'TIMESTAMP WITH TIME ZONE' THEN STRFTIME(TRY_CAST(kf_v AS TIMESTAMPTZ), '%Y-%m-%d %H:%M:%S.%g ') "
    "|| (LIST_TRANSFORM([CAST(EPOCH(CAST(TRY_CAST(kf_v AS TIMESTAMPTZ) AS TIMESTAMP)) - EPOCH(TRY_CAST(kf_v AS "
    "TIMESTAMPTZ)) AS INTEGER)], lambda kf_o: "
    "CASE WHEN kf_o < 0 THEN '-' ELSE '+' END || LPAD(CAST(ABS(kf_o) // 3600 AS VARCHAR), 2, '0') "
    "|| LPAD(CAST(ABS(kf_o) % 3600 // 60 AS VARCHAR), 2, '0')))[1] "
    "WHEN TYPEOF(kf_v) = 'TIME' THEN STRFTIME(DATE '2000-01-01' + TRY_CAST(kf_v AS TIME), '%H:%M:%S') "
    "ELSE kf_else END")
# SFX-088: Snowflake casts an ARRAY to text as its JSON (["a","b"], [2,1]) and a VARIANT holding a string to the
# string itself (TO_VARCHAR); DuckDB wrote a list its own way ([a, b], [2, 1]) and kept a JSON string's quotes
# ("new", as FLATTEN's VALUE gave it). A list of whole numbers, text, booleans, dates or VARIANT values is written
# as JSON; a list of another type (decimals, floats, timestamps, nested lists), or one holding an SQL NULL (which
# Snowflake writes as undefined), stops by name (SFN-087). TYPEOF folds when the query is planned, so a value of
# another type takes kf_else; each branch binds for any type (TRY_CAST to VARCHAR[] is NULL for a non-list).
_ARRAY_TEXT_STOP = _refuse("SFN-087", "An ARRAY cast to text that holds a NULL or values of another type", (
    "Snowflake writes an ARRAY cast to text as JSON. This PC writes it the same way for whole numbers, text, "
    "booleans, dates and VARIANT values, but not for an SQL NULL (Snowflake writes undefined), decimals, floats, "
    "timestamps or nested arrays, whose text in Snowflake can differ. Use TO_JSON(ARRAY_COMPACT(a)), or ARRAY_TO_STRING."))
_LIST_JSON = ('^(BOOLEAN|TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|UTINYINT|USMALLINT|UINTEGER|UBIGINT|VARCHAR|DATE|'
              'VARIANT|JSON|"NULL")[[][]]$')  # [[] and []] match a [ and a ], with no escapes to read twice
_JSON_TEXT = ("(LIST_TRANSFORM([TRY_CAST(kf_v AS JSON)], lambda kf_j: "
              "CASE WHEN JSON_TYPE(kf_j) = 'VARCHAR' THEN kf_j ->> '$' WHEN JSON_TYPE(kf_j) = 'NULL' THEN NULL "
              "ELSE CAST(kf_j AS VARCHAR) END))[1]")
# A list, or a VARIANT holding an array or object, as JSON text, read through VARIANT to JSON: DuckDB 1.5.6's TO_JSON
# writes a VARIANT number or boolean in a list as a JSON string (["1","2"]) and a VARIANT array as DuckDB's text in
# quotes. For every element type _LIST_JSON lets through, this gives TO_JSON's text on DuckDB 1.5.6 and 2.0, and
# Snowflake's for VARIANT elements ([1,"a",true]).
_VARIANT_JSON_TEXT = "CAST(TRY_CAST(CAST(kf_v AS VARIANT) AS JSON) AS VARCHAR)"
_LIST_TEXT = (  # a list, which TYPEOF names ...[]
    "CASE WHEN kf_v IS NULL THEN NULL "
    f"WHEN NOT REGEXP_MATCHES(TYPEOF(kf_v), '{_LIST_JSON}') "
    "OR LIST_AGGREGATE(TRY_CAST(kf_v AS VARCHAR[]), 'count') < LEN(TRY_CAST(kf_v AS VARCHAR[])) "
    f"THEN {_stop_sql(_ARRAY_TEXT_STOP)} ELSE {_VARIANT_JSON_TEXT} END")
_SEMI_STRUCTURED_TEXT = (
    f"CASE WHEN TYPEOF(kf_v) = 'JSON' THEN {_JSON_TEXT} "
    f"WHEN TYPEOF(kf_v) LIKE '%[]' THEN {_LIST_TEXT} "
    "ELSE kf_else END")
# a VARIANT holding an array or an object, for a cast to VARIANT cast on to text (only there: the template above is
# in every text cast, and nesting multiplies its length)
_VARIANT_VALUE_TEXT = (
    "CASE WHEN TYPEOF(kf_v) = 'VARIANT' AND REGEXP_MATCHES(VARIANT_TYPEOF(CAST(kf_v AS VARIANT)), '^(ARRAY|OBJECT)') "
    f"THEN {_VARIANT_JSON_TEXT} ELSE ({_SEMI_STRUCTURED_TEXT}) END")


def _as_time_text(value: exp.Expression, otherwise: exp.Expression) -> exp.Expression:
    """_TIME_TEXT over ``value``, read once; ``otherwise`` (naming kf_v) for any other type, after SFX-088's
    text of a JSON value or a list (_SEMI_STRUCTURED_TEXT). ``value`` itself goes in, not a copy, so text casts
    nested in each other take time in step with their depth (WR-1073); the caller no longer holds it."""
    template = _TIME_TEXT.replace("kf_else", f"({_SEMI_STRUCTURED_TEXT})")
    tree = cast(exp.Expression, sqlglot.parse_one(f"(LIST_TRANSFORM([kf_arg], lambda kf_v: {template}))[1]",
                                                  read="duckdb"))
    for column in list(tree.find_all(exp.Column)):
        if column.name == "kf_arg" and not column.table:
            column.replace(value)
        elif column.name == "kf_else" and not column.table:
            column.replace(otherwise)
    return tree


def _read_once(node: exp.Bracket) -> bool:
    """``node`` is LIST_TRANSFORM([value], lambda ...)[1], the form a rewrite uses to read a value once."""
    inner = node.this
    while isinstance(inner, exp.Paren):
        inner = inner.this
    named = inner.name.upper() if isinstance(inner, exp.Anonymous) else ""
    return (isinstance(inner, exp.Transform) or named == "LIST_TRANSFORM") and len(node.expressions) == 1 \
        and isinstance(node.expressions[0], exp.Literal) and node.expressions[0].name in ("0", "1")  # sqlglot: 0-based


def _maybe_semi_structured(node: exp.Expression) -> bool:
    """``node`` may be an array or a VARIANT holding one, though _maybe_time says it isn't a timestamp: another
    rewrite's read-once form (ARRAY_DISTINCT), an element of a column read by its place, or a cast to VARIANT or
    ARRAY."""
    if isinstance(node, exp.Bracket):
        return _read_once(node) or _element(node)
    # WR-1072: also ::ARRAY, which SFX-024 has made VARIANT[] by now
    return isinstance(node, (exp.Cast, exp.TryCast)) and isinstance(node.to, exp.DataType) and \
        node.to.this in (exp.DataType.Type.VARIANT, exp.DataType.Type.ARRAY, exp.DataType.Type.LIST)


def _element(node: exp.Bracket) -> bool:
    """WR-1072: ``node`` reads an element of a column by its place (arr[0], v[1][0]), which may itself be an array.
    Not v['key'], a column whose type the statement doesn't show, which is left as written."""
    while isinstance(node, exp.Bracket):
        if len(node.expressions) != 1 or not isinstance(node.expressions[0], exp.Literal) \
                or node.expressions[0].is_string:
            return False
        node = node.this
    return isinstance(node, exp.Column)


def _as_semi_structured_text(value: exp.Expression, otherwise: exp.Expression) -> exp.Expression:
    """_VARIANT_VALUE_TEXT over ``value`` itself (as _as_time_text), read once; ``otherwise`` (naming kf_v)
    for any other type."""
    tree = cast(exp.Expression, sqlglot.parse_one(f"(LIST_TRANSFORM([kf_arg], lambda kf_v: {_VARIANT_VALUE_TEXT}))[1]",
                                                  read="duckdb"))
    for column in list(tree.find_all(exp.Column)):
        if column.name == "kf_arg" and not column.table:
            column.replace(value)
        elif column.name == "kf_else" and not column.table:
            column.replace(otherwise)
    return tree


def _maybe_time(node: exp.Expression) -> bool:
    """``node`` isn't plainly something other than a timestamp or time: a literal, or a cast to another type."""
    if isinstance(node, (exp.Literal, exp.Null, exp.Boolean, exp.Bracket, exp.JSONExtract, exp.JSONExtractScalar)):
        return False
    return not (isinstance(node, (exp.Cast, exp.TryCast)) and isinstance(node.to, exp.DataType)
                and node.to.this not in _TIME_TYPES)


_TEXT_NODES = (exp.Cast, exp.TryCast, exp.ToChar, exp.DPipe, exp.Concat)


def _cast_of_kf_v(node: exp.Expression) -> tuple[exp.Expression, exp.Expression]:
    """The value ``node`` casts, and a copy of the cast with kf_v in its place, without copying the value (a copy
    of each nested cast's whole value made text casts in text casts take time with the square of their depth)."""
    value = node.this
    node.set("this", exp.column("kf_v"))
    return value, node.copy()


def _rewrite_time_text(statement: exp.Expression, written: list[Any]) -> None:
    """SFX-029: casts to text (::VARCHAR, CAST, TRY_CAST, TO_VARCHAR and TO_CHAR with no format) and the parts
    of || and CONCAT, written in Snowflake's default output formats when they are a timestamp or time. Only the
    ones in ``written`` (the statement as written, held so no new node reuses an id) and still in it: the casts
    the other rewrites make are their own. A JSON or VARIANT path isn't a timestamp, and is left as it is."""
    ids = {id(n) for n in written}
    for node in reversed(list(statement.find_all(*_TEXT_NODES))):
        if id(node) not in ids:
            continue
        if isinstance(node, exp.ToChar):
            if node.args.get("format") is None and _maybe_time(node.this):
                node.replace(_as_time_text(node.this, exp.cast(exp.column("kf_v"), exp.DataType.Type.VARCHAR)))
            elif node.args.get("format") is None and _maybe_semi_structured(node.this):
                node.replace(_as_semi_structured_text(node.this,
                                                      exp.cast(exp.column("kf_v"), exp.DataType.Type.VARCHAR)))
        elif isinstance(node, (exp.Cast, exp.TryCast)):
            to = node.args.get("to")
            if isinstance(to, exp.DataType) and to.this in _TEXT_TYPES and _maybe_time(node.this):
                value, other = _cast_of_kf_v(node)
                node.replace(_as_time_text(value, other))
            elif isinstance(to, exp.DataType) and to.this in _TEXT_TYPES and _maybe_semi_structured(node.this):
                value, other = _cast_of_kf_v(node)  # a timestamp in it keeps its cast, as before
                node.replace(_as_semi_structured_text(value, other))
        else:
            parts = [node.this, node.expression] if isinstance(node, exp.DPipe) else list(node.expressions)
            for part in parts:
                if isinstance(part, exp.Expression) and _maybe_time(part) \
                        and not isinstance(part, (exp.DPipe, exp.Concat, exp.Paren)):
                    holder = exp.Null()
                    part.replace(holder)
                    holder.replace(_as_time_text(part, exp.cast(exp.column("kf_v"), exp.DataType.Type.VARCHAR)))


def _object_key(key: exp.Expression) -> exp.Expression:
    """A key as text: an OBJECT constant's {'a': 1} reads its key as a name, which would be a column."""
    return exp.Literal.string(key.name) if isinstance(key, exp.Identifier) else key


def _rewrite_object_construct(statement: exp.Expression) -> None:
    """SFX-004: OBJECT_CONSTRUCT drops pairs whose value is SQL NULL and keeps JSON nulls. Keys are put in
    order, as Snowflake keeps them, so two objects with the same pairs are equal however they were written."""
    for _node in list(statement.find_all(exp.StarMap)):
        raise _Untranslatable(_refuse("SFX-004", "OBJECT_CONSTRUCT(*)", "Building an object from every column "
                                      "isn't rewritten.", f"{_DOCS}/functions/object_construct"))
    for node in list(statement.find_all(exp.Struct)):
        pairs = node.expressions
        if not pairs:
            node.replace(sqlglot.parse_one("'{}'::JSON", read="duckdb"))
            continue
        if not all(isinstance(p, exp.PropertyEQ) for p in pairs):
            continue
        entries = ", ".join(f"{{'k': {_duck(_object_key(p.this))}, 'v': to_json({_duck(p.expression)})}}"
                            for p in pairs)
        node.replace(sqlglot.parse_one(
            f"to_json(map_from_entries(list_sort(list_filter([{entries}], kf_e -> kf_e.v IS NOT NULL))))", read="duckdb"))


def _rewrite_soundex(statement: exp.Expression) -> None:
    """SFX-006: SOUNDEX is American Soundex in Snowflake, as in Spark, so it takes the DuckDB engine's
    Spark template (#1180)."""
    from .sql import _ANON_TEMPLATES, _from_template

    for node in list(statement.find_all(exp.Soundex)):
        node.replace(_from_template(_ANON_TEMPLATES["SOUNDEX"], [node.this]))


def _rewrite_values(statement: exp.Expression) -> None:
    """SFX-005: a VALUES list in FROM names its columns COLUMN1, COLUMN2... in Snowflake; DuckDB names
    them col0, col1..., so a query that reads COLUMN1 would fail. An alias with column names is kept."""
    for node in list(statement.find_all(exp.Values)):
        if isinstance(node.parent, exp.Insert) or not node.expressions:
            continue
        alias = node.args.get("alias")
        if alias is not None and alias.columns:
            continue
        first = node.expressions[0]
        width = len(first.expressions) if isinstance(first, exp.Tuple) else 1
        node.set("alias", exp.TableAlias(this=alias.this if alias is not None else exp.to_identifier("_values"),
                                         columns=[exp.to_identifier(f"COLUMN{i}", quoted=True)
                                                  for i in range(1, width + 1)]))


def _rewrite_ratio_to_report(statement: exp.Expression) -> None:
    """SFX-007: RATIO_TO_REPORT(x) OVER (PARTITION BY p) is x over the partition's sum, and null when x is
    null or the sum is 0. Snowflake's docs say an ORDER BY in the window doesn't change the result, so it's
    dropped; a window frame isn't allowed there."""
    for node in list(statement.find_all(exp.Window)):
        func = node.this
        if not (isinstance(func, exp.Anonymous) and str(func.this).upper() == "RATIO_TO_REPORT"):
            continue
        if len(func.expressions) != 1 or node.args.get("spec") is not None:
            raise _Untranslatable(_refuse("SFX-007", "RATIO_TO_REPORT", "Only RATIO_TO_REPORT(expr) OVER "
                                          "(PARTITION BY ...) is rewritten.", f"{_DOCS}/functions/ratio_to_report"))
        value = _duck(func.expressions[0])
        partition = node.args.get("partition_by") or []
        over = f"PARTITION BY {', '.join(_duck(p) for p in partition)}" if partition else ""
        node.replace(sqlglot.parse_one(f"(({value}) / NULLIF(SUM({value}) OVER ({over}), 0))", read="duckdb"))


_EARTH_RADIUS_KM = 6371


def _soundex_p123_template() -> str:
    """SOUNDEX's template with one change: the second letter keeps its number even when it is the
    first letter's (Pfister is P123, not P236)."""
    from .sql import _ANON_TEMPLATES
    template = _ANON_TEMPLATES["SOUNDEX"]
    old = "kf_v <> '0' AND kf_v <> kf_c[kf_i]"
    if old not in template:  # sql.py's SOUNDEX changed: fail loudly rather than give SOUNDEX's codes
        raise RuntimeError("SOUNDEX_P123 can't be built from the SOUNDEX template")
    return template.replace(old, "kf_v <> '0' AND (kf_i = 1 OR kf_v <> kf_c[kf_i])")


def _binary_valued(node: exp.Expression) -> bool:
    """Plainly BINARY: X'..', a cast to BINARY, or a function that returns BINARY."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, (exp.HexString, exp.ByteString)):
        return True
    if isinstance(node, (exp.Cast, exp.TryCast)):
        return node.to.this in (exp.DataType.Type.BINARY, exp.DataType.Type.VARBINARY, exp.DataType.Type.BLOB)
    return isinstance(node, (exp.Unhex, exp.FromBase64, exp.TryBase64DecodeBinary, exp.TryHexDecodeBinary)) or (
        type(node).__name__ in ("Base64DecodeBinary", "HexDecodeBinary", "ToBinary", "TryToBinary"))


def _rewrite_time(statement: exp.Expression) -> None:
    """SFX-017: TIME(x) is TO_TIME(x): the time of a string or of a timestamp. sqlglot writes it as a cast
    through TIMESTAMPTZ at an empty time zone, which DuckDB can't read.
    SFX-076: CURRENT_TIME(p) and LOCALTIME(p), with p a whole number from 0 to 9, are the time cut to p digits
    after the second; DuckDB keeps 6, so 6 to 9 keep them all. sqlglot couldn't write them for DuckDB."""
    for clock in list(statement.find_all(exp.Localtime)):  # SFX-076
        digits = clock.this
        if isinstance(digits, exp.Literal) and digits.is_int and 0 <= int(digits.name) <= 9:
            step = 10 ** max(6 - int(digits.name), 0)
            clock.replace(exp.Localtime() if step == 1 else sqlglot.parse_one(
                f"TIME '00:00:00' + to_microseconds(epoch_us(LOCALTIME) // {step} * {step})", read="duckdb"))
    for node in list(statement.find_all(exp.Time)):
        if node.this is None:  # TIME() with no argument: left for sqlglot, which refuses it (SFX-000)
            continue
        value = node.this.copy()
        if _zoned(value):  # DuckDB has no TIMESTAMPTZ -> TIME cast; TIMESTAMP is the session zone's local time
            value = exp.Cast(this=value, to=exp.DataType.build("TIMESTAMP"))
        node.replace(exp.Cast(this=value, to=exp.DataType.build("TIME")))


_WEEKDAYS = {"mo": "monday", "tu": "tuesday", "we": "wednesday", "th": "thursday", "fr": "friday", "sa": "saturday",
             "su": "sunday"}
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
# TIME_SLICE counts slices from 1970-01-01 (weeks from Monday 1969-12-29, the start of the week holding it);
# DuckDB's TIME_BUCKET counts from 2000-01-03 for days and shorter and from 2000-01-01 for months, so the
# offset moves its origin back to Snowflake's.
_SLICE_UNITS = {"SECOND": ("SECOND", 1, "-10959 days"), "MINUTE": ("MINUTE", 1, "-10959 days"),
                "HOUR": ("HOUR", 1, "-10959 days"), "DAY": ("DAY", 1, "-10959 days"),
                "WEEK": ("WEEK", 1, "-10962 days"), "MONTH": ("MONTH", 1, "-360 months"),
                "QUARTER": ("MONTH", 3, "-360 months"), "YEAR": ("MONTH", 12, "-360 months")}


def _auto_date(text: str) -> dt.date | None:
    """A date in one of the AUTO input formats DuckDB's cast doesn't read: MM/DD/YYYY and DD-MON-YYYY
    (date-time-input-output). None for any other text, or a date that doesn't exist."""
    try:
        if m := re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*", text):
            return dt.date(int(m[3]), int(m[1]), int(m[2]))
        if (m := re.fullmatch(r"\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s*", text)) and m[2].upper() in _MONTHS:
            return dt.date(int(m[3]), _MONTHS.index(m[2].upper()) + 1, int(m[1]))
    except ValueError:
        return None
    return None


def _epoch_date(text: str) -> dt.date | None:
    """TO_DATE of a string holding a whole number: seconds, milliseconds, microseconds or nanoseconds by its
    size, as TO_TIMESTAMP reads it (SFX-022), then the date."""
    if not re.fullmatch(r"-?\d+", text.strip()):
        return None
    number = int(text)
    scale = next(s for limit, s in ((31536000000, 0), (31536000000000, 3), (31536000000000000, 6), (None, 9))
                 if limit is None or number < limit)
    try:
        micro = number * 10 ** (6 - scale) if scale <= 6 else number // 10 ** (scale - 6)
        return (dt.datetime(1970, 1, 1) + dt.timedelta(microseconds=micro)).date()
    except OverflowError:
        return None


def _date_literal(day: dt.date | None) -> exp.Expression:
    return exp.cast(exp.Literal.string(day.isoformat()), "DATE") if day else exp.cast(exp.null(), "DATE")


def _rewrite_documented_edges(statement: exp.Expression) -> None:
    """SFX-026: where DuckDB's function answered differently from Snowflake's documented rule.

    - REGEXP_SUBSTR is NULL when nothing matches ("returns NULL ... No match is found"); DuckDB's
      REGEXP_EXTRACT gave ''.
    - CEIL and FLOOR with a scale written as a whole number stay exact for a NUMBER: CEIL(17.94, 2) is 17.94.
      DuckDB's rewrite went through FLOAT (17.94 * 100 is 1794.0000000000002) and gave 17.95.
    - EDITDISTANCE with a negative maximum "uses 0 as the maximum distance and returns 0".
    - NEXT_DAY and PREVIOUS_DAY read the first two letters of the day: "Any leading spaces and trailing
      characters, including spaces, in the string are ignored."
    - CONTAINS with a bare NULL is NULL (DuckDB couldn't choose which CONTAINS was meant).
    - TIME_SLICE counts its slices from 1970-01-01, as "All slices are aligned relative to midnight January
      1, 1970"; TIME_BUCKET counted them from 2000.
    - TO_DATE and a cast to DATE of a string written in the query read MM/DD/YYYY and DD-MON-YYYY, and TO_DATE
      of a whole number reads it as epoch seconds, milliseconds, microseconds or nanoseconds by its size.
    Arguments may be worked out more than once, which matters only when they aren't deterministic."""
    from .sql import _from_template
    for found in reversed(list(statement.find_all(exp.RegexpExtract))):
        if found.args.get("occurrence") is not None and not (isinstance(found.args["occurrence"], exp.Literal)
                                                             and found.args["occurrence"].name == "1"):
            continue  # a later occurrence is read from REGEXP_EXTRACT_ALL, which is NULL past the last match
        subject = found.this
        start = found.args.get("position")
        if start is not None and not (isinstance(start, exp.Literal) and start.name == "1"):
            subject = exp.Substring(this=subject.copy(), start=start.copy())
        flags = found.args.get("parameters")
        mode = "".join(c for c in flags.name if c in "cis") if isinstance(flags, exp.Literal) else ""
        test = [subject.copy(), found.expression.copy()] + ([exp.Literal.string(mode)] if mode else [])
        found.replace(exp.Case(ifs=[exp.If(this=exp.Anonymous(this="REGEXP_MATCHES", expressions=test),
                                           true=found.copy())]))
    for rounded in reversed(list(statement.find_all(exp.Ceil, exp.Floor))):
        scale = rounded.args.get("decimals")
        if scale is None:
            # WR-1174: DuckDB's FLOOR and CEIL of a whole number give a DOUBLE (FLOOR(9007199254740993) was
            # 9007199254740992.0, and arithmetic after it went floating point); Snowflake keeps the input's type.
            # TRUNC keeps the type for whole numbers, decimals and floats alike, and one step down (FLOOR) or up
            # (CEIL) when something was cut off; the value is read once, in a lambda.
            beyond = "kf_x > TRUNC(kf_x)" if isinstance(rounded, exp.Ceil) else "kf_x < TRUNC(kf_x)"
            move = "+" if isinstance(rounded, exp.Ceil) else "-"
            rounded.replace(_from_template(
                f"(LIST_TRANSFORM([{{0}}], kf_x -> TRUNC(kf_x) {move} CASE WHEN {beyond} THEN 1 ELSE 0 END))[1]",
                [rounded.this]))
            continue
        sign, places = (-1, scale.this) if isinstance(scale, exp.Neg) else (1, scale)
        if not (isinstance(places, exp.Literal) and not places.is_string and places.name.isdigit()):
            continue
        k = sign * int(places.name)
        # Up to 6 places (the step's scale joins the NUMBER's, so a larger one could leave too few digits for a very
        # large value) and down to -18; any other scale is left to the FLOAT rewrite, and no huge text is built.
        if not -18 <= k <= 6:
            continue
        step = f"0.{'0' * (k - 1)}1" if k > 0 else f"CAST(1{'0' * -k} AS DECIMAL({1 - k}, 0))"
        ceil = isinstance(rounded, exp.Ceil)
        beyond, move = ("kf_x > TRUNC(kf_x, {k})", step) if ceil else ("kf_x < TRUNC(kf_x, {k})", f"-{step}")
        # TRUNC to the scale, then one step up (CEIL) or down (FLOOR) when something was cut off: a NUMBER stays
        # exact and can't overflow as a multiply by 10^scale would, and ROUND clears a FLOAT's last bits. The value
        # is read once, in a lambda.
        body = (f"ROUND(TRUNC(kf_x, {k}) + CASE WHEN {beyond.format(k=k)} THEN {move} ELSE 0 END, {k})")
        rounded.replace(_from_template(f"(LIST_TRANSFORM([{{0}}], kf_x -> {body}))[1]", [rounded.this]))
    for distance in list(statement.find_all(exp.Levenshtein)):
        most = distance.args.get("max_dist")
        if most is None or (isinstance(most, exp.Literal) and not most.is_string):
            continue
        if isinstance(most, exp.Neg) and isinstance(most.this, exp.Literal):
            distance.set("max_dist", exp.Literal.number(0))
            continue
        distance.set("max_dist", _from_template("(CASE WHEN {0} < 0 THEN 0 ELSE {0} END)", [most]))
    for day in list(statement.find_all(exp.NextDay, *([exp.PreviousDay] if hasattr(exp, "PreviousDay") else []))):
        name = day.expression
        if isinstance(name, exp.Literal) and name.is_string:
            code = name.name.lstrip(" ")[:2].lower()
            if code not in _WEEKDAYS:
                raise _Untranslatable(_refuse("SFX-026", f"{_function_name(day)} day", "The day must start with "
                                              "the first two letters of a day's name.", f"{_DOCS}/functions/next_day"))
            day.set("expression", exp.Literal.string(_WEEKDAYS[code]))
    for contains in list(statement.find_all(exp.Contains)):
        for key in ("this", "expression"):
            if isinstance(contains.args.get(key), exp.Null):
                contains.set(key, exp.cast(exp.null(), "VARCHAR"))
    for slice_ in list(statement.find_all(exp.TimeSlice)):
        unit = slice_.args.get("unit")
        size = slice_.expression
        kind = slice_.args.get("kind")
        if not (isinstance(unit, exp.Var) and unit.name.upper() in _SLICE_UNITS and isinstance(size, exp.Literal)
                and not size.is_string and size.name.isdigit()):
            continue
        duck, times, offset = _SLICE_UNITS[unit.name.upper()]
        width = f"INTERVAL {int(size.name) * times} {duck}"
        end = isinstance(kind, exp.Literal) and kind.name.upper() == "END"
        bucket = f"TIME_BUCKET({width}, {{0}}, INTERVAL '{offset}')"
        if end:  # a DATE plus an INTERVAL is a TIMESTAMP in DuckDB; TIME_SLICE of a DATE is a DATE
            bucket = f"CAST({bucket} + {width} AS DATE)" if _plainly_a_date(slice_.this) else f"{bucket} + {width}"
        slice_.replace(_from_template(f"({bucket})", [slice_.this]))
    for cast_ in list(statement.find_all(exp.Cast, exp.TryCast)):
        value = cast_.this
        if cast_.to.is_type(exp.DataType.Type.DATE) and isinstance(value, exp.Literal) and value.is_string \
                and not re.fullmatch(r"\s*\d{4}-\d{1,2}-\d{1,2}.*", value.name):
            read = _auto_date(value.name)
            if read is not None or (isinstance(cast_, exp.TryCast) and re.fullmatch(r"\s*\d{1,2}[/-]\w+[/-]\d{4}\s*",
                                                                                     value.name)):
                cast_.replace(_date_literal(read))
    for call in list(statement.find_all(exp.Anonymous)):
        name = call.name.upper()
        if name in ("TO_DATE", "TRY_TO_DATE", "DATE") and len(call.expressions) == 1:
            value = call.expressions[0]
            if isinstance(value, exp.Literal) and value.is_string and re.fullmatch(r"\s*-?\d+\s*", value.name):
                epoch = _epoch_date(value.name)
                if epoch is None and name != "TRY_TO_DATE":
                    continue  # past the dates DuckDB holds: left to stop loudly
                call.replace(_date_literal(epoch))


# ---------------------------------------------------------------- WR-279: whole numbers, NULLs and domains

# SFX-080 to SFX-083 and SFN-081 to SFN-084 (2026.11.28). A whole number past 64 bits stops by SFN-036.
_WHOLE_TYPES = (exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT, exp.DataType.Type.INT)
_WHOLE_CAST = "kf_sf_whole_cast"    # a cast to INT, INTEGER, BIGINT, SMALLINT, TINYINT or BYTEINT the query wrote
_EDGE = "kf_sf_wr279_edge"          # a call the query wrote, which _rewrite_user_edges rewrites
_EDGE_NODES = (exp.MonthsBetween, exp.Round, exp.ArrayConcat, exp.ArrayAgg, exp.GroupConcat, exp.RegrSlope,
               exp.Ln, exp.Log, exp.Sqrt, exp.Mod)
_BIGINT_MIN, _BIGINT_MAX = -2**63, 2**63 - 1

_ROUND_MODE = _refuse(
    "SFN-081", "ROUND with this rounding mode", "Snowflake's ROUND takes 'HALF_AWAY_FROM_ZERO' or 'HALF_TO_EVEN', "
    "and only for a NUMBER. A mode written any other way, or given by a column, and 'HALF_TO_EVEN' with a scale "
    "that isn't a whole number written in the query, aren't rewritten. A FLOAT with a rounding mode stops, as "
    "Snowflake doesn't take one.", f"{_DOCS}/functions/round")
_FLAT_SLOPE = _refuse(
    "SFN-082", "REGR_SLOPE when x doesn't vary", "Snowflake's page gives REGR_SLOPE as COVAR_POP(x, y) / "
    "VAR_POP(x) and doesn't say what it gives when VAR_POP(x) is 0 (one pair, or every x the same). DuckDB "
    "gives NaN, so the query stops there. IFF(REGR_SXX(y, x) = 0, NULL, REGR_SLOPE(y, x)) gives NULL for it, "
    "as REGR_R2 and REGR_INTERCEPT do.", f"{_DOCS}/functions/regr_slope")
_OUT_OF_DOMAIN = _refuse(
    "SFN-083", "LN, LOG or SQRT outside its domain", "Snowflake's pages don't say what LN or LOG of 0 or a "
    "negative number, LOG to base 1, or SQRT of a negative number give, and the two DuckDB versions this PC "
    "runs give an error or -inf and NaN, so the query stops there.", f"{_DOCS}/functions/ln")
_MOD_ZERO = _refuse(
    "SFN-084", "MOD or % by zero", "Snowflake's MOD page doesn't say what a zero divisor gives, and the two DuckDB "
    "versions this PC runs give NULL or an error, so the query stops there. Use IFF(b = 0, NULL, MOD(a, b)) "
    "for NULL.", f"{_DOCS}/functions/mod")


def _whole_literal(node: exp.Expression) -> bool:
    """A whole number written in the query that a 64-bit cast holds as it is."""
    negative = isinstance(node, exp.Neg)
    value = node.this if negative else node
    if not (isinstance(value, exp.Literal) and not value.is_string and value.name.isdigit()):
        return False
    return _BIGINT_MIN <= (-1 if negative else 1) * int(value.name) <= _BIGINT_MAX


def _mark_user_edges(statement: exp.Expression) -> None:
    """Before the rewrites: the calls and casts the query wrote, which _rewrite_user_edges rewrites after
    them (a call another rule writes, such as HAVERSINE's SQRT, isn't one). SFX-080: INT, INTEGER, SMALLINT,
    TINYINT and BYTEINT, which Snowflake keeps as NUMBER(38, 0), are 64-bit (BIGINT) everywhere, so a table's
    INT column holds 3000000000 as Snowflake's does."""
    for node in statement.find_all(*_EDGE_NODES):
        node.meta[_EDGE] = True
    for cast_ in statement.find_all(exp.Cast):
        if cast_.to.this in (*_WHOLE_TYPES, exp.DataType.Type.BIGINT) and not cast_.to.expressions:
            cast_.meta[_WHOLE_CAST] = True
    for kind in list(statement.find_all(exp.DataType)):
        if kind.this in _WHOLE_TYPES and not kind.expressions:
            kind.set("this", exp.DataType.Type.BIGINT)


def _stop(note: Note) -> str:
    return _stop_sql(note)


def _whole_cast(node: exp.Cast) -> None:
    """SFX-080: a cast to INT and its synonyms is a cast to NUMBER(38, 0) (data-types-numeric: "Synonymous with
    NUMBER, except that precision and scale can't be specified"), so 2.5::FLOAT::INT and PARSE_JSON('2.5')::INT
    are 3, as ::NUMBER is; DuckDB's cast of a DOUBLE to a whole number rounded half to even (2). The value is
    then a BIGINT, and one past 64 bits stops by name (SFN-036), where TRY_CAST gave NULL."""
    value = node.this
    if _whole_literal(value):
        return
    read = "TRY_CAST" if isinstance(node, exp.TryCast) else "CAST"
    _put(node, f"list_extract(list_transform([{read}(fj_arg0 AS DECIMAL(38, 0))], __sf_n -> CASE WHEN __sf_n IS NULL "
               f"OR __sf_n BETWEEN {_BIGINT_MIN} AND {_BIGINT_MAX} THEN CAST(__sf_n AS BIGINT) "
               f"ELSE {_stop(_INT_RANGE)} END), 1)", [value])


# months_between: "the fractional portion is calculated using the day and time parts of the input values", with
# each month 31 days long; zero when the days of the month are the same or both are the last day of a month.
_MONTHS_BETWEEN = (
    "list_extract(list_transform([[CAST(fj_arg0 AS TIMESTAMP), CAST(fj_arg1 AS TIMESTAMP)]], __sf_m -> "
    "CAST((year(__sf_m[1]) * 12 + month(__sf_m[1])) - (year(__sf_m[2]) * 12 + month(__sf_m[2])) + CASE "
    "WHEN day(__sf_m[1]) = day(__sf_m[2]) OR (CAST(__sf_m[1] AS DATE) = last_day(__sf_m[1]) "
    "AND CAST(__sf_m[2] AS DATE) = last_day(__sf_m[2])) THEN 0 "
    "ELSE ((day(__sf_m[1]) - day(__sf_m[2])) * 86400 + (epoch(__sf_m[1]) - epoch(date_trunc('day', __sf_m[1]))) "
    "- (epoch(__sf_m[2]) - epoch(date_trunc('day', __sf_m[2])))) / 2678400.0 END AS DOUBLE)), 1)")


def _round_mode(node: exp.Round) -> None:
    """SFX-082: ROUND(x, scale, 'HALF_TO_EVEN') of a NUMBER rounds a value exactly half way to the even
    neighbor, in decimal arithmetic: DuckDB 1.x's ROUND_EVEN went through DOUBLE, so ROUND(1.005, 2,
    'HALF_TO_EVEN') was 1.01. A FLOAT with a rounding mode stops, as Snowflake doesn't take one (SFN-081)."""
    from .sql import _bround
    mode = node.args.get("truncate")
    if mode is None:
        return
    if not (isinstance(mode, exp.Literal) and mode.is_string and mode.name in ("HALF_AWAY_FROM_ZERO", "HALF_TO_EVEN")):
        raise _Untranslatable(_ROUND_MODE)
    scale = node.args.get("decimals")
    if mode.name == "HALF_AWAY_FROM_ZERO":
        body = "ROUND(__sf_r)" if scale is None else "ROUND(__sf_r, fj_arg1)"
    else:
        places = 0 if scale is None else scale
        sign, digits = (-1, places.this) if isinstance(places, exp.Neg) else (1, places)
        if isinstance(digits, exp.Expression):
            if not (isinstance(digits, exp.Literal) and not digits.is_string and digits.name.isdigit()):
                raise _Untranslatable(_ROUND_MODE)
            k = sign * int(digits.name)
        else:
            k = 0
        body = _bround(max(-38, min(38, k))).replace("{0}", "__sf_r")
    _put(node, "list_extract(list_transform([fj_arg0], __sf_r -> CASE WHEN TYPEOF(__sf_r) IN ('FLOAT', 'DOUBLE') "
               f"THEN {_stop(_ROUND_MODE)} ELSE {body} END), 1)",
         [node.this] + ([] if scale is None else [scale]))


def _outer(node: exp.Expression) -> exp.Expression:
    """The aggregate with its WITHIN GROUP and OVER, which a wrapper goes around."""
    while isinstance(node.parent, (exp.WithinGroup, exp.Window)) and node.parent.this is node:
        node = node.parent
    return node


def _guard(node: exp.Expression, test: str, note: Note) -> None:
    """``node`` worked out once, stopping by ``note`` where ``test`` (of __sf_g) holds."""
    _put(node, f"list_extract(list_transform([fj_arg0], __sf_g -> CASE WHEN {test} THEN {_stop(note)} "
               "ELSE __sf_g END), 1)", [node])


def _rewrite_user_edges(statement: exp.Expression) -> None:
    """SFX-080 to SFX-083, SFN-036 and SFN-081 to SFN-084, after the other rewrites, on what the query wrote. Each argument is
    read once."""
    for cast_ in reversed(list(statement.find_all(exp.Cast))):
        if cast_.meta.get(_WHOLE_CAST):
            _whole_cast(cast_)
    for node in reversed(list(statement.find_all(*_EDGE_NODES))):
        if not node.meta.get(_EDGE):
            continue
        if isinstance(node, exp.MonthsBetween):  # SFX-081
            _put(node, _MONTHS_BETWEEN, [node.this, node.expression])
        elif isinstance(node, exp.Round):
            _round_mode(node)
        elif isinstance(node, exp.ArrayConcat) and len(node.expressions) == 1 \
                and not (isinstance(node.this, exp.Array) and isinstance(node.expressions[0], exp.Array)):
            # SFX-083: array_cat: "If either argument is NULL, the function returns NULL"; sqlglot left out the
            # check when the first argument is written as an array (ARRAY_CAT(ARRAY_CONSTRUCT(1), NULL) was [1])
            _put(node, "list_extract(list_transform([ROW(fj_arg0, fj_arg1)], __sf_c -> CASE WHEN "
                       "struct_extract(__sf_c, 1) IS NULL OR struct_extract(__sf_c, 2) IS NULL THEN NULL ELSE "
                       "LIST_CONCAT(struct_extract(__sf_c, 1), struct_extract(__sf_c, 2)) END), 1)",
                 [node.this, node.expressions[0]])
        elif isinstance(node, exp.ArrayAgg):
            # SFX-083: array_agg: "If the input is empty, the function returns an empty array"; NULLs are omitted
            outer = _outer(node)
            _put(outer, "COALESCE(fj_arg0, [])", [outer])
        elif isinstance(node, exp.GroupConcat):
            # SFX-083: listagg: "If no delimiter is specified, an empty string is used" (DuckDB's is ','), and
            # "If the input is empty, an empty string is returned", as when every value is NULL
            if node.args.get("separator") is None:
                node.set("separator", exp.Literal.string(""))
            outer = _outer(node)
            _put(outer, "COALESCE(fj_arg0, '')", [outer])
        elif isinstance(node, exp.RegrSlope):
            _guard(_outer(node), "isnan(__sf_g)", _FLAT_SLOPE)
        elif isinstance(node, (exp.Ln, exp.Sqrt)):
            test = "__sf_g < 0" if isinstance(node, exp.Sqrt) else "__sf_g <= 0"
            _put(node.this, f"list_extract(list_transform([fj_arg0], __sf_g -> CASE WHEN {test} THEN "
                            f"{_stop(_OUT_OF_DOMAIN)} ELSE __sf_g END), 1)", [node.this])
        elif isinstance(node, exp.Log) and node.expression is not None:
            _put(node, "list_extract(list_transform([ROW(fj_arg0, fj_arg1)], __sf_l -> CASE WHEN "
                       "struct_extract(__sf_l, 1) <= 0 OR struct_extract(__sf_l, 1) = 1 OR struct_extract(__sf_l, 2) "
                       f"<= 0 THEN {_stop(_OUT_OF_DOMAIN)} ELSE LOG(struct_extract(__sf_l, 1), "
                       "struct_extract(__sf_l, 2)) END), 1)", [node.this, node.expression])
        elif isinstance(node, exp.Mod) and not _nonzero_number(node.expression):
            _put(node.expression, f"list_extract(list_transform([fj_arg0], __sf_g -> CASE WHEN __sf_g = 0 THEN "
                                  f"{_stop(_MOD_ZERO)} ELSE __sf_g END), 1)", [node.expression])


def _variant_arrays(statement: exp.Expression) -> None:
    """SFX-075: an array written in the query with both text and numbers in it is a list of VARIANT values, as
    an ARRAY column is (SFX-024), so each element keeps its own type, as in Snowflake's array; a DuckDB list of
    plain values holds one type. SFN-025, which refused it, is retired."""
    variant = exp.DataType.build("VARIANT")
    # deepest first (find_all goes breadth first): an array inside a mixed one is made a VARIANT[] before the
    # array around it is looked at, which then holds a VARIANT[] beside other values and is made one too
    for node in reversed(list(statement.find_all(exp.Array, exp.ArrayConstructCompact, exp.ArrayInsert,
                                                 exp.ArrayPrepend, exp.ArrayAppend))):
        if not _mixed_array(node):
            continue
        array = node if isinstance(node, (exp.Array, exp.ArrayConstructCompact)) else node.this
        for element in [*array.expressions, *([] if array is node else [node.args["expression"]])]:
            element.replace(exp.Cast(this=element.copy(), to=variant.copy()))
        # a VARIANT[] cast marks each list as such a list for TO_JSON (SFX-024)
        for made in {id(array): array, id(node): node}.values():
            made.replace(exp.Cast(this=made.copy(), to=exp.DataType.build("VARIANT[]", dialect="duckdb")))


_MAP_KEY_EXISTS = ("MAP_INSERT found the key already in the map; pass TRUE as updateFlag to replace its value, as "
                   "Snowflake requires.")


def _map_inserts(statement: exp.Expression) -> None:
    """WR-331: MAP_INSERT(map, key, value [, updateFlag]) as Snowflake's page has it. A key already in the map
    stops unless updateFlag is TRUE (DuckDB's MAP_CONCAT would replace it silently); a NULL key leaves the map as
    it is; updateFlag TRUE replaces the value or adds the key. The map and key are worked out once."""
    from .sql import _with_args
    for insert in list(statement.find_all(exp.MapInsert)):
        flag = insert.args.get("update_flag")
        # the new entry joins the others (any old one for the key left out) and the map is built again, keys in
        # order as Snowflake shows them; LIST_CONCAT finds the entries' common type (1 joins NUMBER's DECIMAL)
        body = ("LIST_TRANSFORM([{'m': fj_arg0, 'k': fj_arg1}], LAMBDA kf_a: CASE WHEN kf_a.m IS NULL THEN NULL "
                "WHEN kf_a.k IS NULL THEN kf_a.m "
                "WHEN MAP_CONTAINS(kf_a.m, kf_a.k) AND NOT COALESCE(fj_arg2, FALSE) THEN "
                f"ERROR('{_MAP_KEY_EXISTS}') ELSE MAP_FROM_ENTRIES(LIST_SORT(LIST_CONCAT(LIST_FILTER("
                "MAP_ENTRIES(kf_a.m), LAMBDA kf_e: kf_e.key <> kf_a.k), [{'key': kf_a.k, 'value': fj_arg3}]))) END)[1]")
        insert.replace(_with_args(body, [insert.this.copy(), insert.args["key"].copy(),
                                         flag.copy() if flag is not None else exp.false(), insert.args["value"].copy()]))


def _array_union_aggs(statement: exp.Expression) -> None:
    """WR-331: ARRAY_UNION_AGG, as an aggregate or over a window: each value as many times as it is in the one
    array that holds it most often (Snowflake's multiset union), NULLs (SQL or JSON) left out, [] when no array
    has a value. The arrays are listed once and the union is made from that list, in time linear in its elements."""
    from .sql import _with_args
    kind = getattr(exp, "ArrayUnionAgg", None)
    if not isinstance(kind, type):
        return
    for agg in list(statement.find_all(cast(type[exp.Expression], kind))):
        listed = _with_args("LIST(CAST(TO_JSON(fj_arg0) AS JSON[])) FILTER (WHERE fj_arg0 IS NOT NULL)",
                            [agg.this.copy()])
        target = _in_window(agg)
        if target is not agg:  # the list is the window's, the union made outside it
            agg.replace(listed)
            listed = target.copy()
        # a list of VARIANT values, as ARRAY_UNIQUE_AGG's is here; [] when no row has an array
        # WR-332: the multiset union is the distinct (value, n) pairs, n = 1..its count in one array, so each
        # array's values are counted once (LIST_HISTOGRAM) and the pairs deduplicated by hash: work grows with
        # the number of elements, not with distinct values times elements
        union = ("LIST_TRANSFORM(LIST_DISTINCT(FLATTEN(LIST_TRANSFORM(COALESCE(fj_arg0, []), LAMBDA kf_a: "
                 "FLATTEN(LIST_TRANSFORM(COALESCE(MAP_ENTRIES(LIST_HISTOGRAM(LIST_FILTER(kf_a, LAMBDA kf_x: "
                 "kf_x IS NOT NULL AND json_type(kf_x) <> 'NULL'))), []), LAMBDA kf_e: LIST_TRANSFORM("
                 "RANGE(CAST(kf_e.value AS BIGINT)), LAMBDA kf_n: {'v': kf_e.key, 'n': kf_n})))))), LAMBDA kf_p: kf_p.v)")
        target.replace(_with_args(union, [listed]))


def _rewrite_arrays(statement: exp.Expression) -> None:
    """SFX-019: ARRAY_DISTINCT keeps each value's first place and one NULL where the first NULL was, as
    Snowflake's does (DuckDB's LIST_DISTINCT doesn't keep the order). ARRAY_FLATTEN of an array holding
    a NULL in place of an array is NULL, as in Snowflake; DuckDB's FLATTEN skips it. ARRAY_INSERT past the
    end fills the gap with NULLs (Snowflake leaves empty elements); DuckDB's slices would close it."""
    _variant_arrays(statement)
    # innermost first: _put copies its argument, so an outer call rewritten first would hold a copy of the inner
    # one that is never rewritten, and sqlglot writes that with its argument four times (WR-1070)
    for distinct in reversed(list(statement.find_all(exp.ArrayDistinct))):
        # the array is worked out once (fj_arg0 is read once), then searched for each element's first place
        array = distinct.this
        holder = exp.Null()
        distinct.replace(holder)
        holder.replace(_from_duckdb("LIST_TRANSFORM([fj_arg0], LAMBDA kf_l: "
                                    "LIST_FILTER(kf_l, LAMBDA kf_x, kf_i: LIST_POSITION(kf_l, kf_x) = kf_i))[1]",
                                    [array], copy=False))
    for flatten in list(statement.find_all(exp.Flatten)):
        if flatten.expressions:
            continue
        _put(flatten, "CASE WHEN LEN(LIST_FILTER(fj_arg0, LAMBDA kf_e: kf_e IS NULL)) > 0 THEN NULL "
                      "ELSE FLATTEN(fj_arg0) END", [flatten.this])
    _map_inserts(statement)
    _array_union_aggs(statement)
    # ARRAY_INSERT past the end: Snowflake fills the gap with empty elements; DuckDB's slices would close it
    # The array is read once, in a LIST_TRANSFORM, and ARRAY_INSERT is given its name: sqlglot writes the array
    # three times, so ARRAY_INSERT(ARRAY_INSERT(...)) grew about 10 times with each level (WR-1070). Innermost first.
    for insert in reversed(list(statement.find_all(exp.ArrayInsert))):
        array = insert.this
        if array is None:
            continue
        position = insert.args.get("position")
        inner = insert.copy()
        inner.set("this", exp.column("kf_r"))
        if isinstance(position, exp.Literal) and not position.is_string and position.name.isdigit():
            _put(inner.this, "LIST_RESIZE(fj_arg0, GREATEST(LEN(fj_arg0), fj_arg1))",
                 [inner.this.copy(), position.copy()])
        once = cast(exp.Expression, sqlglot.parse_one("(LIST_TRANSFORM([kf_r_arg], LAMBDA kf_r: kf_r_body))[1]",
                                                      read="duckdb"))
        for column in list(once.find_all(exp.Column)):
            if column.name == "kf_r_arg":
                column.replace(array.copy())
            elif column.name == "kf_r_body":
                column.replace(inner)
        insert.replace(once)


_JSON_CALL = "sf_json_call"


def _key_path(text: str) -> str:
    """DuckDB SQL for the JSON path that reads the one key ``text`` (SQL giving VARCHAR): see _key_path_of."""
    return (f"(CASE WHEN regexp_full_match({text}, '[0-9]+') THEN '$.\"' || {text} || '\"' "
            f"ELSE '/' || replace(replace({text}, '~', '~0'), '/', '~1') END)")


def _key_path_of(key: str) -> str:
    """The JSON path that reads the one key ``key`` in DuckDB, whatever it holds. A JSON pointer ('/b.c'), as
    DuckDB reads '$."*"' as every key and has no path for the empty key; digits alone are '$."2"', as the
    pointer '/2' would read an array's position 2 too."""
    if key.isascii() and key.isdigit():
        return f'$."{key}"'
    return "/" + key.replace("~", "~0").replace("/", "~1")


def _json_extract_calls(tree: exp.Expression) -> None:
    """WR-1075: a GET whose index isn't a literal is written json_extract(v, i), not v -> i. DuckDB binds ->
    by trying its overloads, binding the index again for each, so nested GET(w, GET(w, ...)) took twice as long
    to bind at each level (w[...] 20 deep took 9 s); json_extract binds it once. The answers are the same."""
    for node in reversed(list(tree.find_all(exp.GetExtract))):  # the innermost first
        key = node.expression
        if isinstance(key, exp.Literal) and key.is_string:
            # WR-1386: GET(v, 'b.c') reads the key "b.c", as Snowflake does; sqlglot wrote the path '$.b.c'
            node.set("expression", exp.Literal.string(_key_path_of(key.name)))
            node.meta[_JSON_CALL] = True
        if node.meta.get(_JSON_CALL):
            holder = exp.Null()
            node.replace(holder)
            holder.replace(exp.Anonymous(this="json_extract", expressions=[node.this, node.expression]))


def _rewrite_variant_reads(statement: exp.Expression) -> None:
    """SFX-023: GET and the : path read a VARIANT made with TO_VARIANT (or a cast to VARIANT), or a column
    (a VARIANT column among them), as JSON, as Snowflake reads any VARIANT; DuckDB reads its own VARIANT as
    text that isn't JSON, and stops. A JSON or text column holding JSON reads the same once cast."""
    for read in list(statement.find_all(exp.GetExtract, exp.JSONExtract)):
        value = read.this
        index = read.expression
        if isinstance(read, exp.GetExtract) and isinstance(index, exp.Expression) and not (
                isinstance(index, exp.Literal) and (index.is_string or index.name.isdigit())):
            # WR-1075: GET(v, n) with a negative index is NULL in Snowflake; DuckDB's JSON counts from the end
            # (WR-1386: a fraction, GET(v, 1.2), goes this way too: DuckDB has no json_extract of a DECIMAL)
            holder = exp.Null()
            index.replace(holder)
            # The index is worked out once and read by name: NULLIF holds it twice, so nested reads doubled
            # DuckDB's work at each level. The index may be a number, JSON (a nested GET) or text (an object
            # key, from a VARCHAR column too): a number or JSON number below 0 becomes NULL, and text is always a
            # key, '-1' too, as in Snowflake. Both tests bind for any type (GREATEST(key, -1) and key < 0 stop
            # DuckDB's binder on a VARCHAR column); typeof is DuckDB's own (_duckdb_typeof).
            # WR-1386: the index is written as a JSON path, so text is always one key ('b.c', '$x', '*' and ''
            # too, which DuckDB reads as a path, a wildcard or the whole value when given bare), and JSON or a
            # DuckDB VARIANT (a Snowflake VARIANT such as w[0]) reads as Snowflake reads it: a JSON string as a key, a JSON number as a
            # position; DuckDB read JSON 2 as the key "2", so w[w[0]] was NULL.
            once = _duckdb_typeof(cast(exp.Expression, sqlglot.parse_one(
                "(LIST_TRANSFORM([__sf_value], __sf_index -> CASE "
                f"WHEN typeof(__sf_index) = 'VARCHAR' THEN {_key_path('CAST(__sf_index AS VARCHAR)')} "
                "WHEN typeof(__sf_index) IN ('JSON', 'VARIANT') AND json_type(TRY_CAST(__sf_index AS JSON)) = 'VARCHAR' "
                f"THEN {_key_path('__sf_json_text(TRY_CAST(__sf_index AS JSON))')} "
                "WHEN typeof(__sf_index) IN ('JSON', 'VARIANT') AND json_type(TRY_CAST(__sf_index AS JSON)) NOT IN "
                "('UBIGINT', 'BIGINT', 'DOUBLE') THEN NULL "
                "WHEN TRY_CAST(__sf_index AS BIGINT) < 0 THEN NULL "
                "ELSE '$[' || CAST(TRY_CAST(__sf_index AS BIGINT) AS VARCHAR) || ']' END))[1]",
                read="duckdb")))
            for text in list(once.find_all(exp.Anonymous)):  # written as a call: sqlglot would write ->>
                if text.name == "__sf_json_text":
                    text.replace(exp.Anonymous(this="json_extract_string",
                                               expressions=[text.expressions[0], exp.Literal.string("$")]))
            _swap(once, "__sf_value", index)
            holder.replace(once)
            read.meta[_JSON_CALL] = True  # written as json_extract at the end (_json_extract_calls)
        if isinstance(value, (exp.ToVariant, exp.Column)) or (isinstance(value, (exp.Cast, exp.TryCast))
                                                              and value.to.is_type(exp.DataType.Type.VARIANT)):
            value.replace(exp.Cast(this=value.copy(), to=exp.DataType.build("JSON")))


_MERGE_DUPLICATE = ("A target row matches more than one source row, so the MERGE stopped without changing "
                    "anything. Snowflake stops on it too (ERROR_ON_NONDETERMINISTIC_MERGE). Make the source one row "
                    "per target row, for example with GROUP BY or QUALIFY ROW_NUMBER() OVER (PARTITION BY key "
                    "ORDER BY ...) = 1.")


_POSITION_ELSEWHERE = _refuse(
    "SFN-085", "$1 in ORDER BY, GROUP BY, HAVING or QUALIFY", "Snowflake reads $1 as the first column of the "
    "FROM clause. In these clauses DuckDB reads a column position as the SELECT list's instead, so the query "
    "could answer differently. Write the column's name there.", f"{_DOCS}/constructs/values")


_POSITION_OF_TABLE = _refuse(
    "SFN-085", "$1 of a named table (t.$1)", "Snowflake reads t.$1 as the first column of t. DuckDB has no way to "
    "name a column of one table by its position, so it isn't rewritten. Write the column's name, or $1 alone "
    "when the FROM clause reads one table.", f"{_DOCS}/constructs/values")


def _rewrite_positions(statement: exp.Expression) -> None:
    """SFX-086: $1, $2, ... name a column of the FROM clause by its position, as on Snowflake's VALUES page
    (SELECT $1, $2 FROM VALUES (1, 'one')). DuckDB's #1 means the same in the SELECT list, WHERE and ON. A
    bare $1 in the SELECT list is named "$1", as Snowflake names it. In ORDER BY, GROUP BY, HAVING and
    QUALIFY, DuckDB's #1 is a SELECT list position, so $1 there is refused by name (SFN-085), and so is t.$1,
    which DuckDB can't write."""
    for parameter in list(statement.find_all(exp.Parameter)):
        if not (isinstance(parameter.this, exp.Literal) and not parameter.this.is_string
                and str(parameter.this.this).isdigit()):
            continue
        if parameter.find_ancestor(exp.Order, exp.Group, exp.Having, exp.Qualify) is not None:
            raise _Untranslatable(_POSITION_ELSEWHERE)
        if isinstance(parameter.parent, exp.Column) and parameter.parent.args.get("table") is not None:
            raise _Untranslatable(_POSITION_OF_TABLE)
        number = int(str(parameter.this.this))
        column = exp.column(exp.Identifier(this=f"#{number}", quoted=False))
        if isinstance(parameter.parent, exp.Select) and parameter.arg_key == "expressions":
            parameter.replace(exp.alias_(column, exp.to_identifier(f"${number}", quoted=True)))
        else:
            parameter.replace(column)


def _rewrite_statements(statement: exp.Expression) -> None:
    """SFX-025: what Snowflake's statements do that DuckDB's don't by themselves.
    - MERGE with WHEN MATCHED ... UPDATE stops when a target row matches more than one source row, as
      Snowflake does by default; DuckDB would update it from one of them. (It stops even when those rows
      would give the same values, or when a DELETE clause would take the row: Snowflake's page doesn't
      say what happens then.)
    - PIVOT ... IN ('a', ...) names its columns 'a' with the quotes, as Snowflake does. DEFAULT ON NULL (x)
      becomes COALESCE(aggregate, x), and IN (ANY) DuckDB's own PIVOT statement (SFX-094, _pivot_on_any).
    - $name reads the session variable (DuckDB's getvariable).
    - ARRAY_SIZE of a JSON or VARIANT value counts a JSON array, and is NULL for anything else.
    - SAMPLE ROW and SAMPLE BLOCK are Snowflake's names for BERNOULLI and SYSTEM, which DuckDB reads.
    (A VARIANT column cast to text: _variant_text.)"""
    for sample in statement.find_all(exp.TableSample):
        method = sample.args.get("method")
        if isinstance(method, exp.Var) and method.name.upper() in ("ROW", "BLOCK"):
            method.replace(exp.var("BERNOULLI" if method.name.upper() == "ROW" else "SYSTEM"))
    merge_whens = statement.args.get("whens") if isinstance(statement, exp.Merge) else None
    if merge_whens is not None and any(
            isinstance(when, exp.When) and when.args.get("matched") and isinstance(when.args.get("then"), exp.Update)
            for when in merge_whens.expressions):
        source = statement.args.get("using")
        alias = source.alias_or_name if source is not None else ""
        on = statement.args.get("on")
        if source is not None and alias and on is not None:
            inner = source.copy()
            if not inner.alias:
                inner.set("alias", exp.TableAlias(this=exp.to_identifier(alias)))
            count = exp.select(exp.Count(this=exp.Star())).from_(inner).where(on.copy())
            check = exp.When(matched=True, condition=exp.GT(this=exp.Subquery(this=count),
                                                            expression=exp.Literal.number(1)),
                             then=exp.var(f"ERROR {_quoted(_MERGE_DUPLICATE)}"))
            merge_whens.expressions.insert(0, check)
    for pivot in list(statement.find_all(exp.Pivot)):
        default = pivot.args.get("default_on_null")
        if isinstance(default, exp.Expression):  # SFX-094: DuckDB's PIVOT has no DEFAULT ON NULL
            for aggregate in list(pivot.expressions):
                bare = aggregate.this if isinstance(aggregate, exp.Alias) else aggregate
                bare.replace(exp.Coalesce(this=bare.copy(), expressions=[default.copy()]))
            pivot.set("default_on_null", None)
        if _pivot_any(pivot) is not None:
            _pivot_on_any(pivot)
            continue
        for field in pivot.args.get("fields") or []:
            for value in list(field.expressions):
                if isinstance(value, exp.Literal) and value.is_string:
                    value.replace(exp.PivotAlias(this=value.copy(),
                                                 alias=exp.to_identifier(f"'{value.name}'", quoted=True)))
    _rewrite_positions(statement)
    for parameter in list(statement.find_all(exp.Parameter)):
        if isinstance(parameter.this, exp.Var) and not isinstance(parameter.parent, exp.DynamicIdentifier):
            parameter.replace(exp.Anonymous(this="getvariable",
                                            expressions=[exp.Literal.string(parameter.this.name.upper())]))
    for size in list(statement.find_all(exp.ArraySize)):
        value = size.this
        if isinstance(value, (exp.Column, exp.JSONExtract, exp.GetExtract, exp.ParseJSON, exp.ToVariant)) or (
                isinstance(value, (exp.Cast, exp.TryCast)) and value.to.is_type(exp.DataType.Type.VARIANT,
                                                                                 exp.DataType.Type.JSON)):
            _keep_name(size)
            _put(size, "CASE WHEN json_type(CAST(CAST(fj_arg0 AS VARIANT) AS JSON)) = 'ARRAY' "
                       "THEN CAST(json_array_length(CAST(CAST(fj_arg0 AS VARIANT) AS JSON)) AS BIGINT) END", [value])


def _merge_set_names(statement: exp.Expression) -> None:
    """SFX-027: UPDATE SET target.col = ... in a MERGE names the target's column, as Snowflake's own MERGE
    examples write it; DuckDB takes only the bare column name there."""
    if not isinstance(statement, exp.Merge) or not isinstance(statement.this, exp.Table):
        return
    target = {statement.this.name.upper(), statement.this.alias_or_name.upper()}
    for when in (statement.args.get("whens") or exp.Whens()).expressions:
        update = when.args.get("then") if isinstance(when, exp.When) else None
        if not isinstance(update, exp.Update):
            continue
        for assignment in update.expressions:
            column = assignment.this if isinstance(assignment, exp.EQ) else None
            if isinstance(column, exp.Column) and column.table and column.table.upper() in target \
                    and not column.args.get("db"):
                column.set("table", None)


# databricks_builtins_sql.IDENTITY_PREFIXES names it, so DuckDBSession.plan() makes these sequences before it
# plans the CREATE TABLE, as for a Databricks identity column
_IDENTITY_SEQUENCE = "__kf_identity_"
_BIGINT_RANGE = "MINVALUE -9223372036854775808 MAXVALUE 9223372036854775807"


def _whole(value: exp.Expression | None, default: int) -> int:
    if value is None:
        return default
    negative = isinstance(value, exp.Neg)
    number = value.this if negative else value
    if not (isinstance(number, exp.Literal) and not number.is_string and number.name.isdigit()):
        raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", "AUTOINCREMENT and IDENTITY are "
                                      "rewritten only with whole numbers written for their start and step."))
    whole = None if len(number.name) > 19 else (-int(number.name) if negative else int(number.name))
    if whole is None or not -(2 ** 63) <= whole < 2 ** 63:
        raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", "AUTOINCREMENT and IDENTITY are "
                                      "rewritten only when their start and step fit in a BIGINT."))
    return whole


def _rewrite_tables(statement: exp.Expression) -> list[exp.Expression]:
    """SFX-027: CREATE TABLE as Snowflake makes a standard table. Returns statements to run before it.
    - PRIMARY KEY, UNIQUE and FOREIGN KEY aren't enforced by Snowflake, so they are dropped; a PRIMARY KEY
      column keeps NOT NULL, which the constraint implies (constraints-overview).
    - AUTOINCREMENT and IDENTITY (start and step 1 unless given) become a DuckDB sequence the column takes
      its DEFAULT from. Snowflake's values are unique but not always one after another, so DuckDB's are
      among those it could give.
    - TRANSIENT and CLUSTER BY change how Snowflake keeps the table, not what a query reads; both are dropped."""
    if not (isinstance(statement, exp.Create) and (statement.args.get("kind") or "").upper() == "TABLE"):
        return []
    properties = statement.args.get("properties")
    if isinstance(properties, exp.Properties):
        for prop in list(properties.expressions):
            if isinstance(prop, (exp.TransientProperty, exp.ClusterProperty)):
                prop.pop()
        if not properties.expressions:
            statement.set("properties", None)
    schema = statement.this
    if not isinstance(schema, exp.Schema):
        return []
    columns = {c.name.upper(): c for c in schema.expressions if isinstance(c, exp.ColumnDef)}
    not_null: set[str] = set()
    for item in list(schema.expressions):
        kinds = item.expressions if isinstance(item, exp.Constraint) else [item]
        keys = [k for k in kinds if isinstance(k, (exp.PrimaryKey, exp.UniqueColumnConstraint, exp.ForeignKey))]
        if not keys:
            continue
        for key in keys:
            if isinstance(key, exp.PrimaryKey):
                not_null.update(e.name.upper() for e in key.expressions)
        if len(keys) == len(kinds):
            item.pop()
    sequences: list[exp.Expression] = []
    for name, column in columns.items():
        constraints = column.args.get("constraints") or []
        if any(isinstance(c.args.get("kind"), exp.PrimaryKeyColumnConstraint) for c in constraints):
            not_null.add(name)
        for constraint in list(constraints):
            kind = constraint.args.get("kind")  # an IN or OUT "constraint" has none
            if isinstance(kind, (exp.PrimaryKeyColumnConstraint, exp.UniqueColumnConstraint, exp.Reference)):
                constraint.pop()
            elif isinstance(kind, (exp.AutoIncrementColumnConstraint, exp.GeneratedAsIdentityColumnConstraint)):
                start = _whole(kind.args.get("start"), 1) if isinstance(kind, exp.GeneratedAsIdentityColumnConstraint) else 1
                step = _whole(kind.args.get("increment"), 1) if isinstance(kind, exp.GeneratedAsIdentityColumnConstraint) else 1
                if step == 0:
                    raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB",
                                                  "An AUTOINCREMENT step of 0 isn't rewritten."))
                sequence = f"{_IDENTITY_SEQUENCE}{uuid.uuid4().hex}"
                constraint.set("kind", exp.DefaultColumnConstraint(
                    this=exp.Anonymous(this="nextval", expressions=[exp.Literal.string(sequence)])))
                sequences.append(cast(exp.Expression, sqlglot.parse_one(  # this rule's own name, two whole numbers
                    f"CREATE SEQUENCE {sequence} START WITH {start} INCREMENT BY {step} {_BIGINT_RANGE}",
                    read="duckdb")))
    for name in not_null:
        key_column = columns.get(name)
        if key_column is not None and not any(isinstance(c.args.get("kind"), exp.NotNullColumnConstraint)
                                              for c in key_column.args.get("constraints") or []):
            key_column.append("constraints", exp.ColumnConstraint(kind=exp.NotNullColumnConstraint()))
    return sequences


def _upper(identifier: object) -> None:
    """An unquoted name as Snowflake stores it: upper case, and quoted so DuckDB keeps it so."""
    if isinstance(identifier, exp.Identifier) and not identifier.args.get("quoted"):
        identifier.set("this", identifier.name.upper())
        identifier.set("quoted", True)


def _output_names(query: object) -> bool:
    """SFX-072 for a CREATE TABLE AS or CREATE VIEW query: each column it names (a column, or an alias) gets its
    name as Snowflake stores it. False when a column is an expression with no alias, whose name Snowflake writes
    its own way (SFD-001)."""
    while isinstance(query, exp.SetOperation):  # the first query names a UNION's columns
        query = query.this
    if isinstance(query, exp.Subquery):
        return _output_names(query.this)
    if not isinstance(query, exp.Select):
        return True
    named = True
    for item in query.expressions:
        if isinstance(item, exp.Alias):
            _upper(item.args.get("alias"))
        elif isinstance(item, exp.Column) and isinstance(item.this, exp.Identifier):
            if item.this.args.get("quoted"):
                item.replace(exp.alias_(item.copy(), exp.Identifier(this=item.name, quoted=True)))
            else:
                item.replace(exp.alias_(item.copy(), exp.Identifier(this=item.name.upper(), quoted=True)))
        elif not isinstance(item, exp.Star) and not (isinstance(item, exp.Column) and isinstance(item.this, exp.Star)):
            named = False
    return named


_SELF_ALIAS = re.compile(r'Binder Error: Column "((?:[^"]|"")+)" referenced that exists in the SELECT clause - but '
                         r'this column cannot be referenced before it is defined')


def column_error(message: str) -> str:
    """SFX-073 names ``SELECT nosuch`` as ``nosuch AS "NOSUCH"``. When the table has no such column, DuckDB
    then finds the alias by its name and says the column can't be used before it's defined, which hides the
    typo. That message becomes DuckDB's own for a missing column (Snowflake reports an invalid identifier).
    Any other message is given back as it is."""
    found = _SELF_ALIAS.search(message)
    if found is None:
        return message
    return (f'{message[:found.start()]}Binder Error: Referenced column "{found.group(1)}" not found in FROM clause!'
            + message[found.end():])


def _rewrite_names(statement: exp.Expression) -> bool:
    """SFX-072: Snowflake stores an unquoted name in upper case (identifiers-syntax), so CREATE TABLE, CREATE
    TEMPORARY TABLE, CREATE VIEW, CREATE SCHEMA and ALTER TABLE store the names they make that way here too: the
    table, view or schema, its columns, a renamed table or column, an added column. INFORMATION_SCHEMA and
    SELECT * then give Snowflake's names; a query finds them by any case, as Snowflake finds an unquoted
    name (DuckDB also finds a quoted name by any case, where Snowflake needs its stored case). The schema
    of mysch.tab and a column list with no types (CREATE VIEW v (a, b) AS, CREATE TABLE t (a, b) AS) are
    names the statement makes too. False when a CREATE ... AS column is an expression with no alias and no
    column list names it (SFD-001)."""
    named = True
    kind = (statement.args.get("kind") or "").upper()
    if isinstance(statement, exp.Create) and kind in ("TABLE", "VIEW", "SCHEMA"):
        target = statement.this
        table = target.this if isinstance(target, exp.Schema) else target
        if isinstance(table, exp.Table):
            if kind == "SCHEMA" and table.args.get("this") is None:
                _upper(table.args.get("db"))
            else:
                _upper(table.args.get("this"))
                _upper(table.args.get("db"))  # mysch.tab: the schema is resolved as MYSCH
        listed = False
        if isinstance(target, exp.Schema):
            for column in target.expressions:
                if isinstance(column, exp.ColumnDef):
                    _upper(column.this)
                elif isinstance(column, exp.Identifier):  # CREATE VIEW v (a, b) AS: a name with no type
                    _upper(column)
                listed = True
        if statement.expression is not None:
            named = _output_names(statement.expression) or listed
    elif isinstance(statement, exp.Alter) and (statement.args.get("kind") or "").upper() == "TABLE":
        for action in statement.args.get("actions") or []:
            if isinstance(action, exp.ColumnDef):
                _upper(action.this)
            elif isinstance(action, exp.AlterRename) and isinstance(action.this, exp.Table):
                _upper(action.this.args.get("this"))
            elif isinstance(action, exp.RenameColumn) and isinstance(action.args.get("to"), exp.Column):
                _upper(action.args["to"].this)
    return named


_WRITTEN_NAMES = "kf_sf_written_names"  # a SELECT or alias list the query wrote: SFX-073 names its columns


def _mark_result_names(statement: exp.Expression) -> None:
    """SFX-073, before the rewrites: the SELECTs and the alias column lists (AS v(a, b), WITH c(a) AS ...) the
    query wrote are marked (a copy keeps the mark), so only those are named, not the ones a rewrite writes."""
    for node in statement.find_all(exp.Select, exp.TableAlias, exp.Typeof):
        node.meta[_WRITTEN_NAMES] = True  # and the TYPEOF calls the query wrote, for SFN-073


def _rewrite_result_names(statement: exp.Expression) -> None:
    """SFX-073: Snowflake resolves an unquoted name in upper case (identifiers-syntax), so a result's column is
    named that way: SELECT last_name FROM t gives LAST_NAME and ... AS area_of_circle gives AREA_OF_CIRCLE (the
    SELECT page). In each SELECT the query wrote, a column with no alias and an unquoted alias (also in * RENAME
    and * REPLACE) get the upper-case name, quoted so DuckDB keeps it; so do the names of an alias column list.
    A quoted name keeps its case. DuckDB finds a name by any case, so the query reads as before. A column made
    by an expression with no alias keeps DuckDB's name (SFD-001)."""
    for node in list(statement.find_all(exp.Select, exp.TableAlias)):
        if not node.meta.pop(_WRITTEN_NAMES, False):
            continue
        if isinstance(node, exp.TableAlias):
            for column in node.columns:
                _upper(column)
            continue
        for item in list(node.expressions):
            if isinstance(item, exp.Alias):
                _upper(item.args.get("alias"))
            elif isinstance(item, exp.Column) and isinstance(item.this, exp.Identifier) \
                    and not item.this.args.get("quoted"):
                item.replace(exp.alias_(item.copy(), exp.Identifier(this=item.name.upper(), quoted=True)))
            star = item.this if isinstance(item, exp.Column) else item
            if isinstance(star, exp.Star):
                for key in ("rename", "replace"):
                    for renamed in star.args.get(key) or []:
                        if isinstance(renamed, exp.Alias):
                            _upper(renamed.args.get("alias"))


def _variant_text(statement: exp.Expression) -> None:
    """SFX-025: a VARIANT column holding an object or array, cast to text (or TO_VARCHAR with no format), is
    JSON text, as Snowflake's TO_VARCHAR gives it; DuckDB writes its own VARIANT its own way ({'k': 1}).
    Run first, so only a cast written in the query is read (not one another rewrite writes)."""
    from .sql import _with_args
    for to_text_node in list(statement.find_all(exp.Cast, exp.TryCast, exp.ToChar)):
        to_text = (isinstance(to_text_node, exp.ToChar) and to_text_node.args.get("format") is None
                   and not to_text_node.args.get("nlsparam")) or (isinstance(to_text_node, exp.Cast)
                                                         and to_text_node.to.this in _TEXT_TYPES)
        if isinstance(to_text_node.this, exp.Column) and to_text:
            column = to_text_node.this
            kind = exp.Anonymous(this="variant_typeof", expressions=[
                exp.Cast(this=column.copy(), to=exp.DataType.build("VARIANT"))])
            compound = exp.and_(
                exp.EQ(this=exp.Anonymous(this="typeof", expressions=[column.copy()]),
                       expression=exp.Literal.string("VARIANT")),
                exp.RegexpLike(this=kind, expression=exp.Literal.string("^(OBJECT|ARRAY)")))
            # TRY_CAST: DuckDB may work out a shared part of several columns once for every row, before the
            # CASE picks its branch, and a text column that isn't JSON mustn't stop the query there
            text_type = to_text_node.to.copy() if isinstance(to_text_node, exp.Cast) else exp.DataType.build("VARCHAR")
            # SFX-088: a JSON column (FLATTEN's VALUE) holding a string is the string, without its quotes
            json_text = _with_args(_JSON_TEXT.replace("kf_v", "fj_arg0"), [column.copy()])
            written: exp.Expression = exp.Case(ifs=[
                exp.If(this=compound, true=exp.Cast(
                    this=exp.TryCast(this=column.copy(), to=exp.DataType.build("JSON")), to=text_type)),
                exp.If(this=exp.EQ(this=exp.Anonymous(this="typeof", expressions=[column.copy()]),
                                   expression=exp.Literal.string("JSON")),
                       true=exp.Cast(this=json_text, to=text_type.copy()))],
                default=to_text_node.copy())
            if not _in_window_keys(to_text_node):
                # WR-1072: an ARRAY column (VARIANT[]) is its JSON text too (SFX-088), as || already wrote it. Not
                # in a window's ORDER BY or PARTITION BY, which DuckDB 2.0 refuses SFN-087's stop (volatile) in.
                listed = exp.Like(this=exp.Anonymous(this="typeof", expressions=[column.copy()]),
                                  expression=exp.Literal.string("%[]"))
                list_text = _duckdb_typeof(_with_args(_LIST_TEXT.replace("kf_v", "fj_arg0"), [column.copy()]))
                written.append("ifs", exp.If(this=listed, true=exp.Cast(this=list_text, to=text_type.copy())))
            _keep_name(to_text_node)
            to_text_node.replace(written)


def _in_window_keys(node: exp.Expr) -> bool:
    """``node`` is in a window's ORDER BY or PARTITION BY."""
    while node.parent is not None:
        if isinstance(node.parent, exp.Window) and node.arg_key in ("order", "partition_by"):
            return True
        node = node.parent
    return False


def _duckdb_typeof(tree: exp.Expression) -> exp.Expression:
    """``tree`` with each TYPEOF made DuckDB's own call, for a template put in before _rewrite_typeof, which would
    read it as Snowflake's TYPEOF."""
    for node in list(tree.find_all(exp.Typeof)):
        node.replace(exp.Anonymous(this="typeof", expressions=[node.this]))
    return tree


def _keep_name(node: exp.Expr) -> None:
    """Name the select-list item ``node`` is in as it reads now, when it has no name of its own, so a
    rewrite that writes a long CASE in its place doesn't give the column that CASE's text as its name. The
    same for each query it sits in, outward, so a scalar subquery in a select list keeps its name too."""
    from . import sql
    item = node
    while item.parent is not None:
        while isinstance(item.parent, exp.Expression) and not isinstance(item.parent, exp.Select):
            item = item.parent
        select = item.parent
        if select is None:
            return
        if not isinstance(item, exp.Alias) and any(e is item for e in select.expressions):
            named = exp.Alias(alias=exp.to_identifier(sql.duckdb_sql(_as_named(item)), quoted=True))
            item.replace(named)
            named.set("this", item)
        item = select


def _as_named(item: exp.Expr) -> exp.Expr:
    """``item`` with each TO_BOOLEAN, SPLIT and ARRAY_CONTAINS written as the call it is (WR-283, WR-1073).
    sqlglot writes TO_BOOLEAN(v) in DuckDB SQL as a CASE that holds v four times, SPLIT(x, s) one that holds x
    twice and ARRAY_CONTAINS(v, a) one that holds a three times, so a name taken from it multiplied with each
    level nested in another (TO_BOOLEAN 8 deep was 30 MB); this way the name grows by the length of each call."""
    kinds = (exp.ToBoolean, exp.Split, exp.ArrayContains)
    if not any(True for _ in item.find_all(*kinds)):
        return item
    item = item.copy()
    for node in reversed(list(item.find_all(*kinds))):  # the innermost first
        if isinstance(node, exp.ToBoolean):
            call = exp.Anonymous(this="TRY_TO_BOOLEAN" if node.args.get("safe") else "TO_BOOLEAN",
                                 expressions=[node.this])
        elif isinstance(node, exp.Split):
            call = exp.Anonymous(this="SPLIT", expressions=[node.this, node.expression])
        else:  # Snowflake's order: the value, then the array
            call = exp.Anonymous(this="ARRAY_CONTAINS", expressions=[node.expression, node.this])
        if node is item:
            return call
        node.replace(call)
    return item


def _rewrite_semi_structured_types(statement: exp.Expression) -> None:
    """SFX-024: Snowflake's ARRAY type, with no element type, is a list of VARIANT values here (VARIANT[]),
    so an ARRAY column holds the lists ARRAY_CONSTRUCT makes and the array functions read it; a cast to it
    goes through VARIANT, which also reads a JSON array. OBJECT is JSON, as OBJECT_CONSTRUCT makes it."""
    for kind in list(statement.find_all(exp.DataType)):
        if kind.this == exp.DataType.Type.OBJECT and not kind.expressions:
            kind.replace(exp.DataType.build("JSON"))
        elif kind.this == exp.DataType.Type.ARRAY and not kind.expressions:
            cast = kind.parent
            if isinstance(cast, (exp.Cast, exp.TryCast)) and cast.args.get("to") is kind:
                cast.this.replace(exp.Cast(this=cast.this.copy(), to=exp.DataType.build("VARIANT")))
            kind.replace(exp.DataType.build("VARIANT[]", dialect="duckdb"))


def _variant_list_type(kind: exp.DataType) -> bool:
    """Whether ``kind`` is VARIANT[], the type SFX-024 gives Snowflake's ARRAY."""
    return (kind.this == exp.DataType.Type.ARRAY and len(kind.expressions) == 1
            and isinstance(kind.expressions[0], exp.DataType) and kind.expressions[0].this == exp.DataType.Type.VARIANT)


def _may_be_variant_list(value: object) -> bool:
    """Whether ``value`` may be or hold a list of VARIANT values: it reads a column or casts to VARIANT[], and
    isn't a map, JSON value or literal, which never is (so a nested OBJECT_CONSTRUCT isn't copied)."""
    if not isinstance(value, exp.Expression) or isinstance(value, (exp.Literal, exp.Map, exp.Null,
                                                                   exp.MapFromEntries, exp.ParseJSON)):
        return False
    if isinstance(value, exp.Anonymous) and value.name.upper() in ("MAP_FROM_ENTRIES", "TO_JSON", "JSON"):
        return False
    return any(value.find_all(exp.Column)) or any(_variant_list_type(d) for d in value.find_all(exp.DataType))


def _json_of_variant_lists(statement: exp.Expression) -> None:
    """SFX-024: DuckDB's TO_JSON writes each element of a list of VARIANT values (an ARRAY column) as text
    ("1"), so a value that may be such a list goes through VARIANT to JSON, which keeps each element's
    type. Run last, on the DuckDB tree: TO_JSON may come from TO_JSON itself or from another rewrite
    (OBJECT_CONSTRUCT). Only a value with a column or a VARIANT[] cast in it can be such a list. A VARIANT
    column itself goes the same way: DuckDB 1.x's TO_JSON writes an object it holds as quoted text."""
    # innermost first, so an outer TO_JSON copies an inner one already rewritten
    for node in reversed(list(statement.find_all(exp.JSONFormat, exp.Anonymous))):
        if isinstance(node, exp.Anonymous) and (node.name.upper() != "TO_JSON" or len(node.expressions) != 1):
            continue
        value = node.this if isinstance(node, exp.JSONFormat) else node.expressions[0]
        if not _may_be_variant_list(value):
            continue
        listed = exp.Case(ifs=[exp.If(
            this=exp.and_(exp.Like(this=exp.Anonymous(this="typeof", expressions=[value.copy()]),
                                   expression=exp.Literal.string("%VARIANT%")),
                          exp.Not(this=exp.Is(this=value.copy(), expression=exp.Null()))),
            true=exp.Cast(this=exp.Cast(this=value.copy(), to=exp.DataType.build("VARIANT")),
                          to=exp.DataType.build("JSON")))],
            default=exp.Anonymous(this="to_json", expressions=[value.copy()]))
        new = exp.Cast(this=listed, to=exp.DataType.build("VARCHAR")) if isinstance(node, exp.JSONFormat) else listed
        if node.meta.get(_SNOWFLAKE_TO_JSON):  # still Snowflake's TO_JSON, for SFX-070
            new.meta[_SNOWFLAKE_TO_JSON] = node.meta[_SNOWFLAKE_TO_JSON]
        node.replace(new)


_REGEXP_PARAMETERS = {exp.RegexpLike: "flag", exp.RegexpReplace: "modifiers", exp.RegexpExtract: "parameters",
                      exp.RegexpExtractAll: "parameters"}
_QUANTIFIER = re.compile(r"\{\d+(,\d*)?\}")
_NO_LOWER = re.compile(r"\{,\d*\}")


def _rewrite_regexp_patterns(statement: exp.Expression) -> None:
    """SFX-028 and SFN-031 (WR-257): Snowflake's regular expression parameters and patterns as Snowflake reads
    them. The m parameter (multi-line: ^ and $ at each line) and s (. matches a line break) become RE2's (?m) and
    (?s), as regex_flags explains; DuckDB's own m option changed only what . matches, and 'sm' turned s off.
    An empty pattern "matches nothing, not even an empty subject" in every function but REGEXP_LIKE and its
    aliases, where it is '^$'; RE2's matched at every position, so REGEXP_REPLACE('abc', '', 'x') gave 'xaxbxcx'.
    A pattern written in the query with a non-greedy quantifier ("the regular expression functions don't
    support non-greedy quantifiers"), a backreference ("Snowflake does not support backreferences in regular
    expression patterns") or a lookaround, which RE2 can't read, is refused by name (functions-regexp)."""
    from .regex_flags import NO_MATCH, case_flag_only_i, inline_flags
    for node in list(statement.find_all(exp.RegexpLike, exp.RegexpReplace, exp.RegexpExtract, exp.RegexpExtractAll,
                                        exp.RegexpCount, exp.RegexpInstr)):
        pattern = node.expression
        written = isinstance(pattern, exp.Literal) and pattern.is_string
        if written:
            found = _unsupported_regex(pattern.name)
            if found:
                what, step = found
                raise _Untranslatable(_refuse(
                    "SFN-031", "This regular expression",
                    f"The pattern '{_shown_pattern(pattern.name)}' uses {what}, so nothing ran. {step}",
                    f"{_DOCS}/functions-regexp"))
            if _counts_empty_matches_twice(node, pattern.name):
                raise _Untranslatable(_refuse(
                    "SFN-031", "This regular expression",
                    f"The pattern '{_shown_pattern(pattern.name)}' can match empty text at an anchor or word boundary "
                    "(^, $, \\b, \\B), and this PC's DuckDB counts some of those empty matches twice, so nothing "
                    "ran. Use a pattern that always matches a character, or run it in Snowflake.",
                    f"{_DOCS}/functions-regexp"))
        key = _REGEXP_PARAMETERS.get(type(node))
        if key is None:
            case_flag_only_i(node)  # REGEXP_COUNT and REGEXP_INSTR read '' and m, s, i as Snowflake does
            continue
        if not isinstance(node, exp.RegexpLike):
            if written and pattern.name == "":
                node.set("expression", exp.Literal.string(NO_MATCH))
            elif not written:
                node.set("expression", exp.func("REGEXP_REPLACE", pattern.copy(), exp.Literal.string("^$"),
                                                 exp.Literal.string(NO_MATCH)))
        inline_flags(node, key)


_REWRITE = "Rewrite the pattern without it."


def _counts_empty_matches_twice(node: exp.Expression | exp.Func, pattern: str) -> bool:
    """DuckDB 1.x's REGEXP_EXTRACT_ALL takes an empty match found after where it started looking twice, so
    REGEXP_COUNT('one two', '\\b') was 6 here, not 4, and REGEXP_INSTR and REGEXP_SUBSTR_ALL went wrong the same
    way (DuckDB 2.0 gives 4). Those, and REGEXP_SUBSTR with an occurrence, read every match through it. A
    pattern that can only match at the start (^, no m) has one match at most, so it is left alone."""
    from .duckdb_rows import duckdb_major
    from .spark_strings import _at_start_only, _empty_matches
    every = isinstance(node, (exp.RegexpCount, exp.RegexpExtractAll, exp.RegexpInstr)) or (
        isinstance(node, exp.RegexpExtract) and node.args.get("occurrence") is not None)
    if not every or duckdb_major() >= 2:
        return False
    can, _only, anchors = _empty_matches(pattern)
    params = node.args.get("parameters")
    multi_line = isinstance(params, exp.Literal) and "m" in params.name
    return can and anchors and (multi_line or not _at_start_only(pattern))


def _shown_pattern(pattern: str, most: int = 80) -> str:
    """A pattern as a refusal shows it: a long one is cut, so its message (and a log line) stays short."""
    return pattern if len(pattern) <= most else pattern[:most] + f"... ({len(pattern):,} characters)"


def _unsupported_regex(pattern: str) -> tuple[str, str] | None:
    """What in ``pattern`` neither Snowflake nor RE2 reads, named for the user, with the step to take, or None."""
    i, n, in_class, class_start, quantified = 0, len(pattern), False, 0, False
    unclosed: set[str] = set()  # a [: (or [. [=) with no :] after it: later ones have none either, so no rescan
    while i < n:
        c = pattern[i]
        if c == "\\":
            d = pattern[i + 1:i + 2]
            if d and d in "123456789" and not in_class:
                return ((f"a backreference ('\\{d}'), which Snowflake's regular expressions don't support "
                        "(a replacement can use one)"), _REWRITE)
            if d and d in "<>" and not in_class:
                return ((f"a word start or end ('\\{d}'), which RE2, the engine that runs it here, reads as the "
                         f"character {d}"), "Use \\b for a word boundary, or write the character without the backslash.")
            if d in ("Z", "C") and not in_class:
                if d == "Z":
                    return (("'\\Z' (the end, or just before a final line break), which RE2, the engine that runs "
                             "it here, can't read"), "Use \\z for the very end.")
                return (("'\\C', which RE2, the engine that runs it here, reads as any one byte, so it can match "
                         "half of a character"), "Use . for one character.")
            i, quantified = i + 2, False
            continue
        if in_class:
            if c == "[" and pattern[i + 1:i + 2] in (":", ".", "=") and pattern[i + 1] not in unclosed:
                end = pattern.find(pattern[i + 1] + "]", i + 2)  # [:alpha:] inside a class
                if end > 0 and pattern[i + 1] != ":":
                    # POSIX reads [[.x.]] and [[=x=]] as x; RE2 has neither and reads [.x then a literal ],
                    # so the query would run with another answer
                    shown = pattern[i:end + 2] if end + 2 - i <= 20 else pattern[i:i + 2] + " ... " + pattern[end:end + 2]
                    return ((f"a collating element or equivalence class ('{shown}'), which RE2, "
                             "the engine that runs it here, reads as other characters"),
                            "Write the character itself in the brackets, as [x] for [[.x.]] or [[=x=]].")
                if end > 0:
                    i = end + 2
                    continue
                unclosed.add(pattern[i + 1])
            if c == "]" and i > class_start:
                in_class = False
            i += 1
            continue
        if c == "[":
            in_class, quantified = True, False
            i += 2 if pattern.startswith("^", i + 1) else 1
            class_start = i  # a ] right here is a character of the class
            continue
        if pattern.startswith("(?>", i):
            return ("an atomic group ('(?>'), which RE2, the engine that runs it here, can't read", _REWRITE)
        if c in "*+" and quantified or (c == "{" and quantified and _QUANTIFIER.match(pattern, i)):
            return (("a quantifier right after another ('a**', 'a*+', 'a{2}{3}'), which RE2, the engine that runs it "
                     "here, can't read"), "Put the first one in a group, as (a*)*, or write one quantifier.")
        if c == "{" and (no_low := _NO_LOWER.match(pattern, i)):
            return ((f"a repeat with no lower bound ('{_shown_pattern(no_low.group(), 20)}'), which POSIX doesn't define and RE2 reads as "
                     "the characters themselves"), "Write the lower bound, as {0,3}, or \\{ for a brace.")
        if pattern.startswith(("(?=", "(?!", "(?<=", "(?<!"), i):
            return (("a lookahead or lookbehind ('(?=', '(?!', '(?<=', '(?<!'), which RE2, the engine that runs it here, "
                    "can't read"), _REWRITE)
        if c == "?" and quantified:
            return ("a non-greedy quantifier ('*?', '+?', '??'), which Snowflake's regular expressions don't support",
                    "Use a narrower class, such as [^,]* in place of .*?.")
        if c == "{" and (quantifier := _QUANTIFIER.match(pattern, i)):
            i, quantified = quantifier.end(), True
            continue
        quantified = c in "*+?"
        i += 1
    return None


def _rewrite_regexp_groups(statement: exp.Expression) -> None:
    """SFX-021: REGEXP_SUBSTR and REGEXP_SUBSTR_ALL with the 'e' parameter and no group number give the
    first group, as Snowflake does; sqlglot writes group 0, the whole match. (sqlglot reads group 0 written
    in the query the same way, so it gives the first group too.) Only a pattern written in the query with
    at least one group is changed; any other pattern keeps the whole match, as before."""
    for node in list(statement.find_all(exp.RegexpExtract, exp.RegexpExtractAll)):
        params, group = node.args.get("parameters"), node.args.get("group")
        if isinstance(params, exp.Literal) and "e" in params.name.lower() and (
                group is None or (isinstance(group, exp.Literal) and group.name == "0")) \
                and _pattern_groups(node.expression) > 0:
            node.set("group", exp.Literal.number(1))


def _pattern_groups(pattern: exp.Expression | None) -> int:
    """The number of capture groups in a pattern written in the query as a string, else 0."""
    if not (isinstance(pattern, exp.Literal) and pattern.is_string):
        return 0
    try:
        with warnings.catch_warnings():  # POSIX classes such as [[:alpha:]] warn in Python's re
            warnings.simplefilter("ignore")
            return re.compile(pattern.name).groups
    except (re.error, OverflowError, RecursionError):  # silent-ok: a pattern Python can't read is left unchanged
        return 0


def _rewrite_string_epochs(statement: exp.Expression) -> None:
    """SFX-022: TO_TIMESTAMP of a string holding a whole number reads it by its size, as Snowflake does:
    seconds below 31536000000, then milliseconds, microseconds, and nanoseconds from 31536000000000000.
    Only a string written in the query is read this way here; a column is read as before."""
    for node in list(statement.find_all(exp.UnixToTime)):
        value = node.this
        if not (isinstance(value, exp.Literal) and value.is_string and re.fullmatch(r"-?\d+", value.name)):
            continue
        number = int(value.name)
        scale = next(s for limit, s in ((31536000000, 0), (31536000000000, 3), (31536000000000000, 6), (None, 9))
                     if limit is None or number < limit)
        node.set("this", exp.Literal.number(number))
        node.set("scale", exp.Literal.number(scale) if scale else None)


def _rewrite_timestamp_parts(statement: exp.Expression) -> None:
    """SFX-017: TIMESTAMP_FROM_PARTS and TIMESTAMP_NTZ_FROM_PARTS from numbers take a month, day, hour,
    minute or second outside its range and carry it over, as Snowflake does (seconds of -3600 is an hour
    earlier); DuckDB's MAKE_TIMESTAMP stops on them. TO_TIMESTAMP and TO_TIMESTAMP_NTZ of a number written
    in the query (40 * 365.25 * 86400) are seconds since 1970 with no time zone. TIMESTAMP_TZ_FROM_PARTS with
    no time zone argument is in the session's time zone."""
    for node in list(statement.find_all(exp.TimestampFromParts)):
        parts = [node.args.get(k) for k in ("year", "month", "day", "hour", "min", "sec")]
        if any(p is None for p in parts) or node.args.get("zone") is not None or node.args.get("milli") is not None:
            continue
        nano = node.args.get("nano")
        template = ("CAST(MAKE_DATE(fj_arg0, 1, 1) + INTERVAL (fj_arg1 - 1) MONTH + INTERVAL (fj_arg2 - 1) DAY AS TIMESTAMP)"
                    " + INTERVAL (CAST(fj_arg3 AS BIGINT) * 3600 + CAST(fj_arg4 AS BIGINT) * 60 + fj_arg5) SECOND")
        if nano is not None:
            template += " + INTERVAL (CAST(fj_arg6 AS BIGINT) // 1000) MICROSECOND"
            parts.append(nano)
        _put(node, template, [p for p in parts if p is not None])
    # TIMESTAMP_TZ_FROM_PARTS with no time zone is in the session's zone, as TIMESTAMP_LTZ_FROM_PARTS is;
    # sqlglot writes a plain MAKE_TIMESTAMP, which DuckDB reads as UTC
    for tz_parts in list(statement.find_all(exp.TimestampTzFromParts)):
        if tz_parts.args.get("zone") is None:
            ltz = exp.TimestampLtzFromParts(**{k: v for k, v in tz_parts.args.items() if v is not None})
            tz_parts.replace(ltz)
    for anonymous in reversed(list(statement.find_all(exp.Anonymous))):  # the innermost first
        if str(anonymous.this).upper() in ("TO_TIMESTAMP", "TO_TIMESTAMP_NTZ") and len(anonymous.expressions) == 1:
            if _written_number(anonymous.expressions[0]):
                _put(anonymous, "CAST(TO_TIMESTAMP(fj_arg0) AT TIME ZONE 'UTC' AS TIMESTAMP)", [anonymous.expressions[0]])
            else:  # a column or expression, whose type is known only when the query runs
                _put(anonymous, _TIMESTAMP_OF_ANY, [anonymous.expressions[0]])
        elif str(anonymous.this).upper() == "TO_TIMESTAMP_LTZ" and len(anonymous.expressions) == 1:
            _put(anonymous, _ZONED_TIMESTAMP_OF_ANY, [anonymous.expressions[0]])  # SFX-030 (TO_TIMESTAMP_TZ: SFX-071)


# SFX-077 (2026.11.28): data-types-logical, "Conversion to BOOLEAN": text is TRUE for 'true', 't', 'yes', 'y', 'on'
# and '1', FALSE for 'false', 'f', 'no', 'n', 'off' and '0', case ignored; other text can't be converted. DuckDB's
# cast takes all of these but 'on' and 'off', and stops with its own message on any other text.
_TRUE_TEXT, _FALSE_TEXT = ("true", "t", "yes", "y", "on", "1"), ("false", "f", "no", "n", "off", "0")


def _boolean_of_text(text: str, safe: bool) -> str:
    """DuckDB SQL for Snowflake's BOOLEAN of the VARCHAR ``text`` (SQL that is cheap to repeat): NULL for other
    text under TRY_CAST, else Snowflake's own error."""
    def listed(words: tuple[str, ...]) -> str:
        return ", ".join(f"'{w}'" for w in words)
    other = "NULL" if safe else f"error('Boolean value ''' || {text} || ''' is not recognized')"
    return (f"CASE WHEN LOWER({text}) IN ({listed(_TRUE_TEXT)}) THEN TRUE "
            f"WHEN LOWER({text}) IN ({listed(_FALSE_TEXT)}) THEN FALSE ELSE {other} END")


_WRITTEN_BOOLEAN = "kf_sf_boolean"  # a conversion to BOOLEAN the query wrote, which SFX-077 rewrites last
_WRITTEN_EPOCH = "kf_sf_epoch"      # an epoch part the query wrote (its size in microseconds), for SFX-078


def _mark_booleans_and_epochs(statement: exp.Expression) -> None:
    """SFX-077 and SFX-078, before the rewrites: the conversions to BOOLEAN and the epoch parts the query wrote
    are marked, and rewritten last, so the TYPEOF and the cast to text in their rewrites stay DuckDB's own."""
    for node in statement.find_all(exp.Cast, exp.ToBoolean, exp.Extract):
        if isinstance(node, exp.Extract):
            part = node.this
            unit = _EPOCH_PARTS.get(part.name.upper()) if isinstance(part, (exp.Var, exp.Literal)) else None
            if unit is not None:
                node.meta[_WRITTEN_EPOCH] = unit
        elif isinstance(node, exp.ToBoolean) or cast(exp.Cast, node).to.is_type(exp.DataType.Type.BOOLEAN):
            node.meta[_WRITTEN_BOOLEAN] = True


def _rewrite_booleans(statement: exp.Expression) -> None:
    """SFX-077: ::BOOLEAN, CAST, TRY_CAST, TO_BOOLEAN and TRY_TO_BOOLEAN of text read it as Snowflake does. Text
    written in the query is read here; any other value is read once, and by its type when the query runs: text by
    Snowflake's words, anything else (a number: 0 is FALSE, any other is TRUE) as before. A JSON value is left
    as it is."""
    for node in reversed(list(statement.find_all(exp.Cast, exp.ToBoolean))):  # the innermost first
        if not node.meta.get(_WRITTEN_BOOLEAN):
            continue
        value, safe = node.this, bool(node.args.get("safe")) or isinstance(node, exp.TryCast)
        if value is None or isinstance(value, (exp.Null, exp.Boolean)) or _json_valued(value) \
                or (isinstance(value, exp.Literal) and not value.is_string):
            continue
        if isinstance(value, exp.Literal):
            word = value.name.lower()
            if word in _TRUE_TEXT or word in _FALSE_TEXT:
                node.replace(exp.Boolean(this=word in _TRUE_TEXT))
            else:
                text = "'" + value.name.replace("'", "''") + "'"
                _put(node, f"CAST({_boolean_of_text(text, safe)} AS BOOLEAN)", [])
            continue
        other = cast(exp.Expression, node.copy())
        other.set("this", exp.column("kf_bool"))
        _put(node, "(LIST_TRANSFORM([fj_arg0], kf_bool -> CASE WHEN TYPEOF(kf_bool) = 'VARCHAR' THEN "
                   f"{_boolean_of_text('CAST(kf_bool AS VARCHAR)', safe)} ELSE fj_arg1 END))[1]", [value, other])


# SFX-078 (2026.11.28): functions-date-time, "Supported date and time parts": epoch (also epoch_seconds) is
# epoch_second; date_part returns NUMBER, and its example gives 1712619560 for 2024-04-08T23:39:20.123-07:00, the
# whole seconds with the fraction cut off. DuckDB's EXTRACT(epoch) gave a DOUBLE with the fraction, and its
# epoch_second rounded (1.7 seconds was 2). Each part's size in microseconds; 0 for nanoseconds, read as DuckDB's.
_EPOCH_PARTS = {"EPOCH": 1000000, "EPOCH_SECOND": 1000000, "EPOCH_SECONDS": 1000000, "EPOCH_MILLISECOND": 1000,
                "EPOCH_MILLISECONDS": 1000, "EPOCH_MICROSECOND": 1, "EPOCH_MICROSECONDS": 1,
                "EPOCH_NANOSECOND": 0, "EPOCH_NANOSECONDS": 0}
_EPOCH_BEFORE_1970 = _refuse(
    "SFN-077", "An epoch part of a time before 1970 with a fraction", "DATE_PART and EXTRACT with epoch_second "
    "(epoch) or epoch_millisecond give a whole number, and Snowflake's example cuts the fraction off a time after "
    "1970. Snowflake doesn't document whether a time before 1970 with a fraction of the unit (1969-12-31 23:59:59.5 "
    "is -0.5 seconds) goes toward 0 or down, so the query stops at that row. A whole number of the unit before 1970 "
    "runs.", f"{_DOCS}/functions/date_part")


def _rewrite_epoch_parts(statement: exp.Expression) -> None:
    """SFX-078: DATE_PART and EXTRACT with epoch_second (epoch, epoch_seconds), epoch_millisecond,
    epoch_microsecond and epoch_nanosecond give a whole number, the value read once: the fraction is cut off a time
    after 1970, and a time before 1970 with a fraction stops by name (SFN-077). date_part: epoch_millisecond,
    epoch_microsecond and epoch_nanosecond aren't supported for a DATE, so a DATE stops there as in Snowflake."""
    for node in reversed(list(statement.find_all(exp.Extract))):  # the innermost first
        part, unit = node.this, node.meta.get(_WRITTEN_EPOCH)
        if unit is None or node.expression is None:
            continue
        name = part.name.upper().rstrip("S")
        no_date = (f"error('DATE_PART: {name} isn''t supported for a DATE value in Snowflake (date_part usage "
                   "notes). Cast the value to TIMESTAMP first.')")
        if unit == 0:
            whole = "EPOCH_NS(kf_epoch)"
        else:
            whole = ("(LIST_TRANSFORM([EPOCH_US(kf_epoch)], kf_us -> CASE WHEN kf_us < 0 AND kf_us % "
                     f"{unit} <> 0 THEN {_stop_sql(_EPOCH_BEFORE_1970)} ELSE kf_us // {unit} END))[1]")
        body = whole if unit == 1000000 else f"CASE WHEN TYPEOF(kf_epoch) = 'DATE' THEN {no_date} ELSE {whole} END"
        _put(node, f"(LIST_TRANSFORM([fj_arg0], kf_epoch -> {body}))[1]", [node.expression])


# TO_TIMESTAMP and TO_TIMESTAMP_NTZ of a value whose type isn't known here (a column), by its type when the query
# runs: a number is seconds since 1970 with no time zone (fractions to the microsecond, cut off); text holding a
# whole number is read by its size, as SFX-022 reads one written in the query; anything else (a date, other text)
# is cast to TIMESTAMP. DuckDB has no TO_TIMESTAMP_NTZ, so a column stopped with its catalog error. The value is
# read once; each branch binds for any type, and TYPEOF picks one when the query is planned.
_SF_NUMBER_TYPES = ("'TINYINT', 'SMALLINT', 'INTEGER', 'BIGINT', 'HUGEINT', 'UTINYINT', 'USMALLINT', 'UINTEGER', "
                    "'UBIGINT', 'UHUGEINT', 'FLOAT', 'DOUBLE'")
_SF_WHOLE_TEXT = r"^\s*-?[0-9]+\s*$"
_TIMESTAMP_OF_ANY = (
    "(LIST_TRANSFORM([fj_arg0], kf_ts -> CASE "
    f"WHEN TYPEOF(kf_ts) IN ({_SF_NUMBER_TYPES}) OR TYPEOF(kf_ts) LIKE 'DECIMAL%' "
    "THEN MAKE_TIMESTAMP(CAST(TRUNC(TRY_CAST(CAST(kf_ts AS VARCHAR) AS DECIMAL(38, 9)) * 1000000) AS BIGINT)) "
    f"WHEN TYPEOF(kf_ts) = 'VARCHAR' AND REGEXP_MATCHES(CAST(kf_ts AS VARCHAR), '{_SF_WHOLE_TEXT}') THEN "
    "(LIST_TRANSFORM([TRY_CAST(TRIM(CAST(kf_ts AS VARCHAR)) AS HUGEINT)], kf_n -> MAKE_TIMESTAMP(CAST(CASE "
    "WHEN kf_n < 31536000000 THEN kf_n * 1000000 WHEN kf_n < 31536000000000 THEN kf_n * 1000 "
    "WHEN kf_n < 31536000000000000 THEN kf_n ELSE kf_n // 1000 END AS BIGINT))))[1] "
    # Text with a UTC offset ('... 03:04:05 +02:00') is read as Snowflake's NTZ reads it: the offset is dropped.
    # DuckDB 1.5.6 stops on it ("not UTC") where 2.0 drops it, so it is dropped here for both.
    r"ELSE CAST(REGEXP_REPLACE(CAST(kf_ts AS VARCHAR), '(\d:\d\d(:\d\d(\.\d+)?)?)\s*(Z|[+-]\d\d(:?\d\d)?)$', "
    r"'\1') AS TIMESTAMP) END))[1]")


# SFX-030: TO_TIMESTAMP_LTZ of a value whose type isn't known here (a column), by its type when
# the query runs. docs.snowflake.com functions/to_timestamp: a number is seconds since 1970-01-01 00:00:00 UTC (an
# instant), and text holding a whole number is read by its size as for TO_TIMESTAMP (SFX-022); text with no time
# zone, a DATE and a TIMESTAMP_NTZ are wall-clock times in the session's time zone (the TIMEZONE parameter, which is
# DuckDB's TimeZone here: SFX-020); text with an offset, and a value with a time zone, keep their instant. An offset
# after a space ('... 10:00:00 +02:00') is joined to the time, since DuckDB's cast reads it as a zone name. DuckDB
# has no such function, so a column stopped with its catalog error. TO_TIMESTAMP_TZ of a column is SFX-071's cast.
# The value is read once, as in _TIMESTAMP_OF_ANY.
_ZONED_TIMESTAMP_OF_ANY = (
    "(LIST_TRANSFORM([fj_arg0], kf_ts -> CASE "
    f"WHEN TYPEOF(kf_ts) IN ({_SF_NUMBER_TYPES}) OR TYPEOF(kf_ts) LIKE 'DECIMAL%' "
    "THEN MAKE_TIMESTAMP(CAST(TRUNC(TRY_CAST(CAST(kf_ts AS VARCHAR) AS DECIMAL(38, 9)) * 1000000) AS BIGINT)) "
    "AT TIME ZONE 'UTC' "
    f"WHEN TYPEOF(kf_ts) = 'VARCHAR' AND REGEXP_MATCHES(CAST(kf_ts AS VARCHAR), '{_SF_WHOLE_TEXT}') THEN "
    "(LIST_TRANSFORM([TRY_CAST(TRIM(CAST(kf_ts AS VARCHAR)) AS HUGEINT)], kf_n -> MAKE_TIMESTAMP(CAST(CASE "
    "WHEN kf_n < 31536000000 THEN kf_n * 1000000 WHEN kf_n < 31536000000000 THEN kf_n * 1000 "
    "WHEN kf_n < 31536000000000000 THEN kf_n ELSE kf_n // 1000 END AS BIGINT)) AT TIME ZONE 'UTC'))[1] "
    r"ELSE CAST(REGEXP_REPLACE(TRIM(CAST(kf_ts AS VARCHAR)), '(\d)\s+([+-]\d\d(:?\d\d)?)$', '\1\2') "
    "AS TIMESTAMPTZ) END))[1]")


def _written_number(node: exp.Expression) -> bool:
    """Whether ``node`` is a number written in the query: number literals and arithmetic on them."""
    if isinstance(node, exp.Literal):
        return not node.is_string
    if isinstance(node, (exp.Paren, exp.Neg)):
        return _written_number(node.this)
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        return _written_number(node.this) and _written_number(node.expression)
    return False


def _zoned(node: exp.Expression) -> bool:
    """Whether ``node`` is plainly a timestamp with a time zone in DuckDB: CURRENT_TIMESTAMP or a cast to
    TIMESTAMP_TZ or TIMESTAMP_LTZ (SYSDATE and CONVERT_TIMEZONE already give a TIMESTAMP there)."""
    if isinstance(node, exp.CurrentTimestamp):
        return not node.args.get("sysdate")
    return isinstance(node, exp.Cast) and node.to.this in (exp.DataType.Type.TIMESTAMPTZ,
                                                           exp.DataType.Type.TIMESTAMPLTZ)


def _rewrite_strings(statement: exp.Expression) -> None:
    """SFX-015: string, binary and number functions DuckDB has under other names or not at all.
    OCTET_LENGTH counts bytes (strlen of text, octet_length of BINARY; a column's type isn't known, so it
    is taken for text and a BINARY column stops with DuckDB's error rather than a wrong count).
    MD5_NUMBER_LOWER64 and _UPPER64 read the last and first 16 hex digits of MD5 as an unsigned number.
    WIDTH_BUCKET follows Snowflake's rules: 0 below min, num_buckets + 1 at or above max, NULL when any
    argument is; min_value at or above max_value stops with an error rather than give a silent 0. TRY_BASE64_DECODE_* and TRY_HEX_DECODE_* give NULL where the text doesn't decode (an
    odd number of hex digits too). SOUNDEX_P123 keeps the second letter's number. Arguments are worked
    out more than once, which matters only when they aren't deterministic."""
    def sql(node: exp.Expression) -> str:
        return _duck(node)

    def put(node: exp.Expr, text: str) -> None:
        node.replace(sqlglot.parse_one(text, read="duckdb"))

    for length in list(statement.find_all(exp.ByteLength)):
        value = length.this
        put(length, f"octet_length({sql(value)})" if _binary_valued(value) else f"strlen(CAST({sql(value)} AS VARCHAR))")
    for md5 in list(statement.find_all(exp.MD5NumberLower64, exp.MD5NumberUpper64)):
        digits = "right" if isinstance(md5, exp.MD5NumberLower64) else "left"
        put(md5, f"CAST('0x' || {digits}(md5(CAST({sql(md5.this)} AS VARCHAR)), 16) AS UBIGINT)")
    for bucket in list(statement.find_all(exp.WidthBucket)):
        args = [bucket.this, bucket.args.get("min_value"), bucket.args.get("max_value"), bucket.args.get("num_buckets")]
        if any(a is None for a in args):
            raise _Untranslatable(_refuse("SFX-015", "WIDTH_BUCKET", "WIDTH_BUCKET takes a value, min_value, "
                                          "max_value and num_buckets.", f"{_DOCS}/functions/width_bucket"))
        e, lo, hi, n = (f"({sql(a)})" for a in args if a is not None)
        put(bucket, f"(CASE WHEN {e} IS NULL OR {lo} IS NULL OR {hi} IS NULL OR {n} IS NULL THEN NULL "
                  f"WHEN {lo} >= {hi} THEN error('WIDTH_BUCKET here needs min_value below max_value') "
                  f"WHEN {e} < {lo} THEN 0 WHEN {e} >= {hi} THEN {n} + 1 "
                  f"ELSE CAST(floor(CAST({e} - {lo} AS DOUBLE) * {n} / CAST({hi} - {lo} AS DOUBLE)) AS BIGINT) + 1 END)")
    decoders = {exp.TryBase64DecodeBinary: "try(from_base64({0}))",
                exp.TryBase64DecodeString: "try(decode(from_base64({0})))",
                exp.TryHexDecodeBinary: "(CASE WHEN length({0}) % 2 = 0 THEN try(unhex({0})) END)",
                exp.TryHexDecodeString: "(CASE WHEN length({0}) % 2 = 0 THEN try(decode(unhex({0}))) END)"}
    for decoder in list(statement.find_all(*decoders)):
        if any(decoder.args.get(k) is not None for k in decoder.args if k != "this"):
            raise _Untranslatable(_refuse("SFX-015", f"{_function_name(decoder)} with an alphabet", "The "
                                          "alphabet argument isn't rewritten; the default (+, / and =) is.",
                                          f"{_DOCS}/functions/{_function_name(decoder).lower()}"))
        put(decoder, decoders[type(decoder)].format(f"CAST({sql(decoder.this)} AS VARCHAR)"))
    for getbit in list(statement.find_all(exp.Getbit)):
        put(getbit, f"CAST((CAST({sql(getbit.this)} AS HUGEINT) >> CAST({sql(getbit.expression)} AS INTEGER)) & 1 AS INTEGER)")
    for agg in list(statement.find_all(exp.BitwiseAndAgg, exp.BitwiseOrAgg, exp.BitwiseXorAgg)):
        if not isinstance(agg.this, exp.Distinct):  # a decimal is rounded to a whole number first, as in Snowflake
            agg.set("this", exp.Cast(this=agg.this, to=exp.DataType.build("HUGEINT", dialect="duckdb")))
    from .sql import _from_template
    for soundex in list(statement.find_all(exp.SoundexP123)):
        soundex.replace(_from_template(_soundex_p123_template(), [soundex.this]))
    # POSITION and CHARINDEX: "If the specified optional start_pos is beyond the end of the second argument (the
    # string to search), the function returns 0." DuckDB's search from past the end found an empty search text
    # there (POSITION('', 'a', 11) was 11). Binary values are left as they are.
    # Deepest first in both loops, so a call nested in another is rewritten before the outer one is copied.
    for found in reversed(list(statement.find_all(exp.StrPosition))):
        start = found.args.get("position")
        if start is None or _binary_valued(found.this):
            continue
        found.replace(_from_template("(CASE WHEN {1} > LENGTH({2}) THEN 0 ELSE {0} END)",
                                     [found.copy(), start, found.this]))
    # LPAD and RPAD: "If the pad argument is empty, no padding is inserted, but the result is still truncated to
    # length length_expr." DuckDB's stopped with "Insufficient padding". A pad written as non-empty text needs nothing.
    # A negative length gives '' (GREATEST), where DuckDB's LEFT would drop characters from the end.
    for pad in reversed(list(statement.find_all(exp.Pad))):
        fill = pad.args.get("fill_pattern")
        if fill is None or (isinstance(fill, exp.Literal) and fill.is_string and fill.name) or _binary_valued(pad.this):
            continue
        pad.replace(_from_template("(CASE WHEN {2} = '' THEN LEFT({0}, GREATEST({1}, 0)) ELSE {3} END)",
                                   [pad.this, pad.expression, fill, pad.copy()]))


_SFN_BINARY_SLICE = ("SFN-034", "LEFT, RIGHT and SUBSTR of a BINARY value",
                     ("Snowflake cuts a BINARY value by bytes and gives BINARY. DuckDB's functions take only text, "
                     "and its text of a BINARY value escapes the bytes, so the answer would differ."))
_BINARY_SLICE_TEXT = ("Cutting a BINARY value with LEFT, RIGHT or SUBSTR isn't run on this PC (SFN-034), so nothing "
                      "ran. Run it in Snowflake, or cut HEX_ENCODE(value) instead, two hex digits for each byte.")
# SFX-031: the text LEFT, RIGHT and SUBSTR cut from a value that isn't text, by its type when the query runs. A
# number, date, time, timestamp or boolean is coerced to VARCHAR (docs.snowflake.com data-type-conversion), and its
# text is the session's default output format (parameters TIMESTAMP_NTZ_OUTPUT_FORMAT 'YYYY-MM-DD HH24:MI:SS.FF3',
# TIMESTAMP_OUTPUT_FORMAT 'YYYY-MM-DD HH24:MI:SS.FF3 TZHTZM' for TIMESTAMP_LTZ and TIMESTAMP_TZ, TIME_OUTPUT_FORMAT
# 'HH24:MI:SS'); a FLOAT drops trailing zeros ("When a FLOAT value is cast to a VARCHAR value, trailing zeros are
# omitted"). A VARIANT or OBJECT (JSON here) holding a string is that string, as TO_VARCHAR gives it (SFX-025), and
# any other JSON value or an ARRAY is its JSON text, not DuckDB's '[a, b]'. A BINARY column stops by name (SFN-034). Each branch binds for any type, reading the value through
# VARCHAR; TYPEOF picks one when the query is planned. The value is read once.
_TEXT_OF_ANY = (
    "(LIST_TRANSFORM([fj_arg0], kf_s -> CASE "
    "WHEN TYPEOF(kf_s) = 'BLOB' THEN ERROR('" + _BINARY_SLICE_TEXT.replace("'", "''") + "') "
    "WHEN TYPEOF(kf_s) IN ('TIMESTAMP', 'TIMESTAMP_S', 'TIMESTAMP_MS', 'TIMESTAMP_NS') "
    "THEN STRFTIME(CAST(CAST(kf_s AS VARCHAR) AS TIMESTAMP), '%Y-%m-%d %H:%M:%S.%g') "
    "WHEN TYPEOF(kf_s) = 'TIMESTAMP WITH TIME ZONE' THEN (LIST_TRANSFORM([CAST(CAST(kf_s AS VARCHAR) AS TIMESTAMPTZ)], "
    "kf_z -> STRFTIME(CAST(kf_z AS TIMESTAMP), '%Y-%m-%d %H:%M:%S.%g ') "
    "|| CASE WHEN DATE_PART('timezone', kf_z) < 0 THEN '-' ELSE '+' END "
    "|| LPAD(CAST(ABS(DATE_PART('timezone', kf_z)) // 3600 AS VARCHAR), 2, '0') "
    "|| LPAD(CAST(ABS(DATE_PART('timezone', kf_z)) % 3600 // 60 AS VARCHAR), 2, '0')))[1] "
    "WHEN TYPEOF(kf_s) = 'TIME' THEN LEFT(CAST(kf_s AS VARCHAR), 8) "
    "WHEN TYPEOF(kf_s) = 'JSON' THEN (LIST_TRANSFORM([TRY_CAST(CAST(kf_s AS VARCHAR) AS JSON)], kf_j -> CASE "
    "WHEN JSON_TYPE(kf_j) = 'VARCHAR' THEN kf_j ->> '$' WHEN JSON_TYPE(kf_j) = 'NULL' THEN NULL "
    "ELSE CAST(kf_j AS VARCHAR) END))[1] "
    "WHEN TYPEOF(kf_s) LIKE '%[]' THEN CAST(TO_JSON(kf_s) AS VARCHAR) "
    r"WHEN TYPEOF(kf_s) IN ('FLOAT', 'DOUBLE') THEN REGEXP_REPLACE(CAST(kf_s AS VARCHAR), '\.0$', '') "
    "ELSE CAST(kf_s AS VARCHAR) END))[1]")
_TEXT_FUNCTIONS = (exp.Concat, exp.DPipe, exp.Upper, exp.Lower, exp.Trim, exp.Substring, exp.Left, exp.Right,
                   exp.Initcap, exp.Pad, exp.ConcatWs)


def _plainly_text(node: exp.Expression) -> bool:
    """Plainly text: a string, a cast to text, or a function that returns text."""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.Literal):
        return node.is_string
    if isinstance(node, (exp.Cast, exp.TryCast)):
        return node.to.this in exp.DataType.TEXT_TYPES
    if isinstance(node, exp.Case) and node.args.get("default") is not None:  # SFX-025's text of a VARIANT, too
        return all(_plainly_text(branch.args["true"]) for branch in node.args.get("ifs") or []) \
            and _plainly_text(node.args["default"])
    if isinstance(node, exp.Anonymous) and node.name.upper() == "PRINTF":  # SFX-032's text of a FLOAT
        return True
    return isinstance(node, _TEXT_FUNCTIONS)


def _rewrite_text_arguments(statement: exp.Expression) -> None:
    """SFX-031: LEFT, RIGHT and SUBSTR (SUBSTRING) of a number, a date or a timestamp cut its text, as Snowflake
    coerces it to VARCHAR (_TEXT_OF_ANY); DuckDB's functions take only text, so a column of another type stopped
    with a binder error. A BINARY value written as one (X'..', TO_BINARY, a cast) is refused (SFN-034)."""
    for node in reversed(list(statement.find_all(exp.Left, exp.Right, exp.Substring))):  # the innermost first
        subject = node.this
        if subject is None or _plainly_text(subject):
            continue
        if _binary_valued(subject):
            raise _Untranslatable(_refuse(_SFN_BINARY_SLICE[0], _SFN_BINARY_SLICE[1], _SFN_BINARY_SLICE[2] + " Use "
                                          "HEX_ENCODE(value) and cut its hex digits, two for each byte.",
                                          f"{_DOCS}/functions/substr"))
        if isinstance(subject, exp.Null) or (isinstance(subject, exp.Literal) and "E" not in subject.name.upper()):
            # a NUMBER written in the query: its text needs no lambda (1e2 is a FLOAT, whose text drops the .0)
            node.set("this", exp.cast(subject, "VARCHAR"))
            continue
        node.set("this", _with_text_of(subject))


def _with_text_of(value: exp.Expression) -> exp.Expression:
    return _from_duckdb(_TEXT_OF_ANY, [value])


def _entries(obj: str) -> str:
    return f"map_entries(CAST({obj} AS MAP(VARCHAR, JSON)))"


def _object(entries: str) -> str:
    """An object from {key, value} entries, keys in order as Snowflake keeps them."""
    return f"to_json(map_from_entries(list_sort({entries})))"


def _as_json(value: str) -> str:
    """``value`` as JSON whatever its type: a VARIANT round trip gives 21 for 21 and "Joe" for 'Joe'."""
    return f"CAST(CAST({value} AS VARIANT) AS JSON)"


def _bind(names: list[str], body: str) -> str:
    """A template in which the arguments (fj_arg0, fj_arg1...) are worked out once, as __sf_a.<name>, and
    ``body`` reads them there: a nested call would otherwise repeat its argument at every level."""
    fields = ", ".join(f"'{name}': fj_arg{i}" for i, name in enumerate(names))
    return f"list_extract(list_transform([{{{fields}}}], __sf_a -> {body}), 1)"


def _put(node: exp.Expr, template: str, args: list[exp.Expression]) -> None:
    """``node`` becomes ``template`` with the argument nodes put in (not their text, so a deep nest of
    calls isn't read again from SQL)."""
    node.replace(_from_duckdb(template, args))


_DUCKDB_TYPEOF = "kf_duckdb_typeof"


def _from_duckdb(template: str, args: list[exp.Expression], copy: bool = True) -> exp.Expression:
    """``template`` (DuckDB SQL) with the argument nodes put in place of fj_arg0, fj_arg1... A TYPEOF the template
    itself writes asks DuckDB's type name, so it is marked to keep it from SFX-009's rewrite to Snowflake's names
    (a TYPEOF in an argument is the person's own and is still rewritten). ``copy`` False, for a template that names
    each argument once: the nodes themselves are moved in, so a later pass that holds them (the casts written in
    the query, for SFX-029's text) still finds them."""
    tree = cast(exp.Expression, sqlglot.parse_one(template, read="duckdb"))
    for typeof in tree.find_all(exp.Typeof):
        typeof.meta[_DUCKDB_TYPEOF] = True
    for column in list(tree.find_all(exp.Column)):
        if column.name.startswith("fj_arg") and not column.table:
            column.replace(args[int(column.name[6:])].copy() if copy else args[int(column.name[6:])])
    return tree


def _object_refusal(name: str, why: str) -> _Untranslatable:
    return _Untranslatable(_refuse("SFX-016", name, why, f"{_DOCS}/functions/{name.lower()}"))


def _object_insert(insert: exp.ObjectInsert) -> None:
    args = [insert.args["this"], insert.args["key"], insert.args["value"]]
    obj, key, value = "__sf_a.o", "__sf_a.k", "__sf_a.v"
    flag = insert.args.get("update_flag")
    entries = (f"list_append(list_filter({_entries(obj)}, __sf_e -> __sf_e.key <> {key}), "
               f"{{'key': CAST({key} AS VARCHAR), 'value': {_as_json(value)}}})")
    exists = f"list_contains(map_keys(CAST({obj} AS MAP(VARCHAR, JSON))), {key})"
    duplicate = f"error(concat('Duplicate field key ', {key}))"
    names = ["o", "k", "v"]
    if isinstance(flag, exp.Boolean) and flag.this is True:
        guard = ""
    elif flag is not None:
        guard = f"WHEN {exists} AND NOT coalesce(__sf_a.u, FALSE) THEN {duplicate} "
        names.append("u")
        args.append(flag)
    else:
        guard = f"WHEN {exists} THEN {duplicate} "
    _put(insert, _bind(names, f"CASE WHEN {key} IS NULL OR {value} IS NULL THEN {obj} {guard}"
                              f"ELSE {_object(entries)} END"), args)


def _object_agg(agg: exp.ObjectAgg) -> None:
    if isinstance(agg.this, exp.Distinct) or agg.expression is None:
        raise _object_refusal("OBJECT_AGG", "OBJECT_AGG(DISTINCT ...) isn't rewritten; OBJECT_AGG(key, value) is.")
    from .sql import _with_args
    listed = _with_args("list({'key': CAST(fj_arg0 AS VARCHAR), 'value': " + _as_json("fj_arg1") + "}) "
                        "FILTER (WHERE fj_arg0 IS NOT NULL AND fj_arg1 IS NOT NULL)", [agg.this, agg.expression])
    target = _in_window(agg)  # OBJECT_AGG(...) OVER (...): the list is the window's, the object built outside it
    if target is not agg:
        agg.replace(listed)
        listed = target.copy()
    _put(target, _object("fj_arg0"), [listed])


def _object_function(node: exp.Expr) -> None:
    if isinstance(node, _GET_IGNORE_CASE):  # sqlglot's own node for it
        name, args = "GET_IGNORE_CASE", [node.this, node.expression]
    else:
        name, args = str(node.this).upper(), list(node.expressions)
    if name == "OBJECTAGG":
        raise _object_refusal("OBJECT_AGG", "Write OBJECT_AGG; the OBJECTAGG spelling isn't rewritten.")
    if name in ("OBJECT_DELETE", "OBJECT_PICK"):
        if len(args) < 2:
            raise _object_refusal(name, f"{name} takes an object and at least one key.")
        # OBJECT_PICK(obj, array): only a value plainly an array is taken for one; a single column or other
        # expression is a key (a key column is the usual case, and an ARRAY column stops with DuckDB's error)
        one_array = len(args) == 2 and name == "OBJECT_PICK" and isinstance(args[1], (exp.Array, exp.ParseJSON))
        listed = ("CAST(fj_arg1 AS VARCHAR[])" if one_array
                  else "[" + ", ".join(f"fj_arg{i}" for i in range(1, len(args))) + "]")
        keep = "" if name == "OBJECT_PICK" else "NOT "
        _put(node, _object(f"list_filter({_entries('fj_arg0')}, __sf_e -> {keep}list_contains({listed}, "
                           "__sf_e.key))"), args)
    elif name == "TO_OBJECT":
        if len(args) != 1:
            raise _object_refusal(name, "TO_OBJECT takes one value.")
        value = "CAST(__sf_a.v AS JSON)"
        _put(node, _bind(["v"], f"CASE WHEN {value} IS NULL OR json_type({value}) = 'NULL' THEN NULL "
                                f"WHEN json_type({value}) = 'OBJECT' THEN {value} "
                                "ELSE error('TO_OBJECT needs an OBJECT') END"), args)
    elif name == "ARRAYS_TO_OBJECT":
        if len(args) != 2:
            raise _object_refusal(name, "ARRAYS_TO_OBJECT takes a key array and a value array.")
        ks, vs = "__sf_a.k", "__sf_a.v"
        value = _as_json(f"list_extract({vs}, __sf_i)")
        entries = (f"list_filter(list_transform(range(1, len({ks}) + 1), __sf_i -> {{'key': "
                   f"CAST(list_extract({ks}, __sf_i) AS VARCHAR), 'value': {value}}}), __sf_e -> __sf_e.key IS NOT NULL)")
        _put(node, _bind(["k", "v"], f"CASE WHEN {ks} IS NULL OR {vs} IS NULL THEN NULL WHEN len({ks}) <> len({vs}) "
                                     "THEN error('Key array and value array had unequal lengths in ARRAYS_TO_OBJECT') "
                                     f"ELSE {_object(entries)} END"), args)
    elif name == "GET_IGNORE_CASE":
        # WR-331: the value of the key that matches exactly, or else of the first that matches ignoring case
        # (Snowflake returns one of those, with no promise which); NULL for a NULL, a missing key, or a value
        # that isn't an OBJECT. A MAP's GET_IGNORE_CASE isn't rewritten: DuckDB stops on it, saying so.
        if len(args) != 2:
            raise _object_refusal(name, "GET_IGNORE_CASE takes an object and a key.")
        value, key = "CAST(__sf_a.o AS JSON)", "CAST(__sf_a.k AS VARCHAR)"
        keys = f"json_keys({value})"
        found = (f"CASE WHEN list_contains({keys}, {key}) THEN {key} "
                 f"ELSE list_filter({keys}, __sf_x -> lower(__sf_x) = lower({key}))[1] END")
        # read by JSON pointer, with ~ and / escaped, so any key is read as a key and a JSON null stays one
        pointer = f"'/' || replace(replace({found}, '~', '~0'), '/', '~1')"
        from .sql import _with_args
        read = _with_args(_bind(["o", "k"], f"CASE WHEN {value} IS NULL OR __sf_a.k IS NULL OR json_type({value}) <> "
                                            f"'OBJECT' OR ({found}) IS NULL THEN NULL "
                                            f"ELSE json_extract({value}, {pointer}) END"), args)
        read.type = exp.DataType.build("JSON")  # a VARIANT, so a cast of it to text is read as GET's is
        node.replace(read)


_OBJECT_FUNCTIONS = ("OBJECT_DELETE", "OBJECT_PICK", "TO_OBJECT", "ARRAYS_TO_OBJECT", "OBJECTAGG", "GET_IGNORE_CASE")
# sqlglot reads GET_IGNORE_CASE as its own node where it has one, and as an Anonymous call where it doesn't
_GET_IGNORE_CASE: tuple[type[exp.Expression], ...] = tuple(
    t for t in (getattr(exp, "GetIgnoreCase", None),) if isinstance(t, type))


# scheme ":" ["//" authority] path ["?" query] ["#" fragment], as PARSE_URL splits a URL
_URL_PARTS = r"^([A-Za-z][A-Za-z0-9+.\-]*):(//([^/?#]*))?([^?#]*)(\?([^#]*))?(#(.*))?$"


_URL_UNCLEAR = ("PARSE_URL stopped on this PC: the query of the URL repeats a name or has an empty part, and "
                "Snowflake does not document the object it gives for that. Run the cell in Snowflake")


def _parse_urls(statement: exp.Expression) -> None:
    """WR-331: PARSE_URL(url [, permissive]) as an OBJECT with Snowflake's keys: fragment, host (with any user
    and password, as Snowflake keeps them), parameters (the query's name=value pairs), path (no leading /),
    port (text), query and scheme, each JSON null when the URL has none. A URL with no scheme stops with
    Snowflake's "Error parsing URL: scheme not specified", or gives {"error": ...} with permissive 1. NULL in
    either argument gives NULL. A query that repeats a name or has an empty part stops (or gives {"error": ...}
    with permissive 1): Snowflake documents no result for it. The URL is split once."""
    from .sql import _with_args
    for parse in list(statement.find_all(exp.ParseUrl)):
        if parse.args.get("part_to_extract") is not None or parse.args.get("key") is not None:
            continue  # another dialect's PARSE_URL(url, part); Snowflake's has no such form
        permissive = parse.args.get("permissive") or exp.Literal.number(0)
        query = ("CASE WHEN kf_u.q = '' THEN NULL ELSE to_json(map_from_entries(LIST_TRANSFORM("
                 "string_split(kf_u.query, '&'), LAMBDA kf_p: {'key': split_part(kf_p, '=', 1), 'value': CASE WHEN "
                 "contains(kf_p, '=') THEN substr(kf_p, strpos(kf_p, '=') + 1) END}))) END")
        # a query that repeats a name (?tag=x&tag=y) or has an empty part (?a=1&&b=2, a bare ?) has no
        # documented PARSE_URL result, so it stops rather than give an object Snowflake may not give
        names = "list_transform(string_split(kf_u.query, '&'), kf_p -> split_part(kf_p, '=', 1))"
        unclear = f"list_contains({names}, '') OR len(list_distinct({names})) <> len({names})"
        parts = ("json_object('fragment', CASE WHEN kf_u.f = '' THEN NULL ELSE kf_u.frag END, "
                 "'host', CASE WHEN kf_u.sl = '' THEN NULL ELSE regexp_replace(kf_u.auth, ':[0-9]+$', '') END, "
                 f"'parameters', {query}, 'path', regexp_replace(kf_u.path, '^/', ''), "
                 "'port', CASE WHEN kf_u.sl = '' THEN NULL ELSE nullif(regexp_extract(kf_u.auth, ':([0-9]+)$', 1), '') END, "
                 "'query', CASE WHEN kf_u.q = '' THEN NULL ELSE kf_u.query END, 'scheme', kf_u.s)")
        body = (f"LIST_TRANSFORM([regexp_extract(CAST(fj_arg0 AS VARCHAR), '{_URL_PARTS}', "
                "['s', 'sl', 'auth', 'path', 'q', 'query', 'f', 'frag'])], LAMBDA kf_u: CASE "
                "WHEN fj_arg0 IS NULL OR fj_arg1 IS NULL THEN NULL WHEN kf_u.s = '' THEN CASE WHEN fj_arg1 = 1 "
                "THEN json_object('error', 'scheme not specified') ELSE CAST(ERROR('Error parsing URL: scheme not "
                f"specified') AS JSON) END WHEN kf_u.q <> '' AND ({unclear}) THEN CASE WHEN fj_arg1 = 1 THEN "
                f"json_object('error', '{_URL_UNCLEAR}') ELSE CAST(ERROR('{_URL_UNCLEAR}') AS JSON) END "
                f"ELSE {parts} END)[1]")
        read = _with_args(body, [parse.this.copy(), permissive.copy()])
        read.type = exp.DataType.build("JSON")  # an OBJECT: a cast of it, or a : path, reads it as one
        parse.replace(read)


def _udf_functions(statement: exp.Expression) -> None:
    """WR-333: PARSE_IP of INET and DECOMPRESS_BINARY / DECOMPRESS_STRING of SNAPPY, through snowflake_udf's DuckDB
    functions (the session registers them). The type and a written method are checked here: CIDR, and ZLIB, ZSTD
    and BZ2 (whose bytes Snowflake doesn't document), are refused by name before anything runs; a method read from
    a column is checked on each row."""
    from .snowflake_udf import method_runs
    from .sql import _with_args
    for parse in list(statement.find_all(exp.ParseIp)):
        kind = parse.args.get("type")
        if not (isinstance(kind, exp.Literal) and kind.is_string):
            raise _object_refusal("PARSE_IP", "Write PARSE_IP's type as the text 'INET'.")
        if kind.name.strip().upper() == "CIDR":
            raise _object_refusal("PARSE_IP", ("PARSE_IP of CIDR: Snowflake's page shows no CIDR example, so how it "
                                               "reads host bits there isn't known. PARSE_IP(x, 'INET') runs."))
        if kind.name.strip().upper() != "INET":
            raise _object_refusal("PARSE_IP", "PARSE_IP takes the type 'INET' or 'CIDR'.")
        permissive = parse.args.get("permissive") or exp.Literal.number(0)
        read = _with_args("CAST(__kf_sf_parse_ip(CAST(fj_arg0 AS VARCHAR), CAST(fj_arg1 AS INTEGER)) AS JSON)",
                          [parse.this.copy(), permissive.copy()])
        read.type = exp.DataType.build("JSON")  # an OBJECT: a cast of it, or a : path, reads it as one
        parse.replace(read)
    for kind_name, as_text in (("DecompressBinary", "false"), ("DecompressString", "true")):
        node_type = getattr(exp, kind_name, None)
        if not isinstance(node_type, type):
            continue
        name = "DECOMPRESS_BINARY" if as_text == "false" else "DECOMPRESS_STRING"
        for call in list(statement.find_all(cast(type[exp.Expression], node_type))):
            method = call.args.get("method")
            if method is None:
                raise _object_refusal(name, f"{name} takes the compressed value and its method.")
            if isinstance(method, exp.Literal) and method.is_string and not method_runs(method.name):
                raise _object_refusal(name, (f"{name} runs only SNAPPY on this PC: Snowflake doesn't document the "
                                             "bytes of ZLIB, ZSTD or BZ2, and other names aren't COMPRESS methods."))
            body = f"__kf_sf_decompress(hex(fj_arg0), CAST(fj_arg1 AS VARCHAR), {as_text})"
            call.replace(_with_args(body if as_text == "true" else f"unhex({body})",
                                    [call.this.copy(), method.copy()]))


def _rewrite_objects(statement: exp.Expression) -> None:
    """SFX-016: OBJECT_DELETE, OBJECT_PICK, OBJECT_INSERT, OBJECT_AGG, TO_OBJECT and ARRAYS_TO_OBJECT on
    DuckDB JSON, through a MAP of JSON values, with Snowflake's NULL rules: OBJECT_INSERT and
    ARRAYS_TO_OBJECT leave out a SQL NULL key, OBJECT_INSERT and OBJECT_AGG a SQL NULL value (JSON null is
    kept); an existing key in OBJECT_INSERT without updateFlag, a repeated key in OBJECT_AGG and arrays of
    unequal length stop with an error. Inner calls are rewritten first, so an outer one takes them as
    they now are."""
    _parse_urls(statement)
    _udf_functions(statement)
    found = [n for n in statement.find_all(exp.ObjectInsert, exp.ObjectAgg, exp.Anonymous, *_GET_IGNORE_CASE)
             if not isinstance(n, exp.Anonymous) or str(n.this).upper() in _OBJECT_FUNCTIONS]
    for node in sorted(found, key=lambda n: -n.depth):
        if isinstance(node, exp.ObjectInsert):
            _object_insert(node)
        elif isinstance(node, exp.ObjectAgg):
            _object_agg(node)
        elif isinstance(node, (exp.Anonymous, *_GET_IGNORE_CASE)):
            _object_function(node)


_EVENT_FUNCTIONS = ("CONDITIONAL_TRUE_EVENT", "CONDITIONAL_CHANGE_EVENT", "INTERPOLATE_FFILL", "INTERPOLATE_BFILL",
                    "INTERPOLATE_LINEAR")


def _event_refusal(name: str, why: str) -> _Untranslatable:
    page = "interpolate_bfill" if name.startswith("INTERPOLATE") else name.lower()
    return _Untranslatable(_refuse("SFX-018", name, why, f"{_DOCS}/functions/{page}"))


def _over(window: exp.Window, func: exp.Expression, frame: str, order: exp.Expression | None = None) -> exp.Window:
    """``func`` over ``window``'s partition and order (or ``order``), with ``frame`` (a ROWS frame)."""
    spec = cast(exp.Window, sqlglot.parse_one(f"f() OVER (ORDER BY 1 ROWS {frame})", read="duckdb")).args["spec"]
    over = exp.Window(this=func, partition_by=[p.copy() for p in window.args.get("partition_by") or []],
                      order=(order or window.args["order"]).copy(), spec=spec, over="OVER")
    return over


def _ignoring_nulls(func: type[exp.Func], value: exp.Expression) -> exp.Expression:
    return exp.IgnoreNulls(this=func(this=value))


def _linear(window: exp.Window, value: exp.Expression) -> exp.Expression:
    """INTERPOLATE_LINEAR: a NULL between two values is put on the line between them, by the distance of its
    ORDER BY value (a number, or a DATE or timestamp as seconds) from theirs."""
    order = window.args["order"].expressions
    if len(order) != 1:
        raise _event_refusal("INTERPOLATE_LINEAR", "INTERPOLATE_LINEAR needs exactly one ORDER BY expression.")
    from .sql import _with_args
    key = _with_args("CASE WHEN variant_typeof(CAST(fj_arg0 AS VARIANT)) = 'DATE' OR variant_typeof(CAST(fj_arg0 AS "
                     "VARIANT)) LIKE 'TIMESTAMP%' THEN epoch(CAST(CAST(fj_arg0 AS VARIANT) AS TIMESTAMP)) "
                     "ELSE CAST(CAST(fj_arg0 AS VARIANT) AS DOUBLE) END", [order[0].this])
    seen_key = _with_args("CASE WHEN fj_arg0 IS NOT NULL THEN fj_arg1 END", [value, key])
    before, after = "BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING", "BETWEEN 1 FOLLOWING AND UNBOUNDED FOLLOWING"
    parts = [value, exp.paren(key, copy=False),
             _over(window, _ignoring_nulls(exp.LastValue, value.copy()), before),
             _over(window, _ignoring_nulls(exp.LastValue, seen_key.copy()), before),
             _over(window, _ignoring_nulls(exp.FirstValue, value.copy()), after),
             _over(window, _ignoring_nulls(exp.FirstValue, seen_key.copy()), after)]
    return _with_args("CASE WHEN fj_arg0 IS NOT NULL THEN fj_arg0 WHEN fj_arg5 = fj_arg3 THEN fj_arg2 "
                      "ELSE fj_arg2 + (fj_arg4 - fj_arg2) * (fj_arg1 - fj_arg3) / (fj_arg5 - fj_arg3) END", parts)


def _event_select(window: exp.Window) -> exp.Select:
    """The SELECT a window function belongs to."""
    select = window.find_ancestor(exp.Select)
    if select is None:
        raise _event_refusal(str(cast(exp.Anonymous, window.this).this).upper(), "It is rewritten only in a SELECT.")
    return select


def _hoist(select: exp.Select, flags: list[tuple[exp.Window, exp.Expression]]) -> None:
    """Window functions can't nest in DuckDB, so each event's 0-or-1 flag (worked out with LAG or another
    window) and its row's place are worked out in a subquery over the SELECT's FROM and WHERE, and the
    count is a running sum over them outside it. A SELECT that joins, groups or aggregates isn't rewritten."""
    source = select.args.get("from_")
    name = str(cast(exp.Anonymous, flags[0][0].this).this).upper()
    shape = ("It is rewritten in a SELECT from one table or subquery without JOIN, GROUP BY, HAVING or an "
             "aggregate; put that SELECT in a subquery first.")
    if (source is None or select.args.get("joins") or select.args.get("group") or select.args.get("having")
            or select.args.get("laterals") or not isinstance(source.this, (exp.Table, exp.Subquery, exp.Values))
            or any(isinstance(a, exp.AggFunc) and a.find_ancestor(exp.Window, exp.Select) is select
                   for e in select.expressions for a in e.find_all(exp.AggFunc))):
        raise _event_refusal(name, shape)
    table = source.this
    alias = table.alias_or_name or "__sf_source"  # a subquery without a name can only be read by column name
    placed = exp.select(exp.Star()).from_(table.copy())
    where = select.args.get("where")
    if where is not None:
        placed.set("where", where.copy())
        select.set("where", None)
    inner = exp.select(exp.Star()).from_(exp.Subquery(this=placed, alias=exp.TableAlias(
        this=exp.to_identifier(alias))))
    added = []
    for i, (window, flag) in enumerate(flags):
        place, mark = f"__sf_place{i}", f"__sf_flag{i}"
        order = _over(window, exp.RowNumber(), "BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW")
        order.set("spec", None)
        placed.select(exp.alias_(order, place), copy=False)
        by_place = exp.Order(expressions=[exp.Ordered(this=exp.column(place))])
        same = _window_key(window)
        for lag in list(flag.find_all(exp.Window)):  # LAG over the event's window reads rows in place order,
            if _window_key(lag) == same:                # so tied ORDER BY values are taken in one order
                lag.set("order", by_place.copy())
        inner.select(exp.alias_(flag, mark), copy=False)
        added += [place, mark]
        running = _over(window, exp.Sum(this=exp.column(mark)), "BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW",
                        by_place)
        window.replace(exp.Cast(this=exp.Coalesce(this=running, expressions=[exp.Literal.number(0)]),
                                to=exp.DataType.build("BIGINT")))
    source.set("this", exp.Subquery(this=inner, alias=exp.TableAlias(this=exp.to_identifier(alias))))
    hidden = [exp.column(n) for n in added]
    for star in [s for e in select.expressions for s in e.find_all(exp.Star)]:
        if star.find_ancestor(exp.Select) is select:
            star.set("except_", [*(star.args.get("except_") or []), *[h.copy() for h in hidden]])


def _window_key(window: exp.Window) -> tuple[str, str]:
    """A window's PARTITION BY and ORDER BY as text, to tell two windows over the same rows in the same order."""
    order = window.args.get("order")
    return (", ".join(p.sql() for p in window.args.get("partition_by") or []), order.sql() if order else "")


def _rewrite_events(statement: exp.Expression) -> None:
    """SFX-018: CONDITIONAL_TRUE_EVENT and CONDITIONAL_CHANGE_EVENT count events from the partition's
    first row (a NULL is neither true nor a change: CHANGE_EVENT(x) is TRUE_EVENT(x <> LAG(x))), and
    INTERPOLATE_FFILL, INTERPOLATE_BFILL and INTERPOLATE_LINEAR fill NULLs from the rows before and after,
    as running windows over the ORDER BY. A window frame isn't allowed, as in Snowflake."""
    windows = [w for w in statement.find_all(exp.Window)
               if isinstance(w.this, exp.Anonymous) and str(w.this.this).upper() in _EVENT_FUNCTIONS]
    hoisted: dict[int, tuple[exp.Select, list[tuple[exp.Window, exp.Expression]]]] = {}
    for window in sorted(windows, key=lambda w: -w.depth):
        func = cast(exp.Anonymous, window.this)
        name = str(func.this).upper()
        if len(func.expressions) != 1:
            raise _event_refusal(name, f"{name} takes one value.")
        if window.args.get("spec") is not None:
            raise _event_refusal(name, f"{name} takes no window frame, as in Snowflake.")
        if window.args.get("order") is None:
            raise _event_refusal(name, f"{name} needs an ORDER BY in its OVER clause.")
        value = exp.paren(func.expressions[0].copy(), copy=False)  # put into templates whole: o < 15 <> ...
        upto = "BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW"
        if name == "INTERPOLATE_FFILL":
            window.replace(_over(window, _ignoring_nulls(exp.LastValue, value.copy()), upto))
        elif name == "INTERPOLATE_BFILL":
            window.replace(_over(window, _ignoring_nulls(exp.FirstValue, value.copy()),
                                 "BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING"))
        elif name == "INTERPOLATE_LINEAR":
            window.replace(_linear(window, value))
        else:
            from .sql import _with_args
            if name == "CONDITIONAL_CHANGE_EVENT":
                previous = _over(window, exp.Lag(this=value.copy()), upto)
                previous.set("spec", None)
                flag = _with_args("CASE WHEN fj_arg0 <> fj_arg1 THEN 1 ELSE 0 END", [value, previous])
            else:
                flag = _with_args("CASE WHEN CAST(fj_arg0 AS BOOLEAN) THEN 1 ELSE 0 END", [value])
            if name == "CONDITIONAL_TRUE_EVENT" and not any(value.find_all(exp.Window)):
                running = _over(window, exp.Sum(this=flag), upto)
                window.replace(exp.Cast(this=exp.Coalesce(this=running, expressions=[exp.Literal.number(0)]),
                                        to=exp.DataType.build("BIGINT")))
                continue
            select = _event_select(window)
            hoisted.setdefault(id(select), (select, []))[1].append((window, flag))
    for select, flags in hoisted.values():
        _hoist(select, flags)


def _in_window(node: exp.Expression) -> exp.Expression:
    """The node a cast of aggregate ``node`` wraps: its window when it has one (x(...) OVER (...))."""
    return node.parent if isinstance(node.parent, exp.Window) and node.parent.this is node else node


def _rewrite_approximate(statement: exp.Expression) -> None:
    """SFX-014: HLL is APPROX_COUNT_DISTINCT; DATASKETCHES_HLL is the same estimate as a DOUBLE (its optional
    max_log_k is a precision setting with no DuckDB equivalent); APPROX_PERCENTILE returns a DOUBLE.
    DISTINCT inside HLL and DATASKETCHES_HLL has no effect in Snowflake and is dropped. SFD-010 applies."""
    for hll in list(statement.find_all(exp.Hll)):
        args = [hll.this, *hll.expressions]
        args = [a.expressions[0] if isinstance(a, exp.Distinct) and len(a.expressions) == 1 else a for a in args]
        if len(args) != 1 or isinstance(args[0], exp.Star) or isinstance(args[0], exp.Distinct):
            raise _Untranslatable(_refuse("SFX-014", "HLL of more than one value", "HLL(*) and HLL(a, b) "
                                          "aren't rewritten; HLL(x) is.", f"{_DOCS}/functions/hll"))
        hll.replace(exp.ApproxDistinct(this=args[0].copy()))
    for node in list(statement.find_all(exp.Anonymous)):
        if str(node.this).upper() != "DATASKETCHES_HLL":
            continue
        args = list(node.expressions)
        if args and isinstance(args[0], exp.Distinct):  # DISTINCT v, 12 reads as one DISTINCT of two
            args = [*args[0].expressions, *args[1:]]
        value = args[0] if args else None
        if value is None or len(args) > 2:
            raise _Untranslatable(_refuse("SFX-014", "DATASKETCHES_HLL", "DATASKETCHES_HLL takes a value and "
                                          "an optional max_log_k.", f"{_DOCS}/functions/datasketches_hll"))
        target = _in_window(node)
        estimate = exp.ApproxDistinct(this=value.copy())
        if target is node:
            node.replace(exp.Cast(this=estimate, to=exp.DataType.build("DOUBLE")))
        else:
            node.replace(estimate)
            target.replace(exp.Cast(this=target.copy(), to=exp.DataType.build("DOUBLE")))
    for quantile in list(statement.find_all(exp.ApproxQuantile)):
        target = _in_window(quantile)
        if isinstance(target.parent, exp.Cast) and target.parent.to.is_type(exp.DataType.Type.DOUBLE):
            continue
        target.replace(exp.Cast(this=target.copy(), to=exp.DataType.build("DOUBLE")))


def _rewrite_haversine(statement: exp.Expression) -> None:
    """SFX-008: HAVERSINE(lat1, lon1, lat2, lon2) is the great-circle distance in kilometres on a sphere of
    radius 6,371 km; that radius reproduces the docs example (3936.385096389 km, New York to Los Angeles)."""
    for node in list(statement.find_all(exp.Anonymous)):
        if str(node.this).upper() != "HAVERSINE":
            continue
        if len(node.expressions) != 4:
            raise _Untranslatable(_refuse("SFX-008", "HAVERSINE", "HAVERSINE takes four numbers.",
                                          f"{_DOCS}/functions/haversine"))
        lat1, lon1, lat2, lon2 = (f"radians(CAST({_duck(a)} AS DOUBLE))" for a in node.expressions)
        node.replace(sqlglot.parse_one(
            f"(2 * {_EARTH_RADIUS_KM} * asin(sqrt(power(sin(({lat2} - {lat1}) / 2), 2) + "
            f"cos({lat1}) * cos({lat2}) * power(sin(({lon2} - {lon1}) / 2), 2))))", read="duckdb"))


# SFX-011: the type a VARIANT holds, in Snowflake's words. A Snowflake VARIANT is DuckDB JSON (PARSE_JSON) or
# a DuckDB VARIANT (TO_VARIANT, a cast); variant_typeof names both once cast to VARIANT. A JSON number with a
# fraction or exponent is DOUBLE in DuckDB, where Snowflake has DECIMAL or DOUBLE: that is NUMBER (SFN-072).
_KIND_OF = "variant_typeof(CAST(__sf_v AS VARIANT))"
_KIND = (f"CASE WHEN __sf_v IS NULL THEN NULL "
         f"WHEN {_KIND_OF} LIKE 'INT%' OR {_KIND_OF} LIKE 'UINT%' OR {_KIND_OF} LIKE 'DECIMAL(%, 0)' THEN 'INTEGER' "
         f"WHEN {_KIND_OF} LIKE 'DECIMAL%' THEN 'DECIMAL' "
         f"WHEN {_KIND_OF} IN ('DOUBLE', 'FLOAT') THEN CASE WHEN typeof(__sf_v) = 'VARIANT' THEN 'DOUBLE' "
         f"ELSE 'NUMBER' END "
         f"WHEN {_KIND_OF} LIKE 'BOOL%' THEN 'BOOLEAN' "
         f"WHEN {_KIND_OF} = 'VARCHAR' THEN 'VARCHAR' "
         f"WHEN {_KIND_OF} LIKE 'ARRAY%' THEN 'ARRAY' "
         f"WHEN {_KIND_OF} LIKE 'OBJECT%' THEN 'OBJECT' "
         f"WHEN {_KIND_OF} = 'VARIANT_NULL' THEN 'NULL_VALUE' "
         f"WHEN {_KIND_OF} = 'DATE' THEN 'DATE' "
         f"WHEN {_KIND_OF} LIKE 'TIME\\_%' ESCAPE '\\' THEN 'TIME' "
         f"WHEN {_KIND_OF} LIKE 'TIMESTAMP%TZ' THEN 'TIMESTAMP_TZ' "
         f"WHEN {_KIND_OF} LIKE 'TIMESTAMP%' THEN 'TIMESTAMP_NTZ' "
         f"WHEN {_KIND_OF} = 'BLOB' THEN 'BINARY' ELSE {_KIND_OF} END")
_INTEGER, _NUMBERS = ("INTEGER",), ("INTEGER", "DECIMAL", "NUMBER", "DOUBLE")
_DECIMALS = ("INTEGER", "DECIMAL", "NUMBER")
# IS_<type>: the kinds that answer TRUE (Snowflake's IS_ pages).
_IS_KINDS = {"IS_INTEGER": _INTEGER, "IS_DECIMAL": _DECIMALS, "IS_DOUBLE": _NUMBERS, "IS_REAL": _NUMBERS,
             "IS_BOOLEAN": ("BOOLEAN",), "IS_CHAR": ("VARCHAR",), "IS_VARCHAR": ("VARCHAR",),
             "IS_ARRAY": ("ARRAY",), "IS_OBJECT": ("OBJECT",), "IS_BINARY": ("BINARY",), "IS_DATE": ("DATE",),
             "IS_DATE_VALUE": ("DATE",), "IS_TIME": ("TIME",), "IS_TIMESTAMP_NTZ": ("TIMESTAMP_NTZ",)}
# AS_<type>: the kinds it returns and the DuckDB type it returns them as (None: the VARIANT itself).
_AS_KINDS: dict[str, tuple[tuple[str, ...], str | None]] = {
    "AS_INTEGER": (_INTEGER, "DECIMAL(38, 0)"), "AS_DOUBLE": (_NUMBERS, "DOUBLE"), "AS_REAL": (_NUMBERS, "DOUBLE"),
    "AS_CHAR": (("VARCHAR",), "VARCHAR"), "AS_VARCHAR": (("VARCHAR",), "VARCHAR"),
    "AS_BOOLEAN": (("BOOLEAN",), "BOOLEAN"), "AS_ARRAY": (("ARRAY",), None), "AS_OBJECT": (("OBJECT",), None), "AS_BINARY": (("BINARY",), "BLOB"),
    "AS_DATE": (("DATE",), "DATE"), "AS_TIME": (("TIME",), "TIME"), "AS_TIMESTAMP_NTZ": (("TIMESTAMP_NTZ",), "TIMESTAMP"),
    "AS_DECIMAL": (_DECIMALS, "DECIMAL"), "AS_NUMBER": (_DECIMALS, "DECIMAL")}
_DECIMAL_FAMILY = frozenset({"IS_DECIMAL", "AS_DECIMAL", "AS_NUMBER"})


def _with_value(template: str, value: exp.Expression) -> exp.Expr:
    """``template`` (DuckDB SQL) applied to ``value``: __sf_v is a lambda's parameter, so the value is worked
    out once a row however often the template names it."""
    if "__sf_v_text" in template and isinstance(value, exp.ParseJSON):  # PARSE_JSON's text too, read once
        template = f"list_transform([__sf_text], lambda __sf_v_text: {template})[1]"
    tree = sqlglot.parse_one(f"list_transform([__sf_arg], lambda __sf_v: {template})[1]", read="duckdb")
    for column in list(tree.find_all(exp.Column)):
        if column.name == "__sf_arg" and not column.table:
            column.replace(value.copy())
        elif column.name == "__sf_text" and not column.table and isinstance(value, exp.ParseJSON):
            column.replace(value.this.copy())
    return tree


def _decimal_type(name: str, args: list[exp.Expression]) -> str:
    """DECIMAL(p, s) for AS_DECIMAL(v [, p [, s]]); Snowflake's defaults are 38 and 0."""
    sizes = []
    for a in args:
        if not (isinstance(a, exp.Literal) and not a.is_string and a.name.isdigit()):
            raise _Untranslatable(_refuse("SFX-011", f"{name} with a computed precision or scale",
                                          "Precision and scale are rewritten only when they are numbers.",
                                          f"{_DOCS}/functions/as_decimal-number"))
        sizes.append(int(a.name))
    precision, scale = (sizes + [38, 0][len(sizes):])[:2]
    if not 1 <= precision <= 38 or not 0 <= scale <= precision:
        raise _Untranslatable(_refuse("SFX-011", f"{name} precision and scale",
                                      "Precision is 1 to 38 and scale 0 to the precision.",
                                      f"{_DOCS}/functions/as_decimal-number"))
    return f"DECIMAL({precision}, {scale})"


def _rewrite_variant_types(statement: exp.Expression) -> None:
    """SFX-011: IS_<type> and AS_<type> test and read a VARIANT's type as Snowflake names it (_KIND)."""
    # Innermost first: a call inside another's argument is rewritten before that argument is copied.
    for node in reversed(list(statement.find_all(exp.Anonymous))):
        name = str(node.this).upper()
        if name not in _IS_KINDS and name not in _AS_KINDS:
            continue
        args = list(node.expressions)
        if not args or (name not in ("AS_DECIMAL", "AS_NUMBER") and len(args) != 1) or len(args) > 3:
            raise _Untranslatable(_refuse("SFX-011", name, f"{name} takes one VARIANT"
                                          + (" and an optional precision and scale." if name.startswith("AS_D")
                                             or name == "AS_NUMBER" else "."), f"{_DOCS}/functions/is"))
        value = args[0]
        kind = _decimal_kind(value) if name in _DECIMAL_FAMILY else _KIND
        if name in _IS_KINDS:
            kinds = ", ".join(f"'{k}'" for k in _IS_KINDS[name])
            node.replace(_with_value(f"(({kind}) IN ({kinds}))", value))
            continue
        kinds_t, to = _AS_KINDS[name]
        if to == "DECIMAL":
            to = _decimal_type(name, args[1:])
        kinds = ", ".join(f"'{k}'" for k in kinds_t)
        read = "__sf_v" if to is None else f"CAST(CAST(__sf_v AS VARIANT) AS {to})"
        node.replace(_with_value(f"(CASE WHEN ({kind}) IN ({kinds}) THEN {read} END)", value))


def _decimal_kind(value: exp.Expression) -> str:
    """_KIND for IS_DECIMAL, AS_DECIMAL and AS_NUMBER, where a JSON number with a fraction or exponent (NUMBER)
    is DECIMAL or DOUBLE in Snowflake by how it was written: worked out from the text of a path into PARSE_JSON
    of text in the query, or of PARSE_JSON's own text when the value is PARSE_JSON(...); otherwise the query
    stops at such a value (SFN-072)."""
    known = _typeof_of_literal_path(value)
    if known is not _NOT_KNOWN:
        return f"CASE WHEN ({_KIND}) = 'NUMBER' THEN {_quoted(known) if known else 'NULL'} ELSE ({_KIND}) END"
    if isinstance(value, exp.ParseJSON):  # the text is PARSE_JSON's own argument, read once by the lambda
        return f"CASE WHEN ({_KIND}) = 'NUMBER' THEN {_written_number_kind('__sf_v_text')} ELSE ({_KIND}) END"
    return f"CASE WHEN ({_KIND}) = 'NUMBER' THEN {_stop_sql(_JSON_FRACTION)} ELSE ({_KIND}) END"
_TEXT_TYPES = {exp.DataType.Type.TEXT, exp.DataType.Type.VARCHAR, exp.DataType.Type.CHAR,
               exp.DataType.Type.NVARCHAR, exp.DataType.Type.NCHAR}


def _is_json(node: exp.Expression) -> bool:
    return node.type is not None and node.type.this == exp.DataType.Type.JSON


def _json_valued(node: exp.Expression) -> bool:
    """Is ``node`` DuckDB JSON whatever the data: a path (v:a, which becomes ->), PARSE_JSON, a column or
    bracket that _type_values found JSON, or [...] on one of those, maybe in parentheses?"""
    while isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, (exp.JSONExtract, exp.ParseJSON, exp.StripNullValue)) or _is_json(node):
        return True
    if isinstance(node, exp.GetExtract) and isinstance(node.expression, exp.Literal) and node.expression.is_string:
        return True  # GET(object, 'key') is JSON; GET(array, 0) is the list's element
    # [...] or .name on one of those: v[0].name[1] reads the JSON all along, as Snowflake's path does
    return isinstance(node, (exp.Bracket, exp.Dot)) and _json_valued(node.this)


def _json_text(value: exp.Expression, to: exp.DataType) -> exp.Expression:
    """CAST(value AS to) for a JSON ``value``: a JSON string unquoted, JSON null as SQL NULL (Snowflake's
    "To convert a JSON null value to a SQL NULL value, cast it as a string"), anything else as before."""
    def kind_is(name: str) -> exp.Expression:
        return exp.EQ(this=exp.Anonymous(this="json_type", expressions=[value.copy()]),
                      expression=exp.Literal.string(name))
    text = exp.JSONExtractScalar(this=value.copy(), expression=exp.Literal.string("$"))
    case = exp.Case().when(kind_is("VARCHAR"), text).when(kind_is("NULL"), exp.Null())
    return exp.Cast(this=case.else_(exp.Cast(this=value.copy(), to=to.copy())), to=to.copy())


def _rewrite_json_text(statement: exp.Expression) -> None:
    """SFX-012: v:a::string is the string itself in Snowflake ('Pine'), where DuckDB's cast of JSON to text
    keeps the JSON quotes ('"Pine"'), and JSON null cast to text is SQL NULL. Numbers, objects and arrays
    are cast as before."""
    _variant_comparisons(statement)  # first, so a cast of GREATEST's or MAX's VARIANT is read as one (WR-334)
    _variant_extremes(statement)
    _variant_orderings(statement)
    for node in list(statement.find_all(exp.Cast)):
        if node.to.this in _TEXT_TYPES and _json_valued(node.this):
            node.replace(_json_text(node.this, node.to))
    for to_char in list(statement.find_all(exp.ToChar)):
        if to_char.args.get("format") is None and _json_valued(to_char.this):
            to_char.replace(_json_text(to_char.this, exp.DataType.build("VARCHAR")))
    # WR-333: v:a BETWEEN v:b AND v:c (PARSE_IP's range lookups) became j -> '$.a' BETWEEN j -> '$.b' AND ..., which
    # DuckDB doesn't parse; each path is put in brackets
    for between in list(statement.find_all(exp.Between)):
        for key in ("this", "low", "high"):
            part = between.args.get(key)
            if isinstance(part, (exp.JSONExtract, exp.JSONExtractScalar)):
                part.replace(exp.Paren(this=part.copy()))
    # ARRAY_AGG(v:a) is written with FILTER (WHERE j -> '$.a' IS NOT NULL), which DuckDB reads as j -> ('$.a' IS NOT
    # NULL) and stops; the path is put in brackets there too
    for agg in reversed(list(statement.find_all(exp.ArrayAgg))):
        if isinstance(agg.this, (exp.JSONExtract, exp.JSONExtractScalar)):
            agg.this.replace(exp.Paren(this=agg.this.copy()))
        _write_null_filter(agg)
    for within in list(statement.find_all(exp.In)):  # v:h IN ('a', 'b') is v:h = 'a' OR v:h = 'b'
        if _json_valued(within.this):
            for item in within.expressions:
                if isinstance(item, exp.Literal) and item.is_string:
                    item.replace(exp.Anonymous(this="to_json", expressions=[item.copy()]))


# WR-334: what a VARIANT value is, for comparing it: a number, a string, a boolean, JSON null or an array/object
def _variant_kind(value: str) -> str:
    return (f"CASE json_type({value}) WHEN 'BIGINT' THEN 'i' WHEN 'UBIGINT' THEN 'i' WHEN 'HUGEINT' THEN 'i' "
            f"WHEN 'DOUBLE' THEN 'n' WHEN 'VARCHAR' THEN 's' WHEN 'BOOLEAN' THEN 'b' WHEN 'NULL' THEN 'z' "
            "WHEN 'ARRAY' THEN 'c' WHEN 'OBJECT' THEN 'c' END")  # SQL NULL has no kind


_MIXED = _refuse("SFN-086", "VARIANT values of different types compared", (
    "Snowflake documents no order between a VARIANT number, string, boolean, null, array or object, so <, >, "
    "BETWEEN, GREATEST, LEAST, MIN, MAX and ORDER BY of VARIANT values of different types (or of arrays and objects) "
    "stop here. Cast both sides to one type to compare them (v:a::NUMBER > 5)."))


def _variant_order(a: str, b: str, equality: bool) -> str:
    """-1, 0 or 1 as VARIANT ``a`` is below, equal to or above ``b``, Snowflake-style (WR-334): numbers as numbers
    (10 > 9, 10 = 10.0), strings by their text, booleans false before true, JSON null equal to itself; NULL when
    either is SQL NULL. Values of different kinds, or arrays and objects, stop by name (SFN-086); for = and <>
    (``equality``) they are unequal, and arrays or objects equal when their JSON is."""
    ka, kb = "__sf_k.x", "__sf_k.y"  # each kind worked out once, as _bind does for the values
    def sign(x: str, y: str) -> str:
        return f"(CASE WHEN {x} < {y} THEN -1 WHEN {x} > {y} THEN 1 ELSE 0 END)"
    other = (f"CASE WHEN CAST({a} AS VARCHAR) = CAST({b} AS VARCHAR) THEN 0 ELSE 1 END" if equality
             else f"CAST({_stop_sql(_MIXED)} AS INTEGER)")
    return (f"list_extract(list_transform([{{'x': {_variant_kind(a)}, 'y': {_variant_kind(b)}}}], __sf_k -> "
            f"CASE WHEN {a} IS NULL OR {b} IS NULL THEN NULL "
            f"WHEN {ka} IN ('i', 'n') AND {kb} IN ('i', 'n') THEN CASE WHEN {ka} = 'i' AND {kb} = 'i' "
            f"THEN {sign(f'CAST({a} AS HUGEINT)', f'CAST({b} AS HUGEINT)')} "
            f"ELSE {sign(f'CAST({a} AS DOUBLE)', f'CAST({b} AS DOUBLE)')} END "
            f"WHEN {ka} <> {kb} OR {ka} = 'c' THEN {other} "
            f"WHEN {ka} = 's' THEN {sign(f'({a} ->> {_ROOT})', f'({b} ->> {_ROOT})')} "
            f"WHEN {ka} = 'b' THEN {sign(f'CAST({a} AS BOOLEAN)', f'CAST({b} AS BOOLEAN)')} "
            "ELSE 0 END), 1)")  # two JSON nulls


_ROOT = "'$'"
_COMPARISONS: dict[type[exp.Expression], str] = {exp.EQ: "=", exp.NEQ: "<>", exp.LT: "<", exp.LTE: "<=",
                                                   exp.GT: ">", exp.GTE: ">="}


def _as_variant(node: exp.Expression) -> exp.Expression | None:
    """``node`` as a VARIANT to compare, or None when it isn't one: a VARIANT itself, or a number, text or boolean
    literal, which Snowflake makes a VARIANT to compare with one."""
    if _json_valued(node):
        return node  # the caller puts it in place of the call it came from, so it isn't copied
    if isinstance(node, exp.Literal) or isinstance(node, exp.Boolean):
        return exp.Anonymous(this="to_json", expressions=[node.copy()])
    if isinstance(node, exp.Neg) and isinstance(node.this, exp.Literal) and not node.this.is_string:
        return exp.Anonymous(this="to_json", expressions=[node.copy()])
    return None


def _variant_comparisons(statement: exp.Expression) -> None:
    """WR-334: =, <>, <, <=, >, >=, BETWEEN, GREATEST and LEAST of VARIANT values compare them as Snowflake does
    (_variant_order), where DuckDB compared their JSON text (10 < 9) or stopped on a cast. A side that isn't a
    VARIANT must be a literal for this (v:a > 5, v:h = 'x'); a column of another type is left to DuckDB's cast."""
    from .sql import _with_args
    # innermost first (find_all goes outside in): an outer call then takes its inner calls already rewritten, where it
    # took copies of them that a later rewrite of GREATEST repeated at every level
    for compare in reversed(list(statement.find_all(*_COMPARISONS))):
        left, right = compare.this, compare.expression
        if not (_json_valued(left) or _json_valued(right)):
            continue
        a, b = _as_variant(left), _as_variant(right)
        if a is None or b is None:
            continue
        sides: list[exp.Expression] = [a, b]
        equality = isinstance(compare, (exp.EQ, exp.NEQ))
        order = _with_args(_bind(["a", "b"], _variant_order("__sf_a.a", "__sf_a.b", equality)), sides,
                           copy=False)
        compare.replace(exp.Paren(this=_compare_zero(order, _COMPARISONS[type(compare)])))
    for between in reversed(list(statement.find_all(exp.Between))):
        parts = [between.this, between.args.get("low"), between.args.get("high")]
        if not any(p is not None and _json_valued(p) for p in parts):
            continue
        a, low, high = (_as_variant(p) if p is not None else None for p in parts)
        if a is None or low is None or high is None:
            continue
        body = (f"({_variant_order('__sf_a.a', '__sf_a.l', False)}) >= 0 AND "
                f"({_variant_order('__sf_a.a', '__sf_a.h', False)}) <= 0")
        between.replace(exp.Paren(this=_with_args(_bind(["a", "l", "h"], body), [a, low, high], copy=False)))
    for call in reversed(list(statement.find_all(exp.Greatest, exp.Least))):
        keep = ">=" if isinstance(call, exp.Greatest) else "<="
        values = [call.this, *call.expressions]
        if not any(_json_valued(v) for v in values):
            continue
        variants = [v for v in (_as_variant(v) for v in values) if v is not None]
        if len(variants) != len(values):
            continue
        # one list of the values, folded left to right with one comparison (a nest of one per value grew with the
        # count and hit the depth cap at 100); GREATEST and LEAST are NULL when any argument is
        pick = (f"CASE WHEN {_bind_list_has_null('__sf_a.l')} THEN NULL ELSE list_reduce(__sf_a.l, "
                f"(__sf_p, __sf_q) -> CASE WHEN ({_variant_order('__sf_p', '__sf_q', False)}) {keep} 0 "
                "THEN __sf_p ELSE __sf_q END) END")
        best = _with_args(_bind(["l"], pick), [exp.Array(expressions=variants)], copy=False)
        best.type = exp.DataType.build("JSON")
        call.replace(best)


def _bind_list_has_null(values: str) -> str:
    return f"len(list_filter({values}, __sf_x -> __sf_x IS NULL)) > 0"


def _variant_extremes(statement: exp.Expression) -> None:
    """WR-334: MIN and MAX of VARIANT values pick the least or greatest as _variant_order does (numbers as numbers,
    strings by text, false before true), where DuckDB picked by JSON text (MAX of 10, 9 and 100 was 9). A group
    that mixes types, or holds arrays or objects, stops by name (SFN-086); SQL NULLs are left out as before."""
    for kind, pick in ((exp.Max, "arg_max"), (exp.Min, "arg_min")):
        for agg in list(statement.find_all(kind)):
            if agg.expressions or not _json_valued(agg.this):
                continue  # MAX(a, b) is GREATEST's spelling in some dialects; not a VARIANT aggregate
            if isinstance(agg.parent, (exp.Window, exp.Filter)):
                raise _Untranslatable(_refuse("SFX-087", f"{kind.__name__.upper()} of a VARIANT over a window or "
                                              "with FILTER", "only the plain aggregate is rewritten.",
                                              f"{_DOCS}/functions/{kind.__name__.lower()}"))
            # one sort key per row, made once from the value: its kind and its value as a number, text and boolean.
            # Each row's key is read 4 times below; reading the value itself at every use made a nest of GREATEST
            # inside MAX many times larger. In one group all keys are of one kind, so the key orders them.
            kinds = f"CASE WHEN {_variant_kind('__sf_x')} IN ('i', 'n') THEN 'n' ELSE {_variant_kind('__sf_x')} END"
            key = (f"list_extract(list_transform([fj_arg0], __sf_x -> CASE WHEN __sf_x IS NULL THEN NULL ELSE "
                   f"{{'g': {kinds}, 'd': TRY_CAST(__sf_x AS DOUBLE), 's': __sf_x ->> {_ROOT}, "
                   "'b': TRY_CAST(__sf_x AS BOOLEAN), 'v': __sf_x} END), 1)")
            body = (f"CASE WHEN count(DISTINCT ({key}).g) > 1 OR max(({key}).g) = 'c' "
                    f"THEN CAST({_stop_sql(_MIXED)} AS JSON) ELSE {pick}(({key}).v, {key}) END")
            from .sql import _with_args
            out = _with_args(body, [agg.this], copy=False)
            out.type = exp.DataType.build("JSON")
            agg.replace(exp.Paren(this=out))


def _variant_orderings(statement: exp.Expression) -> None:
    """WR-334: ORDER BY a VARIANT orders numbers as numbers and strings by their text, as Snowflake does, where
    DuckDB ordered the JSON text (10, 100, 9). The value becomes three keys (its number, its text, its boolean) with
    the same direction and NULLS placement. Values of different types, or arrays and objects, stop by name
    (SFN-086): a window over the query's rows checks it, or, in WITHIN GROUP, a count over the group. ORDER BY a
    VARIANT inside OVER (...) is refused by name, and so is one in SELECT DISTINCT, where DuckDB orders only by
    the select list."""
    from .sql import _with_args
    for ordered in reversed(list(statement.find_all(exp.Ordered))):  # innermost first, as _variant_comparisons
        order = ordered.parent
        holder = order.parent if isinstance(order, exp.Order) else None
        if (isinstance(holder, exp.Select) and isinstance(ordered.this, exp.Literal) and not ordered.this.is_string
                and ordered.this.name.isdigit() and 0 < int(ordered.this.name) <= len(holder.expressions)):
            chosen = holder.expressions[int(ordered.this.name) - 1]  # ORDER BY 1: the first select item
            if _json_valued(chosen.unalias()) or _is_json(ordered.this):  # typed from the item it names
                ordered.set("this", exp.column(chosen.alias) if chosen.alias else chosen.unalias().copy())
                ordered.this.type = exp.DataType.build("JSON")
        if isinstance(holder, exp.Select) and isinstance(ordered.this, exp.Column) and not ordered.this.table:
            named = next((item for item in holder.expressions if isinstance(item, exp.Alias)
                          and item.alias.lower() == ordered.this.name.lower()), None)
            if named is not None and _json_valued(named.this):  # ORDER BY x, for SELECT v:a AS x
                ordered.set("this", named.this.copy())
        if isinstance(holder, (exp.Subquery, exp.Union, exp.Intersect, exp.Except)) and order is not None \
                and _orders_a_variant_output(holder, ordered.this):
            raise _Untranslatable(_refuse("SFX-087", "ORDER BY a VARIANT of a query in brackets or of UNION",
                                          "only a query's own ORDER BY and WITHIN GROUP are rewritten.",
                                          f"{_DOCS}/constructs/order-by"))
        if order is None or not _json_valued(ordered.this):
            continue
        if holder is not None and not isinstance(holder, (exp.Select, exp.Window, exp.WithinGroup)):
            holder = ordered.find_ancestor(exp.WithinGroup, exp.AggFunc, exp.Select)  # LISTAGG's own ORDER BY
        if isinstance(order, exp.Window) or isinstance(holder, exp.Window):
            raise _Untranslatable(_refuse("SFX-087", "ORDER BY a VARIANT in a window",
                                          "only ORDER BY of a query or of WITHIN GROUP is rewritten.",
                                          f"{_DOCS}/constructs/order-by"))
        if isinstance(holder, exp.Select) and holder.args.get("distinct"):
            raise _Untranslatable(_refuse("SFX-087", "ORDER BY a VARIANT with SELECT DISTINCT",
                                          "DuckDB orders a DISTINCT query only by its select list.",
                                          f"{_DOCS}/constructs/order-by"))
        value = ordered.this
        group = (f"(CASE WHEN {_variant_kind('fj_arg0')} IN ('i', 'n') THEN 'n' "
                 f"ELSE {_variant_kind('fj_arg0')} END)")
        # each key only for its own kind: a VARIANT string "10" sorts as text, not as the number 10
        keys = [_with_args("CASE WHEN json_type(fj_arg0) IN ('BIGINT', 'UBIGINT', 'HUGEINT', 'DOUBLE') "
                           "THEN TRY_CAST(fj_arg0 AS DOUBLE) END", [value.copy()]),
                _with_args(f"CASE WHEN json_type(fj_arg0) = 'VARCHAR' THEN (fj_arg0 ->> {_ROOT}) END", [value.copy()]),
                _with_args("CASE WHEN json_type(fj_arg0) = 'BOOLEAN' THEN TRY_CAST(fj_arg0 AS BOOLEAN) END",
                           [value.copy()])]
        position = order.expressions.index(ordered)
        flags = {"desc": ordered.args.get("desc"), "nulls_first": ordered.args.get("nulls_first")}
        replacement = [exp.Ordered(this=key, **flags) for key in keys]
        order.set("expressions", order.expressions[:position] + replacement + order.expressions[position + 1:])
        if isinstance(holder, (exp.WithinGroup, exp.AggFunc)):
            guard = _with_args(f"count(DISTINCT {group}) > 1 OR max({group}) = 'c'", [value.copy()])
            checked = exp.Case(ifs=[exp.If(this=guard, true=exp.maybe_parse(_stop_sql(_MIXED)))])
            holder.replace(checked)
            checked.set("default", holder)  # the aggregate itself, so a second VARIANT key in it is still found
        elif isinstance(holder, exp.Select):
            guard = _with_args(f"CASE WHEN count(DISTINCT {group}) OVER () > 1 OR max({group}) OVER () = 'c' THEN "
                               f"{_stop_sql(_MIXED)} END", [value.copy()])
            # NULL on every row unless the values mix types, so it doesn't change the order
            order.set("expressions", [exp.Ordered(this=guard), *order.expressions])


def _write_null_filter(agg: exp.ArrayAgg) -> None:
    """ARRAY_AGG leaves out NULLs in Snowflake, so sqlglot writes FILTER (WHERE x IS NOT NULL) for DuckDB, but it
    does so by writing the whole aggregate's SQL again, at every level of a nest of them: 5 nested ARRAY_AGG ...
    WITHIN GROUP took minutes to write. A FILTER also repeats the value, so a value holding a subquery with the
    next ARRAY_AGG doubled per level. The NULLs are taken out of the list afterwards instead, with the value
    written once, and sqlglot's FILTER is turned off. Only a value that reads a column, as sqlglot does. No rows
    at all give an empty array, as in Snowflake."""
    if not agg.args.get("nulls_excluded"):
        return
    value = agg.this.this if isinstance(agg.this, exp.Order) else agg.this
    if isinstance(value, exp.Distinct):
        if len(value.expressions) != 1:
            return  # left to sqlglot
        value = value.expressions[0]
    agg.set("nulls_excluded", None)
    whole: exp.Expression = agg  # with its WITHIN GROUP, FILTER and OVER
    while isinstance(whole.parent, (exp.WithinGroup, exp.Filter, exp.Window)) and whole.parent.this is whole:
        whole = whole.parent
    # WR-340: no rows (or none in the window's frame) give an empty array in Snowflake, where DuckDB's gives NULL
    template = ("coalesce(list_filter(fj_arg0, __sf_e -> __sf_e IS NOT NULL), [])" if value.find(exp.Column)
                else "coalesce(fj_arg0, [])")
    from .sql import _with_args
    spot = exp.null()
    kept = _with_args(template, [spot], copy=False)
    whole.replace(kept)
    spot.replace(whole)  # the node itself, not a copy: a copy would leave a nested ARRAY_AGG unseen


def _orders_a_variant_output(holder: exp.Expression, key: exp.Expression) -> bool:
    """Whether ``key`` (a position or a name), ordering a query in brackets or a UNION, names a VARIANT output of
    its first SELECT."""
    first = holder.this
    while isinstance(first, (exp.Subquery, exp.Union, exp.Intersect, exp.Except)):
        first = first.this
    if not isinstance(first, exp.Select):
        return False
    items = first.expressions
    if isinstance(key, exp.Literal) and not key.is_string and key.name.isdigit():
        picked = items[int(key.name) - 1] if 0 < int(key.name) <= len(items) else None
    elif isinstance(key, exp.Column):
        picked = next((item for item in items if item.alias_or_name.lower() == key.name.lower()), None)
    else:
        return _json_valued(key)
    return picked is not None and _json_valued(picked.unalias())


def _compare_zero(order: exp.Expression, operator: str) -> exp.Expression:
    zero = exp.Literal.number(0)
    return cast(exp.Expression, {"=": exp.EQ, "<>": exp.NEQ, "<": exp.LT, "<=": exp.LTE, ">": exp.GT, ">=": exp.GTE}[operator](
        this=exp.Paren(this=order), expression=zero))


def _type_values(statement: exp.Expression, written: set[int] | None = None) -> bool:
    """SFX-012 and SFX-013 need to know which values are JSON. sqlglot's type inference, run on a qualified
    copy so the SQL itself isn't changed, tells a column read from PARSE_JSON (in a subquery or WITH) or
    an integer column; the types found are copied onto the same nodes here.

    SFX-013: [i] is 0-based in Snowflake, on an ARRAY and on JSON alike. DuckDB's JSON is 0-based too but
    its lists are 1-based, and sqlglot adds 1 only when it can tell the value is a list and the index an
    integer (a column it can't type is taken for a list). So v[0] stays [0] on JSON, and l[i] becomes
    l[i + 1] on a list.

    True when a [...] is on a value whose type isn't known (a table's column): SFD-009. A string key
    raises it only under a cast to text, since v['a'] alone is right on JSON and on a MAP. Only the
    [...] the user wrote count (``written``, their ids), not ones an earlier rewrite made."""
    kinds = (exp.Bracket, exp.Cast, exp.ToChar, exp.Max, exp.Min, exp.Ordered)  # VARIANT MIN, MAX, ORDER BY
    mine = [n for n in statement.find_all(*kinds)]
    if not mine:
        return False
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify
    try:
        typed = annotate_types(qualify(statement.copy(), dialect="snowflake", validate_qualify_columns=False,
                                       identify=False), dialect="snowflake")
    except (SqlglotError, AssertionError):  # sqlglot's qualify asserts on ORDER BY 1 after a SELECT * (WR-1043)
        return any(isinstance(n, exp.Bracket) and _written(n, written) for n in mine)
    theirs = [n for n in typed.find_all(*kinds)]
    if [type(n) for n in theirs] != [type(n) for n in mine]:
        return any(isinstance(n, exp.Bracket) and _written(n, written) for n in mine)
    unknown = set()
    wanted = (exp.DataType.Type.JSON, exp.DataType.Type.ARRAY)
    for m, t in zip(mine, theirs, strict=True):
        if m.this.type is None and t.this.type is not None and t.this.type.this in wanted:
            m.this.type = t.this.type.copy()
        if isinstance(m, exp.Bracket) and (t.this.type is None or t.this.type.this == exp.DataType.Type.UNKNOWN):
            unknown.add(id(m))
        if isinstance(m, exp.Bracket) and len(m.expressions) == len(t.expressions) == 1 \
                and m.expressions[0].type is None and t.expressions[0].type is not None \
                and t.expressions[0].type.this in exp.DataType.INTEGER_TYPES:
            m.expressions[0].type = t.expressions[0].type.copy()
    for m in reversed(mine):  # v['arr'][0]: [...] on JSON is JSON too, inner first
        if isinstance(m, exp.Bracket) and m.this.type is None and _json_valued(m.this):
            m.this.type = exp.DataType.build("JSON")
    return any(id(m) in unknown and not _json_valued(m.this) and _bracket_may_differ(m)
               for m in mine if isinstance(m, exp.Bracket) and _written(m, written))


def _written(node: exp.Expression, written: set[int] | None) -> bool:
    return written is None or id(node) in written


def _bracket_may_differ(node: exp.Bracket) -> bool:
    """A [...] on a value whose type isn't known: a key that isn't a string (the 0- or 1-based question),
    or any key under a cast to text (the JSON quotes)."""
    if not (len(node.expressions) == 1 and node.expressions[0].is_string):
        return True
    parent = node.parent
    while isinstance(parent, exp.Paren):
        parent = parent.parent
    return (isinstance(parent, exp.Cast) and parent.to.this in _TEXT_TYPES) or \
        (isinstance(parent, exp.ToChar) and parent.args.get("format") is None)


# DuckDB's typeof -> Snowflake's TYPEOF, where the name is the same whatever the value.
_TYPEOF_NAMES = {**{t: "INTEGER" for t in ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UTINYINT",
                                           "USMALLINT", "UINTEGER", "UBIGINT", "UHUGEINT")},
                 "FLOAT": "DOUBLE", "DOUBLE": "DOUBLE", "VARCHAR": "VARCHAR", "BOOLEAN": "BOOLEAN", "DATE": "DATE",
                 "TIME": "TIME", "BLOB": "BINARY",
                 **{t: "TIMESTAMP_NTZ" for t in ("TIMESTAMP", "TIMESTAMP_S", "TIMESTAMP_MS", "TIMESTAMP_NS")}}
_JSON_NAMES = {"NULL": "NULL_VALUE", "BOOLEAN": "BOOLEAN", "VARCHAR": "VARCHAR", "ARRAY": "ARRAY",
               "OBJECT": "OBJECT", "BIGINT": "INTEGER", "UBIGINT": "INTEGER"}
# Types a cast gives whose name is one of _TYPEOF_NAMES (or DECIMAL), so TYPEOF of the cast is exact.
_TYPEOF_KNOWN_CASTS = {exp.DataType.Type.TEXT, exp.DataType.Type.VARCHAR, exp.DataType.Type.CHAR,
                       exp.DataType.Type.NCHAR, exp.DataType.Type.NVARCHAR, exp.DataType.Type.BOOLEAN,
                       exp.DataType.Type.DATE, exp.DataType.Type.TIME, exp.DataType.Type.TIMESTAMP,
                       exp.DataType.Type.TIMESTAMPNTZ, exp.DataType.Type.DATETIME, exp.DataType.Type.DOUBLE,
                       exp.DataType.Type.FLOAT, exp.DataType.Type.TINYINT, exp.DataType.Type.SMALLINT,
                       exp.DataType.Type.INT, exp.DataType.Type.BIGINT, exp.DataType.Type.DECIMAL,
                       exp.DataType.Type.BINARY, exp.DataType.Type.VARBINARY}


_ZONED_FUNCTIONS = {"TO_TIMESTAMP_TZ": "TIMESTAMP_TZ", "TRY_TO_TIMESTAMP_TZ": "TIMESTAMP_TZ",
                    "TO_TIMESTAMP_LTZ": "TIMESTAMP_LTZ", "TRY_TO_TIMESTAMP_LTZ": "TIMESTAMP_LTZ"}


def _zoned_type_name(value: exp.Expression) -> str | None:
    """SFX-009: TIMESTAMP_TZ or TIMESTAMP_LTZ for a value the query plainly makes as one (is_timestamp's
    example: TYPEOF of TO_TIMESTAMP_TZ is TIMESTAMP_TZ and of TO_TIMESTAMP_LTZ is TIMESTAMP_LTZ; CURRENT_TIMESTAMP
    returns TIMESTAMP_LTZ), else None."""
    if isinstance(value, exp.CurrentTimestamp):
        return "TIMESTAMP_LTZ"
    kind = value.to if isinstance(value, (exp.Cast, exp.TryCast)) else \
        value.args.get("target_type") if isinstance(value, exp.StrToTime) else None
    if isinstance(kind, exp.DataType) and kind.this == exp.DataType.Type.TIMESTAMPTZ:
        return "TIMESTAMP_TZ"
    if isinstance(kind, exp.DataType) and kind.this == exp.DataType.Type.TIMESTAMPLTZ:
        return "TIMESTAMP_LTZ"
    if isinstance(value, exp.Anonymous):
        return _ZONED_FUNCTIONS.get(value.name.upper())
    return None


def _typeof_value(node: exp.Typeof) -> exp.Expression:
    """TYPEOF's argument without casts to VARIANT: Snowflake names the value inside, and DuckDB's VARIANT
    (1.5 and later) would hide it."""
    value = node.this
    while isinstance(value, exp.ToVariant) or (isinstance(value, (exp.Cast, exp.TryCast))
                                               and value.to.is_type(exp.DataType.Type.VARIANT)):
        value = value.this
    return value


class _JsonNumber(str):
    """A JSON number as written in the text, so its TYPEOF goes by how it was written."""


_NOT_KNOWN = object()


def _json_type_name(value: Any) -> str:
    """SFX-009's name for a value json.loads read with numbers kept as _JsonNumber."""
    if value is None:
        return "NULL_VALUE"
    if isinstance(value, bool):
        return "BOOLEAN"
    if isinstance(value, _JsonNumber):
        if "e" in value.lower():
            return "DOUBLE"
        whole, _, frac = value.lstrip("-").partition(".")
        if len(whole.lstrip("0")) + len(frac) > 38 or len(frac) > 37:
            return "DOUBLE"
        return "DECIMAL" if "." in value else "INTEGER"
    if isinstance(value, str):
        return "VARCHAR"
    return "ARRAY" if isinstance(value, list) else "OBJECT"


def _not_json(text: str) -> Any:
    raise ValueError(f"{text} isn't JSON")  # json.loads takes NaN and Infinity; Snowflake's PARSE_JSON doesn't


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def _typeof_of_literal_path(value: exp.Expression) -> Any:
    """TYPEOF of a path into PARSE_JSON of text written in the query (PARSE_JSON('{"a": 1.5e2}'):a), worked
    out here from the text as written: None for SQL NULL (no such key or element), or _NOT_KNOWN."""
    if not (isinstance(value, exp.JSONExtract) and isinstance(value.this, exp.ParseJSON)
            and isinstance(value.this.this, exp.Literal) and value.this.this.is_string
            and isinstance(value.expression, exp.JSONPath)):
        return _NOT_KNOWN
    try:
        doc = json.loads(value.this.this.name, parse_float=_JsonNumber, parse_int=_JsonNumber,
                         parse_constant=_not_json, object_pairs_hook=_no_duplicate_keys)
    except ValueError:  # silent-ok: Snowflake's own error comes from the query, as without this rule
        return _NOT_KNOWN
    for part in value.expression.expressions:
        if isinstance(part, exp.JSONPathRoot):
            continue
        if isinstance(part, exp.JSONPathKey) and isinstance(part.this, str):
            found = isinstance(doc, dict) and part.this in doc
            key: Any = part.this
        elif isinstance(part, exp.JSONPathSubscript) and isinstance(part.this, int):
            found = isinstance(doc, list) and 0 <= part.this < len(doc)
            key = part.this
        else:
            return _NOT_KNOWN
        if not found:
            return None  # no such key or element: SQL NULL, as in Snowflake
        doc = doc[key]
    return _json_type_name(doc)


def _typeof_known(node: exp.Typeof) -> bool:
    """True when SFX-009 names the argument's type exactly whatever its value: PARSE_JSON in the same
    call or a path into PARSE_JSON of text in the query, a literal, or a cast to a type Snowflake names
    one way."""
    value = _typeof_value(node)
    if _typeof_of_literal_path(value) is not _NOT_KNOWN:
        return True
    if isinstance(value, (exp.ParseJSON, exp.Literal, exp.Boolean, exp.Null)) or _zoned_type_name(value):
        return True
    return isinstance(value, (exp.Cast, exp.TryCast)) and value.to.this in _TYPEOF_KNOWN_CASTS


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _written_number_kind(text_column: str) -> str:
    """DuckDB SQL naming a JSON number by how its text (``text_column``) was written, as Snowflake's PARSE_JSON
    reads it: with an exponent it's DOUBLE; otherwise INTEGER or DECIMAL while it fits NUMBER (38 digits, 37
    after the point), and DOUBLE when it doesn't."""
    text = f"trim(CAST({text_column} AS VARCHAR))"
    return (f"CASE WHEN regexp_matches({text}, '[eE]') THEN 'DOUBLE' "
            f"WHEN length(ltrim(regexp_extract({text}, '^-?([0-9]+)', 1), '0')) "
            f"+ length(regexp_extract({text}, '\\.([0-9]+)', 1)) > 38 "
            f"OR length(regexp_extract({text}, '\\.([0-9]+)', 1)) > 37 THEN 'DOUBLE' "
            f"WHEN contains({text}, '.') THEN 'DECIMAL' ELSE 'INTEGER' END")


def _rewrite_typeof(statement: exp.Expression) -> None:
    """SFX-009: TYPEOF gives Snowflake's names. A JSON value goes by json_type; a JSON number by how it was
    written, as PARSE_JSON reads it: with an exponent it's DOUBLE; otherwise INTEGER or DECIMAL while it
    fits NUMBER (38 digits, 37 after the point) and DOUBLE when it doesn't. DuckDB writes a parsed double
    again its own way (1.912e2 becomes 191.2), so only PARSE_JSON's own input text tells; any other
    JSON number with a fraction stops the query (SFN-072). Another type goes by DuckDB's typeof;
    one with no single Snowflake name keeps DuckDB's name."""
    for node in list(statement.find_all(exp.Typeof)):
        if node.meta.get(_DUCKDB_TYPEOF):
            continue
        written = node.meta.pop(_WRITTEN_NAMES, False)  # not one a rewrite wrote, which reads DuckDB's name
        value = _typeof_value(node)
        known = _typeof_of_literal_path(value)
        if known is not _NOT_KNOWN:
            node.replace(exp.Literal.string(known) if known else exp.cast(exp.Null(), "VARCHAR"))
            continue
        zoned = _zoned_type_name(value)
        if zoned:
            # the name is the type's; only a NULL (TRY_TO_TIMESTAMP_TZ of bad text) is NULL. The value's offset
            # doesn't change its type, so SFX-071's check is left out here
            value = value.copy()
            for marked in value.find_all(exp.Cast, exp.TryCast):
                marked.meta.pop(_OFFSET_CHECK, None)
            _offset_unspaced(value)
            node.replace(exp.Case(ifs=[exp.If(this=exp.Is(this=value, expression=exp.Null()),
                                               true=exp.cast(exp.Null(), "VARCHAR"))],
                                  default=exp.Literal.string(zoned)))
            continue
        if isinstance(value, exp.ParseJSON):
            # Snowflake's rule on the text as written: DuckDB's JSON() writes doubles again.
            number = _written_number_kind("_kf_t")
        else:
            # Only a whole number keeps its text (DuckDB keeps big integers as written); one with a fraction
            # or an exponent stops the query (SFN-072).
            text = "trim(CAST(_kf_v AS VARCHAR))"
            number = (f"CASE WHEN NOT regexp_full_match({text}, '-?[0-9]+') THEN {_stop_sql(_JSON_FRACTION)} "
                      f"WHEN length(ltrim(ltrim({text}, '-'), '0')) > 38 THEN 'DOUBLE' ELSE 'INTEGER' END")
        # a timestamp with a time zone is TIMESTAMP_TZ or TIMESTAMP_LTZ in Snowflake: which isn't known (SFN-073)
        stop = _stop_sql(_ZONED_TYPEOF) if written else "typeof(_kf_v)"
        zoned_kind = _KIND.replace("'TIMESTAMP_TZ'", _stop_sql(_ZONED_TYPEOF) if written else "'TIMESTAMP_TZ'") \
            .replace("__sf_v", "_kf_v")
        json_case = " ".join(f"WHEN {_quoted(k)} THEN {_quoted(v)}" for k, v in _JSON_NAMES.items())
        type_case = " ".join(f"WHEN {_quoted(k)} THEN {_quoted(v)}" for k, v in _TYPEOF_NAMES.items())
        template = (f"SELECT CASE WHEN _kf_v IS NULL THEN NULL "
                    f"WHEN typeof(_kf_v) = 'JSON' THEN CASE json_type(TRY_CAST(_kf_v AS JSON)) {json_case} "
                    f"ELSE {number} END "
                    # a DuckDB VARIANT, such as an ARRAY column's element (SFX-024), by the value it holds
                    f"WHEN typeof(_kf_v) = 'VARIANT' THEN {zoned_kind} "
                    f"WHEN regexp_full_match(typeof(_kf_v), 'DECIMAL\\([0-9]+,0\\)') THEN 'INTEGER' "
                    f"WHEN typeof(_kf_v) LIKE 'DECIMAL(%' THEN 'DECIMAL' "
                    f"WHEN typeof(_kf_v) LIKE '%[]' THEN 'ARRAY' "
                    f"WHEN typeof(_kf_v) = 'TIMESTAMP WITH TIME ZONE' THEN {stop} "
                    f"ELSE CASE typeof(_kf_v) {type_case} ELSE typeof(_kf_v) END END")
        case = sqlglot.parse_one(template, read="duckdb").expressions[0]
        # The value goes in as a tree, not as text read again (#1252), as in SFX-001.
        for col in list(case.find_all(exp.Column)):
            if col.name == "_kf_v":
                col.replace(value.copy())
            elif col.name == "_kf_t":
                col.replace(value.this.copy())
        node.replace(case)


def _div0_branch(node: exp.Div) -> bool:
    """True for the division inside DIV0 and DIV0NULL as sqlglot reads them (IF(b = 0 ..., 0, a / b)),
    which never runs with a zero divisor."""
    parent, b = node.parent, node.expression
    if not (isinstance(parent, exp.If) and parent.args.get("false") is node):
        return False
    cond = parent.this

    def zero(e: exp.Expression) -> bool:
        return isinstance(e, exp.EQ) and e.this == b and e.expression == exp.Literal.number(0)

    if zero(cond):
        return True
    if isinstance(cond, exp.And):  # DIV0: b = 0 AND NOT a IS NULL
        return zero(cond.this) and isinstance(cond.expression, exp.Not) and cond.expression.this == exp.Is(
            this=node.this.copy(), expression=exp.Null())
    if isinstance(cond, exp.Or):  # DIV0NULL: b = 0 OR b IS NULL
        return zero(cond.this) and cond.expression == exp.Is(this=b.copy(), expression=exp.Null())
    return False


def _nonzero_number(e: exp.Expression) -> bool:
    if not (isinstance(e, exp.Literal) and not e.is_string):
        return False
    try:
        return float(e.name) != 0
    except ValueError:  # silent-ok: not a plain number, so the divisor gets the check
        return False


def _rewrite_division(statement: exp.Expression) -> None:
    """SFX-010: a / b stops with Snowflake's "Division by zero" error when b is 0, where DuckDB gives
    infinity or NULL. A divisor written as a non-zero number is left as it is."""
    for node in list(statement.find_all(exp.Div)):
        divisor = node.expression
        if _div0_branch(node) or _nonzero_number(divisor):
            continue
        check = exp.Case(ifs=[exp.If(this=exp.EQ(this=divisor.copy(), expression=exp.Literal.number(0)),
                                     true=exp.Anonymous(this="ERROR",
                                                        expressions=[exp.Literal.string("Division by zero")]))],
                         default=divisor.copy())
        divisor.replace(check)


# ---------------------------------------------------------------- numbers as text, and text as numbers (WR-272)

_NUMERIC_DOCS = f"{_DOCS}/data-types-numeric"
_FLOAT_KINDS = {exp.DataType.Type.DOUBLE, exp.DataType.Type.FLOAT}
# Snowflake's INT, INTEGER, BIGINT, SMALLINT, TINYINT and BYTEINT are all NUMBER(38, 0) ("Synonymous with NUMBER,
# except that precision and scale can't be specified", data-types-numeric). A cast the query writes to any of them
# is a BIGINT by now (SFX-080, _mark_user_edges), so it holds 64 bits; one another rule writes keeps DuckDB's width.
_WHOLE_RANGES = {exp.DataType.Type.TINYINT: ("TINYINT", 2 ** 7), exp.DataType.Type.SMALLINT: ("SMALLINT", 2 ** 15),
                 exp.DataType.Type.INT: ("INTEGER", 2 ** 31), exp.DataType.Type.BIGINT: ("BIGINT", 2 ** 63)}
_FLOAT_FUNCTIONS = (exp.ToDouble, exp.Sqrt, exp.Exp, exp.Ln, exp.Pow)
_JSONISH = (exp.JSONExtract, exp.JSONExtractScalar, exp.Bracket, exp.ParseJSON)

_INT_RANGE = _refuse(
    "SFN-036", "A whole number past 64 bits",
    "In Snowflake, INT, INTEGER, BIGINT, SMALLINT, TINYINT and BYTEINT are all NUMBER(38, 0) and hold 38 digits. Here "
    "they are 64-bit whole numbers (BIGINT), so the query stopped at a value past -9223372036854775808 to "
    "9223372036854775807 and nothing after it ran. Cast to NUMBER (or NUMBER(38, 0)) instead.",
    _NUMERIC_DOCS)
_FORMAT_OVERFLOW = _refuse(
    "SFN-037", "A number with more digits than its format",
    "When a number has more digits before the point than the format has places, Snowflake prints it as #. The query "
    "stopped at that value and nothing after it ran. Give the format more 9s or 0s.", f"{_DOCS}/sql-format-models")


def _floaty(node: exp.Expr | None) -> bool:
    """Whether ``node`` is plainly a FLOAT: a cast to FLOAT, DOUBLE or REAL, TO_DOUBLE, a function Snowflake
    answers with a FLOAT (SQRT, EXP, LN, POWER), a number written with an exponent, or arithmetic with one."""
    if isinstance(node, (exp.Cast, exp.TryCast)):
        return node.to.this in _FLOAT_KINDS
    if isinstance(node, exp.Literal):
        return not node.is_string and "e" in node.name.lower()
    if isinstance(node, (exp.Paren, exp.Neg)):
        return _floaty(node.this)
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        return (_floaty(node.this) and (_floaty(node.expression) or _fixed(node.expression) is not None)) or \
            (_floaty(node.expression) and _fixed(node.this) is not None)
    return isinstance(node, _FLOAT_FUNCTIONS)


def _fixed(node: exp.Expr | None) -> tuple[int, int] | None:
    """The NUMBER(precision, scale) Snowflake gives ``node``, when the statement shows it: a number written in
    the query, a cast to NUMBER or a whole-number type, and +, -, * and / of those, by the rules of
    https://docs.snowflake.com/en/sql-reference/operators-arithmetic ("Scale and precision in arithmetic
    operations"). A NUMBER column of a table the session knows counts too (WR-1172). None for anything else (a
    column of unknown type, a FLOAT, a function)."""
    if node is not None and _NUMBER_SHAPE in node.meta:  # a known column, or a read-once name (_once)
        return node.meta[_NUMBER_SHAPE]
    if isinstance(node, exp.Column):
        return None
    if isinstance(node, (exp.Nullif, exp.Abs)):  # WR-1176: the first argument's NUMBER type
        return _fixed(node.this)
    if isinstance(node, (exp.Coalesce, exp.Greatest, exp.Least, exp.If, exp.Case, exp.Mod)):
        # WR-1177: one NUMBER type for every branch (and MOD's two arguments), with the largest scale
        shapes = [_fixed(branch) for branch in _branches(node)]
        known = [shape for shape in shapes if shape is not None]
        if not known or len(known) != len(shapes):
            return None
        scale = max(shape[1] for shape in known)
        return min(max(shape[0] - shape[1] for shape in known) + scale, 38), scale
    if isinstance(node, (exp.Round, exp.Ceil, exp.Floor, exp.Trunc)):  # WR-1175: NUMBER(38, the places kept)
        inner, places = _fixed(node.this), node.args.get("decimals")
        if inner is None:
            return None
        if places is None:
            return 38, 0
        kept = _literal_whole(places)
        return None if kept is None else (38, max(0, min(kept, inner[1])))
    if isinstance(node, exp.Literal):
        if node.is_string or not re.fullmatch(r"\d+(\.\d*)?|\.\d+", node.name):
            return None
        whole, _, fraction = node.name.partition(".")
        lead = len(whole.lstrip("0"))
        if lead + len(fraction) > 38:  # past any NUMBER: left to DuckDB, not rewritten
            return None
        return max(lead + len(fraction), 1), len(fraction)
    if isinstance(node, (exp.Paren, exp.Neg)):
        return _fixed(node.this)
    if isinstance(node, (exp.Cast, exp.TryCast)):
        if node.to.this in _WHOLE_RANGES:
            return 38, 0
        if node.to.this != exp.DataType.Type.DECIMAL:
            return None
        params = [p.this for p in node.to.expressions]
        if len(params) > 2 or not all(isinstance(p, exp.Literal) and p.name.isdigit() and len(p.name) <= 3
                                      for p in params):
            return None
        sizes = [int(p.name) for p in params] + [38, 0][len(params):]
        # data-types-numeric: precision 1 to 38, scale 0 to the precision. Anything else isn't a NUMBER
        # Snowflake would make, so nothing is rewritten (and no power of ten is built from it).
        if not (1 <= sizes[0] <= 38 and 0 <= sizes[1] <= sizes[0]):
            return None
        return sizes[0], sizes[1]
    if not isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        return None
    left, right = _fixed(node.this), _fixed(node.expression)
    if left is None or right is None:
        return None
    (p1, s1), (p2, s2) = left, right
    l1, l2 = p1 - s1, p2 - s2
    if isinstance(node, exp.Mul):  # L = L1 + L2; S = S1 + S2, but no more than 12 unless an input's is
        lead, scale = l1 + l2, min(s1 + s2, max(s1, s2, 12))
    elif isinstance(node, exp.Div):  # L = L1 + S2; S = S1 + 6, but no more than 12 unless the numerator's is
        lead, scale = l1 + s2, max(s1, min(s1 + 6, 12))
    else:  # + and -: L = max(L1, L2) + 1; S = max(S1, S2)
        lead, scale = max(l1, l2) + 1, max(s1, s2)
    return min(38, max(lead + scale, 1)), scale


def _divided(node: exp.Div, scale: int, precision: int, s1: int, s2: int, paired: bool = False) -> exp.Expr:
    """a / b as Snowflake works out NUMBER division: "Snowflake rounds the output (rather than truncating
    the output)" to the scale, here half away from zero, in whole numbers (HUGEINT) so no digit is lost.
    a and b are read once each. A zero divisor stops with Snowflake's "Division by zero" (SFX-010), except
    inside DIV0 and DIV0NULL, which give 0 first. ``paired`` reads both from one list first, for aggregates
    (AVG, WR-1173): DuckDB 2.0 stops with an internal error at an aggregate of a lambda inside a nested lambda's
    list."""
    from .sql import _from_template
    numerator = (f"CAST(CAST({{0}} AS DECIMAL(38, {s1})) * {10 ** s1} AS HUGEINT) * "
                 f"CAST({10 ** (scale + s2 - s1)} AS HUGEINT)")
    denominator = f"CAST(CAST({{1}} AS DECIMAL(38, {s2})) * {10 ** s2} AS HUGEINT)"
    n, d = "abs(kf_n)", "abs(kf_d)"
    whole = (f"sign(kf_n) * sign(kf_d) * ({n} // {d} + CASE WHEN {n} % {d} >= {d} - {n} % {d} "
             "THEN 1 ELSE 0 END)")
    text = (f"CAST(CAST({whole} AS DECIMAL(38, 0)) * CAST(0.{'0' * (scale - 1)}1 AS DECIMAL({scale + 1}, "
            f"{scale})) AS DECIMAL({precision}, {scale}))" if scale else
            f"CAST({whole} AS DECIMAL({precision}, 0))")
    if not (_div0_branch(node) or _nonzero_number(node.expression)):
        text = f"CASE WHEN kf_d = 0 THEN ERROR('Division by zero') ELSE {text} END"
    if paired:
        return _from_template(f"(LIST_TRANSFORM([[{numerator}, {denominator}]], kf_p -> (LIST_TRANSFORM([kf_p[1]], "
                              f"kf_n -> (LIST_TRANSFORM([kf_p[2]], kf_d -> {text}))[1]))[1]))[1]",
                              [node.this, node.expression])
    # Nested lambdas, not a struct: a {'n': ...} constant would be read as a Snowflake OBJECT (SFX-016)
    return _from_template(f"(LIST_TRANSFORM([{numerator}], kf_n -> (LIST_TRANSFORM([{denominator}], kf_d -> "
                          f"{text}))[1]))[1]", [node.this, node.expression])


def _literal_whole(node: exp.Expr) -> int | None:
    """The value of arithmetic written with whole numbers only, or None."""
    if isinstance(node, exp.Literal) and not node.is_string and node.name.isdigit():
        return int(node.name) if len(node.name.lstrip("0")) <= 38 else None
    if isinstance(node, exp.Paren):
        return _literal_whole(node.this)
    if isinstance(node, exp.Neg):
        inner = _literal_whole(node.this)
        return None if inner is None else -inner
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul)):
        left, right = _literal_whole(node.this), _literal_whole(node.expression)
        if left is None or right is None:
            return None
        value = left + right if isinstance(node, exp.Add) else left - right if isinstance(node, exp.Sub) \
            else left * right
        return value if abs(value) < 10 ** 38 else None  # past NUMBER(38, 0): no longer worked out here
    return None


_WIDE = "sf_wide_product"


def _cast_to_whole(node: exp.Expression) -> bool:
    while isinstance(node, (exp.Paren, exp.Neg)):
        node = node.this
    return isinstance(node, (exp.Cast, exp.TryCast)) and node.to.this in _WHOLE_RANGES


def _wide(node: exp.Expression, scale: int) -> exp.Expression:
    """``node`` as NUMBER(38, ``scale``), so DuckDB multiplies it in 38 digits as Snowflake does. A product
    already made so (its type is DECIMAL(38, scale) in DuckDB) is left as it is, so a chain adds no levels."""
    if isinstance(node, exp.Cast) and _decimal_shape(node.to) == (38, scale) or node.meta.get(_WIDE):
        return node
    return exp.Cast(this=node, to=exp.DataType.build(f"DECIMAL(38, {scale})"))


def _inside_arithmetic(node: exp.Expr) -> bool:
    """Whether ``node`` is an operand of + - * or unary minus, through any brackets around it. (Brackets alone
    don't make a node an operand: (76094 * 91148) is a top of its own, WR-1177.)"""
    parent = node.parent
    while isinstance(parent, exp.Paren):
        parent = parent.parent
    return isinstance(parent, (exp.Add, exp.Sub, exp.Mul, exp.Neg))


def _overflows_int32(node: exp.Expr) -> bool:
    return any(abs(v) >= 2 ** 31 for v in (_literal_whole(n) for n in node.find_all(exp.Add, exp.Sub, exp.Mul))
               if v is not None)


def _rewrite_number_scales(statement: exp.Expression) -> None:
    """SFX-035 and SFX-036: NUMBER arithmetic with Snowflake's result scale, and ROUND to tens and beyond.

    Per https://docs.snowflake.com/en/sql-reference/operators-arithmetic:
    - a / b (and DIV0, DIV0NULL) of two NUMBER values the statement shows is a NUMBER with the numerator's
      scale plus 6, at most 12 (2 / 7 is 0.285714), rounded; DuckDB gave a DOUBLE (0.2857142857142857).
    - a * b keeps S1 + S2 places only up to 12 (or the larger input scale): 0.12345678 * 0.12345678 of
      NUMBER(20, 8) is 0.015241576528 there; DuckDB kept 16 places.
    - Whole numbers written in the query whose arithmetic leaves DuckDB's 32 bits (100000 * 100000) are
      NUMBER(38, 0), as every Snowflake number is; DuckDB stopped with "Overflow in multiplication of INT32".
    Per https://docs.snowflake.com/en/sql-reference/functions/round: ROUND with a negative scale rounds to
    tens, hundreds...; DuckDB 1.5's ROUND of an INTEGER near its largest value wrapped round (ROUND(2147483647,
    -1) was -2147483646) and 2.0's stops, so the value is widened to HUGEINT first."""
    plans: list[tuple[exp.Expr, tuple[int, int], tuple[int, int], tuple[int, int]]] = []
    for node in statement.find_all(exp.Div, exp.Mul):
        kind, left, right = _fixed(node), _fixed(node.this), _fixed(node.expression)
        if kind is not None and left is not None and right is not None:
            plans.append((node, kind, left, right))
    for planned, (precision, scale), (_, s1), (_, s2) in reversed(plans):
        if isinstance(planned, exp.Div):
            planned.replace(_divided(planned, scale, precision, s1, s2))
        elif scale < s1 + s2:
            from .sql import _from_template
            planned.replace(_from_template(f"CAST(ROUND({{0}} * {{1}}, {scale}) AS DECIMAL({precision}, {scale}))",
                                           [_wide(planned.this, s1), _wide(planned.expression, s2)]))
        elif precision > 9 and not (_cast_to_whole(planned.this) or _cast_to_whole(planned.expression)):
            # WR-1178: past 32 bits (or DuckDB's 18-digit decimals) Snowflake still has 38 digits. Multiplied in
            # 38 digits, then given Snowflake's own NUMBER(p, s), which the common scale of the branches around
            # it (_common_number_scale) was worked out from; at 38 digits that is already DuckDB's type. A
            # BIGINT cast (SFX-080) is 64 bits already and stays a BIGINT.
            planned.set("this", _wide(planned.this, s1))
            planned.set("expression", _wide(planned.expression, s2))
            planned.meta[_WIDE] = True
            if precision < 38:
                holder = exp.Null()
                planned.replace(holder)
                holder.replace(exp.Cast(this=planned, to=exp.DataType.build(f"DECIMAL({precision}, {scale})")))
    for top in [n for n in statement.find_all(exp.Add, exp.Sub, exp.Mul) if not _inside_arithmetic(n)]:
        if _literal_whole(top) is not None and _overflows_int32(top):
            for literal in list(top.find_all(exp.Literal)):
                literal.replace(exp.cast(literal.copy(), exp.DataType.build("DECIMAL(38, 0)")))
    for rounded in statement.find_all(exp.Round):
        places, value = rounded.args.get("decimals"), rounded.this
        if isinstance(places, exp.Neg) and isinstance(places.this, exp.Literal) and not places.this.is_string \
                and not (isinstance(value, exp.Literal) and value.is_string) and not _floaty(value):
            rounded.set("this", exp.Paren(this=exp.Mul(this=value, expression=exp.cast(
                exp.Literal.number(1), exp.DataType.build("HUGEINT")))))


def _rewrite_number_types(statement: exp.Expression) -> None:
    """SFX-034: Snowflake's number types, per https://docs.snowflake.com/en/sql-reference/data-types-numeric.

    - FLOAT, FLOAT4, FLOAT8, DOUBLE, DOUBLE PRECISION and REAL are all 64-bit: REAL and FLOAT4 were DuckDB's
      32-bit FLOAT (0.1::REAL * 3 was 0.30000001192092896).
    - A cast to INT, INTEGER, BIGINT, SMALLINT, TINYINT or BYTEINT reads the value as NUMBER(38, 0) first:
      text in hexadecimal isn't a number (to_decimal: hex is read only with the X format element), where
      DuckDB read '0x1F'::INT as 31; and "Converting a FLOAT value to an INTEGER value rounds the value"
      (data-type-conversion), half away from zero as NUMBER rounds, where DuckDB rounded 2.5 to 2. The type
      is a BIGINT (SFX-080), so it still works as a function's argument; a value past 64 bits stops by name
      (SFN-036), where Snowflake's 38 digits would hold it."""
    from .sql import _from_template
    for kind in statement.find_all(exp.DataType):
        if kind.this == exp.DataType.Type.FLOAT:
            kind.set("this", exp.DataType.Type.DOUBLE)
    for cast_ in reversed(list(statement.find_all(exp.Cast, exp.TryCast))):  # the innermost first
        if cast_.to.this not in _WHOLE_RANGES or cast_.to.expressions or isinstance(cast_.this, _JSONISH):
            continue
        name, bound = _WHOLE_RANGES[cast_.to.this]
        written = _literal_whole(cast_.this) if isinstance(cast_.this, (exp.Literal, exp.Neg)) else None
        if written is not None and -bound <= written < bound:
            continue  # a whole number written in the query that the type holds: cast as it is
        read = "TRY_CAST" if isinstance(cast_, exp.TryCast) else "CAST"
        cast_.replace(_from_template(
            f"(LIST_TRANSFORM([{read}({{0}} AS DECIMAL(38, 0))], kf_w -> CASE WHEN kf_w < -{bound} OR "
            f"kf_w > {bound - 1} THEN {_stop_sql(_INT_RANGE)} ELSE CAST(kf_w AS {name}) END))[1]", [cast_.this]))


_FLOAT_TEXT = ("(LIST_TRANSFORM([{0}], kf_f -> CASE WHEN isnan(kf_f) THEN 'NaN' WHEN isinf(kf_f) THEN "
               "CASE WHEN kf_f > 0 THEN 'inf' ELSE '-inf' END ELSE printf('%.15g', kf_f) END))[1]")


def _rewrite_float_text(statement: exp.Expression) -> None:
    """SFX-032: a FLOAT written as text, by TO_VARCHAR, TO_CHAR with no format or a cast to VARCHAR, as Snowflake
    writes it: "When a FLOAT value is cast to a VARCHAR value, trailing zeros are omitted" (5.0 is '5';
    https://docs.snowflake.com/en/sql-reference/data-type-conversion), with up to 15 significant digits and an
    exponent past them (1.23456789012346e+28, data-types-numeric), and inf, -inf and NaN. DuckDB wrote '5.0',
    '1000000000000000.0' and 17 digits. A column is written so when it holds a DOUBLE when the query runs; the
    value is read once."""
    from .sql import _from_template
    for node in reversed(list(statement.find_all(exp.Cast, exp.TryCast, exp.ToChar))):  # the innermost first
        to_text = (isinstance(node, exp.ToChar) and node.args.get("format") is None
                   and not node.args.get("nlsparam")) or (isinstance(node, (exp.Cast, exp.TryCast))
                                                          and node.to.this in _TEXT_TYPES)
        if not to_text:
            continue
        if _floaty(node.this):
            _keep_name(node)
            node.replace(_from_template(_FLOAT_TEXT.format("CAST({0} AS DOUBLE)"), [node.this]))
        elif isinstance(node.this, exp.Column):
            _keep_name(node)
            as_text = _duck(node.to) if isinstance(node, (exp.Cast, exp.TryCast)) else "VARCHAR"
            # No lambda: a column is short to repeat, and DuckDB 2.0 takes a lambda for volatile, which a window's
            # ORDER BY refuses. pg_typeof (TYPEOF would be read as Snowflake's, SFX-009) picks the branch when the
            # query is planned; each binds for any type.
            double = "TRY_CAST(CAST({0} AS VARCHAR) AS DOUBLE)"
            node.replace(_from_template(
                f"(CASE WHEN pg_typeof({{0}}) NOT IN ('double', 'float') THEN CAST({{0}} AS {as_text}) "
                f"WHEN isnan({double}) THEN 'NaN' WHEN isinf({double}) THEN CASE WHEN {double} > 0 THEN 'inf' "
                f"ELSE '-inf' END ELSE printf('%.15g', {double}) END)", [node.this]))


def _model_refusal(model: str, why: str) -> _Untranslatable:
    return _Untranslatable(_refuse(
        "SFX-003", "This number format", f"The number format '{model}' {why}, so nothing ran. TO_CHAR and TO_VARCHAR "
        "with 9, 0, '.', 'D', ',', 'G', '$', 'S', 'MI' and 'FM' run here. Write the number with those, or with "
        "TO_VARCHAR(n) and no format.", f"{_DOCS}/sql-format-models"))


@dataclass(frozen=True)
class _NumberModel:
    """A fixed-position number format (sql-format-models): its digit places before and after the point."""
    whole: str            # '9' and '0' for each place before the point, ',' for a group separator
    fraction: str         # '9' and '0' after the point; '' with no point
    point: bool
    sign: str             # '' (a place for a blank or '-'), 'S', 'MI'
    sign_last: bool       # S or MI after the digits
    dollar: bool
    compact: bool         # FM


def _number_model(model: str) -> _NumberModel:
    upper, i = model.upper(), 0
    compact = upper.startswith("FM")
    i = 2 if compact else 0
    whole, fraction, point, sign, sign_last, dollar, seen_digit = "", "", False, "", False, False, False
    while i < len(upper):
        c = upper[i]
        if upper.startswith("MI", i) or c == "S":
            if sign or (seen_digit and i + (2 if c == "M" else 1) != len(upper)):
                raise _model_refusal(model, "has a sign that isn't at its start or end")
            sign, sign_last = ("MI" if c == "M" else "S"), seen_digit
            i += 2 if c == "M" else 1
            continue
        if c in "90":
            if point:
                fraction += c
            else:
                whole += c
            seen_digit = True
        elif c in ".D":
            if point:
                raise _model_refusal(model, "has two decimal points")
            point = True
        elif c in ",G":
            if point or not whole or not whole[-1] in "90":
                raise _model_refusal(model, "has a group separator that isn't between two digits")
            whole += ","
        elif c == "$":
            if dollar or seen_digit or point:
                raise _model_refusal(model, "has a $ after its digits")
            dollar = True
        else:
            raise _model_refusal(model, f"uses '{model[i:]}', which isn't rewritten for DuckDB")
        i += 1
    if not seen_digit or whole.endswith(","):
        raise _model_refusal(model, "has no digit after a group separator, or no digit at all")
    if len(whole.replace(",", "")) + len(fraction) > 38:
        raise _model_refusal(model, "has more than 38 digit places")
    return _NumberModel(whole, fraction, point, sign, sign_last, dollar, compact)


def _number_format_sql(m: _NumberModel) -> str:
    """DuckDB SQL ({0} for the value) that writes the value in format ``m`` as sql-format-models says: '9'
    leaves a leading zero of the whole part blank ("except when the value of the integer part is zero, in
    which case it is rendered as a single 0 character") and a trailing zero of the fraction blank, '0' prints
    it; ',' is a blank among the leading blanks; "fixed-position formats always reserve a space for the
    number's sign", which goes just before the first digit, after any blank, with '$' after it; S prints + or
    -, MI a blank or -, where they are written; FM drops the blanks. The value is rounded to the format's
    places, half away from zero, and read once; more whole digits than places stop by name (SFN-037)."""
    digits = m.whole.replace(",", "")
    places, frac = len(digits), len(m.fraction)
    whole = f"lpad(split_part(kf_t, '.', 1), {places}, '0')"
    parts: list[str] = []
    k = 0
    for c in m.whole:
        e = places - 1 - k if c != "," else places - k  # the power of ten of the digit before a separator
        forced = "0" in digits[:k + (0 if c == "," else 1)] or (c != "," and k == places - 1)
        if c == ",":
            parts.append("','" if forced else f"CASE WHEN kf_i < {10 ** e} THEN ' ' ELSE ',' END")
            continue
        digit = f"substr({whole}, {k + 1}, 1)"
        parts.append(digit if forced else f"CASE WHEN kf_i < {10 ** e} THEN ' ' ELSE {digit} END")
        k += 1
    if m.point:
        parts.append("'.'")
    for j in range(frac):
        digit = f"substr(split_part(kf_t, '.', 2), {j + 1}, 1)"
        if "0" in m.fraction[j:]:
            parts.append(digit)
        else:
            parts.append(f"CASE WHEN ltrim(substr(split_part(kf_t, '.', 2), {j + 1}), '0') = '' THEN ' ' "
                         f"ELSE {digit} END")
    body = " || ".join(parts)
    plus = "'+'" if m.sign == "S" else ("''" if m.compact else "' '")
    sign = f"CASE WHEN kf_v < 0 THEN '-' ELSE {plus} END"
    dollar = "'$' || " if m.dollar else ""
    if m.compact:
        core = "trim(kf_b)"
        text = f"{dollar}{core} || {sign}" if m.sign_last else f"{sign} || {dollar}{core}"
    else:
        lead, core = "repeat(' ', length(kf_b) - length(ltrim(kf_b)))", "ltrim(kf_b)"
        if m.sign_last:
            text = f"{lead} || {dollar}{core} || {sign}"
        elif m.sign == "MI":
            text = f"{sign} || {lead} || {dollar}{core}"
        else:
            text = f"{lead} || {sign} || {dollar}{core}"
    return (f"(LIST_TRANSFORM([CAST({{0}} AS DECIMAL(38, {frac}))], kf_v -> (LIST_TRANSFORM([CAST(TRUNC(abs(kf_v)) "
            f"AS HUGEINT)], kf_i -> (LIST_TRANSFORM([CAST(abs(kf_v) AS VARCHAR)], kf_t -> CASE WHEN kf_i >= "
            f"{10 ** places} THEN {_stop_sql(_FORMAT_OVERFLOW)} ELSE (LIST_TRANSFORM([{body}], kf_b -> {text}))[1] "
            "END))[1]))[1]))[1]")


_TO_NUMBER_FORMAT = _refuse(
    "SFN-035", "TO_NUMBER with a format",
    "TO_NUMBER, TO_DECIMAL, TO_NUMERIC and their TRY_ forms read text by a format ('$9,999.99', 'XXX', 'TM9') with "
    "Snowflake's own rules, which aren't rewritten for DuckDB, so nothing ran. Take the format's characters out "
    "first (REPLACE(t, ',', '')) and call TO_NUMBER(t, precision, scale) without one.",
    f"{_DOCS}/functions/to_decimal")


def _refuse_number_formats(statement: exp.Expression) -> None:
    """SFN-035: TO_NUMBER and its kin with a format (sqlglot stopped with "Unsupported TO_NUMBER function")."""
    if any(n.args.get("format") is not None for n in statement.find_all(exp.ToNumber)):
        raise _Untranslatable(_TO_NUMBER_FORMAT)


# ---------------------------------------------------------------- known differences (SFD-*)

_TIMESTAMP_TYPES = {exp.DataType.Type.TIMESTAMP, exp.DataType.Type.TIMESTAMPNTZ, exp.DataType.Type.TIMESTAMPLTZ,
                    exp.DataType.Type.TIMESTAMPTZ, exp.DataType.Type.DATETIME}


_TIMESTAMP_FUNCTIONS = {f"{try_}TO_TIMESTAMP{kind}" for try_ in ("", "TRY_") for kind in ("", "_NTZ", "_LTZ", "_TZ")}


def _may_be_date(value: exp.Expression | None) -> bool:
    """False only when the value is plainly a timestamp: a cast to one (TO_TIMESTAMP of a literal reads
    as a cast), a TO_TIMESTAMP function (and its _NTZ, _LTZ, _TZ and TRY_ forms), CURRENT_TIMESTAMP or
    CONVERT_TIMEZONE. A column, a literal or anything else may be a DATE."""
    if isinstance(value, (exp.Cast, exp.TryCast)):
        return value.to.this not in _TIMESTAMP_TYPES
    if isinstance(value, exp.Anonymous) and str(value.this).upper() in _TIMESTAMP_FUNCTIONS:
        return False
    return not isinstance(value, (exp.CurrentTimestamp, exp.ConvertTimezone))


_DATE_UNITS = {"YEAR", "YEARS", "Y", "YY", "YYY", "YYYY", "YR", "YRS", "QUARTER", "QUARTERS", "Q", "QTR", "QTRS",
               "MONTH", "MONTHS", "MM", "MON", "MONS", "WEEK", "WEEKS", "W", "WK", "WEEKOFYEAR", "WOY", "WY",
               "DAY", "DAYS", "D", "DD", "DAYOFMONTH"}


_OFFSET_CHECK = "kf_sf_offset_check"   # a cast to TIMESTAMP_TZ the query wrote: SFX-071 checks its offset
_SNOWFLAKE_TO_JSON = "kf_sf_to_json"    # Snowflake's own TO_JSON, whose keys SFX-070 sorts


def _offset_checked(kind: exp.DataType) -> bool:
    """Whether a TIMESTAMP_TZ type in the query is one SFX-071 or SFN-071 deals with, so SFD-002 isn't raised
    for it: the type of a cast (TO_TIMESTAMP_TZ, TRY_TO_TIMESTAMP_TZ, ::TIMESTAMP_TZ), or of TO_TIMESTAMP_TZ
    with a format (which has no offset in it, or is refused)."""
    parent = kind.parent
    if isinstance(parent, (exp.Cast, exp.TryCast)) and parent.args.get("to") is kind:
        return True
    return isinstance(parent, exp.StrToTime) and parent.args.get("target_type") is kind


# ---------------------------------------------------------------- writes to a TIMESTAMP_TZ column (SFX-074)

_TZ_KIND, _LTZ_KIND, _ZONED_KIND, _OTHER_KIND = "TIMESTAMP_TZ", "TIMESTAMP_LTZ", "ZONED", "OTHER"
_VARIANT_KIND, _ARRAY_KIND = "VARIANT", "ARRAY"  # WR-1077: a column's Snowflake type, which DuckDB keeps as JSON
_DATE_KIND = "DATE"  # WR-1074: a DATE column, which DATEADD, DATE_TRUNC and ADD_MONTHS keep a DATE
_ZONE_KINDS = (_TZ_KIND, _LTZ_KIND, _ZONED_KIND)
_COLUMN_KIND = "kf_sf_column_kind"  # a column's meta: its _VARIANT_KIND or _ARRAY_KIND, from the table it reads


def _column_kind(kind: object) -> str:
    if isinstance(kind, exp.DataType) and kind.this == exp.DataType.Type.TIMESTAMPTZ:
        return _TZ_KIND
    if isinstance(kind, exp.DataType) and kind.this == exp.DataType.Type.TIMESTAMPLTZ:
        return _LTZ_KIND
    if isinstance(kind, exp.DataType) and kind.this == exp.DataType.Type.VARIANT:
        return _VARIANT_KIND
    if isinstance(kind, exp.DataType) and kind.this == exp.DataType.Type.DATE:
        return _DATE_KIND
    if isinstance(kind, exp.DataType) and kind.this == exp.DataType.Type.ARRAY and not kind.expressions:
        return _ARRAY_KIND
    shape = (38, 0) if isinstance(kind, exp.DataType) and kind.this in _WHOLE_RANGES else _decimal_shape(kind)
    if shape is not None:  # WR-1171: NUMBER(p, s), so a branch beside a decimal keeps its scale
        return f"NUMBER({shape[0]},{shape[1]})"
    return _OTHER_KIND


def _decimal_shape(kind: object) -> tuple[int, int] | None:
    """(precision, scale) of a DECIMAL type (NUMBER(p, s); NUMBER alone is NUMBER(38, 0)), else None."""
    if not isinstance(kind, exp.DataType) or kind.this != exp.DataType.Type.DECIMAL:
        return None
    params = [e.name for e in kind.expressions]
    if not all(p.isdigit() for p in params) or len(params) > 2:
        return None
    precision = int(params[0]) if params else 38
    return precision, int(params[1]) if len(params) == 2 else 0


_NUMBER_KIND = re.compile(r"NUMBER\((\d+),(\d+)\)")
_DECIMAL_TEXT = re.compile(r"DECIMAL\((\d+),\s*(\d+)\)")


def _refuse_number_date_forms(statement: exp.Expression) -> None:
    """WR-1078: forms DuckDB stopped on with a raw error (a catalog or parser error), refused by name instead,
    with what to write: TO_DATE, TRY_TO_DATE or DATE of a number, and DATEADD or TIMEADD by a fraction."""
    for call in statement.find_all(exp.Anonymous):
        args = call.expressions
        if str(call.this).upper() in ("TO_DATE", "TRY_TO_DATE", "DATE") and len(args) == 1 \
                and _scalar_kind(args[0]) == "number":
            raise _Untranslatable(_refuse("SFX-000", "TO_DATE of a number", (
                "TO_DATE of a number isn't rewritten for DuckDB. For seconds since 1970 write "
                "TO_DATE(TO_TIMESTAMP(n)), and for a date written as digits TO_DATE(n::VARCHAR, 'YYYYMMDD').")))
    for node in statement.find_all(exp.DateAdd, exp.TimeAdd, exp.TimestampAdd):
        amount = node.expression
        while isinstance(amount, (exp.Neg, exp.Paren)):
            amount = amount.this
        if not isinstance(amount, exp.Literal) or amount.is_string or amount.name.lstrip("+-").isdigit():
            continue
        try:
            number = float(amount.name)
        except ValueError:
            continue
        if number.is_integer() and abs(number) < 2 ** 53:  # 1.0 or 1e2, a whole number DuckDB reads as written
            amount.replace(exp.Literal.number(int(number)))
        else:
            raise _Untranslatable(_refuse("SFX-000", "DATEADD by a fraction", (
                "DATEADD and TIMEADD by an amount with a fraction aren't rewritten for DuckDB, whose interval takes "
                "a whole number. Write a whole number of a smaller unit, for example DATEADD(hour, 36, d) for a "
                "day and a half.")))


def _mark_column_kinds(statement: exp.Expression, tables: Tables) -> None:
    """WR-1077: each column that reads a VARIANT or ARRAY column of a table this session made is marked with its
    kind (_COLUMN_KIND), so a rewrite can tell a VARIANT (JSON here) from a list, and one that reads a DATE column
    is typed DATE (WR-1074). Only where it is plain which
    table the column reads: the SELECT reads tables, and none of them is a WITH query of the same name."""
    if not tables:
        return
    shadowed = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}
    for select in statement.find_all(exp.Select):
        sources: dict[str, tuple[tuple[str, str], ...] | None] = {}
        from_ = select.args.get("from_")
        for item in ([from_.this] if from_ is not None else []) + [j.this for j in select.args.get("joins") or []]:
            key = _table_key(item) if isinstance(item, exp.Table) and item.name.lower() not in shadowed else None
            spec = tables.get(key) if key is not None else None
            sources[(item.alias_or_name or "").lower()] = spec
        if not sources:
            continue
        for column in select.find_all(exp.Column):
            if column.find_ancestor(exp.Select) is not select or not column.name:
                continue
            name = column.name.lower()
            if column.table:
                specs = [sources.get(column.table.lower())]
            elif None in sources.values():
                continue  # a source whose columns aren't known here may hold the name
            else:
                specs = [spec for spec in sources.values() if spec and any(c == name for c, _ in spec)]
            if len(specs) == 1 and specs[0]:
                kind = dict(specs[0]).get(name)
                if kind in (_VARIANT_KIND, _ARRAY_KIND):
                    column.meta[_COLUMN_KIND] = kind
                elif kind == _DATE_KIND and column.type is None:
                    column.type = exp.DataType.build("DATE")  # WR-1074: _plainly_a_date reads it
                elif kind and (number := _NUMBER_KIND.fullmatch(kind)):
                    column.meta[_NUMBER_SHAPE] = (int(number[1]), int(number[2]))  # WR-1171


# WR-1075: the cap keeps index + 1 inside BIGINT; an index at or past it is past every array's end, as in
# Snowflake, so it reads NULL either way.
_INDEX_CAP = 2**61


_NUMBER_SHAPE = "sf_number_shape"


def _number_shape_of(node: exp.Expression) -> tuple[int, int] | None:
    """(precision, scale) of a NUMBER value it is plain to see (see _fixed): a NUMBER column of a known table, a
    cast to NUMBER(p, s), a number literal (1.25 is NUMBER(3, 2)), or arithmetic of those; else None."""
    return _fixed(node)


def _branches(node: exp.Expression) -> list[exp.Expression]:
    if isinstance(node, (exp.Coalesce, exp.Greatest, exp.Least)):
        return [node.this, *node.expressions]
    if isinstance(node, exp.Mod):  # WR-1175: DuckDB's % of DECIMAL(10, 4) and DECIMAL(38, 1) was a DOUBLE
        return [node.this, node.expression]
    if isinstance(node, exp.If):
        return [v for v in (node.args.get("true"), node.args.get("false")) if isinstance(v, exp.Expression)]
    if isinstance(node, exp.Case):
        return [i.args["true"] for i in node.args.get("ifs") or []] + (
            [node.args["default"]] if isinstance(node.args.get("default"), exp.Expression) else [])
    return []


def _widen_to_scale(values: list[exp.Expression]) -> None:
    """Each of ``values`` whose NUMBER type can't hold the largest scale among them beside its whole digits in
    38 digits (NUMBER(38, 0) beside 1.25) is cast to NUMBER(38, that scale) first."""
    shapes = [_number_shape_of(v) for v in values]
    scale = max((s for _, s in filter(None, shapes)), default=0)
    if scale == 0:
        return
    for value, shape in zip(values, shapes, strict=True):
        if shape is not None and shape[0] - shape[1] + scale > 38:
            holder = exp.Null()
            value.replace(holder)
            holder.replace(exp.Cast(this=value, to=exp.DataType.build(f"DECIMAL(38, {scale})")))


def _common_number_scale(statement: exp.Expression) -> None:
    """WR-1171: Snowflake gives the branches of CASE, IFF, COALESCE, NVL, GREATEST and LEAST, and the columns of
    a UNION, INTERSECT or MINUS, one NUMBER type that keeps the largest scale. DuckDB's common type of
    DECIMAL(38, 0) (a plain NUMBER column) and DECIMAL(10, 2) has no room for the scale, so it rounded the decimal
    to a whole number (COALESCE(k, d) gave 1 for 1.25). Such a branch is cast to NUMBER(38, scale) first."""
    branched: list[exp.Expression] = list(statement.find_all(exp.Coalesce, exp.Greatest, exp.Least, exp.If, exp.Case,
                                                             exp.Mod))
    for node in branched:
        _widen_to_scale(_branches(node))
    for operation in list(statement.find_all(exp.SetOperation)):
        if not isinstance(operation.parent, exp.SetOperation):
            leaves = _set_leaves(operation)
            widths = {len(leaf.expressions) for leaf in leaves}
            if len(widths) != 1 or any(isinstance(e, exp.Star) for leaf in leaves for e in leaf.expressions):
                continue
            for i in range(widths.pop()):
                _widen_to_scale([leaf.expressions[i].this if isinstance(leaf.expressions[i], exp.Alias)
                                 else leaf.expressions[i] for leaf in leaves])


def _values_shapes(statement: exp.Expression) -> None:
    """WR-1173: column1, column2... of FROM VALUES with numbers written in each row are NUMBER(p, s), the common
    type of the row's numbers (Snowflake's VALUES: one type per column), so AVG and MEDIAN of them are exact."""
    for select in list(statement.find_all(exp.Select)):
        source = select.args.get("from_")
        values = source.this if isinstance(source, exp.From) else None
        if not isinstance(values, exp.Values) or values.args.get("alias") is not None:
            continue
        rows = [row.expressions for row in values.expressions if isinstance(row, exp.Tuple)]
        if not rows or len({len(row) for row in rows}) != 1:
            continue
        shapes: list[tuple[int, int] | None] = []
        for place in range(len(rows[0])):
            found = [_fixed(row[place]) for row in rows if not isinstance(row[place], exp.Null)]
            if not found or any(f is None for f in found):
                shapes.append(None)
                continue
            known = [f for f in found if f is not None]
            scale = max(f[1] for f in known)
            shapes.append((min(max(f[0] - f[1] for f in known) + scale, 38), scale))
        for column in select.find_all(exp.Column):
            named = re.fullmatch(r"column(\d+)", column.name, re.IGNORECASE)
            if named and not column.table and column.parent_select is select \
                    and 1 <= int(named[1]) <= len(shapes) and shapes[int(named[1]) - 1] is not None:
                column.meta[_NUMBER_SHAPE] = shapes[int(named[1]) - 1]


def _framed_like(made: exp.Expression, window: exp.Window | None) -> exp.Expression:
    """``made`` over a copy of ``window``'s OVER clause, or ``made`` itself when there is none."""
    if window is None:
        return made
    framed = window.copy()
    framed.set("this", made)
    return framed


def _exact_number_aggregates(statement: exp.Expression) -> None:
    """WR-1173: AVG, MEDIAN and PERCENTILE_CONT of a NUMBER the statement shows (a NUMBER column of a known
    table, a cast, numbers written in VALUES) are exact NUMBERs in Snowflake. DuckDB averaged through a DOUBLE
    (AVG of 0.1 and 0.2 times 3 was 0.44999999999999996) and DuckDB 1.5's MEDIAN of 17-digit decimals came back
    wrong in the last digits. AVG is SUM / COUNT with Snowflake's division scale (the input's plus 6, at most 12,
    rounded); MEDIAN and PERCENTILE_CONT interpolate between the two sorted values around the position, in the
    input's NUMBER type. A FLOAT or a value of unknown type is left to DuckDB."""
    from .sql import _from_template
    for node in list(statement.find_all(exp.Avg, exp.Median, exp.PercentileCont)):
        outer: exp.Expression
        window = node.parent if isinstance(node.parent, exp.Window) and node.parent.this is node else None
        if isinstance(node, exp.PercentileCont):
            group = node.parent
            if window is not None or not isinstance(group, exp.WithinGroup) or group.this is not node:
                continue
            order = group.expression.expressions if isinstance(group.expression, exp.Order) else []
            share = node.this
            if len(order) != 1 or not (isinstance(share, exp.Literal) and not share.is_string
                                       and re.fullmatch(r"0?\.\d{1,6}|[01](\.0*)?", share.name)):
                continue
            value, place, outer = order[0].this, share.name, group
            if order[0].args.get("desc"):
                place = f"(1 - {place})"
        else:
            argument = node.this
            distinct = isinstance(argument, exp.Distinct)
            value = argument.expressions[0] if distinct and len(argument.expressions) == 1 else argument
            place, outer = "0.5", cast(exp.Expression, window or node)
            if isinstance(node, exp.Median) and (distinct or window is not None):
                continue
        shape = _fixed(value)
        if shape is None:
            continue
        if isinstance(node, exp.Avg):
            scale = max(shape[1], min(shape[1] + 6, 12))
            total = _framed_like(exp.Sum(this=node.this.copy()), window)
            count = exp.Nullif(this=_framed_like(exp.Count(this=node.this.copy()), window),
                               expression=exp.Literal.number(0))
            outer.replace(_divided(exp.Div(this=total, expression=count), scale, 38, shape[1], 0, paired=True))
            continue
        # position h = (n - 1) * p in the sorted values; the answer is lo + (hi - lo) * (h - floor(h))
        # The count goes first in the same list as the sorted values: DuckDB 2.0 stops with an internal error at
        # an aggregate of a lambda inside a nested lambda's list. Any NULL sorts last, past the count.
        outer.replace(_from_template(
            "(LIST_TRANSFORM([list_concat([CAST(COUNT({0}) AS DECIMAL(38, %d))], "
            "list_sort(ARRAY_AGG(CAST({0} AS DECIMAL(38, %d)))))], kf_s -> "
            "(LIST_TRANSFORM([CAST(kf_s[1] - 1 AS DECIMAL(38, 0)) * %s], kf_h -> "
            "(LIST_TRANSFORM([CAST(TRUNC(kf_h) AS BIGINT) + 2], kf_i -> kf_s[kf_i] + "
            "(kf_s[LEAST(kf_i + 1, CAST(kf_s[1] AS BIGINT) + 1)] - kf_s[kf_i]) * (kf_h - TRUNC(kf_h))))[1]))[1]))[1]"
            % (shape[1], shape[1], place), [value]))


def _rewrite_kind_brackets(statement: exp.Expression) -> None:
    """WR-1075: [n] with an index that isn't a number literal, on a column _mark_column_kinds knows. Snowflake's
    index is 0-based, and a negative one gives NULL. On an ARRAY column (a list here, 1-based, where a negative
    index counts from the end) it reads element n + 1, or NULL. On a VARIANT column, whose index DuckDB takes
    only as a constant, it reads as GET(v, n) does (_rewrite_variant_reads)."""
    for node in list(statement.find_all(exp.Bracket)):
        column = node.this
        if not isinstance(column, exp.Column) or len(node.expressions) != 1:
            continue
        index = node.expressions[0]
        kind = column.meta.get(_COLUMN_KIND)
        if isinstance(index, exp.Literal) and (index.is_string or index.name.isdigit()):
            continue  # a whole number literal is typed, and a string key isn't a place
        if kind == _ARRAY_KIND and isinstance(index, exp.Literal):  # a[1.5]: DuckDB takes no DECIMAL index
            index = exp.Cast(this=index.copy(), to=exp.DataType.build("BIGINT"))  # rounds half away, as Snowflake
        elif kind != _VARIANT_KIND and (isinstance(index, exp.Literal) or (
                isinstance(index, exp.Neg) and isinstance(index.this, exp.Literal))):
            continue
        if kind == _VARIANT_KIND:  # v[-1] and v[1.5] too (WR-1386): DuckDB's VARIANT stopped on them
            node.replace(exp.GetExtract(this=column, expression=index))
        elif kind == _ARRAY_KIND:  # a negative index is NULL, and the index is read once
            # (a negative index reads element 0, which is NULL; not NULLIF, which holds the index twice)
            node.replace(_from_duckdb(f"list_extract(fj_arg0, LEAST(GREATEST(fj_arg1, -1), {_INDEX_CAP}) + 1)",
                                      [column, index], copy=False))


def _table_key(table: object) -> tuple[str, str] | None:
    if not isinstance(table, exp.Table) or not table.name:
        return None
    return ((table.db or "main").lower(), table.name.lower())


def _track_tables(statement: exp.Expression, tables: dict[tuple[str, str], tuple[tuple[str, str], ...]]) -> None:
    """``tables`` as it is after ``statement`` runs: a CREATE TABLE with its columns written out adds the
    table (with each column's Snowflake type); one whose columns aren't written (AS, LIKE, CLONE), a DROP or a
    rename forgets it, and ALTER TABLE ... ADD COLUMN adds the column."""
    if isinstance(statement, exp.Create) and (statement.args.get("kind") or "").upper() == "TABLE":
        target = statement.this
        key = _table_key(target.this if isinstance(target, exp.Schema) else target)
        if key is None:
            return
        tables.pop(key, None)
        if isinstance(target, exp.Schema) and statement.expression is None and not statement.args.get("clone"):
            columns = [c for c in target.expressions if isinstance(c, exp.ColumnDef)]
            if len(columns) == len(target.expressions):
                tables[key] = tuple((c.name.lower(), _column_kind(c.args.get("kind"))) for c in columns)
    elif isinstance(statement, exp.Drop):
        key = _table_key(statement.this)
        if key is not None:
            tables.pop(key, None)
    elif isinstance(statement, exp.Alter) and (statement.args.get("kind") or "").upper() == "TABLE":
        key = _table_key(statement.this)
        if key is None or key not in tables:
            return
        for action in statement.args.get("actions") or []:
            if isinstance(action, exp.ColumnDef) and key in tables:
                tables[key] = (*tables[key], (action.name.lower(), _column_kind(action.args.get("kind"))))
            else:  # a rename, a dropped or changed column: no longer known here
                tables.pop(key, None)


def _catalog_kind(data_type: str) -> str:
    """A column's kind from DuckDB's catalog type: ZONED for TIMESTAMP WITH TIME ZONE, NUMBER(p,s) for a DECIMAL
    (WR-1171), else OTHER."""
    if data_type == "TIMESTAMP WITH TIME ZONE":
        return _ZONED_KIND
    if data_type in ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT"):
        return "NUMBER(38,0)"  # every Snowflake whole number is NUMBER(38, 0)
    decimal = _DECIMAL_TEXT.fullmatch(data_type)
    return f"NUMBER({decimal[1]},{decimal[2]})" if decimal else _OTHER_KIND


def session_tables(con: Any, made: Tables | None = None) -> dict[tuple[str, str], tuple[tuple[str, str], ...]]:
    """SFX-074: the session's tables, from DuckDB's catalog (the session's database and its temporary
    tables, which hide one of the same name). A TIMESTAMPTZ column is TIMESTAMP_TZ or TIMESTAMP_LTZ as ``made``
    (what earlier Snowflake cells created) says, while the table still has those columns in that order;
    otherwise ZONED, as DuckDB keeps one type for both."""
    rows = con.execute(
        "SELECT database_name = 'temp', schema_name, table_name, column_name, data_type FROM duckdb_columns() "
        "WHERE database_name = current_database() OR database_name = 'temp' "
        "ORDER BY 1, schema_name, table_name, column_index").fetchall()
    by_database: tuple[dict[tuple[str, str], list[tuple[str, str]]], ...] = ({}, {})
    for temporary, schema, table, column, kind in rows:
        by_database[bool(temporary)].setdefault((str(schema).lower(), str(table).lower()), []).append(
            (str(column).lower(), _catalog_kind(str(kind))))
    found = {**by_database[0], **by_database[1]}
    tables: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {}
    for key, columns in found.items():
        known = (made or {}).get(key)
        if known is not None and [c for c, _ in known] == [c for c, _ in columns] and all(
                (k in (_TZ_KIND, _LTZ_KIND)) == (z == _ZONED_KIND) for (_, k), (_, z) in zip(known, columns, strict=True)):
            tables[key] = tuple(known)
        else:
            tables[key] = tuple(columns)
    return tables


_WRITES = re.compile(r"\b(INSERT|UPDATE|MERGE)\b", re.IGNORECASE)


def may_write(code: str) -> bool:
    """Whether ``code`` may hold an INSERT, UPDATE or MERGE, so SFX-074 needs the session's tables."""
    return bool(_WRITES.search(code))


def tables_after(code: str, tables: Tables) -> dict[tuple[str, str], tuple[tuple[str, str], ...]]:
    """``tables`` as they are once ``code`` (Snowflake SQL that translate() read) has run."""
    known = dict(tables)
    for statement in parse(code):
        _track_tables(statement, known)
    return known


def _plain_text(value: exp.Expression) -> bool:
    """Text or NULL written in the query, or a value already cast to TIMESTAMP_TZ (which SFX-071 checks)."""
    if _scalar_kind(value) in ("text", "null"):
        return True
    return isinstance(value, (exp.Cast, exp.TryCast)) and value.to.this == exp.DataType.Type.TIMESTAMPTZ


def _zoned_value(value: exp.Expression, kind: str) -> bool:
    """A value written to a column of ``kind``: one written to a TIMESTAMP_TZ column becomes a cast to
    TIMESTAMP_TZ, which SFX-071 checks. True when SFD-002 still applies: a value that isn't text (its offset
    isn't known here), or any value but NULL written to a ZONED column."""
    if kind == _ARRAY_KIND:  # WR-1078: PARSE_JSON('[1]') into an ARRAY column (VARIANT[]) is cast as SFX-089 does
        if _plainly_variant(value):
            value.replace(_as_array(value.copy()))
        return False
    if kind == _ZONED_KIND:
        return _scalar_kind(value) != "null"
    if kind == _LTZ_KIND and isinstance(value, exp.Literal) and value.is_string:
        _offset_unspaced(value)  # Snowflake reads the offset and keeps the instant, as DuckDB does
        return False
    if kind != _TZ_KIND or (isinstance(value, exp.Var) and value.name.upper() == "DEFAULT"):
        return False
    if isinstance(value, exp.Literal) and value.is_string and _SPACED_OFFSET_TEXT.search(value.name):
        raise _Untranslatable(_SPACED_OFFSET)
    plain = _plain_text(value)
    if not (isinstance(value, (exp.Cast, exp.TryCast)) and value.to.this == exp.DataType.Type.TIMESTAMPTZ):
        value.replace(exp.Cast(this=value.copy(), to=exp.DataType.build("TIMESTAMPTZ")))
    return not plain


def _written_columns(table: object, columns: list[exp.Expression] | None,
                     tables: Tables) -> list[str] | None:
    """The kinds of the columns a write names (all the table's, in order, when it names none), or None when
    the table isn't known."""
    key = _table_key(table)
    spec = tables.get(key) if key is not None else None
    if spec is None:
        return None
    if not columns:
        return [k for _, k in spec]
    kinds = dict(spec)
    return [kinds.get(c.name.lower(), _OTHER_KIND) for c in columns]


def _set_values(assignments: list[exp.Expression], table: object, tables: Tables) -> bool:
    kinds = _written_columns(table, None, tables)
    key = _table_key(table)
    if kinds is None or key is None:
        return False
    named = dict(tables[key])
    unknown = False
    for assignment in assignments:
        if isinstance(assignment, exp.EQ) and isinstance(assignment.this, exp.Column):
            unknown |= _zoned_value(assignment.expression, named.get(assignment.this.name.lower(), _OTHER_KIND))
    return unknown


def _query_values(query: exp.Expression, kinds: list[str]) -> bool:
    """The rows of INSERT ... SELECT, with each value for a TIMESTAMP_TZ column cast as _zoned_value does."""
    if isinstance(query, exp.Select) and len(query.expressions) == len(kinds) \
            and not any(isinstance(item, exp.Star) or (isinstance(item, exp.Column) and isinstance(item.this, exp.Star))
                        for item in query.expressions):
        unknown = False
        for item, kind in zip(list(query.expressions), kinds, strict=True):
            value = item.this if isinstance(item, exp.Alias) else item
            unknown |= _zoned_value(value, kind)
        return unknown
    if not any(k in (_TZ_KIND, _ZONED_KIND) for k in kinds):
        return False  # an LTZ column reads text as DuckDB does
    if _TZ_KIND in kinds:  # a star or a set operation: its columns by place, through a subquery
        names = [f"__sf_c{i}" for i in range(len(kinds))]
        rows = exp.Subquery(this=query.copy(), alias=exp.TableAlias(
            this=exp.to_identifier("__sf_rows"), columns=[exp.to_identifier(n) for n in names]))
        outer = exp.select(*[exp.column(n) for n in names]).from_(rows)
        query.replace(outer)
        _query_values(outer, kinds)
    return True


def _rewrite_zoned_writes(statement: exp.Expression, tables: Tables) -> bool:
    """SFX-074: Snowflake keeps the UTC offset of each value in a TIMESTAMP_TZ column, and DuckDB keeps only its
    instant. Each value INSERT, UPDATE or MERGE writes to a TIMESTAMP_TZ column that a Snowflake cell in this
    session made becomes a cast to TIMESTAMP_TZ, so SFX-071 checks it: text with no offset, or the session
    zone's own, is stored as Snowflake stores it, and text with another offset stops the query (SFN-071).
    True when SFD-002 still applies: a value that isn't text, or a TIMESTAMPTZ column whose Snowflake type
    isn't known here (one not made by a Snowflake cell in this session)."""
    if not tables:
        return False
    if isinstance(statement, exp.Insert):
        target = statement.this
        table = target.this if isinstance(target, exp.Schema) else target
        kinds = _written_columns(table, list(target.expressions) if isinstance(target, exp.Schema) else None, tables)
        source = statement.expression
        if kinds is None or source is None or not any(k in (*_ZONE_KINDS, _ARRAY_KIND) for k in kinds):
            return False
        if isinstance(source, exp.Values):
            unknown = False
            for row in source.expressions:
                values = list(row.expressions) if isinstance(row, exp.Tuple) else [row]
                for value, kind in zip(values, kinds, strict=False):  # a short row stops in DuckDB
                    unknown |= _zoned_value(value, kind)
            return unknown
        return _query_values(source.this if isinstance(source, exp.Subquery) and not source.alias else source,
                             kinds)
    if isinstance(statement, exp.Update):
        return _set_values(list(statement.expressions), statement.this, tables)
    if isinstance(statement, exp.Merge):
        unknown = False
        whens = statement.args.get("whens")
        for when in (whens.expressions if isinstance(whens, exp.Whens) else []):
            then = when.args.get("then")
            if isinstance(then, exp.Update):
                unknown |= _set_values(list(then.expressions), statement.this, tables)
            elif isinstance(then, exp.Insert) and isinstance(then.expression, exp.Tuple):
                columns = list(then.this.expressions) if isinstance(then.this, exp.Tuple) else None
                kinds = _written_columns(statement.this, columns, tables)
                for value, kind in zip(list(then.expression.expressions), kinds or [], strict=False):
                    unknown |= _zoned_value(value, kind)
        return unknown
    return False


def _mark_offsets_and_json(statement: exp.Expression) -> None:
    """SFX-070 and SFX-071, before the rewrites: Snowflake's TO_JSON calls and its casts to TIMESTAMP_TZ are
    marked (a copy keeps the mark), and TO_TIMESTAMP_TZ or TRY_TO_TIMESTAMP_TZ of a column (which sqlglot
    leaves as a function DuckDB doesn't have) becomes the cast it is of text."""
    for node in list(statement.find_all(exp.Anonymous)):
        name = node.name.upper()
        if name in ("TO_TIMESTAMP_TZ", "TRY_TO_TIMESTAMP_TZ") and len(node.expressions) == 1:
            kind = exp.TryCast if name.startswith("TRY_") else exp.Cast
            node.replace(kind(this=node.expressions[0].copy(), to=exp.DataType.build("TIMESTAMPTZ")))
    for found in statement.find_all(exp.Cast, exp.TryCast, exp.JSONFormat):
        if isinstance(found, exp.JSONFormat):
            found.meta[_SNOWFLAKE_TO_JSON] = found.sql(dialect="snowflake")  # the call as written, for its name
        elif isinstance(found, (exp.Cast, exp.TryCast)) and found.to.this == exp.DataType.Type.TIMESTAMPTZ:
            found.meta[_OFFSET_CHECK] = True


def _check_offsets(statement: exp.Expression) -> exp.Expression:
    """SFX-071, on the DuckDB tree: a marked cast of text to TIMESTAMP_TZ gives the instant DuckDB reads, which
    is Snowflake's value when the text has no offset, or has the session zone's own (reading it without its
    offset gives the same instant); text with another offset stops the query by name (SFN-071)."""
    for node in list(statement.find_all(exp.Cast, exp.TryCast)):
        if not node.meta.get(_OFFSET_CHECK):
            continue
        how = "TRY_CAST" if isinstance(node, exp.TryCast) else "CAST"
        template = (f"list_transform([__sf_arg], lambda __sf_tz: CASE WHEN typeof(__sf_tz) = 'VARCHAR' "
                    f"AND {how}(__sf_tz AS TIMESTAMPTZ) IS DISTINCT FROM "
                    f"CAST(TRY_CAST(__sf_tz AS TIMESTAMP) AS TIMESTAMPTZ) "
                    f"{'AND TRY_CAST(__sf_tz AS TIMESTAMPTZ) IS NOT NULL ' if how == 'TRY_CAST' else ''}"
                    f"THEN {_stop_sql(_TZ_OFFSET)} ELSE {how}(__sf_tz AS TIMESTAMPTZ) END)[1]")
        tree = cast(exp.Expression, sqlglot.parse_one(template, read="duckdb"))
        for column in list(tree.find_all(exp.Column)):
            if column.name == "__sf_arg" and not column.table:
                column.replace(node.this.copy())
        if node is statement:
            statement = tree
        else:
            node.replace(tree)
    return statement


# SFX-070: the JSON text with every object's keys sorted, from json_tree's nodes: each node's place is the list
# of its ancestors' keys (an object's) or positions (an array's), so a node comes after its parent, siblings in
# key order, and a container's closing bracket after its last child. The tree is MATERIALIZED: DuckDB 2.0
# otherwise reruns json_tree for each reference in the recursion and drops rows ({"b":1,"a":2} gave {"a":2}).
# A key given twice in one object stops the query, as Snowflake's PARSE_JSON does ("Duplicate field key"):
# the two would share a place, so the text would come out with no comma between them.
_SORTED_JSON = """(
  WITH RECURSIVE __sf_tree AS MATERIALIZED (SELECT * FROM json_tree(CAST(__sf_arg AS JSON))),
  __sf_walk(id, place) AS (
    SELECT id, [{'z': 0, 'k': CAST(NULL AS VARCHAR), 'i': CAST(NULL AS BIGINT)}] FROM __sf_tree WHERE parent IS NULL
    UNION ALL
    SELECT c.id, w.place || [{'z': 0, 'k': CASE WHEN p.type = 'OBJECT' THEN c.key END,
                              'i': CASE WHEN p.type = 'ARRAY' THEN CAST(c.key AS BIGINT) END}]
    FROM __sf_walk AS w JOIN __sf_tree AS c ON c.parent = w.id JOIN __sf_tree AS p ON p.id = w.id),
  __sf_tokens(place, token) AS (
    SELECT w.place, CASE WHEN c.parent IS NOT NULL AND w.place[-1] <> min(w.place[-1]) OVER (PARTITION BY c.parent)
                         THEN ',' ELSE '' END
                    || CASE WHEN p.type = 'OBJECT' THEN CAST(to_json(c.key) AS VARCHAR) || ':' ELSE '' END
                    || CASE c.type WHEN 'OBJECT' THEN '{' WHEN 'ARRAY' THEN '[' ELSE CAST(c.value AS VARCHAR) END
    FROM __sf_walk AS w JOIN __sf_tree AS c ON c.id = w.id LEFT JOIN __sf_tree AS p ON p.id = c.parent
    UNION ALL
    SELECT w.place || [{'z': 1, 'k': CAST(NULL AS VARCHAR), 'i': CAST(NULL AS BIGINT)}],
           CASE c.type WHEN 'OBJECT' THEN '}' ELSE ']' END
    FROM __sf_walk AS w JOIN __sf_tree AS c ON c.id = w.id WHERE c.type IN ('OBJECT', 'ARRAY'))
  SELECT coalesce((SELECT error(concat('Duplicate field key ', c.key)) FROM __sf_tree AS c
                    JOIN __sf_tree AS p ON p.id = c.parent WHERE p.type = 'OBJECT'
                    GROUP BY c.parent, c.key HAVING count(*) > 1 LIMIT 1),
                  string_agg(token, '' ORDER BY place)) FROM __sf_tokens)"""


def _sort_json_keys(statement: exp.Expression) -> exp.Expression:
    """SFX-070, last, on the DuckDB tree: Snowflake's TO_JSON writes an OBJECT's keys sorted at every level
    (TO_JSON(PARSE_JSON('{"b":1,"a":2}')) is {"a":2,"b":1}); DuckDB's keeps them as written."""
    for node in list(statement.find_all(exp.Expression)):
        if not node.meta.get(_SNOWFLAKE_TO_JSON):
            continue
        written = node.meta.pop(_SNOWFLAKE_TO_JSON)
        tree = cast(exp.Expression, sqlglot.parse_one(_SORTED_JSON, read="duckdb"))
        for column in list(tree.find_all(exp.Column)):
            if column.name == "__sf_arg" and not column.table:
                column.replace(node.copy())
        if node is statement:
            return tree
        parent = node.parent
        if isinstance(parent, exp.Select) and any(e is node for e in parent.expressions) and isinstance(written, str):
            tree = cast(exp.Expression, exp.alias_(tree, exp.to_identifier(written, quoted=True)))  # named as written, not by the query
        node.replace(tree)
    return statement


def _differences(statement: exp.Expression) -> list[Note]:
    notes = []
    if isinstance(statement, exp.Create) and statement.expression is not None \
            and (statement.args.get("kind") or "").upper() in ("TABLE", "VIEW") \
            and not (isinstance(statement.this, exp.Schema) and statement.this.expressions) \
            and not _output_names(statement.expression.copy()):
        notes.append(SFD_CASE)  # a column made by an expression with no alias or column list (SFX-072 names the rest)
    if isinstance(statement, exp.Insert) and statement.args.get("overwrite"):
        notes.append(SFD_OVERWRITE)  # SFX-090
    types = {d.this for d in statement.find_all(exp.DataType)}
    called = {str(n.this).upper() for n in statement.find_all(exp.Anonymous)}  # TO_TIMESTAMP_LTZ(column) (SFX-030)
    if any(d.this == exp.DataType.Type.TIMESTAMPTZ and not _offset_checked(d) for d in statement.find_all(exp.DataType)):
        notes.append(SFD_TZ)
    if any(not any(isinstance(side, exp.Literal) and not side.is_string and "." in side.name
                   for side in (d.this, d.expression)) and _fixed(d) is None
           for d in statement.find_all(exp.Div)):  # SFX-035 gives a NUMBER where both sides' types are shown
        notes.append(SFD_DIV)
    # SYSDATE is UTC in Snowflake and here, whatever the session's zone, so it isn't labelled
    if exp.DataType.Type.TIMESTAMPLTZ in types or any(not t.args.get("sysdate")
                                                       for t in statement.find_all(exp.CurrentTimestamp)) \
            or "TO_TIMESTAMP_LTZ" in called:
        notes.append(SFD_LTZ)
    if any(str(getattr(n.args.get("unit"), "name", "") or "").upper() in _DATE_UNITS and _may_be_date(n.this)
           and not _date_trunc_of_a_date(n)
           for n in statement.find_all(exp.TimestampTrunc, exp.DateTrunc, exp.DateAdd)):
        notes.append(SFD_DATE)
    if any(not _typeof_known(n) for n in statement.find_all(exp.Typeof)):
        notes.append(SFD_TYPEOF)
    if any(statement.find_all(exp.ApproxDistinct, exp.Hll, exp.ApproxQuantile)) or any(
            str(n.this).upper() == "DATASKETCHES_HLL" for n in statement.find_all(exp.Anonymous)):
        notes.append(SFD_APPROX)
    if any(str(n.this).upper() == "INTERPOLATE_LINEAR" for n in statement.find_all(exp.Anonymous)):
        notes.append(SFD_LINEAR)
    if any(statement.find_all(exp.Skewness, exp.StddevPop)):
        notes.append(SFD_MOMENTS)
    return notes


# ---------------------------------------------------------------- the rule list for docs/engines.md

# Every rule and note id the code above uses, with what it covers. docs/engines.md holds docs_table()
# word for word (a test checks), so the page can't drift from the code.
CATALOG = (
    ("SFX-001", "Rewritten", ("LATERAL FLATTEN and TABLE(FLATTEN(...)) become DuckDB's json_each, with Snowflake's "
                "columns: KEY is NULL for an array element and INDEX for an object field, PATH is written as "
                "Snowflake writes it (b, b[0], c.d), THIS is the value flattened, OUTER gives one row of NULLs for a value "
                "with nothing to flatten, and PATH => "
                "takes plain names and [n]. A scalar has nothing to flatten (no row, or the OUTER row). A key that isn't a plain name is written in PATH as it is, since "
                "Snowflake's docs don't show how it writes one. MODE => 'OBJECT' or 'ARRAY' flattens only that kind "
                "of value. RECURSIVE => TRUE reads DuckDB's json_tree: a row for every value at every level, with "
                "its parent as THIS and its PATH from the input (c.d, b[1][0]), as in Snowflake's example. SEQ "
                "isn't rewritten, and RECURSIVE with another MODE is SFN-091; "
                "SFD-005 is retired. The columns are named KEY, PATH, INDEX, VALUE and THIS (SFX-073).")),
    ("SFX-002", "Rewritten", ("TO_VARCHAR and TO_CHAR with a date or time format written in the query become "
                "strftime. Elements with no equivalent (quarter, week) aren't rewritten.")),
    ("SFX-003", "Runs only in Snowflake", ("TO_VARCHAR and TO_CHAR with a number format other than SFX-033's: TM, "
                "TM9, TME, EE, X, B, quoted text, or a sign or $ in another place.")),
    ("SFX-004", "Rewritten", ("OBJECT_CONSTRUCT drops a pair whose value is SQL NULL and keeps JSON null, as "
                "Snowflake does. OBJECT_CONSTRUCT(*) isn't rewritten.")),
    ("SFX-005", "Rewritten", ("A VALUES list in FROM gets Snowflake's column names COLUMN1, COLUMN2..., unless "
                "its alias names the columns.")),
    ("SFX-006", "Rewritten", ("SOUNDEX becomes American Soundex in DuckDB SQL (the first letter and three digits). "
                "Text that starts with a non-letter comes back as it is, as in Spark; Snowflake doesn't document that "
                "case.")),
    ("SFX-007", "Rewritten", ("RATIO_TO_REPORT(x) OVER (PARTITION BY ...) becomes x divided by the partition's "
                "sum, null when x is null or the sum is 0. An ORDER BY in its window is dropped, as it doesn't "
                "change the result. x is worked out twice, which matters only when it isn't deterministic "
                "(RANDOM(), for example).")),
    ("SFX-008", "Rewritten", ("HAVERSINE becomes the great-circle distance in kilometres on a sphere of radius "
                "6,371 km.")),
    ("SFX-009", "Rewritten", ("TYPEOF gives Snowflake's type names: NULL_VALUE, BOOLEAN, VARCHAR, ARRAY and OBJECT "
                "for JSON; INTEGER, DECIMAL or DOUBLE for a JSON number by how PARSE_JSON reads it (an exponent "
                "makes it DOUBLE; otherwise INTEGER or DECIMAL while it fits NUMBER); INTEGER, DECIMAL, DOUBLE, "
                "VARCHAR, BOOLEAN, DATE, TIME, TIMESTAMP_NTZ, BINARY and ARRAY for other values; TIMESTAMP_TZ "
                "and TIMESTAMP_LTZ for TO_TIMESTAMP_TZ, TO_TIMESTAMP_LTZ (and TRY_), a cast to either, and "
                "CURRENT_TIMESTAMP (LTZ); SQL NULL for "
                "SQL NULL. A whole number is always INTEGER here, where Snowflake notes it may say DECIMAL. "
                "A JSON number with a fraction whose writing isn't known stops the query (SFN-072), and so does "
                "another timestamp with a time zone (SFN-073). A type with no Snowflake name is SFD-007. The argument "
                "is worked out more than once, which matters only when it isn't deterministic.")),
    ("SFX-010", "Rewritten", ("a / b stops with Snowflake's \"Division by zero\" error when b is 0, where DuckDB gives "
                "infinity or NULL. DIV0 and DIV0NULL still give 0. A divisor that isn't a column or a number is "
                "worked out twice, which matters only when it isn't deterministic.")),
    ("SFX-011", "Rewritten", ("IS_<type> and AS_<type> (INTEGER, DECIMAL, NUMBER, DOUBLE, REAL, BOOLEAN, CHAR, "
                "VARCHAR, ARRAY, OBJECT, BINARY, DATE, DATE_VALUE, TIME, TIMESTAMP_NTZ) test and read the type a "
                "VARIANT holds, as Snowflake names it: a PARSE_JSON value by its JSON type, a TO_VARIANT value by "
                "the type it was made from. AS_<type> gives NULL for any other type. A JSON integer too big for 64 "
                "bits is DOUBLE here.")),
    ("SFX-012", "Rewritten", ("A JSON value cast to text (v:a::string, v['a']::string, TO_VARCHAR(v:a), "
                "PARSE_JSON(...)::varchar, GET(o, 'key')::varchar, STRIP_NULL_VALUE(...)::varchar) gives a string without its JSON quotes, and JSON null gives SQL NULL, as "
                "in Snowflake: DuckDB's cast keeps the quotes and writes 'null'. A table's column whose type the "
                "statement doesn't show is cast as written.")),
    ("SFX-013", "Rewritten", ("[i] on a value read from PARSE_JSON stays 0-based, and [i] with an integer column on "
                "an ARRAY becomes 1-based, as DuckDB needs. Where the type can't be told from the statement (a "
                "table's column), [i] is taken for an ARRAY.")),
    ("SFX-014", "Rewritten", ("HLL becomes APPROX_COUNT_DISTINCT, DATASKETCHES_HLL the same estimate as a DOUBLE (its "
                "max_log_k is dropped), and APPROX_PERCENTILE returns a DOUBLE, as in Snowflake. HLL(*) and HLL of "
                "more than one value aren't rewritten. BITMAP_BUCKET_NUMBER and BITMAP_BIT_POSITION run as "
                "arithmetic on 32,768-bit buckets.")),
    ("SFX-015", "Rewritten", ("OCTET_LENGTH counts bytes (a column is taken for text; a BINARY column stops with "
                "DuckDB's error). MD5_NUMBER_LOWER64 and MD5_NUMBER_UPPER64 read MD5's last and first 64 bits. "
                "WIDTH_BUCKET gives 0 below min_value, num_buckets + 1 at or above max_value, and NULL when any "
                "argument is NULL; min_value at or above max_value stops with an error. TRY_BASE64_DECODE_STRING, TRY_BASE64_DECODE_BINARY, TRY_HEX_DECODE_STRING and "
                "TRY_HEX_DECODE_BINARY give NULL where the text doesn't decode; an alphabet argument isn't "
                "rewritten. SOUNDEX_P123 keeps the second letter's number (Pfister is P123). GETBIT reads a bit "
                "of a whole number (0 to 127). BITAND_AGG, BITOR_AGG and BITXOR_AGG round a decimal to a whole "
                "number first. Arguments are "
                "worked out more than once, which matters only when they aren't deterministic.")),
    ("SFX-016", "Rewritten", ("OBJECT_DELETE, OBJECT_PICK, OBJECT_INSERT, OBJECT_AGG, TO_OBJECT and ARRAYS_TO_OBJECT run "
                "on DuckDB JSON with Snowflake's NULL rules: a SQL NULL key or value is left out and JSON null is "
                "kept; an existing key in OBJECT_INSERT without updateFlag, a repeated key in OBJECT_AGG and "
                "arrays of unequal length stop with an error (OBJECT_AGG's text is DuckDB's \"Map keys must be unique\"). "
                "OBJECT_INSERT of a SQL NULL value leaves the object as it is, an existing key too, as the docs "
                "don't say otherwise; OBJECT_AGG of no rows is NULL. OBJECT_PICK with one argument takes it for an "
                "array only when it is written as one ([...], ARRAY_CONSTRUCT or PARSE_JSON); a column is a key. "
                "OBJECT_AGG(DISTINCT ...) isn't rewritten. Objects "
                "keep their keys in order, as Snowflake does, and an object constant ({'a': 1}) reads its keys "
                "as text. Arguments are worked out more than once, which matters only when they aren't "
                "deterministic.")),
    ("SFX-017", "Rewritten", ("TIME(x) is a cast to TIME, as TO_TIME(x) is: the time of a string or a timestamp. "
                "CURRENT_TIMESTAMP and a cast to TIMESTAMP_TZ or TIMESTAMP_LTZ go through TIMESTAMP, the "
                "local time; a TIMESTAMP_TZ column stops with DuckDB's cast error, since its type isn't known "
                "here. TIMESTAMP_FROM_PARTS and TIMESTAMP_NTZ_FROM_PARTS carry a part outside its range over "
                "(seconds of -3600 is an hour earlier). TO_TIMESTAMP and TO_TIMESTAMP_NTZ of a number are seconds "
                "since 1970, with no time zone; of a column, a number is read that way, text holding a whole "
                "number by its size, and anything else is cast to TIMESTAMP, with a UTC offset in text dropped. A TIMESTAMP_TZ "
                "column gives the session time zone's wall clock, since DuckDB doesn't keep a value's own offset, "
                "where Snowflake gives the value's own local time. TIMESTAMP_TZ_FROM_PARTS with no time zone "
                "argument is in the session's time zone.")),
    ("SFX-018", "Rewritten", ("CONDITIONAL_TRUE_EVENT and CONDITIONAL_CHANGE_EVENT count events from each "
                "partition's first row in ORDER BY order (a NULL is neither true nor a change), and "
                "INTERPOLATE_FFILL, INTERPOLATE_BFILL and INTERPOLATE_LINEAR fill a NULL from the rows before "
                "and after it. CONDITIONAL_CHANGE_EVENT, and CONDITIONAL_TRUE_EVENT of a LAG or LEAD, are worked "
                "out in a subquery over the SELECT's FROM and WHERE, so they are rewritten only in a SELECT from "
                "one table or subquery without JOIN, GROUP BY, HAVING or an aggregate. A window frame isn't "
                "allowed, as in Snowflake, and INTERPOLATE_LINEAR needs one ORDER BY expression: a number, DATE "
                "or timestamp.")),
    ("SFX-019", "Rewritten", ("ARRAY_DISTINCT keeps each value where it first appears, and one NULL, as "
                "Snowflake does. ARRAY_FLATTEN of an array with a NULL in place of an array is NULL. ARRAY_INSERT "
                "past the end fills the gap with NULLs, where Snowflake leaves empty elements.")),
    ("SFX-020", "Rewritten", "ALTER SESSION SET TIMEZONE = '...' becomes DuckDB's SET TimeZone, for the statements after it."),
    ("SFX-021", "Rewritten", ("REGEXP_SUBSTR and REGEXP_SUBSTR_ALL with the 'e' parameter and no group number, "
                "or group 0, give the first group, as in Snowflake, when the pattern is written in the query "
                "and has a group.")),
    ("SFX-022", "Rewritten", ("TO_TIMESTAMP of a string written in the query that holds a whole number reads it "
                "as seconds, milliseconds, microseconds or nanoseconds by its size, as Snowflake does. A column "
                "is read as before.")),
    ("SFX-023", "Rewritten", ("GET and the : path read a VARIANT made with TO_VARIANT or a cast to VARIANT as JSON, "
                "as Snowflake does.")),
    ("SFX-025", "Rewritten", ("MERGE with WHEN MATCHED ... UPDATE stops when a target row matches more than one "
                "source row, as Snowflake does by default (here also when those rows would give the same values, or a "
                "DELETE clause would take the row). PIVOT ... IN ('a', ...) names its columns 'a' with the quotes. "
                "$name reads the session variable, and IDENTIFIER($name) the name the same cell sets it to. "
                "ARRAY_SIZE of a JSON or VARIANT value is NULL when it isn't an array. A VARIANT column holding an object or "
                "array, cast to text, is JSON text. SAMPLE ROW and SAMPLE BLOCK are BERNOULLI and SYSTEM sampling.")),
    ("SFX-024", "Rewritten", ("An ARRAY column or cast becomes a list of VARIANT values, so it holds what "
                "ARRAY_CONSTRUCT makes and can read a JSON array. An OBJECT column or cast becomes JSON.")),
    ("SFX-026", "Rewritten", ("REGEXP_SUBSTR is NULL when nothing matches. CEIL and FLOOR with a written scale stay exact for a NUM"
                "BER. EDITDISTANCE with a negative maximum is 0. NEXT_DAY and PREVIOUS_DAY read the first two letters of the day, after any leading spaces. CONTAINS with NULL is NULL. TIME_SLICE counts slices from 1970-01-01 (weeks from Monday 1969-12-29). TO_DATE and a cast to DATE of a string written in the query read MM/DD/YYYY and DD-MON-YYYY, and TO_DATE of a string holding a whole number reads it as epoch seconds, milliseconds, microseconds or nanoseconds by its size.")),
    ("SFX-027", "Rewritten", ("CREATE TABLE makes a table as Snowflake does: PRIMARY KEY, UNIQUE and FOREIGN KEY "
                "aren't enforced, so they are dropped, and a PRIMARY KEY column keeps NOT NULL, which the "
                "constraint implies. AUTOINCREMENT and IDENTITY columns take their DEFAULT from a sequence that "
                "starts and steps as written (1 and 1 unless given); Snowflake's values are unique but not always "
                "one after another, so these are among those it could give. The sequence stays in the session when the "
                "table is replaced or dropped. TRANSIENT and CLUSTER BY are dropped, "
                "as they don't change what a query reads. In MERGE, UPDATE SET target.column = ... names the "
                "target's column. START TRANSACTION is BEGIN.")),
    ("SFX-028", "Rewritten", ("The regular expression parameters m (^ and $ match at each line) and s (. matches "
                "a line break) are read as Snowflake reads them, also together ('sm'), in REGEXP_LIKE, RLIKE, "
                "REGEXP_REPLACE, REGEXP_SUBSTR and REGEXP_SUBSTR_ALL. The c parameter is taken in REGEXP_COUNT and "
                "REGEXP_INSTR too. An empty pattern matches nothing, except in REGEXP_LIKE and its aliases, where it "
                "matches only an empty subject.")),
    ("SFX-029", "Rewritten", ("A timestamp or time cast to text (::VARCHAR, CAST, TRY_CAST, and TO_VARCHAR or "
                "TO_CHAR with no format), or joined with || or CONCAT, is written in Snowflake's default output "
                "formats: TIMESTAMP_NTZ as YYYY-MM-DD HH24:MI:SS.FF3, TIMESTAMP_LTZ and TIMESTAMP_TZ with the "
                "session time zone's offset as TZHTZM after it, and TIME as HH24:MI:SS.")),
    ("SFX-030", "Rewritten", ("TO_TIMESTAMP_LTZ of a column reads it by its type when the query "
                "runs: a number is seconds since 1970 UTC, text holding a whole number is read by its size, and text "
                "with no time zone, a DATE or a TIMESTAMP_NTZ is a time in the session's time zone. Text with an "
                "offset (after a space too) and a value with a time zone keep their instant.")),
    ("SFX-031", "Rewritten", ("LEFT, RIGHT and SUBSTR of a number, date, time, timestamp or boolean cut its text, as "
                "Snowflake converts it to VARCHAR: a timestamp as YYYY-MM-DD HH24:MI:SS.FF3 (with +HHMM for "
                "TIMESTAMP_LTZ and TIMESTAMP_TZ), a time as HH24:MI:SS, and a FLOAT without a trailing .0. A VARIANT holding "
                "a string cuts that string, and an ARRAY, an OBJECT or another VARIANT its JSON text.")),
    ("SFX-032", "Rewritten", ("A FLOAT written as text (TO_VARCHAR, TO_CHAR with no format, a cast to VARCHAR) has "
                "no trailing zeros and up to 15 significant digits, with an exponent past them, as Snowflake writes it: "
                "100 is '100', 1e15 is '1e+15', 1/3 is '0.333333333333333', and inf, -inf and NaN. A column is "
                "written so when it holds a DOUBLE when the query runs.")),
    ("SFX-033", "Rewritten", ("TO_VARCHAR and TO_CHAR of a number with a fixed-position format of 9, 0, '.', D, ',', G, "
                "$, S or MI at the start or end, and FM: a 9 leaves a leading or trailing zero blank (a zero whole part "
                "is one 0), a place is kept for the sign before the first digit, and the value is rounded to the "
                "format's places. More whole digits than places stop the query (SFN-037).")),
    ("SFX-034", "Rewritten", ("REAL and FLOAT4 are 64-bit, as every Snowflake FLOAT is. A cast to INT, INTEGER, BIGINT, "
                "SMALLINT, TINYINT or BYTEINT reads the value as NUMBER(38, 0): hexadecimal text is not a number, and "
                "a FLOAT or a fraction rounds half away from zero (2.5 is 3). The value is a 64-bit BIGINT (SFX-080), "
                "and one past 64 bits stops the query (SFN-036).")),
    ("SFX-035", "Rewritten", ("/, DIV0 and DIV0NULL of two NUMBER values the statement shows (numbers written in the "
                "query, casts to NUMBER or a whole-number type, and arithmetic on them) give a NUMBER with the "
                "numerator's scale plus 6, at most 12, rounded half away from zero (2 / 7 is 0.285714); * keeps at "
                "most 12 places unless an input has more; whole numbers written in the query whose arithmetic passes "
                "32 bits are NUMBER(38, 0). Division of a column of unknown type is SFD-003.")),
    ("SFX-036", "Rewritten", ("ROUND with a negative scale works on a value widened to 128 bits first, so ROUND(2147483647, "
                "-1) is 2147483650.")),
    ("SFX-070", "Rewritten", ("TO_JSON writes an object's keys in sorted order at every level, as Snowflake keeps "
                "an OBJECT's keys, and writes an object a VARIANT column holds as JSON (DuckDB 1.x's TO_JSON "
                "wrote it as quoted text). SFD-014 is retired.")),
    ("SFX-071", "Rewritten", ("TO_TIMESTAMP_TZ and TRY_TO_TIMESTAMP_TZ of a column run as a cast to TIMESTAMP_TZ. "
                "A cast to TIMESTAMP_TZ (and TO_TIMESTAMP_TZ, TRY_TO_TIMESTAMP_TZ) of text with no offset, or with "
                "the session zone's own offset at that time, gives Snowflake's value; text with another offset "
                "stops the query (SFN-071).")),
    ("SFX-072", "Rewritten", ("CREATE TABLE, CREATE TEMPORARY TABLE, CREATE VIEW, CREATE SCHEMA and ALTER TABLE "
                "store an unquoted name in upper case, as Snowflake does (MyCol becomes MYCOL): the object and the "
                "schema it is made in (mysch.tab), its columns, a column list (CREATE VIEW v (a, b) AS), a column "
                "or alias of CREATE ... AS and CREATE VIEW, an alias column list of VALUES (AS t(c1, c2), SFX-073), "
                "a renamed table or column, an added column. A quoted name keeps its case.")),
    ("SFX-073", "Rewritten", ("A query's result names a column, or an unquoted alias, in upper case, as Snowflake "
                "resolves an unquoted name (SELECT last_name gives LAST_NAME, AS area_of_circle gives AREA_OF_CIRCLE): in "
                "each SELECT, in * RENAME and * REPLACE, and in an alias column list (AS v(a, b), WITH c(a) AS). A "
                "quoted name keeps its case. A column made by an expression with no alias keeps DuckDB's name (SFD-001).")),
    ("SFX-074", "Rewritten", ("INSERT, UPDATE and MERGE check each value they write to a TIMESTAMP_TZ column that a "
                "Snowflake cell in this session made (this cell or an earlier one), as SFX-071 checks a cast: text "
                "with no offset, or the session zone's own, is stored as Snowflake stores it; text with another "
                "offset stops the query (SFN-071). Any other value, and a column whose Snowflake type isn't known "
                "here, is SFD-002. INSERT ... SELECT * reads the query's columns by place.")),
    ("SFX-075", "Rewritten", ("An array written with two of text, numbers and booleans in it (ARRAY_CONSTRUCT, "
                "ARRAY_CONSTRUCT_COMPACT, and ARRAY_INSERT, ARRAY_PREPEND or ARRAY_APPEND of the other kind to one) "
                "is a list of VARIANT values, as an ARRAY column is (SFX-024), so each element keeps its own type. "
                "So is one with whole and fractional numbers written side by side (ARRAY_CONSTRUCT(1, 2.5)), so 1 "
                "stays 1 and isn't read back as 1.0. SFN-025, which refused it, is retired.")),
    ("SFX-076", "Rewritten", ("CURRENT_TIME(p) and LOCALTIME(p), with p a whole number from 0 to 9, give the time "
                "cut to p digits after the second; DuckDB keeps 6, so 6 to 9 keep them all.")),
    ("SFX-077", "Rewritten", ("::BOOLEAN, CAST, TRY_CAST, TO_BOOLEAN and TRY_TO_BOOLEAN of text read it as "
                "Snowflake does, with case ignored. 'true', 't', 'yes', 'y', 'on' and '1' are TRUE, 'false', 'f', "
                "'no', 'n', 'off' and '0' are FALSE, and other text stops the query (NULL with TRY_CAST and "
                "TRY_TO_BOOLEAN). A number is FALSE for 0 and TRUE for any other, as before.")),
    ("SFX-078", "Rewritten", ("DATE_PART and EXTRACT with epoch_second (or epoch, epoch_seconds), "
                "epoch_millisecond, epoch_microsecond and epoch_nanosecond give a whole number, with the fraction "
                "of the unit cut off, as Snowflake's DATE_PART example shows. epoch_millisecond, epoch_microsecond "
                "and epoch_nanosecond of a DATE stop the query, as Snowflake doesn't support them for a DATE. A "
                "time before 1970 with a fraction of the unit is SFN-077.")),
    ("SFX-080", "Rewritten", ("INT, INTEGER, BIGINT, SMALLINT, TINYINT and BYTEINT are Snowflake's NUMBER(38, 0). A "
                "cast to one rounds as a cast to NUMBER does, half away from zero (2.5::FLOAT::INT and "
                "PARSE_JSON('2.5')::INT are 3, where DuckDB rounded a DOUBLE half to even), and a column or cast of one "
                "is a 64-bit BIGINT, so 3000000000::INT and an INT column hold 3000000000. Past 64 bits it stops "
                "(SFN-036).")),
    ("SFX-081", "Rewritten", ("MONTHS_BETWEEN counts the time of day in the fraction of a month, as Snowflake does "
                "(a month is 31 days). Before, it was worked out from the dates alone.")),
    ("SFX-082", "Rewritten", ("ROUND(x, scale, 'HALF_TO_EVEN') of a NUMBER rounds a value exactly half way to the even "
                "neighbor in decimal arithmetic, on both DuckDB versions (DuckDB 1.x went through DOUBLE). A FLOAT "
                "with a rounding mode stops, as Snowflake doesn't take one (SFN-081).")),
    ("SFX-083", "Rewritten", ("ARRAY_CAT with a NULL argument is NULL, also when the first is written with "
                "ARRAY_CONSTRUCT. ARRAY_AGG of no rows, or of only NULLs, is an empty array. LISTAGG with no delimiter "
                "joins with an empty string (DuckDB's default is a comma), and of no rows or only NULLs is an empty "
                "string.")),
    ("SFX-087", "Rewritten", ("=, <>, <, >, BETWEEN, GREATEST, LEAST, MIN, MAX and ORDER BY of VARIANT values "
                "compare numbers as numbers (10 > 9, 10 = 10.0), strings by their text and booleans false before "
                "true; DuckDB compared their JSON text. Values of different types stop (SFN-086), but = and <> "
                "call them unequal. Two arrays or objects are equal when their JSON text is, so an object's keys "
                "count in the order they're written. A whole number past 2^53 compared with a decimal is compared "
                "as a DOUBLE.")),
    ("SFX-088", "Rewritten", ("An ARRAY (an ARRAY column, a cast to ARRAY, an element that is itself an array "
                "such as arr[0], or a function's result) cast to text (::VARCHAR, TO_VARCHAR, ||, CONCAT) is its JSON text, "
                "as Snowflake writes it ([\"a\",\"b\"], [2,1]), for an array of whole numbers, text, booleans, dates or "
                "VARIANT values; DuckDB wrote [a, b]. A VARIANT value holding a string (FLATTEN's VALUE) cast to text "
                "is the string without its quotes. Other arrays stop (SFN-087).")),
    ("SFX-089", "Rewritten", ("A VARIANT (a path such as v:tags, PARSE_JSON, a cast to VARIANT) given to an "
                "ARRAY function where it takes an array (ARRAY_CONTAINS, ARRAY_POSITION, ARRAY_SLICE, ARRAY_TO_STRING, "
                "ARRAY_CAT, ARRAYS_OVERLAP, TRANSFORM, FILTER and the rest) is cast to ARRAY, as Snowflake casts it; "
                "DuckDB stopped with a binder error, and ARRAY_SLICE cut the JSON text. ARRAY_CONTAINS and "
                "ARRAY_POSITION over such an array find a number whatever its type (2 finds the JSON 2). One that "
                "holds an object, string, number or boolean stops (SFN-088). A VARIANT column of a table this session "
                "made counts too. ARRAY_SORT, ARRAY_MIN and ARRAY_MAX of such an array, an ARRAY column or a cast to "
                "ARRAY order numbers, text or booleans by value (DuckDB put -1 after 7); other arrays stop (SFN-092). "
                "[n] on an ARRAY or VARIANT column of such a table, and GET(v, n), read from 0, and a negative n is "
                "NULL.")),
    ("SFX-090", "Rewritten", ("INSERT OVERWRITE INTO t [(columns)] query runs as one MERGE that removes every row "
                "of t and inserts the query's rows, so it is all or nothing, as Snowflake's is: a query that stops, a "
                "value that won't convert or a NOT NULL column left NULL leaves the table as it was, and the query "
                "reads the table as it was before. Columns left out of a column list take their DEFAULT. It counts "
                "the rows it removed too (SFD-015).")),
    ("SFX-091", "Rewritten", ("CREATE TABLE t (a NUMBER(38, 0), b VARCHAR) AS query gives the query's columns the "
                "listed names and types, in order (a column with no type keeps the query's); DuckDB takes no types "
                "there. It stays one statement, so a query that stops leaves an old table as it was.")),
    ("SFX-092", "Rewritten", ("CREATE TABLE and CREATE VIEW leave out SECURE, COPY GRANTS, DATA_RETENTION_TIME_IN_DAYS, "
                "MAX_DATA_EXTENSION_TIME_IN_DAYS and CHANGE_TRACKING, which change nothing a query here answers. A "
                "COMMENT on the table or view, or on a table's column, and ALTER TABLE ... SET COMMENT, become COMMENT "
                "ON, as DuckDB keeps comments; DuckDB keeps none on a view's column, so that one is left out.")),
    ("SFX-093", "Rewritten", ("CREATE SEQUENCE is DuckDB's, with Snowflake's defaults (START 1, INCREMENT 1) and "
                "64-bit range; ORDER and NOORDER change nothing here, as each value comes in order, and a COMMENT "
                "becomes COMMENT ON. seq.NEXTVAL is nextval('SEQ'), also in a column's DEFAULT; a NEXTVAL column of a "
                "table the query reads stays that column.")),
    ("SFX-094", "Rewritten", ("PIVOT ... FOR c IN (ANY [ORDER BY c]) pivots on every value c holds, as DuckDB's own "
                "PIVOT statement in a subquery: the rest of the table's columns group the rows, and each new column "
                "is named as Snowflake names one written out ('2023_Q1' with its quotes for text, and an aggregate's "
                "alias after an underscore), in ascending order. DEFAULT ON NULL (x) gives x for a NULL result, "
                "with ANY or a list of values. What still runs only in Snowflake is SFN-024.")),
    ("SFX-095", "Rewritten", ("A VARIANT given to a string function where it takes text (UPPER, LOWER, INITCAP, LENGTH, "
                "TRIM, SUBSTR, REPLACE, LEFT, RIGHT, SPLIT_PART, STARTSWITH, ENDSWITH, CONTAINS, POSITION, LPAD, "
                "RPAD, REGEXP_LIKE, REGEXP_REPLACE, REGEXP_SUBSTR, REPEAT, REVERSE, ASCII, SOUNDEX, TRANSLATE) is cast "
                "to VARCHAR first, as Snowflake casts it: UPPER(v:name) of \"pine\" is PINE and LENGTH 4, without the "
                "JSON quotes. A path, PARSE_JSON, a cast to VARIANT and FLATTEN's VALUE and THIS are such values; a "
                "table's column whose type the statement doesn't show is read as it is (SFD-009). INITCAP of "
                "anything but a name or a literal reads its argument once.")),
    ("SFX-086", "Rewritten", ("$1, $2, ... read a column of the FROM clause by its position (SELECT $1, $2 FROM "
                "VALUES (1, 'one')), in the SELECT list, WHERE and ON. A bare $1 in the SELECT list is named $1, "
                "as in Snowflake.")),
    ("SFX-000", "Runs only in Snowflake", "Anything else sqlglot can't write for DuckDB."),
    ("SFD-001", "Runs, with a difference: " + SFD_CASE.title, SFD_CASE.reason),
    ("SFD-002", "Runs, with a difference: " + SFD_TZ.title, SFD_TZ.reason),
    ("SFD-003", "Runs, with a difference: " + SFD_DIV.title, SFD_DIV.reason),
    ("SFD-004", "Runs, with a difference: " + SFD_LTZ.title, SFD_LTZ.reason),
    ("SFD-006", "Runs, with a difference: " + SFD_DATE.title, SFD_DATE.reason),
    ("SFD-007", "Runs, with a difference: " + SFD_TYPEOF.title, SFD_TYPEOF.reason),
    ("SFD-009", "Runs, with a difference: " + SFD_BRACKET.title, SFD_BRACKET.reason),
    ("SFD-010", "Runs, with a difference: " + SFD_APPROX.title, SFD_APPROX.reason),
    ("SFD-011", "Runs, with a difference: " + SFD_LINEAR.title, SFD_LINEAR.reason),
    ("SFD-013", "Runs, with a difference: " + SFD_MOMENTS.title, SFD_MOMENTS.reason),
    ("SFD-015", "Runs, with a difference: " + SFD_OVERWRITE.title, SFD_OVERWRITE.reason),
    ("SFN-001", "Runs only in Snowflake", "Streams."),
    ("SFN-002", "Runs only in Snowflake", "Tasks."),
    ("SFN-003", "Runs only in Snowflake", "Dynamic tables (their SELECT can be tried on its own)."),
    ("SFN-004", "Runs only in Snowflake", "Snowflake Scripting, procedures, user-defined functions and CALL."),
    ("SFN-005", "Runs only in Snowflake", "EXECUTE IMMEDIATE."),
    ("SFN-006", "Runs only in Snowflake", "Time travel: AT and BEFORE."),
    ("SFN-007", "Runs only in Snowflake", "UNDROP and zero-copy CLONE."),
    ("SFN-008", "Runs only in Snowflake", "Stages: @stage references, COPY INTO, PUT, GET, LIST, REMOVE."),
    ("SFN-009", "Runs only in Snowflake", "USE, SHOW and DESCRIBE."),
    ("SFN-010", "Runs only in Snowflake", ("GRANT, REVOKE, and ALTER of Snowflake settings (policies, tags, "
                "suspend and resume).")),
    ("SFN-011", "Runs only in Snowflake", ("Snowflake-only objects: stages, pipes, warehouses, roles, users, shares, "
                "integrations, file formats, policies, tags. Sequences run (SFX-093).")),
    ("SFN-012", "Runs only in Snowflake", "Cortex AI functions."),
    ("SFN-013", "Runs only in Snowflake", ("TIMESTAMP_TZ text with an offset after a space; DuckDB reads it as a "
                "time zone name.")),
    ("SFN-014", "Runs only in Snowflake", ("Context functions about the Snowflake account, session or client: "
                "CURRENT_ACCOUNT, CURRENT_ACCOUNT_NAME, CURRENT_AVAILABLE_ROLES, CURRENT_CLIENT, CURRENT_IP_ADDRESS, "
                "CURRENT_ORGANIZATION_NAME, CURRENT_REGION, CURRENT_ROLE_TYPE, CURRENT_SECONDARY_ROLES, "
                "CURRENT_SESSION, CURRENT_STATEMENT, CURRENT_TRANSACTION, CURRENT_WAREHOUSE and LAST_QUERY_ID, and "
                "CURRENT_USER, CURRENT_ROLE, CURRENT_DATABASE and CURRENT_SCHEMA, for which DuckDB would name its "
                "own session.")),
    ("SFN-015", "Runs only in Snowflake", ("IS_TIMESTAMP_LTZ, IS_TIMESTAMP_TZ, AS_TIMESTAMP_LTZ and AS_TIMESTAMP_TZ: "
                "DuckDB keeps one kind of timestamp with a time zone.")),
    ("SFN-016", "Runs only in Snowflake", ("Sketch and bitmap states in Snowflake's own format: HLL_ACCUMULATE, "
                "HLL_COMBINE, HLL_ESTIMATE, HLL_EXPORT, HLL_IMPORT, the DATASKETCHES_HLL_ACCUMULATE, _COMBINE and "
                "_ESTIMATE functions, APPROX_TOP_K and its _ACCUMULATE, _COMBINE and _ESTIMATE, the "
                "APPROX_PERCENTILE_ACCUMULATE, _COMBINE and _ESTIMATE functions, MINHASH, MINHASH_COMBINE, "
                "APPROXIMATE_SIMILARITY, APPROXIMATE_JACCARD_INDEX, BITMAP_CONSTRUCT_AGG, BITMAP_COUNT and "
                "BITMAP_OR_AGG.")),
    ("SFN-017", "Runs only in Snowflake", ("SEARCH and SEARCH_IP (Snowflake's search analyzers), COLLATE (Snowflake "
                "collation specifications), HASH and HASH_AGG (Snowflake's own hash), and XML: CHECK_XML, PARSE_XML, "
                "XMLGET, TO_XML.")),
    ("SFN-018", "Runs only in Snowflake", ("DECFLOAT, TO_DECFLOAT and TRY_TO_DECFLOAT: DuckDB has no decimal "
                "floating-point type.")),
    ("SFN-019", "Runs only in Snowflake", "MATCH_RECOGNIZE: DuckDB has no row pattern matching."),
    ("SFN-020", "Runs only in Snowflake", ("INSERT OVERWRITE with a column list and a query whose number of columns "
                "isn't plain from the SQL (SELECT *), or isn't the list's: the rewrite (SFX-090) names the query's "
                "columns in order.")),
    ("SFN-021", "Runs only in Snowflake", ("UNIFORM with a generator other than RANDOM() (a number, a column or "
                "a seeded RANDOM): Snowflake's series from it can't be reproduced here.")),
    ("SFN-022", "Runs only in Snowflake", ("ALTER SESSION, other than SET TIMEZONE: other session parameters "
                "and UNSET change how Snowflake itself reads or prints values.")),
    ("SFN-023", "Runs only in Snowflake", ("IDENTIFIER($name) where the same cell doesn't set the variable to a "
                "string first: its value isn't known here.")),
    ("SFN-024", "Runs only in Snowflake", ("PIVOT ... IN (subquery): DuckDB's PIVOT takes a list of values. IN (ANY) "
                "runs (SFX-094), except in a view, beside other values, ordered by anything but the pivot column "
                "ascending, and it stops by name when the column holds NULL (Snowflake gives NULL its own column) "
                "or, with ORDER BY, a value that isn't text (DuckDB would put 10 before 2).")),
    ("SFN-026", "Runs only in Snowflake", ("INSERT ALL and INSERT FIRST: DuckDB has no multi-table INSERT, and "
                "separate INSERTs wouldn't be one statement.")),
    ("SFN-027", "Runs only in Snowflake", ("CREATE TABLE ... LIKE: Snowflake copies the other table's defaults and "
                "constraints, which the rewrite can't see.")),
    ("SFN-028", "Runs only in Snowflake", "TRUNCATE TABLE IF EXISTS: DuckDB's TRUNCATE has no IF EXISTS."),
    ("SFN-029", "Runs only in Snowflake", ("ALTER TABLE with more than one column, and ALTER TABLE ... SWAP WITH: "
                "DuckDB's ALTER TABLE changes one column at a time and has no SWAP.")),
    ("SFN-030", "Runs only in Snowflake", ("CREATE, ALTER or DROP after BEGIN in the same cell: Snowflake commits "
                "the open transaction first, and DuckDB doesn't.")),
    ("SFN-031", "Runs only in Snowflake", ("A regular expression written with a non-greedy quantifier ('*?', '+?', "
                "'??') or a backreference ('\\1') in the pattern, which Snowflake doesn't support, or with what RE2 "
                "can't read or reads another way: a lookahead or lookbehind, an atomic group ('(?>'), a quantifier "
                "right after another ('a**'), '\\Z', '\\C', a word start or end ('\\<', '\\>'), a repeat with no "
                "lower bound ('{,3}'), or a collating element or equivalence class ('[[.x.]]', '[[=x=]]'). With DuckDB 1.x, "
                "also REGEXP_COUNT, REGEXP_INSTR, REGEXP_SUBSTR_ALL and REGEXP_SUBSTR with an occurrence, with a "
                "pattern that can match empty text at ^, $, \\b or \\B, whose empty matches DuckDB 1.x counts "
                "twice. See Regular expressions in Snowflake SQL.")),
    ("SFN-032", "Runs only in Snowflake", ("A UNION, INTERSECT or MINUS with text written in one SELECT and a number "
                "in another in the same column: Snowflake converts the text to a number (and stops on text that isn't "
                "one), and DuckDB makes the column text.")),
    ("SFN-033", "Runs only in Snowflake", ("Nanoseconds: text with a nonzero digit of a second past the sixth cast "
                "to a timestamp or time, DATEADD, TIMEADD or TIMESTAMPADD by NANOSECOND, a nanosecond part of "
                "TIMESTAMP_FROM_PARTS or TIME_FROM_PARTS, and TO_TIMESTAMP with scale 7 to 9, unless the "
                "nanoseconds are written as whole microseconds. Snowflake keeps nanoseconds; DuckDB keeps "
                "microseconds.")),
    ("SFN-034", "Runs only in Snowflake", ("LEFT, RIGHT and SUBSTR of a BINARY value: Snowflake cuts its bytes, "
                "and DuckDB's functions take only text. A BINARY column stops when the query runs.")),
    ("SFN-035", "Runs only in Snowflake", ("TO_NUMBER, TO_DECIMAL, TO_NUMERIC and their TRY_ forms with a format: "
                "Snowflake's rules for reading text by a format aren't rewritten.")),
    ("SFN-036", "Runs only in Snowflake", ("A cast to INT, INTEGER, BIGINT, SMALLINT, TINYINT or BYTEINT of a whole "
                "number past 64 bits (the query stops at that row). Snowflake's NUMBER(38, 0) holds 38 digits, so "
                "cast to NUMBER(38, 0) instead.")),
    ("SFN-037", "Runs only in Snowflake", ("TO_CHAR of a number with more whole digits than its format has places (the "
                "query stops at that row), which Snowflake prints as #.")),
    ("SFN-070", "Runs only in Snowflake", ("JAROWINKLER_SIMILARITY: Snowflake doesn't document its score, and "
                "DuckDB's differs from it for pairs in Snowflake's own example. SFD-012 is retired.")),
    ("SFN-071", "Runs only in Snowflake", ("TIMESTAMP_TZ from text with a UTC offset other than the session zone's "
                "(the query stops at that row; also text written to a TIMESTAMP_TZ column, SFX-074), and TO_TIMESTAMP_TZ with TZH or TZM in its format, because DuckDB keeps the "
                "instant, not the offset.")),
    ("SFN-072", "Runs only in Snowflake", ("TYPEOF, IS_DECIMAL, AS_DECIMAL and AS_NUMBER of a JSON number with a "
                "fraction or exponent read from a column or a path (the query stops at that row), because Snowflake's answer "
                "depends on how the number was written, which DuckDB doesn't keep. Of PARSE_JSON(text) itself, of a "
                "path into PARSE_JSON of text in the query, or of a TO_VARIANT value, they run. SFD-008 is retired.")),
    ("SFN-073", "Runs only in Snowflake", ("TYPEOF of a timestamp with a time zone from a column or a computed value "
                "(the query stops at that row), because Snowflake names TIMESTAMP_TZ and TIMESTAMP_LTZ apart, and DuckDB keeps "
                "one type for both. TYPEOF of TO_TIMESTAMP_TZ, TO_TIMESTAMP_LTZ, a cast to either, or "
                "CURRENT_TIMESTAMP runs (SFX-009).")),
    ("SFN-074", "Runs only in Snowflake", ("CURRENT_VERSION: it gives Snowflake's version, and DuckDB's own "
                "version would come back in its place.")),
    ("SFN-075", "Runs only in Snowflake", ("CURRENT_SCHEMAS: Snowflake gives its session's search path as JSON text "
                "of database.schema names; DuckDB's is a list of its own search path.")),
    ("SFN-076", "Runs only in Snowflake", ("RANDOM with a seed: Snowflake's series for a seed comes from its own "
                "generator (MT19937-64), which DuckDB doesn't reproduce. RANDOM() runs.")),
    ("SFN-077", "Runs only in Snowflake", ("DATE_PART and EXTRACT with epoch_second (epoch) or epoch_millisecond "
                "of a time before 1970 with a fraction of the unit (the query stops at that row), because Snowflake "
                "doesn't document whether the fraction goes toward 0 or down there. A whole number of the unit runs "
                "(SFX-078).")),
    ("SFN-081", "Runs only in Snowflake", ("ROUND with a rounding mode other than 'HALF_AWAY_FROM_ZERO' or "
                "'HALF_TO_EVEN' as written there, or given by a column; 'HALF_TO_EVEN' with a scale that isn't a "
                "whole number written in the query; and a FLOAT with a rounding mode, which Snowflake doesn't take "
                "(the query stops at that row).")),
    ("SFN-082", "Runs only in Snowflake", ("REGR_SLOPE where VAR_POP(x) is 0 (the query stops at that row). "
                "Snowflake's page doesn't say what it gives, and DuckDB gives NaN.")),
    ("SFN-083", "Runs only in Snowflake", ("LN or LOG of 0 or a negative number, LOG to base 1, and SQRT of a "
                "negative number (the query stops at that row). Snowflake's pages don't say what they give, and "
                "the two DuckDB versions give an error or -inf and NaN.")),
    ("SFN-084", "Runs only in Snowflake", ("MOD or % by zero (the query stops at that row). Snowflake's page "
                "doesn't say what it gives, and the two DuckDB versions give NULL or an error.")),
    ("SFN-085", "Runs only in Snowflake", ("$1 in ORDER BY, GROUP BY, HAVING or QUALIFY, where DuckDB reads a "
                "column position as the SELECT list's, not the FROM clause's (SFX-086). Also t.$1, the position "
                "of one named table's column, which DuckDB has no way to write.")),
    ("SFN-086", "Runs only in Snowflake", ("<, >, BETWEEN, GREATEST, LEAST, MIN, MAX or ORDER BY of VARIANT values "
                "of different types, or of arrays and objects: Snowflake documents no order between them (SFX-087), "
                "so the query stops on the first such pair.")),
    ("SFN-087", "Runs only in Snowflake", ("An ARRAY cast to text (::VARCHAR, TO_VARCHAR, ||, CONCAT) that holds an "
                "SQL NULL, which Snowflake writes as undefined, or decimals, floats, timestamps or nested arrays, "
                "whose JSON text in Snowflake can differ (SFX-088): the query stops at the first such array.")),
    ("SFN-088", "Runs only in Snowflake", ("A VARIANT holding an object, string, number or boolean given to an "
                "ARRAY function where it takes an array: Snowflake's cast of it to ARRAY fails (SFX-089), so the "
                "query stops at the first such value.")),
    ("SFN-089", "Runs only in Snowflake", ("CREATE TABLE ... AS with a constraint or comment in its column list, or "
                "with a query whose number of columns isn't plain from the SQL (SELECT *) or isn't the list's: the "
                "rewrite (SFX-091) names the query's columns in order and keeps no constraint.")),
    ("SFN-090", "Runs only in Snowflake", ("ALTER TABLE ... SET of a Snowflake table property only (Time Travel's "
                "retention, change tracking, a clustering key): DuckDB has no statement for them, and they change "
                "nothing a query here answers. SET COMMENT runs (SFX-092).")),
    ("SFN-091", "Runs only in Snowflake", ("FLATTEN with RECURSIVE => TRUE and MODE => 'OBJECT' or 'ARRAY': "
                "Snowflake then skips the values of the other kind at every level, with all they hold. RECURSIVE "
                "runs with MODE => 'BOTH' (SFX-001).")),
    ("SFN-092", "Runs only in Snowflake", ("ARRAY_SORT, ARRAY_MIN or ARRAY_MAX of a VARIANT array (an ARRAY column, "
                "a cast to ARRAY, a VARIANT) that mixes numbers, text and booleans, or holds JSON nulls, nested arrays, "
                "objects or dates, whose order in Snowflake may differ (SFX-089): the query stops at the first such "
                "array.")),
    ("SFN-099", "Runs only in Snowflake", "Any other Snowflake command sqlglot can't read as a statement."),
)


def docs_table() -> str:
    """The rule list as the Markdown table in docs/engines.md."""
    lines = [f"Rules {RULES_VERSION}.", "", "| Id | What | Applies to |", "| --- | --- | --- |"]
    lines += [f"| {id} | {what} | {text} |" for id, what, text in CATALOG]
    return "\n".join(lines)


# ---------------------------------------------------------------- translate


def _session_time_zone(statement: exp.Expression) -> str | None:
    """SFX-020: the zone of ALTER SESSION SET TIMEZONE = 'zone', which becomes DuckDB's SET TimeZone."""
    if not (isinstance(statement, exp.Alter) and (statement.args.get("kind") or "").upper() == "SESSION"):
        return None
    actions = statement.args.get("actions") or []
    items = [i for a in actions if isinstance(a, exp.AlterSession) and not a.args.get("unset")
             for i in a.expressions]
    if len(actions) == 1 and len(items) == 1 and isinstance(items[0], exp.SetItem) \
            and isinstance(items[0].this, exp.EQ) and items[0].this.this.name.upper() == "TIMEZONE" \
            and isinstance(items[0].this.expression, exp.Literal) and items[0].this.expression.is_string:
        return str(items[0].this.expression.name)
    return None


def _query_width(query: exp.Expression) -> int | None:
    """How many columns ``query`` gives, when it's plain from the SQL: a SELECT without a star (the first of a
    UNION), or VALUES; None otherwise."""
    while isinstance(query, (exp.Subquery, exp.Paren)):
        query = query.this
    if isinstance(query, exp.SetOperation):
        return _query_width(query.this)
    if isinstance(query, exp.Values):
        rows = query.expressions
        return len(rows[0].expressions) if rows and isinstance(rows[0], exp.Tuple) else None
    if isinstance(query, exp.Select) and not any(isinstance(e, exp.Star) or (isinstance(e, exp.Column)
                                                 and isinstance(e.this, exp.Star)) for e in query.expressions):
        return len(query.expressions)
    return None


# SFX-092: CREATE TABLE and CREATE VIEW properties that change nothing in what a query on this PC answers: SECURE
# (who sees a view's definition), COPY GRANTS (privileges), Time Travel's retention and CHANGE_TRACKING (for streams,
# which are refused here). sqlglot can't write them for DuckDB, so the statement was refused.
_NO_EFFECT_HERE = ("DATA_RETENTION_TIME_IN_DAYS", "MAX_DATA_EXTENSION_TIME_IN_DAYS", "CHANGE_TRACKING")


def _ddl_properties(statement: exp.Expression) -> list[exp.Expression]:
    """SFX-092: SECURE, COPY GRANTS, DATA_RETENTION_TIME_IN_DAYS, MAX_DATA_EXTENSION_TIME_IN_DAYS and CHANGE_TRACKING
    are left out of CREATE TABLE and CREATE VIEW, as they change nothing a query here answers. A COMMENT on the table
    or view, or on a table's column, becomes COMMENT ON after it (given back, as Snowflake statements to translate),
    since DuckDB keeps comments that way; DuckDB keeps none on a view's column, so that one is left out. ALTER TABLE
    ... SET of a Snowflake table property (DuckDB has no statement for one) stops by name (SFN-090)."""
    if isinstance(statement, exp.Alter) and any(isinstance(a, exp.AlterSet) for a in statement.args.get("actions") or []):
        properties = [p for a in statement.args["actions"] if isinstance(a, exp.AlterSet)
                      for ps in a.expressions if isinstance(ps, exp.Properties) for p in ps.expressions]
        if properties and all(type(p) is exp.Property for p in properties):
            raise _Untranslatable(_refuse("SFN-090", "ALTER TABLE ... SET of a Snowflake table property",
                                          "Properties such as Time Travel's retention, change tracking (for streams) "
                                          "and clustering exist only in Snowflake, and DuckDB has no statement for "
                                          "them. Leave the statement out of the cell.", f"{_DOCS}/sql/alter-table"))
        return []
    if not (isinstance(statement, exp.Create) and (statement.args.get("kind") or "").upper() in ("TABLE", "VIEW")):
        return []
    kind = statement.args["kind"].upper()
    target = statement.this.this if isinstance(statement.this, exp.Schema) else statement.this
    after: list[exp.Expression] = []
    listed = statement.args.get("properties")
    found_properties: list[exp.Expression] = list(listed.expressions) if isinstance(listed, exp.Properties) else []
    for found in found_properties:
        if isinstance(found, (exp.SecureProperty, exp.CopyGrantsProperty)) \
                or (isinstance(found, exp.Property) and found.name.upper() in _NO_EFFECT_HERE):
            found.pop()
        elif isinstance(found, exp.SchemaCommentProperty):
            after.append(exp.Comment(this=target.copy(), kind=kind, expression=found.this.copy()))
            found.pop()
    if isinstance(listed, exp.Properties) and not listed.expressions:
        statement.set("properties", None)
    for column in list(statement.this.expressions) if isinstance(statement.this, exp.Schema) else []:
        if not isinstance(column, exp.ColumnDef):
            continue
        for constraint in list(column.args.get("constraints") or []):
            if isinstance(constraint, exp.ColumnConstraint) and isinstance(constraint.kind, exp.CommentColumnConstraint):
                if kind == "TABLE":
                    after.append(exp.Comment(this=exp.column(column.this.copy(), table=target.this.copy(),
                                                             db=target.args.get("db"), catalog=target.args.get("catalog")),
                                             kind="COLUMN", expression=constraint.kind.this.copy()))
                constraint.pop()
        if not column.args.get("constraints"):
            column.set("constraints", None)
            if kind == "VIEW" and column.args.get("kind") is None:
                column.replace(column.this.copy())  # a view's column list of names only, as DuckDB writes it
    return after


def _comment_sql(n: int, comment: exp.Expression, tables: Tables | None) -> str:
    """A COMMENT ON that _ddl_properties made, as DuckDB SQL: translated as the statement it is."""
    report = _statement(n, comment, tables)
    if report.duckdb_sql is None:
        raise _Untranslatable(report.notes[0])
    return report.duckdb_sql


def _typed_create_as(statement: exp.Expression) -> None:
    """SFX-091: CREATE TABLE t (a NUMBER(38, 0), b VARCHAR) AS query names the query's columns in order and gives
    each listed type, as Snowflake does (a column with no type keeps the query's). DuckDB takes no types in a CREATE
    TABLE ... AS column list (a parser error), so the query becomes SELECT CAST(__sf_1 AS NUMBER(38, 0)) AS a, ...
    FROM (query) AS __sf_q(__sf_1, ...): still one statement, so a query that stops leaves an old table as it was.
    The number of the query's columns must be plain from the SQL and the list's; a constraint in the list is refused,
    as the rewrite keeps none (SFN-089)."""
    if not (isinstance(statement, exp.Create) and (statement.args.get("kind") or "").upper() == "TABLE"
            and isinstance(statement.this, exp.Schema) and isinstance(statement.expression, exp.Query)):
        return
    columns = statement.this.expressions
    if not any(isinstance(c, exp.ColumnDef) and c.args.get("kind") is not None for c in columns):
        return  # names only: DuckDB takes them as they are
    source = f"{_DOCS}/sql/create-table"
    if any(isinstance(c, exp.ColumnDef) and c.args.get("constraints") for c in columns):
        raise _Untranslatable(_refuse("SFN-089", "CREATE TABLE ... AS with a constraint or comment in its column list",
                                      "The rewrite (SFX-091) gives the query's columns the listed names and types, "
                                      "and keeps no constraint or comment. Create the table first, then INSERT.",
                                      source))
    query = statement.expression
    width = _query_width(query) if isinstance(query, exp.Expression) else None
    if width != len(columns):
        raise _Untranslatable(_refuse(
            "SFN-089", "CREATE TABLE ... AS with a column list and a query whose columns aren't plain",
            "The rewrite (SFX-091) names the query's columns in order, so it needs their number from the SQL (no "
            "SELECT *), and the same number as the list." if width is None else
            f"The column list names {len(columns)} columns and the query gives {width}; Snowflake stops on it too.",
            source))
    names = [f"__sf_{i}" for i in range(1, width + 1)]
    items = []
    for name, column in zip(names, columns, strict=True):
        value: exp.Expression = exp.column(name)
        if isinstance(column, exp.ColumnDef) and column.args.get("kind") is not None:
            value = exp.Cast(this=value, to=column.args["kind"].copy())
        identifier = column.this if isinstance(column, exp.ColumnDef) else column
        items.append(exp.alias_(value, identifier.copy()))
    query = exp.Subquery(this=statement.expression.copy(),
                         alias=exp.TableAlias(this=exp.to_identifier("__sf_q"),
                                              columns=[exp.to_identifier(n) for n in names]))
    statement.set("this", statement.this.this.copy())
    statement.set("expression", exp.select(*items).from_(query))


def _overwrite(insert: exp.Expression) -> str:
    """SFX-090: INSERT OVERWRITE INTO t [(columns)] query as one DuckDB MERGE that removes every row of t and
    inserts the query's rows (ON FALSE: no row matches, so every target row is NOT MATCHED BY SOURCE and every
    source row NOT MATCHED). One statement, so it is all or nothing, as Snowflake's is: a query that stops, a
    value that won't convert or a NOT NULL column left NULL leaves the table as it was, and the query reads the
    table as it was before (INSERT OVERWRITE INTO t SELECT ... FROM t). The rows go in by position, as INSERT's
    do. With a column list the query's columns are named in order, so their number must be plain from the SQL;
    other columns take their DEFAULT."""
    target, query = insert.this, insert.expression
    table = target.this if isinstance(target, exp.Schema) else target
    columns = list(target.expressions) if isinstance(target, exp.Schema) else []
    source = _duck(query)
    if not columns:
        return (f"MERGE INTO {_duck(table)} USING ({source}) AS __sf_rows ON FALSE "
                "WHEN NOT MATCHED BY SOURCE THEN DELETE WHEN NOT MATCHED THEN INSERT BY POSITION")
    width = _query_width(query)
    if width != len(columns):
        raise _Untranslatable(_refuse(
            "SFN-020", "INSERT OVERWRITE with a column list and a query whose columns aren't plain",
            "With a column list, the rewrite names the query's columns in order, so it needs their number from "
            "the SQL (no SELECT *), and the same number as the list." if width is None else
            f"The column list names {len(columns)} columns and the query gives {width}; Snowflake stops on it too.",
            f"{_DOCS}/sql/insert"))
    names = [f"__sf_{i}" for i in range(1, width + 1)]
    return (f"MERGE INTO {_duck(table)} USING (SELECT * FROM ({source}) AS __sf_q({', '.join(names)})) AS __sf_rows "
            "ON FALSE WHEN NOT MATCHED BY SOURCE THEN DELETE WHEN NOT MATCHED THEN INSERT "
            f"({', '.join(_duck(c) for c in columns)}) VALUES ({', '.join('__sf_rows.' + n for n in names)})")


def _upper_name(table: exp.Expression) -> exp.Expression:
    """A table or sequence name with each unquoted part in upper case and quoted, as Snowflake stores it (SFX-072)."""
    table = table.copy()
    for part in list(table.find_all(exp.Identifier)):
        if not part.args.get("quoted"):
            part.replace(exp.Identifier(this=part.name.upper(), quoted=True))
    return table


def _sequence_sql(statement: exp.Expression) -> str | None:
    """SFX-093: CREATE SEQUENCE as DuckDB's, with Snowflake's defaults (START 1, INCREMENT 1) and its 64-bit range.
    ORDER and NOORDER change nothing here, since DuckDB gives each value in order; a COMMENT becomes COMMENT ON.
    None for any other statement."""
    if not (isinstance(statement, exp.Create) and (statement.args.get("kind") or "").upper() == "SEQUENCE"):
        return None
    options = {"start": None, "increment": None}
    comment = None
    properties = statement.args.get("properties")
    for found in properties.expressions if isinstance(properties, exp.Properties) else []:
        if isinstance(found, exp.SequenceProperties) and not any(
                found.args.get(k) for k in ("minvalue", "maxvalue", "cache", "owned")):
            options.update({k: found.args.get(k) for k in options})
            if any(o.name.upper() not in ("ORDER", "NOORDER") for o in found.args.get("options") or []):
                raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB",
                                              "Only START, INCREMENT, ORDER, NOORDER and COMMENT are rewritten "
                                              "for CREATE SEQUENCE."))
        elif isinstance(found, exp.SchemaCommentProperty):
            comment = found.this
        else:
            raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", "Only START, INCREMENT, ORDER, "
                                          "NOORDER and COMMENT are rewritten for CREATE SEQUENCE."))
    try:
        start, step = _whole(options["start"], 1), _whole(options["increment"], 1)
    except _Untranslatable:
        raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", "CREATE SEQUENCE is rewritten only "
                                      "with whole numbers that fit in 64 bits written for START and INCREMENT.")) \
            from None
    if step == 0:
        raise _Untranslatable(_refuse("SFX-000", "Not rewritten for DuckDB", "A sequence's INCREMENT can't be 0."))
    name = _duck(_upper_name(statement.this))
    sql = (f"CREATE {'OR REPLACE ' if statement.args.get('replace') else ''}SEQUENCE "
           f"{'IF NOT EXISTS ' if statement.args.get('exists') else ''}{name} START WITH {start} INCREMENT BY {step} "
           f"{_BIGINT_RANGE}")
    if comment is not None:
        sql += f";\nCOMMENT ON SEQUENCE {name} IS {_duck(comment)}"
    return sql


def _rewrite_nextval(statement: exp.Expression) -> None:
    """SFX-093: seq.NEXTVAL (or db.schema.seq.NEXTVAL) is DuckDB's nextval('SEQ'), also in a column's DEFAULT.
    A NEXTVAL column of a table the query reads by that name or alias is left as the column it is."""
    for column in list(statement.find_all(exp.Column)):
        if column.name.upper() != "NEXTVAL" or column.this.args.get("quoted") or not column.table:
            continue
        select = column.find_ancestor(exp.Select)
        if select is not None:
            sources = [t for t in select.find_all(exp.Table) if t.find_ancestor(exp.Select) is select]
            if any(column.table.upper() in (t.name.upper(), t.alias_or_name.upper()) for t in sources):
                continue
        parts = [column.args.get(k) for k in ("catalog", "db", "table") if column.args.get(k) is not None]
        table = exp.Table(this=parts[-1], db=parts[-2] if len(parts) > 1 else None,
                          catalog=parts[-3] if len(parts) > 2 else None)
        column.replace(exp.Anonymous(this="nextval", expressions=[exp.Literal.string(_duck(_upper_name(table)))]))


def _statement(n: int, statement: exp.Expression, tables: Tables | None = None) -> StatementReport:
    refusal = _not_translatable(statement)
    if refusal:
        return StatementReport(n, "not_translatable", None, (refusal,))
    zone = _session_time_zone(statement)
    if zone is not None:  # SFX-020
        return StatementReport(n, "translated", f"SET TimeZone = {exp.Literal.string(zone).sql('duckdb')}", ())
    try:
        sequence = _sequence_sql(statement)
    except _Untranslatable as exc:
        return StatementReport(n, "not_translatable", None, (exc.note,))
    if sequence is not None:
        return StatementReport(n, "translated", sequence, ())
    tree = statement.copy()
    notes = _differences(tree)
    brackets = list(tree.find_all(exp.Bracket))  # held, so no new node can reuse one of these ids
    written = {id(b) for b in brackets}
    try:
        comments = _ddl_properties(tree)
        _rewrite_nextval(tree)
        _variant_text_arguments(tree)
        _typed_create_as(tree)
        _refuse_nanoseconds(tree)
        _mark_booleans_and_epochs(tree)
        _refuse_nested_aggregates(tree)
        _refuse_written_lambda_names(tree)
        _refuse_number_date_forms(tree)
        _mark_column_kinds(tree, tables or {})
        _values_shapes(tree)
        _common_number_scale(tree)
        _exact_number_aggregates(tree)
        _rewrite_kind_brackets(tree)
        as_text = list(tree.find_all(*_TEXT_NODES))
        _mark_result_names(tree)
        _mark_user_edges(tree)
        if _rewrite_zoned_writes(tree, tables or {}) and SFD_TZ not in notes:
            notes.append(SFD_TZ)
        _ltz_text_unspaced(tree)
        _mark_offsets_and_json(tree)
        _variant_text(tree)
        _variant_array_arguments(tree)
        _variant_array_order(tree)
        _rewrite_flatten(tree)
        _refuse_number_formats(tree)
        _rewrite_number_scales(tree)
        _rewrite_number_types(tree)
        _rewrite_float_text(tree)
        _rewrite_to_char(tree)
        _rewrite_date_trunc(tree)
        _rewrite_object_construct(tree)
        _rewrite_values(tree)
        _rewrite_soundex(tree)
        _rewrite_ratio_to_report(tree)
        _rewrite_events(tree)
        _rewrite_haversine(tree)
        _rewrite_approximate(tree)
        _rewrite_regexp_patterns(tree)
        _rewrite_text_arguments(tree)
        _rewrite_documented_edges(tree)
        _rewrite_strings(tree)
        _rewrite_time(tree)
        _rewrite_timestamp_parts(tree)
        _rewrite_arrays(tree)
        _rewrite_variant_reads(tree)
        _rewrite_statements(tree)
        _merge_set_names(tree)
        before = _rewrite_tables(tree)
        _rewrite_names(tree)
        _rewrite_semi_structured_types(tree)
        _rewrite_regexp_groups(tree)
        _rewrite_string_epochs(tree)
        _rewrite_objects(tree)
        _rewrite_typeof(tree)
        _rewrite_variant_types(tree)
        unknown_brackets = _type_values(tree, written)
        _rewrite_json_text(tree)
        _rewrite_division(tree)
        _rewrite_time_text(tree, as_text)
        _json_of_variant_lists(tree)
        _rewrite_user_edges(tree)
        _rewrite_result_names(tree)
        tree = _sort_json_keys(_check_offsets(tree))
        _rewrite_booleans(tree)
        _rewrite_epoch_parts(tree)
        _length_once(tree)
        _repeated_args_once(tree)
        _parenthesize_date_adds(tree)
        _json_extract_calls(tree)
        _refuse_lambda_clashes(statement, [*before, tree], tables or {})
        _initcap_once(tree)
        last = _overwrite(tree) if isinstance(tree, exp.Insert) and tree.args.get("overwrite") else _duck(tree)
        sql = ";\n".join([_duck(b) for b in before] + [last] + [_comment_sql(n, c, tables) for c in comments])
    except _Untranslatable as exc:
        return StatementReport(n, "not_translatable", None, (exc.note,))
    except SqlglotError as exc:  # UnsupportedError, or sqlglot stopping while it writes (TIME() with no argument)
        first = (str(exc).splitlines() or ["sqlglot can't rewrite it"])[0]
        return StatementReport(n, "not_translatable", None,
                               (_refuse("SFX-000", "Not rewritten for DuckDB", first.rstrip(".") + "."),))
    except RecursionError:  # 1::variant::variant... hundreds of times: read, but too deep to rewrite or write
        raise ValueError(sql_dialects.TOO_DEEP) from None
    except (AttributeError, TypeError, KeyError) as exc:  # sqlglot's own, as DATE_PART(year) with no value
        stopped = sql_dialects._sqlglot_stopped(exc)
        if stopped is exc:
            raise
        return StatementReport(n, "not_translatable", None,
                               (_refuse("SFX-000", "Not rewritten for DuckDB", str(stopped)),))
    if unknown_brackets:
        notes.append(SFD_BRACKET)
    return StatementReport(n, "difference" if notes else "translated", sql, tuple(notes))


def translate(code: str, tables: Tables | None = None) -> Translation:
    """Every statement of ``code`` rewritten for DuckDB, with its verdict. Nothing runs here. ``tables`` is
    what the session holds (session_tables), for SFX-074; a table this cell creates is known after it.
    ValueError when the SQL can't be read at all."""
    reports, open_transaction = [], False
    known = dict(tables or {})
    for i, statement in enumerate(_with_identifiers(parse(code)), 1):
        statement = _alter_set_comment(_start_transaction(statement))
        if open_transaction and isinstance(statement, (exp.Create, exp.Drop, exp.Alter)) \
                and _session_time_zone(statement) is None:
            reports.append(StatementReport(i, "not_translatable", None, (_DDL_IN_TRANSACTION,)))
            continue
        if isinstance(statement, exp.Transaction):
            open_transaction = True
        elif isinstance(statement, (exp.Commit, exp.Rollback)):
            open_transaction = False
        reports.append(_statement(i, statement, known))
        _track_tables(statement, known)
    return Translation(tuple(reports), tables=tuple(known.items()))


_DDL_IN_TRANSACTION = _refuse(
    "SFN-030", "CREATE, ALTER or DROP inside a transaction", "Snowflake commits the open transaction before "
    "a CREATE, ALTER or DROP and runs it as its own transaction, where DuckDB keeps it inside the open one, so a "
    "later ROLLBACK would undo different work here. Put COMMIT before the statement.", f"{_DOCS}/transactions")


def _alter_set_comment(statement: exp.Expression) -> exp.Expression:
    """SFX-092: ALTER TABLE t SET COMMENT = 'text' (with any of the properties that change nothing here) is the
    COMMENT ON TABLE t IS 'text' DuckDB keeps comments by; sqlglot can't write the ALTER for DuckDB."""
    if not (isinstance(statement, exp.Alter) and (statement.args.get("kind") or "").upper() in ("TABLE", "VIEW")):
        return statement
    actions = statement.args.get("actions") or []
    properties = [p for a in actions if isinstance(a, exp.AlterSet)
                  for ps in a.expressions if isinstance(ps, exp.Properties) for p in ps.expressions]
    comments = [p for p in properties if isinstance(p, exp.SchemaCommentProperty)]
    if not comments or not all(isinstance(a, exp.AlterSet) for a in actions) \
            or not all(isinstance(p, exp.SchemaCommentProperty)
                       or (isinstance(p, exp.Property) and p.name.upper() in _NO_EFFECT_HERE) for p in properties):
        return statement
    return exp.Comment(this=statement.this.copy(), kind=statement.args["kind"].upper(),
                       expression=comments[-1].this.copy())


def _start_transaction(statement: exp.Expression) -> exp.Expression:
    """SFX-027: START TRANSACTION, Snowflake's synonym for BEGIN, which sqlglot reads as a column named START."""
    if isinstance(statement, exp.Alias) and isinstance(statement.this, exp.Column) \
            and not statement.this.table and statement.this.name.upper() == "START" \
            and statement.alias.upper() == "TRANSACTION":
        return exp.Transaction()
    return statement


def _with_identifiers(statements: list[exp.Expression]) -> list[exp.Expression]:
    """SFX-025: IDENTIFIER($name) as the name a SET earlier in the same cell gives the variable (a string);
    any other stays, and is refused (SFN-023)."""
    names: dict[str, str] = {}
    for statement in statements:
        for dynamic in list(statement.find_all(exp.DynamicIdentifier)):
            parameter = dynamic.this
            if isinstance(parameter, exp.Parameter) and isinstance(parameter.this, exp.Var) \
                    and parameter.this.name.upper() in names:
                value = names[parameter.this.name.upper()]
                parts = value.split(".")
                if all(_FLATTEN_PATH.fullmatch(part) for part in parts):  # a plain (dotted) name only
                    named = exp.to_table(value, dialect="snowflake") if isinstance(dynamic.parent, exp.Table) \
                        else exp.to_column(value, dialect="snowflake")
                    target = dynamic.parent if isinstance(dynamic.parent, exp.Table) else dynamic
                    if isinstance(target, exp.Table) and target.alias:
                        named.set("alias", target.args.get("alias"))
                    target.replace(named)
        if isinstance(statement, exp.Set):
            for item in statement.expressions:
                assignment = item.this if isinstance(item, exp.SetItem) else None
                if isinstance(assignment, exp.EQ) and isinstance(assignment.this, exp.Column):
                    key = assignment.this.name.upper()
                    if isinstance(assignment.expression, exp.Literal) and assignment.expression.is_string:
                        names[key] = assignment.expression.name
                    else:
                        names.pop(key, None)
    return statements
