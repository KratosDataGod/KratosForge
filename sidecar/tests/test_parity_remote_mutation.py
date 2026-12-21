"""Mutation tests for the parity cases on a platform (parity_remote.py, PAR-002): what can't be
inlined is refused by name, the result limit asked for, and how an engine's answer becomes a status.
A small fake session stands in for an engine: nothing here opens a socket."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pyarrow as pa
import pytest

from fabric_desktop import parity_harness as h
from fabric_desktop import parity_remote as r
from fabric_desktop.engines.contract import CellResult


class Session:
    def __init__(self, result: CellResult) -> None:
        self.result, self.asked, self.closed = result, [], False

    def execute(self, request: Any) -> CellResult:
        self.asked.append(request)
        return self.result

    def close(self) -> None:
        self.closed = True


def _case(statement: str, platform: str = "databricks") -> dict[str, Any]:
    return h.validate({"id": "custom", "title": "A case made here", "dataset": {
        "table": "t", "columns": [["a", "int"]], "rows": [[1]]},
        "dialects": {platform: {"statement": statement, "schema": [["a", "int"]], "rows": [[1]], "source": "test"}}})


def test_a_run_asks_for_at_most_ten_thousand_rows() -> None:
    assert r.RESULT_ROWS == 10_000
    session = Session(CellResult("ok", table=pa.table({"a": pa.array([1], pa.int32())})))
    status, _ = r._on_session(session, "SELECT 1", "databricks")
    assert status == "ok" and session.asked[0].result_rows == 10_000


def test_an_unknown_platform_is_refused_by_name() -> None:
    with pytest.raises(h.CaseError, match="databricks or snowflake, not 'duckdb'"):
        r.type_sql("int", "duckdb")


def test_a_type_with_no_platform_type_is_refused() -> None:
    with pytest.raises(r.CannotInline, match="blob has no type on snowflake"):
        r.type_sql("blob", "snowflake")
    assert r.type_sql("decimal(10,2)", "snowflake") == "NUMBER(10,2)"


def test_a_value_of_another_kind_is_refused() -> None:
    with pytest.raises(r.CannotInline, match=r"\[1\] can't be written as a int value on databricks"):
        r.literal_sql([1], "int", "databricks")


@pytest.mark.parametrize("platform", ["databricks", "snowflake"])
def test_a_row_of_the_wrong_width_is_never_cut_to_fit(platform: str) -> None:
    dataset = {"table": "t", "columns": [["a", "int"], ["b", "int"]], "rows": [[1, 2, 3]]}
    with pytest.raises(ValueError):
        r.dataset_cte(dataset, platform)
    with pytest.raises(ValueError):
        r.dataset_cte(dataset | {"rows": [[1]]}, platform)


def test_sql_that_cant_be_read_is_refused() -> None:
    case = _case("SELECT a FROM t") | {"dialects": {"databricks": {"statement": "SELECT (((a FROM t"}}}
    with pytest.raises(r.CannotInline, match="couldn't read the statement"):
        r.inline(case, "databricks")


def test_a_with_that_isnt_at_the_start_is_refused() -> None:
    case = _case("/* first */ WITH x AS (SELECT 1 AS a) SELECT a FROM x")
    with pytest.raises(r.CannotInline, match="isn't at its start"):
        r.inline(case, "databricks")


def test_ok_with_no_table_is_an_error() -> None:
    assert r._on_session(Session(CellResult("ok")), "SELECT 1", "snowflake") == \
        ("error", "The statement returned no result.")


def test_the_last_error_is_the_one_reported() -> None:
    outputs = [{"type": "error", "ename": "First", "evalue": "one"},
               {"type": "stream", "text": "x"},
               {"type": "error", "ename": "Last", "evalue": "two", "statement_failed": True}]
    assert r._on_session(Session(CellResult("error", outputs=outputs)), "SELECT 1", "snowflake") == ("failed", "Last: two")


def test_nanosecond_timestamps_become_microseconds_and_others_stay() -> None:
    when = dt.datetime(2027, 1, 15, 8, 0, 0, 123456)
    table = pa.table({"ns": pa.array([when], pa.timestamp("ns")), "s": pa.array([when.replace(microsecond=0)], pa.timestamp("s")),
                      "n": pa.array([1], pa.int64())})
    out = r._microseconds(table)
    assert out.schema.field("ns").type == pa.timestamp("us")
    assert out.schema.field("s").type == pa.timestamp("s") and out.schema.field("n").type == pa.int64()
    assert out.column("ns").to_pylist() == [when]


def test_an_unknown_case_or_evidence_level_is_refused_before_a_session_opens() -> None:
    opened: list[bool] = []

    def factory() -> Session:
        opened.append(True)
        return Session(CellResult("ok"))

    with pytest.raises(h.CaseError, match="No case 'nope'"):
        r.run_remote("databricks", factory, case_id="nope", cases=[_case("SELECT a FROM t")])
    with pytest.raises(ValueError, match="fake or live evidence, not proof"):
        r.run_remote("databricks", factory, cases=[_case("SELECT a FROM t")], evidence_level="proof")
    assert opened == []
