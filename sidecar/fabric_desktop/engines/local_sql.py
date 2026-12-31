"""SQL engines on this PC: DuckDB, SQLite and Polars.

Each session is its own in-memory database, so nothing one notebook creates is visible to another
and closing the session frees everything. A session can also open an existing DuckDB or SQLite
file as its database, always read-only.

A session never reaches past its own database (the same refusals the SQL page makes, sql_policy):

- DuckDB refuses COPY, EXPORT, ATTACH, INSTALL, LOAD and the other statements sql_policy classes as
  changing something outside the run, before anything runs. Its connection also has external access
  turned off, so no statement can read or write a file on this PC, load an extension or reach the
  network, whatever the classifier makes of it.
- SQLite refuses ATTACH and DETACH (an authorizer on the connection), so a cell can't create or open
  another database file; Python's sqlite3 already refuses loading extensions.
- Polars has no statement that writes outside the session. Its read_parquet and read_csv read files
  the person names; they never change one.

The result of the last statement comes back as a table (the first ``preview_rows`` rows, with the
exact total counted by reading the rest in batches), the same shape the notebook already shows.
Results arrive when the statement finishes; none of these engines stream rows to the cell. DuckDB and
SQLite also hand back the whole result as a table when the request asks (``result_rows``), so
engines/compare.py can compare two engines' answers; more rows than asked for, or more than
``RESULT_BYTES``, is an error, never a cut table.

What runs where, honestly (see each descriptor):

- DuckDB runs DuckDB SQL natively, and Spark SQL and Databricks SQL translated by sqlglot (the same translation the SQL
  page and ``%%sql`` cells use, sql.parse). It is not Fabric's or Databricks' Spark. Snowflake SQL is translated too
  (snowflake_sql.py), statement by statement with a label, and the label comes back as the cell's first output.
- SQLite runs SQLite's SQL. Python's own sqlite3; nothing to install.
- Polars runs the SQL subset Polars implements over its own tables; its plan is Polars' optimized plan.
"""

from __future__ import annotations

import contextlib
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pyarrow as pa

from .capabilities import EngineDescriptor, Support
from .contract import RESULT_BYTES, CellRequest, CellResult, OutputSink, SessionClosed, SessionConfig, Unsupported
from ..duckdb_rows import duckdb_major, first_row, keep_try_cast

_T = "unit_tests"
# a map column's size/cardinality and explode/LATERAL VIEW, written from its type as the notebook's Spark SQL does
# (spark_complex): without them DuckDB's ARRAY_LENGTH and UNNEST of a MAP stopped with a binder error (WR-367)
_MAP_FORMS = ("size", "explode", "lateral", "sequence")  # sequence: WR-375
_LOCAL_COST = Support("unsupported", "Runs on this PC, so the engine bills nothing; Metrics has the measured "
                      "time. Reading or writing OneLake from this PC still uses Fabric capacity.")
_NO_VARIABLES = Support("unsupported", "A SQL session holds tables, not variables; Catalog lists them.")
_NO_STREAM = Support("unsupported", "The result arrives when the statement finishes.")
_RESULT = Support("native", f"The whole result as a table, up to the rows asked for and {RESULT_BYTES // 2**20} MB; "
                  "a larger result is an error, never cut.", _T)
_NO_RESULT = Support("unsupported", "Not in this version; DuckDB and SQLite return whole results.")


class ResultTooLarge(RuntimeError):
    """The whole result was asked for, and it has more rows or bytes than allowed."""


def _too_many(rows: int) -> ResultTooLarge:
    return ResultTooLarge(f"The result has more than the {rows:,} rows asked for, so none of it was kept. "
                          "Narrow the query, or ask for more rows.")


def _too_big() -> ResultTooLarge:
    return ResultTooLarge(f"The result is larger than {RESULT_BYTES // 2**20} MB, so none of it was kept. "
                          "Narrow the query (fewer rows or columns).")


def _table_output(table: pa.Table, total: int) -> dict[str, Any]:
    from ..notebook import display
    out = display(table)
    out["total_rows"] = total
    return out


def _done(seconds: float) -> dict[str, Any]:
    return {"type": "text", "text": f"Done in {seconds:.2f} s."}


