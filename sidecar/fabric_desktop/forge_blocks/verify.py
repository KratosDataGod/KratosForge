"""Run a Forge Block's own tests on a local engine and record the result.

Each test in ``block.json`` names a configuration, input tables (``{"columns": {name: type}, "rows": [...]}``)
and what must come out: output tables (rows compared as a multiset unless ``"ordered": true``), dict
values (each listed key must match) or an error (``{"raises": "text in the message"}``). A block that runs
a step function gets a fixed stand-in by name (``"steps": {"transform": "same" | "fails" | "flaky"}``). The generated
code runs exactly as a notebook would run it, in a fresh namespace holding only the inputs.

Only code written by ``generate`` from this package's own templates runs here; this is the test and
``fabric-desktop blocks verify`` path, never a way to run code someone imported.

``record()`` writes verification.json: which (block, engine, runtime) ran green, on which engine
version and when. ``compatibility()`` shows "verified" only from that file, and the test suite re-runs
every local claim, so a claim can't outlive a change that breaks it.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import hashlib
import json
import math
import os
from decimal import Decimal
from typing import Any

from . import ENGINES, generate, get

TYPES = ("string", "int", "float", "bool", "date", "timestamp")
RUNTIME_FOR = {"polars": "local_polars", "duckdb": "local_duckdb", "pyspark": "local_spark"}


class Unavailable(RuntimeError):
    """The engine isn't installed here (PySpark usually)."""


def _parse_value(kind: str, v: Any) -> Any:
    if v is None:
        return None
    if kind == "date":
        return dt.date.fromisoformat(v)
    if kind == "timestamp":
        return dt.datetime.fromisoformat(v)
    if kind == "float":
        return float(v)
    return v


def _rows(spec: dict[str, Any]) -> tuple[list[str], list[str], list[tuple[Any, ...]]]:
    cols = list(spec["columns"])
    kinds = [spec["columns"][c] for c in cols]
    for k in kinds:
        if k not in TYPES:
            raise ValueError(f"unknown test column type {k}")
    rows = []
    for r in spec["rows"]:
        vals = [r.get(c) for c in cols] if isinstance(r, dict) else list(r)
        rows.append(tuple(_parse_value(k, v) for k, v in zip(kinds, vals, strict=True)))
    return cols, kinds, rows


def _expected(v: Any) -> Any:
    """An expected value; "@sha256:text" stands for the hex SHA-256 of text, so tests stay readable."""
    if isinstance(v, str) and v.startswith("@sha256:"):
        return hashlib.sha256(v[len("@sha256:"):].encode("utf-8")).hexdigest()
    return _norm(v)


def _norm(v: Any) -> Any:
    if isinstance(v, dt.datetime):
        return v.replace(tzinfo=None).isoformat(sep=" ")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, Decimal):
        v = float(v)
    if isinstance(v, float):
        return None if math.isnan(v) else round(v, 9)
    return v


class _Engine:
    name = ""

    def frame(self, spec: dict[str, Any]) -> Any:
        raise NotImplementedError

    def table(self, value: Any) -> tuple[list[str], list[tuple[Any, ...]]]:
        raise NotImplementedError

    def version(self) -> str:
        raise NotImplementedError

    def namespace(self) -> dict[str, Any]:
        return {}


class _Polars(_Engine):
    name = "polars"

    def __init__(self) -> None:
        import polars as pl
        self.pl = pl

    def version(self) -> str:
        return f"polars {self.pl.__version__}"

    def frame(self, spec: dict[str, Any]) -> Any:
        pl = self.pl
        dtypes = {"string": pl.String, "int": pl.Int64, "float": pl.Float64, "bool": pl.Boolean,
                  "date": pl.Date, "timestamp": pl.Datetime("us")}
        cols, kinds, rows = _rows(spec)
        return pl.DataFrame(rows, schema={c: dtypes[k] for c, k in zip(cols, kinds, strict=True)}, orient="row")

    def table(self, value: Any) -> tuple[list[str], list[tuple[Any, ...]]]:
        if isinstance(value, self.pl.LazyFrame):
            value = value.collect()
        if not isinstance(value, self.pl.DataFrame):
            raise AssertionError(f"expected a Polars DataFrame, got {type(value).__name__}")
        return value.columns, value.rows()


