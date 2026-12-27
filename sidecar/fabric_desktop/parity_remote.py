"""The parity cases on a platform, through the remote SQL engines KratosForge already has (PAR-002, third
increment).

``run_remote`` runs each case's statement on a Databricks SQL warehouse (engines/databricks_sql.py) or a
Snowflake warehouse (engines/snowflake_warehouse.py) and gives the same run records as a run on this PC
(parity_harness.py), compared under the same rules.

Nothing is created on the platform. A run is read-only, so the case's dataset can't be a table there.
Instead ``inline`` writes it into the statement as a common table expression of the dataset's typed
rows, each value a CAST in that platform's SQL, named like the case's table:

    WITH t AS (SELECT * FROM VALUES (CAST(7 AS INT), CAST(2 AS INT)) AS t(a, b)) SELECT a / b AS q FROM t

Databricks takes the rows as an inline VALUES table. Snowflake takes them as SELECTs joined with UNION
ALL, since its VALUES clause takes only values it can work out while compiling. A case that can't be
written that way (a statement that isn't one query, a WITH RECURSIVE, its own CTE of the table's name)
is refused by name, and nothing of it is sent. Each engine's own checks still run on what is sent:
the Snowflake engine's read-only check reads every statement.

Evidence: a session whose engine talks to a fake API gives "fake" records. "live" needs a session that
talks to the platform and a valid RemoteAuthorization for its engine (ADR-003). A run with a fake can
never mark an area Verified (``parity_harness.can_verify``), and nothing here makes a session. The
caller opens it with the engine's adapter, which needs its own authorization.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from decimal import Decimal
from typing import Any, Callable

import pyarrow as pa

from . import parity_harness as harness

RESULT_ROWS = 10_000

# platform: (dialect run there, the engine's id, the connector it talks through)
PLATFORMS: dict[str, tuple[str, str, str]] = {
    "databricks": ("databricks", "databricks-sql", "Databricks SQL Statement Execution API 2.0"),
    "snowflake": ("snowflake", "snowflake-sql", "Snowflake SQL API v2"),
}
_SQLGLOT = {"databricks": "databricks", "snowflake": "snowflake"}

# A case's types in each platform's SQL. A timestamp without a zone is TIMESTAMP_NTZ on both.
_TYPE_SQL: dict[str, dict[str, str]] = {
    "databricks": {"boolean": "BOOLEAN", "tinyint": "TINYINT", "smallint": "SMALLINT", "int": "INT",
                   "bigint": "BIGINT", "hugeint": "DECIMAL(38,0)", "float": "FLOAT", "double": "DOUBLE",
                   "string": "STRING", "date": "DATE", "timestamp": "TIMESTAMP_NTZ", "timestamp_tz": "TIMESTAMP"},
    "snowflake": {"boolean": "BOOLEAN", "tinyint": "TINYINT", "smallint": "SMALLINT", "int": "INT",
                  "bigint": "BIGINT", "hugeint": "NUMBER(38,0)", "float": "FLOAT", "double": "DOUBLE",
                  "string": "VARCHAR", "date": "DATE", "timestamp": "TIMESTAMP_NTZ", "timestamp_tz": "TIMESTAMP_TZ"},
}
_DECIMAL_SQL = {"databricks": "DECIMAL", "snowflake": "NUMBER"}
# Special floating-point values as each platform reads them from text.
_SPECIAL = {"databricks": {"nan": "NaN", "inf": "Infinity", "-inf": "-Infinity"},
            "snowflake": {"nan": "NaN", "inf": "inf", "-inf": "-inf"}}
_WITH = re.compile(r"\s*WITH\s+", re.IGNORECASE)


class CannotInline(ValueError):
    """The case can't be run as one query with its dataset inline. Nothing of it is sent."""


def _platform(platform: str) -> tuple[str, str, str]:
    if platform not in PLATFORMS:
        raise harness.CaseError(f"Parity cases run on {' or '.join(PLATFORMS)}, not {platform!r}. Pick one of those.")
    return PLATFORMS[platform]


def type_sql(kind: str, platform: str) -> str:
    """The case type ``kind`` (int, decimal(10,2), timestamp, ...) in ``platform``'s SQL."""
    _platform(platform)
    if kind in _TYPE_SQL[platform]:
        return _TYPE_SQL[platform][kind]
    m = harness._DECIMAL.fullmatch(kind)
    if m:
        return f"{_DECIMAL_SQL[platform]}({m[1]},{m[2]})"
    raise CannotInline(f"{kind} has no type on {platform} that this run knows. Run the case on this PC instead.")