class _SqlSession:
    """What the three SQL sessions share: one statement at a time, cancel, close, timing."""

    engine = ""

    def __init__(self, config: SessionConfig) -> None:
        self.notebook = config.notebook
        self._lock = threading.Lock()
        self._running = False
        self._cancelled = False
        self._closed = False
        self._preamble: list[dict[str, Any]] = []   # outputs _run adds before the result (a translation report)
        self._result: pa.Table | None = None         # the whole result, when the request set result_rows

    @property
    def closed(self) -> bool:
        return self._closed

    def _check_open(self) -> None:
        if self._closed:
            raise SessionClosed(f"This {self.engine} session was closed. Start the engine again to run cells.")

    def execute(self, request: CellRequest, on_output: OutputSink | None = None) -> CellResult:
        self._check_open()
        if request.language != "sql":
            raise Unsupported(f"The {self.engine} engine runs SQL cells only.")
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("A cell is already running in this session. Wait for it, or Cancel it.")
        self._running, self._cancelled = True, False
        self._preamble = []
        self._result = None
        started = time.perf_counter()
        try:
            try:
                table, total = self._run(request)
            except Exception as exc:  # noqa: BLE001 - reported to the person as the cell's error
                seconds = time.perf_counter() - started
                status = "cancelled" if self._cancelled else "error"
                out = {"type": "error", "ename": type(exc).__name__,
                       "evalue": "Cancelled." if self._cancelled else _refusal_text(str(exc))}
                outputs = [*self._preamble, out]
                if on_output:
                    for o in outputs:
                        on_output(o)
                return CellResult(status, outputs, seconds, None, self.engine)
            seconds = time.perf_counter() - started
            outputs = [*self._preamble, _table_output(table, total) if table is not None else _done(seconds)]
            if on_output:
                for o in outputs:
                    on_output(o)
            return CellResult("ok", outputs, seconds, total if table is not None else None, self.engine,
                              table=self._result)
        finally:
            self._running = False
            self._lock.release()

    def _run(self, request: CellRequest) -> tuple[pa.Table | None, int]:
        raise NotImplementedError

    def _keep(self, table: pa.Table, total: int, request: CellRequest) -> tuple[pa.Table, int]:
        """Keep the whole result when it was asked for; the cell shows the first ``preview_rows``."""
        if request.result_rows <= 0:
            return table, total
        if total > request.result_rows:
            raise _too_many(request.result_rows)
        if table.nbytes > RESULT_BYTES:
            raise _too_big()
        self._result = table
        return table.slice(0, request.preview_rows), total

    def cancel(self) -> bool:
        if not self._running:
            return False
        self._cancelled = True
        self._interrupt()
        return True

    def _interrupt(self) -> None:
        raise Unsupported(f"The {self.engine} engine can't stop a running statement.")

    def variables(self) -> list[dict[str, Any]]:
        raise Unsupported(_NO_VARIABLES.note)

    def close(self) -> None:
        if self._closed:
            return
        if self._running:
            with contextlib.suppress(Unsupported):   # Polars can't stop; the statement finishes on its own
                self.cancel()
        self._closed = True
        self._release()

    def _release(self) -> None:
        raise NotImplementedError


def _drain(reader: Any, limit: int, result_rows: int = 0) -> tuple[pa.Table, int]:
    """The first ``limit`` rows of an Arrow batch reader, and how many rows it had in all.

    With ``result_rows``, every row, stopping with an error as soon as there are more rows than that
    or more than RESULT_BYTES, so a big result is never held in memory first."""
    keep = max(limit, result_rows if result_rows > 0 else 0)
    kept: list[pa.RecordBatch] = []
    have = total = size = 0
    for batch in reader:
        total += batch.num_rows
        if result_rows > 0 and total > result_rows:
            raise _too_many(result_rows)
        if have < keep:
            part = batch.slice(0, keep - have)
            kept.append(part)
            have += part.num_rows
            size += part.nbytes
            if result_rows > 0 and size > RESULT_BYTES:
                raise _too_big()
    return pa.Table.from_batches(kept, schema=reader.schema), total


# ---------------------------------------------------------------- DuckDB

DUCKDB = EngineDescriptor(
    id="local-duckdb", label="DuckDB (this PC)", location="local", platform="local", billing="none", adapter=True,
    family="duckdb",
    languages={"sql": Support("native", evidence=_T)},
    dialects={"duckdb": Support("native", evidence=_T),
              "spark": Support("translated", "Spark SQL is rewritten for DuckDB by sqlglot. Most queries match; "
                               "Spark-only functions and Delta commands (OPTIMIZE, VACUUM) don't.", _T),
              "databricks": Support("translated", "Databricks SQL is rewritten for DuckDB by sqlglot, so warehouse "
                                    "queries can be written and tried on this PC without starting a warehouse. "
                                    "Most queries match; Unity Catalog three-part names need the catalog and schema "
                                    "in the session, and Delta-only commands don't run.", _T),
              "snowflake": Support("translated", "Snowflake SQL is rewritten for DuckDB by sqlglot with KratosForge's "
                                   "rules; each statement is labelled translated, runs with a known difference, or "
                                   "runs only in Snowflake, and a cell runs only when every statement can. Results "
                                   "are not checked against a Snowflake account.", _T)},
    capabilities={
        "session": Support("native", "An in-memory database per session; an existing file opens read-only.", _T),
        "execute": Support("native", evidence=_T),
        "cancel": Support("native", "Stops the running statement (DuckDB interrupt).", _T),
        "stream": _NO_STREAM, "variables": _NO_VARIABLES,
        "debug": Support("unsupported", "SQL has no step debugger; use Plan."),
        "plan": Support("native", "DuckDB's EXPLAIN.", _T),
        "metrics": Support("native", "Wall time and exact row count.", _T),
        "catalog": Support("native", "Schemas, tables and views in the session (information_schema).", _T),
        "cost": _LOCAL_COST,
        "compat": Support("native", "The language and dialect are checked before running.", _T),
        "result": _RESULT,
    },
    requirements=("duckdb (ships with KratosForge)",),
    limitations=("Not Fabric's or Databricks' Spark: results can differ where engines differ (use Prove to compare).",
                 "A database file the session opens is read-only.",
                 "No files on this PC, extensions or network: COPY, ATTACH, INSTALL and LOAD are refused."),
)