class _DuckDB(_Engine):
    """Inputs arrive as Polars frames (DuckDB reads them by variable name); outputs are DuckDB relations."""
    name = "duckdb"

    def __init__(self) -> None:
        import duckdb
        self.duckdb = duckdb
        self.pl = _Polars()

    def version(self) -> str:
        return f"duckdb {self.duckdb.__version__}"

    def frame(self, spec: dict[str, Any]) -> Any:
        return self.pl.frame(spec)

    def table(self, value: Any) -> tuple[list[str], list[tuple[Any, ...]]]:
        if not isinstance(value, self.duckdb.DuckDBPyRelation):
            raise AssertionError(f"expected a DuckDB relation, got {type(value).__name__}")
        return list(value.columns), value.fetchall()


class _PySpark(_Engine):
    name = "pyspark"
    _session = None

    def __init__(self) -> None:
        try:
            import pyspark
            from pyspark.sql import SparkSession
        except ImportError as exc:
            raise Unavailable("PySpark isn't installed here") from exc
        # In the engine's own process ``pyspark`` can be a stand-in (DuckDB's Spark API, the local Spark
        # session or the Academy's), so only Apache Spark's own SparkSession class counts.
        if (getattr(SparkSession, "__module__", "") != "pyspark.sql.session"
                or getattr(getattr(pyspark, "version", None), "__version__", None) is None):
            raise Unavailable("pyspark here is a KratosForge stand-in, not Apache Spark")
        if _PySpark._session is None:
            # Starting Spark writes SPARK_* variables into this process's environment; put them back so
            # nothing else in the process sees them (Spark falls back to its defaults without them).
            before = {k: v for k, v in os.environ.items() if k.startswith(("SPARK_", "PYSPARK_"))}
            try:
                _PySpark._session = (SparkSession.builder.master("local[1]").appName("forge-blocks-verify")
                                     .config("spark.ui.enabled", "false").config("spark.sql.session.timeZone", "UTC")
                                     .config("spark.sql.shuffle.partitions", "1").getOrCreate())
            finally:
                for k in [k for k in os.environ if k.startswith(("SPARK_", "PYSPARK_")) and k not in before]:
                    del os.environ[k]
                os.environ.update(before)
        self.spark = _PySpark._session

    def version(self) -> str:
        return f"Apache Spark {self.spark.version}"

    def namespace(self) -> dict[str, Any]:
        return {"spark": self.spark}

    def frame(self, spec: dict[str, Any]) -> Any:
        from pyspark.sql import types as T
        st = {"string": T.StringType(), "int": T.LongType(), "float": T.DoubleType(), "bool": T.BooleanType(),
              "date": T.DateType(), "timestamp": T.TimestampNTZType()}
        cols, kinds, rows = _rows(spec)
        schema = T.StructType([T.StructField(c, st[k], True) for c, k in zip(cols, kinds, strict=True)])
        return self.spark.createDataFrame(rows, schema)

    def table(self, value: Any) -> tuple[list[str], list[tuple[Any, ...]]]:
        from pyspark.sql import DataFrame
        if not isinstance(value, DataFrame):
            raise AssertionError(f"expected a Spark DataFrame, got {type(value).__name__}")
        return value.columns, [tuple(r) for r in value.collect()]


def engine(name: str) -> _Engine:
    return {"polars": _Polars, "duckdb": _DuckDB, "pyspark": _PySpark}[name]()


STEPS = ("same", "fails", "flaky")


def _step(kind: str) -> Any:
    """A stand-in for a step function a person wrote, for blocks that run one (``"steps": {name: kind}``).
    Only these fixed helpers exist: a test names one, it never supplies code. A fresh one per test run."""
    if kind not in STEPS:
        raise ValueError(f"unknown test step {kind}; use one of {STEPS}")
    calls: list[int] = []

    def step(df: Any) -> Any:
        calls.append(1)
        if kind == "fails":
            raise TypeError("the step failed on purpose")
        if kind == "flaky" and len(calls) == 1:
            raise ConnectionResetError("the first attempt failed on purpose")
        return df
    return step