def _text(value: str, platform: str) -> str:
    # Both platforms read a backslash in a string literal as an escape, so it is doubled first. A quote is
    # doubled on Snowflake; Databricks reads 'it''s' as two literals joined ("its"), so there it is \'.
    value = value.replace("\\", "\\\\")
    return "'" + (value.replace("'", "\\'") if platform == "databricks" else value.replace("'", "''")) + "'"


def literal_sql(v: Any, kind: str, platform: str) -> str:
    """One dataset value as a typed CAST in ``platform``'s SQL."""
    target = type_sql(kind, platform)
    if v is None:
        text = "NULL"
    elif isinstance(v, bool):
        text = "TRUE" if v else "FALSE"
    elif isinstance(v, int):
        text = str(v)
    elif isinstance(v, Decimal):
        text = format(v, "f")
    elif isinstance(v, float):
        if math.isfinite(v):
            text = repr(v)
        else:
            text = _text(_SPECIAL[platform]["nan" if math.isnan(v) else "inf" if v > 0 else "-inf"], platform)
    elif isinstance(v, dt.datetime):
        text = _text(v.isoformat(), platform)   # ISO 8601, with +00:00 for a timestamp with a time zone
    elif isinstance(v, (dt.date, str)):
        text = _text(v.isoformat() if isinstance(v, dt.date) else v, platform)
    else:
        raise CannotInline(f"{v!r} can't be written as a {kind} value on {platform}. Run the case on this PC instead.")
    return f"CAST({text} AS {target})"


def dataset_cte(dataset: dict[str, Any], platform: str) -> str:
    """``table AS (...)``: the dataset's rows, typed, as a common table expression in ``platform``'s SQL."""
    table, cols, rows = dataset["table"], dataset["columns"], dataset["rows"]
    names = ", ".join(n for n, _k in cols)
    if not rows:   # no rows, but the columns and their types still
        nulls = ", ".join(f"{literal_sql(None, k, platform)} AS {n}" for n, k in cols)
        return f"{table} AS (SELECT {nulls} FROM (SELECT 1 AS one) AS e WHERE 1 = 0)"
    values = [[literal_sql(v, k, platform) for v, (_n, k) in zip(r, cols, strict=True)] for r in rows]
    if platform == "databricks":
        body = ", ".join("(" + ", ".join(r) + ")" for r in values)
        return f"{table} AS (SELECT * FROM VALUES {body} AS {table}({names}))"
    selects = " UNION ALL ".join(
        "SELECT " + ", ".join(f"{x} AS {n}" for x, (n, _k) in zip(r, cols, strict=True)) for r in values)
    return f"{table} AS ({selects})"


def inline(case: dict[str, Any], platform: str) -> str:
    """The case's statement for ``platform`` with its dataset inline as a CTE. CannotInline, naming why,
    for a statement that isn't one query or whose own CTEs can't take the dataset's."""
    import sqlglot
    from sqlglot import exp

    from .engines.databricks_sql import split_statements
    dialect = _platform(platform)[0]
    statement = case["dialects"][dialect]["statement"]
    parts = split_statements(statement, _SQLGLOT[platform])
    if len(parts) != 1:
        raise CannotInline("A run on a platform sends one query, and this case has "
                           f"{len(parts)} statements. Run it on this PC instead.")
    try:
        tree = sqlglot.parse_one(parts[0], read=_SQLGLOT[platform])
    except Exception:  # noqa: BLE001 - SQL sqlglot can't read is refused, never guessed at
        raise CannotInline("This run couldn't read the statement, so it can't tell it is one query. Check its "
                           "syntax.") from None
    if not isinstance(tree, exp.Query):
        raise CannotInline(f"A run on a platform is read-only and sends queries only, and this statement is "
                           f"{type(tree).__name__.upper()}. Run it on this PC instead.")
    cte = dataset_cte(case["dataset"], platform)
    given = tree.args.get("with_") or tree.args.get("with")   # sqlglot 30 calls it with_, older ones with
    if given is None:
        return f"WITH {cte} {parts[0]}"
    if given.args.get("recursive"):
        raise CannotInline("The statement starts WITH RECURSIVE, so the dataset can't be put in front of it. Run "
                           "it on this PC instead.")
    table = case["dataset"]["table"].lower()
    if any(c.alias_or_name.lower() == table for c in given.expressions):
        raise CannotInline(f"The statement has its own CTE named {case['dataset']['table']}, the dataset's name. "
                           "Rename one of them.")
    m = _WITH.match(parts[0])
    if not m:
        raise CannotInline("The statement's WITH isn't at its start, so the dataset can't join it. Move it to the "
                           "start.")
    return f"WITH {cte}, {parts[0][m.end():]}"