# A DuckDB session reads and writes only its own database: no files, extensions or network.
_DUCKDB_CLOSED = {"enable_external_access": False, "autoinstall_known_extensions": False,
                  "autoload_known_extensions": False}


def _has_variant(kind: object) -> bool:
    return "VARIANT" in str(kind).upper()


def _variants_as_json(rel: Any) -> Any:
    """``rel`` with each column that is or holds a VARIANT (a Snowflake VARIANT or ARRAY column) written as
    JSON, so a result shows its values as Snowflake does ([1,"a"]): DuckDB 1.x can't give a VARIANT to Arrow,
    and DuckDB 2.0 gives its stored bytes. Other columns are as they were. Each column is read by its position
    (#1, #2, ...), not its name: DuckDB matches names without regard to case, so two columns named a and A
    would both read the first one."""
    names, kinds = list(rel.columns), list(rel.types)
    if not any(_has_variant(k) for k in kinds):
        return rel
    def quoted(name: str) -> str:
        return '"' + name.replace('"', '""') + '"'
    return rel.project(", ".join(f"CAST(CAST(#{i} AS VARIANT) AS JSON) AS {quoted(n)}" if _has_variant(k)
                                 else f"#{i} AS {quoted(n)}"
                                 for i, (n, k) in enumerate(zip(names, kinds, strict=True), start=1)))


def _refusal_text(text: str) -> str:
    """A refusal written into the query (an error(...) with a Databricks error class, such as MERGE's, or a CAST's
    CAST_INVALID_INPUT and CAST_OVERFLOW) without the "Invalid Input Error: " DuckDB puts in front of it, so it reads
    as Databricks writes it, and as a cast error DuckDB raised itself reads once given Spark's class (WR-175)."""
    from ..databricks_volumes import MESSAGE_STARTS
    prefix = "Invalid Input Error: "
    starts = (prefix + "[DELTA_", prefix + "[SCHEMA_NOT_FOUND]", prefix + "[CAST_INVALID_INPUT]", prefix + "[CAST_OVERFLOW]",
              *(prefix + s for s in MESSAGE_STARTS))
    return text[len(prefix):] if text.startswith(starts) else text


class OutsideSession(PermissionError):
    """A statement would change something outside the session's own database."""


def _refuse_outside(code: str, dialect: str | None) -> None:
    """Refuse COPY, ATTACH, INSTALL and the rest before anything runs (sql_policy's fabric_mutation).

    A cell sqlglot can't read is left to DuckDB, whose closed connection still can't reach outside."""
    from .. import snowflake_sql, sql, sql_policy
    try:
        if dialect == "snowflake":
            statements = snowflake_sql.parse(code)
        else:
            statements = _databricks(code) if dialect == "databricks" else sql.parse(code, dialect or "duckdb")
    except ValueError:
        return
    from ..databricks_builtins_sql import WRITTEN_HERE
    statements = [s for s in statements if not s.meta.get(WRITTEN_HERE)]  # an identity column's sequence, a comment
    for verdict in sql_policy.classify(statements, "lakehouse"):
        if verdict.kind == "fabric_mutation":
            word = (statements[verdict.statement - 1].sql(dialect="duckdb").split(None, 1) or ["This"])[0].upper()
            raise OutsideSession(f"{word} isn't allowed in a DuckDB engine session (statement {verdict.statement}). "
                                 "A session reads and writes only its own tables, never files, extensions or other "
                                 "databases.")


def _databricks(code: str) -> list[Any]:
    """Databricks SQL statements read by sqlglot's Databricks dialect, with the same Spark spellings and
    fixes sql.parse makes for Spark SQL (X '1010', substring from 0, date_add returning a date, trunc,
    unix_timestamp, Spark's column names), so a query answers here as it does on the warehouse. ValueError when
    it can't be read, or is nested too deeply to rewrite (as sql.parse)."""
    from .. import sql_dialects
    try:
        return _databricks_statements(code)
    except RecursionError:  # 1::string::string... a thousand times: read, but too deep to rewrite
        raise ValueError(sql_dialects.TOO_DEEP) from None