def run_test(block_id: str, test: dict[str, Any], eng: _Engine) -> list[str]:
    """Problems with one test on one engine ([] when it passes)."""
    gen = generate(block_id, test["config"], eng.name)
    ns: dict[str, Any] = {"__name__": "__forge_block_test__", **eng.namespace()}
    for name, spec in test.get("inputs", {}).items():
        ns[name] = eng.frame(spec)
    for name, spec in test.get("scalars", {}).items():
        ns[name] = _parse_value(spec["type"], spec["value"])
    for name, kind in test.get("steps", {}).items():
        ns[name] = _step(kind)
    expect = test["expect"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):  # the cells print their metrics; keep test output clean
            exec(compile(gen["code"], f"<{block_id}:{eng.name}>", "exec"), ns)  # noqa: S102 - our own generated code
    except Exception as exc:  # noqa: BLE001 - a test may expect the block to stop
        want = expect.get("raises")
        if want and want in str(exc):
            return []
        return [f"raised {type(exc).__name__}: {exc}"]
    if "raises" in expect:
        return [f"expected an error containing {expect['raises']!r}, but it ran"]
    problems: list[str] = []
    for name, want in expect.get("tables", {}).items():
        if name not in ns:
            problems.append(f"no output {name}")
            continue
        try:
            cols, rows = eng.table(ns[name])
        except AssertionError as exc:
            problems.append(f"{name}: {exc}")
            continue
        want_cols = want["columns"]
        if cols != want_cols:
            problems.append(f"{name}: columns {cols}, expected {want_cols}")
            continue
        got = [tuple(_norm(v) for v in r) for r in rows]
        exp = [tuple(_expected(v) for v in (r if isinstance(r, list) else [r[c] for c in want_cols])) for r in want["rows"]]
        if not want.get("ordered"):
            got, exp = sorted(got, key=repr), sorted(exp, key=repr)
        if got != exp:
            problems.append(f"{name}: rows {got}, expected {exp}")
    for name, want in expect.get("values", {}).items():
        value = ns.get(name)
        if not isinstance(value, dict):
            problems.append(f"{name}: expected a dict, got {type(value).__name__}")
            continue
        for k, v in want.items():
            if _norm(value.get(k)) != _expected(v):
                problems.append(f"{name}[{k!r}] = {value.get(k)!r}, expected {v!r}")
    return problems


def verify(block_id: str, engine_name: str) -> dict[str, Any]:
    """{"block", "engine", "runtime", "engine_version", "tests", "failures": {test: [problems]}}."""
    b = get(block_id)
    eng = engine(engine_name)
    failures: dict[str, list[str]] = {}
    for t in b.data["tests"]:
        if engine_name in t.get("skip_engines", []):
            continue
        probs = run_test(block_id, t, eng)
        if probs:
            failures[t["name"]] = probs
    ran = sum(1 for t in b.data["tests"] if engine_name not in t.get("skip_engines", []))
    return {"block": b.id, "version": b.version, "engine": engine_name, "runtime": RUNTIME_FOR[engine_name],
            "engine_version": eng.version(), "tests": ran, "failures": failures}


def record(results: list[dict[str, Any]], existing: dict[str, Any], today: str) -> dict[str, Any]:
    """verification.json's content with these results merged in. Only green runs are recorded; a red
    run removes an earlier claim for that block, engine and runtime."""
    out = json.loads(json.dumps(existing or {"about": "", "results": {}}))
    out["about"] = ("Recorded local test runs of each Forge Block (fabric-desktop blocks verify --record). "
                    "A runtime shows verified only when listed here; tests re-run every local claim.")
    res = out.setdefault("results", {})
    for r in results:
        key = f"{r['block']}@{r['version']}"
        slot = res.setdefault(key, {}).setdefault(r["engine"], {})
        if r["failures"]:
            slot.pop(r["runtime"], None)
        else:
            slot[r["runtime"]] = {"status": "verified", "tests": r["tests"], "engine_version": r["engine_version"], "date": today}
    out["results"] = {k: res[k] for k in sorted(res)}
    return out


__all__ = ["ENGINES", "Unavailable", "engine", "record", "run_test", "verify"]