# ---------------------------------------------------------------- running


def _talks_to_platform(session: Any) -> bool:
    """Whether the session's client sends real HTTP requests (the engines' shared requests session), not a
    fake that answers in its place."""
    import requests
    return isinstance(getattr(getattr(session, "_client", None), "_http", None), requests.Session)


def _evidence(session: Any, engine: str, asked: str | None, authorization: Any) -> str:
    from .engines import registry
    from .engines.authorization import RemoteAuthorization, require
    real = _talks_to_platform(session)
    if real:
        if not isinstance(authorization, RemoteAuthorization):
            raise PermissionError("This session talks to the platform, so a run needs its approval. Pass the "
                                  "RemoteAuthorization the session was opened with.")
        require(registry.get(engine), authorization.target, authorization)
    level = "live" if real else "fake"
    if asked not in (None, level):
        raise ValueError(f"These records would be {level} evidence, not {asked}. A live run needs a session that "
                         "talks to the platform and its approval.")
    return level


def _versions(platform: str, session: Any) -> dict[str, str]:
    import sqlglot
    reported = str(getattr(session, "warehouse_version", "") or "")
    return {"sqlglot": sqlglot.__version__, "python": harness.versions()["python"],
            "connector": PLATFORMS[platform][2], platform: reported or "not reported by the engine"}


def _location(platform: str, session: Any) -> str:
    where = getattr(session, "warehouse_id", "") or getattr(session, "warehouse", "") or "unknown"
    return f"{platform}/warehouse/{where}"


def _microseconds(table: pa.Table) -> pa.Table:
    """Nanosecond timestamps (Snowflake's) as microseconds where nothing is lost, as cases are written."""
    for i, f in enumerate(table.schema):
        if pa.types.is_timestamp(f.type) and f.type.unit == "ns":
            try:
                col = table.column(i).cast(pa.timestamp("us", tz=f.type.tz))
            except pa.ArrowInvalid:
                continue   # sub-microsecond digits stay, and the comparison reports them
            table = table.set_column(i, f.name, col)
    return table


def _on_session(session: Any, statement: str, dialect: str) -> tuple[str, Any]:
    from .engines.contract import CellRequest, Unsupported
    try:
        res = session.execute(CellRequest(statement, "sql", dialect, result_rows=RESULT_ROWS))
    except Unsupported as exc:   # the engine's own checks (Snowflake's read-only check among them)
        return "refused", f"Unsupported: {exc}"
    if res.status == "ok" and res.table is not None:
        return "ok", _microseconds(res.table)
    if res.status == "ok":
        return "error", "The statement returned no result."
    errors = [o for o in res.outputs if o.get("type") == "error"] or [{}]
    err = errors[-1]
    text = f"{err.get('ename', 'Error')}: {err.get('evalue', '')}"
    return ("failed" if err.get("statement_failed") and res.status == "error" else "error"), text


def run_remote(platform: str, session_factory: Callable[[], Any], case_id: str | None = None,
               cases: list[dict[str, Any]] | None = None, evidence_level: str | None = None,
               authorization: Any = None) -> list[dict[str, Any]]:
    """A record for each case that has ``platform``'s dialect, run on one session from
    ``session_factory`` (closed afterwards). ``evidence_level`` is worked out from the session ("fake"
    for a fake API, "live" for the platform with ``authorization``). Naming another one raises."""
    dialect, engine, _connector = _platform(platform)
    cases = harness.load() if cases is None else cases
    if case_id is not None and case_id not in {c["id"] for c in cases}:
        raise harness.CaseError(f"No case {case_id!r}. Cases: {', '.join(c['id'] for c in cases)}.")
    chosen = [c for c in cases if case_id in (None, c["id"]) and dialect in c["dialects"]]
    if evidence_level not in (None, "fake", "live"):
        raise ValueError(f"A run on a platform is fake or live evidence, not {evidence_level}.")
    session = session_factory()
    try:
        level = _evidence(session, engine, evidence_level, authorization)
        header = {"schema": harness.SCHEMA, "platform": platform, "location": _location(platform, session),
                  "evidence_level": level,
                  "engine": {"id": engine, "dialect": dialect, "translation": "none", "dataset": "inline CTE"},
                  "versions": _versions(platform, session)}
        out = []
        for case in chosen:
            try:
                status, got = _on_session(session, inline(case, platform), dialect)
            except CannotInline as exc:
                status, got = "refused", f"CannotInline: {exc}"
            out.append(harness.outcome(dict(header), case, dialect, status, got))
        return out
    finally:
        session.close()