def _databricks_statements(code: str) -> list[Any]:
    from sqlglot import exp
    from sqlglot.errors import ParseError, TokenError

    from .. import databricks_volumes, sql, sql_dialects
    # Unity Catalog volume statements (CREATE, DROP, SHOW, DESCRIBE, ALTER VOLUME, LIST), which sqlglot can't read
    # or reads as text only: each is a placeholder query until the end, then DuckDB SQL that runs it here
    code, volume_statements = databricks_volumes.prepare(code)
    try:  # every statement sqlglot returns is an Expression (a Command when it can't read it)
        statements = [s for s in sql_dialects.parse(sql.diff_spellings(sql._spark_spellings(code), databricks=True), read="databricks")
                      if isinstance(s, exp.Expression)]
    except (ParseError, TokenError) as exc:  # TokenError: an unclosed quote or comment
        if re.search(r"\bMERGE\s+WITH\s+SCHEMA\s+EVOLUTION\b", code, re.IGNORECASE):  # sqlglot can't read it
            from ..databricks_builtins_sql import _statement_refusal
            raise _statement_refusal("MERGE WITH SCHEMA EVOLUTION", "DuckDB's MERGE can't add the source's "
                                     "extra columns to the target table", "add them with ALTER TABLE ... ADD "
                                     "COLUMN first, then MERGE without WITH SCHEMA EVOLUTION") from None
        raise ValueError(f"Could not read the query: {sql_dialects.parse_problem(exc)}") from None
    if not statements:
        raise ValueError("The query is empty.")
    # then Databricks' own functions, written for DuckDB or refused by name; not in sql.spark_fixes, which
    # the Academy's learner package carries without them
    from .. import databricks_builtins_sql
    try:
        rewritten = [databricks_builtins_sql.rewrite(sql.spark_fixes(databricks_builtins_sql.mark_variant_sets(s),
                                                                     databricks=True)) for s in statements]
    except ParseError as exc:  # a rewrite reads its own SQL again, and sqlglot misread the query the first time
        raise ValueError(f"Could not read the query: {sql_dialects.parse_problem(exc)}") from None
    except ValueError as exc:  # a Spark refusal names Fabric: this cell runs as Databricks SQL
        text = str(exc)
        if "the way it runs in Fabric" not in text:
            raise
        raise ValueError(_databricks_wording(text)) from None
    # and Unity Catalog names: main.default.t, the schema default, USE CATALOG and USE SCHEMA (WR-316)
    rewritten = [written for statement in rewritten for written in databricks_builtins_sql.unity_names(statement)]
    # and its table statements: identity and generated columns, USING DELTA, refusals for the rest (WR-309)
    rewritten = [written for statement in rewritten for written in databricks_builtins_sql.table_statements(statement)]
    # and the statements Databricks answers another way: DESCRIBE TABLE, MERGE's multiple matches, refusals
    rewritten = [written for statement in rewritten for written in databricks_builtins_sql.other_statements(statement)]
    # the same for a refusal written into the query, which stops it only when a row reaches it; only an
    # ERROR(...) that carries a refusal's own words, so a message the cell's author wrote stays as written
    for statement in rewritten:
        for call in statement.find_all(exp.Anonymous):
            pieces = [t for t in call.find_all(exp.Literal) if t.is_string]
            if call.name.upper() != "ERROR" or not any(_REFUSAL in t.name for t in pieces):
                continue
            for piece in pieces:
                piece.replace(exp.Literal.string(_databricks_wording(piece.name)))
    for statement in rewritten:
        _short_path_chains(statement)
    return _volume_statements(rewritten, volume_statements) if volume_statements else rewritten


def _volume_statements(statements: list[Any], written: dict[str, list[str]]) -> list[Any]:
    """``statements`` with each placeholder databricks_volumes.prepare wrote replaced by the DuckDB SQL that runs
    the volume statement, kept as text (a Command) so it reaches DuckDB as written, and marked as this engine's
    own (the policy check skips it)."""
    from sqlglot import exp

    from .. import databricks_volumes
    from ..databricks_builtins_sql import WRITTEN_HERE
    out: list[Any] = []
    for statement in statements:
        key = databricks_volumes.placeholder(statement)
        if key is None or key not in written:
            out.append(statement)
            continue
        for text in written[key]:
            word, _, rest = text.partition(" ")
            command = exp.Command(this=word, expression=exp.Literal.string(rest))
            command.meta[WRITTEN_HERE] = True
            out.append(command)
    return out


_PATH_CHAIN = 8  # links of v:a:b:c... written as -> before the rest are json_extract()


def _short_path_chains(statement: Any) -> None:
    """A chain of more than _PATH_CHAIN JSON paths (v:a:b:c...) with its inner links written as json_extract(),
    the function -> stands for: DuckDB 1.x binds each -> as a lambda too, in time that doubles with each link,
    so 20 links took a second and 27 never ended. A shorter chain keeps its ->, and its column name."""
    from sqlglot import exp
    for node in list(statement.find_all(exp.JSONExtract)):
        if isinstance(node.parent, exp.JSONExtract):
            continue  # not the outermost link
        chain = [node]
        while isinstance(chain[-1].this, exp.JSONExtract):
            chain.append(chain[-1].this)
        for link in reversed(chain[_PATH_CHAIN:]):  # innermost first, so each takes its rewritten argument
            link.replace(exp.Anonymous(this="json_extract", expressions=[link.this, link.expression]))


_REFUSAL = "can't run on this PC the way it runs in Fabric"


def _databricks_wording(text: str) -> str:
    """A Spark refusal's text, naming Databricks in place of Fabric."""
    from .. import databricks_builtins_sql
    return (text.replace("the way it runs in Fabric", "the way it runs in Databricks")
            .replace(" run in Fabric only", " run on Databricks only")
            .replace("Run the cell in Fabric", databricks_builtins_sql._WAREHOUSE)
            .replace("Run it in Fabric, or rewrite", "Run it on a Databricks SQL warehouse, or rewrite"))


class DuckDBSession(_SqlSession):
    engine = DUCKDB.id

    def __init__(self, config: SessionConfig) -> None:
        super().__init__(config)
        import duckdb
        target = str(Path(config.database)) if config.database else ":memory:"
        self._con = duckdb.connect(target, read_only=bool(config.database), config=dict(_DUCKDB_CLOSED))
        keep_try_cast(self._con)
        # the tables Snowflake cells made, with each column's Snowflake type (SFX-074)
        self._snowflake_tables: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {}
        from .. import databricks_bytes, databricks_ip, databricks_variant
        databricks_ip.register(self._con)  # Databricks SQL's IP address functions (databricks_builtins_sql)
        databricks_bytes.register(self._con)  # its byte-level string functions
        databricks_variant.register(self._con)  # and its VARIANT ones
        from .. import snowflake_udf
        snowflake_udf.register(self._con)  # PARSE_IP and DECOMPRESS_* in Snowflake SQL cells (WR-333)
        from .. import spark_hash
        spark_hash.register(self._con)  # sha2 at 224, 384 and 512 bits
        from .. import databricks_volumes
        databricks_volumes.register(self._con)  # what Unity Catalog volume statements call (Preview)
        self._volume_reads: list[str] = []      # the tables read_files read for the cell before

    def _sql(self, code: str, dialect: str | None) -> str:
        if (dialect or "duckdb") == "duckdb":
            return code
        if dialect == "snowflake":
            from .. import snowflake_sql
            translation = snowflake_sql.translate(code)
            if translation.runnable and snowflake_sql.may_write(code):
                # again with the session's tables, so a write to a TIMESTAMP_TZ column an earlier cell made is
                # checked (SFX-074); a cell that runs only in Snowflake reads nothing
                translation = snowflake_sql.translate(code, snowflake_sql.session_tables(self._con,
                                                                                         self._snowflake_tables))
                if translation.runnable:
                    self._snowflake_tables = dict(translation.tables)
            elif translation.runnable:
                self._snowflake_tables = snowflake_sql.tables_after(code, self._snowflake_tables)
            self._preamble = [translation.as_output()]
            if not translation.runnable:
                raise Unsupported(translation.first_refusal() + " Nothing in the cell ran.")
            return translation.duckdb_sql
        if dialect not in ("spark", "databricks"):
            raise Unsupported(f"DuckDB doesn't run the {dialect} dialect. Use Spark SQL, Databricks SQL, Snowflake SQL "
                              "or DuckDB SQL.")
        from .. import sql
        from ..spark_coercion import ANSI_ALIKE, spark_coercions
        from ..spark_decimals import spark_decimal_types
        statements = _databricks(code) if dialect == "databricks" else sql.parse(code, "spark")
        if dialect == "databricks":
            from ..databricks_builtins_sql import table_writes
            try:
                statements = table_writes(statements, self._con)
            except ValueError as exc:
                raise Unsupported(str(exc)) from None
            statements = self._read_volumes(statements)
            from ..databricks_builtins_sql import cell_tables, typed_stops
            changed = cell_tables(statements)  # WR-344: the session's types for these hold only until the cell runs
            statements = [typed_stops(s, self._con, changed) for s in statements]
            from ..databricks_builtins_sql import string_paths
            statements = [string_paths(s, self._con) for s in statements]  # WR-339: s:a on a STRING is a STRING
            from ..databricks_builtins_sql import ansi_float_widening
            statements = [ansi_float_widening(s, self._con) for s in statements]  # WR-982: FLOAT * 3 is a DOUBLE
        else:
            from ..databricks_builtins_sql import ansi_float_widening
            # WR-983: a FLOAT / 2, + 1.5 or = 0.1 is a DOUBLE in Spark SQL too
            statements = [ansi_float_widening(s, self._con, ansi=False) for s in statements]
            # CASE, if, coalesce and nvl take Spark's one type for their values in _branch_types below (WR-1062,
            # WR-995): a number and a STRING column are text, where DuckDB stopped
        try:
            # Spark's (and Databricks') decimal result types, from the session's tables as they are now: a
            # table the same cell creates isn't there yet, so a statement reading it keeps DuckDB's types
            return ";\n".join(sql.duckdb_sql(self._spark_types(spark_decimal_types(
                spark_coercions(self._branch_types(s, dialect), self._con, codes=None if dialect == "spark" else ANSI_ALIKE,
                                ansi=dialect == "databricks"), self._con,
                ansi=dialect == "databricks"),
                dialect)) for s in statements)
        except ValueError as exc:
            raise Unsupported(_databricks_wording(str(exc)) if dialect == "databricks" else str(exc)) from None

    def _branch_types(self, statement: Any, dialect: str) -> Any:
        """Spark's result types for CASE, if, coalesce, nvl2 and UNION with text among numbers, as a notebook's
        spark.sql gives them: Databricks SQL's (ANSI) a BIGINT or a DOUBLE, the text cast as Spark casts it (WR-933);
        Spark SQL's a STRING (WR-1062). DuckDB kept the number's own type, so '2.5' was rounded to 3, and a mix
        Spark stops on (true beside 1) answered."""
        from ..spark_branch_types import spark_branch_types
        statement = spark_branch_types(statement, self._con, ansi=dialect == "databricks")
        if dialect == "spark":
            from ..spark_text_compare import spark_text_comparisons
            # WR-1213: text compared with a number as Spark SQL compares them, after the branch types as a notebook's
            # spark.sql does (sql._decimal_types): 1 IN ('1.0', 'x') compares text, so it is false, where DuckDB read
            # '1.0' as 1
            statement = spark_text_comparisons(statement, self._con)
        return statement

    def _read_volumes(self, statements: list[Any]) -> list[Any]:
        """read_files('/Volumes/...') and csv.`/Volumes/...` read now, each as a table of this cell's own; the
        tables the cell before read are dropped first."""
        from .. import databricks_volumes
        for name in self._volume_reads:
            with contextlib.suppress(Exception):  # silent-ok: a table this session made and no longer needs
                self._con.unregister(name)
        self._volume_reads = []
        try:
            return databricks_volumes.reads(statements, self._con, self._volume_reads)
        except (ValueError, OSError) as exc:
            raise Unsupported(str(exc)) from None

    def _spark_types(self, statement: Any, dialect: str) -> Any:
        """Spark SQL's to_json, written from its argument's type as Spark writes it (spark_json), and a shift of
        an int typed int, as in Spark. Databricks SQL writes to_json so too, and keeps DuckDB's where the type can't be
        worked out or holds a VARIANT (WR-973), as listed in docs/sql-compatibility.md.
        In both, an array, map or struct holding a decimal cast to STRING is written as Spark writes it (WR-163)."""
        from ..spark_complex import spark_complex_types
        return spark_complex_types(statement, self._con,
                                   kinds=("to_json_or_duckdb", "text", "bool_cast", "reverse", "ansi_index", "typeof",
                                          *_MAP_FORMS) if dialect == "databricks"
                                   else ("to_json", "int_shift", "text", "bool_cast", "reverse", "typeof", *_MAP_FORMS))

    def _run(self, request: CellRequest) -> tuple[pa.Table | None, int]:
        try:
            return self._run_cell(request)
        except UnicodeDecodeError:
            # DuckDB cuts a long error message at a byte count, which can split a character in two, and
            # its Python package then fails to read the message: 'utf-8' codec can't decode byte 0xd9.
            raise ValueError("DuckDB stopped the cell, but its error message can't be shown, because DuckDB "
                             "cut the message in the middle of a non-ASCII character. Shorten the text values "
                             "in the query, or run it a part at a time, to see the error.") from None

    def _run_cell(self, request: CellRequest) -> tuple[pa.Table | None, int]:
        if request.dialect == "snowflake":   # translated first, so even a refused cell shows its label
            code = self._sql(request.code, request.dialect)
            _refuse_outside(request.code, request.dialect)
        else:
            _refuse_outside(request.code, request.dialect)
            code = self._sql(request.code, request.dialect)
        if request.dialect == "snowflake":
            import duckdb
            from .. import snowflake_sql
            try:
                return self._execute(code, request)
            except duckdb.BinderException as exc:
                message = snowflake_sql.column_error(str(exc))
                if message == str(exc):
                    raise
                raise duckdb.BinderException(message) from None
        if request.dialect not in ("spark", "databricks"):
            return self._execute(code, request)
        import duckdb
        # Spark's TIMESTAMP is read in the session's time zone, which is UTC in Fabric and Databricks
        # unless a notebook changes it; sqlglot makes it DuckDB's TIMESTAMPTZ, which DuckDB reads in
        # this PC's zone. So translated cells run in UTC, and the cell after gets the zone back.
        zone = first_row(self._con.execute("SELECT current_setting('TimeZone')"))
        self._con.execute("SET TimeZone = 'UTC'")
        try:
            return self._execute(code, request)
        except (duckdb.ConversionException, OSError) as exc:
            # Databricks SQL runs with ANSI mode on: a CAST that can't be made stops it with Spark's error class
            # (CAST_INVALID_INPUT, CAST_OVERFLOW) where DuckDB gives its own conversion error (WR-175). DuckDB 2
            # raises one met while its Arrow reader streams rows as pyarrow's OSError, with the same text
            from ..databricks_errors import spark_cast_error
            spark = spark_cast_error(str(exc)) if request.dialect == "databricks" else None
            if spark is None:
                raise
            raise duckdb.ConversionException(spark) from None
        finally:
            if zone:
                self._con.execute("SET TimeZone = ?", [str(zone[0])])

    def _execute(self, code: str, request: CellRequest) -> tuple[pa.Table | None, int]:
        if duckdb_major() >= 2:
            # DuckDB 2.0 warns that Arrow from a DB-API result (execute) copies every row once more,
            # and points to a relation's reader. con.sql runs each statement and gives the last one's
            # result, the same result execute gave there (a Count or Success row for a change).
            rel = self._con.sql(code)
            if rel is None:
                return None, 0
            reader = _variants_as_json(rel).to_arrow_reader()
        else:
            # On 1.x con.sql gives no result for a change, where execute gives its Count, so keep execute.
            # DuckDB 1.x can't hand a VARIANT to Arrow, so a cell that ends in a query runs the statements
            # before it, then binds the query as a relation (which runs nothing) to see its columns: one with
            # a VARIANT is read through a relation that writes them as JSON. Each statement runs once.
            relation, code = self._last_query(code)
            if relation is not None:
                table, total = _drain(_variants_as_json(relation).to_arrow_reader(), request.preview_rows,
                                      request.result_rows)
                return self._keep(table, total, request)
            cur = self._con.execute(code)
            if cur is None or cur.description is None:  # 1.x gives no cursor for a cell with no statement
                return None, 0
            reader = (getattr(cur, "to_arrow_reader", None) or cur.fetch_record_batch)()
        table, total = _drain(reader, request.preview_rows, request.result_rows)
        return self._keep(table, total, request)

    def _last_query(self, code: str) -> tuple[Any, str]:
        """DuckDB 1.x: when ``code`` ends in a query, the statements before it are run and the query is bound
        as a relation (nothing runs). A relation whose result holds a VARIANT is given back, with nothing left
        to run; otherwise None and what is left to execute (the query alone once the ones before it ran)."""
        import duckdb
        try:
            statements = self._con.extract_statements(code)
        except duckdb.Error:  # silent-ok: execute reports the same error for the whole cell
            return None, code
        if not statements or statements[-1].type != duckdb.StatementType.SELECT:
            return None, code
        for statement in statements[:-1]:
            self._con.execute(statement.query)
        last = statements[-1].query
        relation = self._con.sql(last)
        if relation is None or not any(_has_variant(k) for k in relation.types):
            return None, last
        return relation, ""

    def _interrupt(self) -> None:
        self._con.interrupt()

    def plan(self, code: str, dialect: str | None = None) -> str:
        self._check_open()
        _refuse_outside(code, dialect)
        # the first statement's plan; EXPLAIN in front of the whole cell would plan the first and run the rest.
        # An identity column's own sequence is made first (it changes nothing a query reads), so a CREATE TABLE
        # that numbers its rows can be planned
        from ..databricks_builtins_sql import IDENTITY_PREFIXES
        statements = [s.query.strip() for s in self._con.extract_statements(self._sql(code, dialect))]
        made: list[str] = []
        try:
            for statement in statements:
                if not statement.upper().startswith(tuple(f"CREATE SEQUENCE {p}".upper() for p in IDENTITY_PREFIXES)):
                    break
                self._con.execute(statement)
                made.append(statement.split()[2])
            else:
                statement = ""
            rows = self._con.execute("EXPLAIN " + statement).fetchall() if statement else []
        finally:  # and dropped again, so a plan leaves the session as it was
            for name in made:
                self._con.execute(f"DROP SEQUENCE IF EXISTS {name}")
        text = "\n".join(str(r[-1]) for r in rows)
        if dialect == "snowflake":
            return "Plan of the DuckDB translation on this PC, not of Snowflake's plan.\n" + text
        return text

    def catalog(self) -> list[dict[str, Any]]:
        self._check_open()
        rows = self._con.execute(
            "SELECT table_catalog, table_schema, table_name, table_type FROM information_schema.tables "
            "ORDER BY 1, 2, 3").fetchall()
        return [{"catalog": c, "schema": s, "name": n, "type": "view" if "VIEW" in t else "table"} for c, s, n, t in rows]

    def _release(self) -> None:
        self._con.close()


class DuckDBAdapter:
    def describe(self) -> EngineDescriptor:
        return DUCKDB

    def open_session(self, config: SessionConfig, authorization: Any = None) -> DuckDBSession:
        return DuckDBSession(config)


# ---------------------------------------------------------------- SQLite

SQLITE = EngineDescriptor(
    id="local-sqlite", label="SQLite (this PC)", location="local", platform="local", billing="none", adapter=True,
    family="sqlite",
    languages={"sql": Support("native", evidence=_T)},
    dialects={"sqlite": Support("native", evidence=_T)},
    capabilities={
        "session": Support("native", "An in-memory database per session; an existing file opens read-only.", _T),
        "execute": Support("native", "Several statements run in order; the last one's rows are shown.", _T),
        "cancel": Support("native", "Stops the running statement (sqlite3 interrupt).", _T),
        "stream": _NO_STREAM, "variables": _NO_VARIABLES,
        "debug": Support("unsupported", "SQL has no step debugger; use Plan."),
        "plan": Support("native", "SQLite's EXPLAIN QUERY PLAN.", _T),
        "metrics": Support("native", "Wall time and exact row count.", _T),
        "catalog": Support("native", "Tables and views in the session (sqlite_master).", _T),
        "cost": _LOCAL_COST,
        "compat": Support("native", "The language and dialect are checked before running.", _T),
        "result": _RESULT,
    },
    requirements=("Python's sqlite3 (built in)",),
    limitations=("SQLite's types and functions are not Spark's or T-SQL's.", "A database file the session opens is read-only.",
                 "ATTACH and DETACH are refused."),
)


def _statements(code: str) -> list[str]:
    """SQLite runs one statement per call; split where sqlite3 says a statement is complete."""
    out: list[str] = []
    buf = ""
    parts = code.split(";")
    for i, part in enumerate(parts):
        buf += part
        if i < len(parts) - 1:
            buf += ";"
            if sqlite3.complete_statement(buf):
                out.append(buf.strip())
                buf = ""
    if buf.strip():
        out.append(buf.strip())
    return [s for s in out if s.strip(" ;\n\t")]


def _sqlite_table(names: list[str], rows: list[Any]) -> pa.Table:
    columns: list[tuple[Any, ...]] = list(zip(*rows, strict=True)) if rows else [() for _ in names]
    return pa.table({n: pa.array([None if v is None else (v if isinstance(v, (int, float, str)) else str(v))
                                  for v in col]) for n, col in zip(names, columns, strict=True)}) if names else pa.table({})


def _sqlite_authorizer(action: int, *_args: Any) -> int:
    """ATTACH and DETACH would open or create another database file; everything else is the session's own."""
    return sqlite3.SQLITE_DENY if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH) else sqlite3.SQLITE_OK


class SQLiteSession(_SqlSession):
    engine = SQLITE.id

    def __init__(self, config: SessionConfig) -> None:
        super().__init__(config)
        if config.database:
            uri = Path(config.database).resolve().as_uri() + "?mode=ro"
            self._con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            self._con = sqlite3.connect(":memory:", check_same_thread=False)
        self._con.set_authorizer(_sqlite_authorizer)

    def _run(self, request: CellRequest) -> tuple[pa.Table | None, int]:
        if (request.dialect or "sqlite") != "sqlite":
            raise Unsupported(f"SQLite doesn't run the {request.dialect} dialect.")
        statements = _statements(request.code)
        if not statements:
            raise ValueError("The cell is empty.")
        cur = None
        for statement in statements:
            cur = self._con.execute(statement)
        self._con.commit()
        assert cur is not None
        if cur.description is None:
            return None, 0
        names = [d[0] for d in cur.description]
        keep = max(request.preview_rows, request.result_rows)
        parts: list[pa.Table] = []   # Arrow per batch, as DuckDB's _drain keeps, never a list of Python rows
        have = total = size = 0
        while True:   # in batches, so a whole result is checked against RESULT_BYTES as it is read
            batch = cur.fetchmany(10_000)
            if not batch:
                break
            total += len(batch)
            if request.result_rows > 0 and total > request.result_rows:
                raise _too_many(request.result_rows)
            if have < keep:
                part = _sqlite_table(names, batch[:keep - have])
                parts.append(part)
                have += part.num_rows
                size += part.nbytes
                if request.result_rows > 0 and size > RESULT_BYTES:
                    raise _too_big()
        # A column that is all NULL in one batch takes its type from the others.
        table = pa.concat_tables(parts, promote_options="permissive") if parts else _sqlite_table(names, [])
        return self._keep(table, total, request)

    def _interrupt(self) -> None:
        self._con.interrupt()

    def plan(self, code: str, dialect: str | None = None) -> str:
        self._check_open()
        statements = _statements(code)
        if len(statements) != 1:
            raise ValueError("Plan shows one statement at a time.")
        rows = self._con.execute("EXPLAIN QUERY PLAN " + statements[0]).fetchall()
        return "\n".join(str(r[-1]) for r in rows)

    def catalog(self) -> list[dict[str, Any]]:
        self._check_open()
        rows = self._con.execute("SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view') "
                                 "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        return [{"catalog": "main", "schema": "main", "name": n, "type": t} for t, n in rows]

    def _release(self) -> None:
        self._con.close()


class SQLiteAdapter:
    def describe(self) -> EngineDescriptor:
        return SQLITE

    def open_session(self, config: SessionConfig, authorization: Any = None) -> SQLiteSession:
        return SQLiteSession(config)


# ---------------------------------------------------------------- Polars

POLARS = EngineDescriptor(
    id="local-polars", label="Polars SQL (this PC)", location="local", platform="local", billing="none", adapter=True,
    family="polars",
    languages={"sql": Support("native", evidence=_T)},
    dialects={"polars": Support("partial", "Polars implements a subset of SQL (SELECT, joins, CTEs, CREATE TABLE AS, "
                                "read_parquet/read_csv); no UPDATE or DELETE.", _T)},
    capabilities={
        "session": Support("native", "Tables live in the session's SQL context and go when it closes.", _T),
        "execute": Support("native", evidence=_T),
        "cancel": Support("unsupported", "Polars can't stop a query part way; it finishes, then the session can close."),
        "stream": _NO_STREAM, "variables": _NO_VARIABLES,
        "debug": Support("unsupported", "SQL has no step debugger; use Plan."),
        "plan": Support("native", "Polars' optimized query plan (LazyFrame.explain).", _T),
        "metrics": Support("native", "Wall time and exact row count.", _T),
        "catalog": Support("native", "Tables registered in the session.", _T),
        "cost": _LOCAL_COST,
        "compat": Support("native", "The language and dialect are checked before running.", _T),
        "result": _NO_RESULT,
    },
    requirements=("polars (ships with KratosForge)",),
    limitations=("Polars SQL is not Spark SQL; many Spark functions don't exist.",),
)


class PolarsSession(_SqlSession):
    engine = POLARS.id

    def __init__(self, config: SessionConfig) -> None:
        super().__init__(config)
        import polars as pl
        self._ctx: Any = pl.SQLContext()

    def _run(self, request: CellRequest) -> tuple[pa.Table | None, int]:
        if (request.dialect or "polars") != "polars":
            raise Unsupported(f"Polars doesn't run the {request.dialect} dialect.")
        result = self._ctx.execute(request.code, eager=True)
        if result.width == 0:
            return None, 0
        return result.head(request.preview_rows).to_arrow(), result.height

    def plan(self, code: str, dialect: str | None = None) -> str:
        self._check_open()
        return str(self._ctx.execute(code, eager=False).explain())

    def catalog(self) -> list[dict[str, Any]]:
        self._check_open()
        return [{"catalog": "session", "schema": "session", "name": n, "type": "table"} for n in sorted(self._ctx.tables())]

    def _release(self) -> None:
        for name in list(self._ctx.tables()):
            self._ctx.unregister(name)


class PolarsAdapter:
    def describe(self) -> EngineDescriptor:
        return POLARS

    def open_session(self, config: SessionConfig, authorization: Any = None) -> PolarsSession:
        return PolarsSession(config)
