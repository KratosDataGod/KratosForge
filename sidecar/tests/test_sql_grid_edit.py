"""S35: editing rows of a warehouse result in the SQL page's grid (sql_grid_edit.py, sql_exec.grid_edit)."""

from __future__ import annotations

import datetime as dt
import decimal
from pathlib import Path

import pyarrow as pa
import pytest
import sqlglot

from fabric_desktop import sql_exec as se
from fabric_desktop import sql_grid_edit as g
from fabric_desktop import warehouse
from fabric_desktop.frames import NOTE_KEY

SCHEMA = pa.schema([
    pa.field("order_id", pa.int64()), pa.field("customer", pa.string()), pa.field("status", pa.string()),
    pa.field("ship_date", pa.date32()), pa.field("amount", pa.decimal128(10, 2)), pa.field("weight", pa.float64()),
])
ROWS = {
    1: {"order_id": 1042, "customer": "Fabrikam", "status": "Open", "ship_date": dt.date(2026, 12, 3),
        "amount": decimal.Decimal("880.00"), "weight": 1.1},
    4: {"order_id": 1045, "customer": "Litware", "status": None, "ship_date": dt.date(2026, 12, 6),
        "amount": decimal.Decimal("610.00"), "weight": 2.5},
}
SOURCE = g.Source("dbo", "orders", list(SCHEMA.names))


def _parses(statement: str) -> None:
    assert len([p for p in sqlglot.parse(statement, read="tsql") if p is not None]) == 1, statement


@pytest.mark.parametrize("query, names, columns", [
    ("SELECT order_id, status AS s FROM dbo.orders WHERE a = 1", ["order_id", "s"], ["order_id", "status"]),
    ("SELECT TOP 10 o.order_id FROM dbo.orders AS o ORDER BY o.order_id", ["order_id"], ["order_id"]),
    ("SELECT * FROM orders", ["a", "b"], ["a", "b"]),
    ("SELECT [x y] FROM [sales].[t]", ["x y"], ["x y"]),
])
def test_a_select_of_plain_columns_from_one_table_is_editable(query, names, columns):
    source, why = g.editable(query, names)
    assert why == "" and source is not None and source.columns == columns


def test_an_alias_maps_to_its_base_column_never_to_the_name_it_shows():
    # SELECT status AS amount: the grid's "amount" is the table's status, so an edit lands on status.
    source, _ = g.editable("SELECT order_id, status AS amount FROM dbo.orders", ["order_id", "amount"])
    assert source is not None and source.columns == ["order_id", "status"]
    schema = pa.schema([pa.field("order_id", pa.int64()), pa.field("amount", pa.string())])
    built = g.build(source, schema, ["order_id"], [{"row": 0, "set": {"amount": "Shipped"}}],
                    {0: {"order_id": 1, "amount": "Open"}})
    assert built.statements == ["UPDATE [dbo].[orders] SET [status] = N'Shipped' WHERE [order_id] = 1 AND [status] = N'Open'"]


@pytest.mark.parametrize("query", [
    "SELECT o.a FROM dbo.t AS o JOIN dbo.x ON 1 = 1",
    "SELECT a * 2 AS a FROM t",
    "SELECT DISTINCT a FROM t",
    "SELECT COUNT(*) AS a FROM t",
    "SELECT a FROM t GROUP BY a",
    "WITH c AS (SELECT a FROM t) SELECT a FROM c",
    "SELECT a FROM (SELECT a FROM t) AS s",
    "SELECT a FROM t WHERE b IN (SELECT b FROM u)",
    "SELECT a FROM t UNION SELECT a FROM u",
    "SELECT a FROM sys.tables",
    "SELECT a FROM #temp",
    "SELECT a FROM other_db.dbo.t",
    "SELECT a FROM t; SELECT a FROM u",
    "UPDATE t SET a = 1",
    "SELECT ROW_NUMBER() OVER (ORDER BY a) AS a FROM t",
    "SELECT a, a FROM t",
    "SELECT x.a FROM t",
])
def test_anything_but_plain_columns_of_one_table_is_not_editable(query):
    names = ["a", "a"] if query.startswith("SELECT a, a") else ["a"]
    source, why = g.editable(query, names)
    assert source is None and why


def test_values_are_typed_literals_and_names_are_bracket_quoted():
    schema = pa.schema([pa.field("id", pa.int64()), pa.field("we]ird", pa.string())])
    source = g.Source("dbo", "ord]ers", ["id", "we]ird"])
    nasty = "x'; DROP TABLE t;--"
    built = g.build(source, schema, ["id"], [{"row": 0, "set": {"we]ird": nasty}}], {0: {"id": 7, "we]ird": "it's"}})
    (statement,) = built.statements
    assert statement == ("UPDATE [dbo].[ord]]ers] SET [we]]ird] = N'x''; DROP TABLE t;--' "
                         "WHERE [id] = 7 AND [we]]ird] = N'it''s'")
    _parses(statement)
    parsed = sqlglot.parse_one(statement, read="tsql")
    assert isinstance(parsed, sqlglot.exp.Update)  # one UPDATE: the value stayed a string


def test_a_null_old_value_matches_with_is_null_and_a_float_is_left_out_of_the_match():
    built = g.build(SOURCE, SCHEMA, ["order_id"], [{"row": 4, "set": {"status": "Open", "weight": "3"}}], ROWS)
    (statement,) = built.statements
    assert "[status] IS NULL" in statement and "= NULL" not in statement
    assert "[weight] =" not in statement.split("WHERE")[1]
    assert "[weight] = 3.0" in statement.split("WHERE")[0]
    assert built.unmatched == ["weight (float values can't be matched exactly)"]


def test_a_delete_matches_the_key_and_every_column_the_grid_read():
    built = g.build(SOURCE, SCHEMA, ["order_id"], [{"row": 1, "delete": True}], ROWS)
    (statement,) = built.statements
    assert statement == ("DELETE FROM [dbo].[orders] WHERE [order_id] = 1042 AND [customer] = N'Fabrikam' "
                         "AND [status] = N'Open' AND [ship_date] = CAST(N'2026-12-03' AS DATE) AND [amount] = 880.00")
    assert built.lines == ["Delete the row with order_id 1042"]


def test_an_insert_names_its_columns_and_types_each_value():
    built = g.build(SOURCE, SCHEMA, ["order_id"], [{"insert": {"order_id": "1046", "customer": "Adventure Works",
                                                               "ship_date": "2026-12-10", "amount": "300.5"}}], ROWS)
    (statement,) = built.statements
    assert statement == ("INSERT INTO [dbo].[orders] ([order_id], [customer], [ship_date], [amount]) "
                         "VALUES (1046, N'Adventure Works', CAST(N'2026-12-10' AS DATE), 300.5)")


def test_datetimes_and_times_use_their_exact_values_as_read():
    schema = pa.schema([pa.field("id", pa.int64()), pa.field("at", pa.timestamp("us")), pa.field("t", pa.time64("us"))])
    source = g.Source("dbo", "e", ["id", "at", "t"])
    row = {"id": 1, "at": dt.datetime(2026, 12, 3, 14, 30, 0, 123456), "t": dt.time(9, 5, 1, 7)}
    built = g.build(source, schema, ["id"], [{"row": 0, "delete": True}], {0: row})
    assert built.statements == [("DELETE FROM [dbo].[e] WHERE [id] = 1 AND [at] = CAST(N'2026-12-03 14:30:00.123456' "
                                 "AS DATETIME2(6)) AND [t] = CAST(N'09:05:01.000007' AS TIME(6))")]


def test_a_time_with_digits_the_result_didnt_keep_is_left_out_of_the_match_and_cant_be_a_key():
    noted = pa.field("at", pa.timestamp("us"), metadata={NOTE_KEY: b"times are kept to the microsecond"})
    schema = pa.schema([pa.field("id", pa.int64()), noted])
    source = g.Source("dbo", "e", ["id", "at"])
    row = {"id": 1, "at": dt.datetime(2026, 1, 1)}
    built = g.build(source, schema, ["id"], [{"row": 0, "delete": True}], {0: row})
    assert built.statements == ["DELETE FROM [dbo].[e] WHERE [id] = 1"]
    with pytest.raises(ValueError, match="can't be a key"):
        g.build(source, schema, ["at"], [{"row": 0, "delete": True}], {0: row})


@pytest.mark.parametrize("column, text, message", [
    ("order_id", "12a", "whole number"),
    ("amount", "1e", "number"),
    ("amount", "12.345", "2 after"),
    ("amount", "123456789", "8 digits before"),
    ("amount", "1e9", "8 digits before"),
    ("ship_date", "12/03/2026", "2026-12-31"),
    ("ship_date", "2026-02-30", "2026-12-31"),
    ("weight", "1e400", "float number between"),
    ("weight", "-1e400", "float number between"),
])
def test_a_value_that_doesnt_fit_its_column_is_refused_and_nothing_is_built(column, text, message):
    with pytest.raises(ValueError, match=message):
        g.build(SOURCE, SCHEMA, ["customer"], [{"row": 1, "set": {column: text}}], ROWS)


def test_key_columns_cant_be_edited_and_a_float_cant_be_a_key():
    with pytest.raises(ValueError, match="Key columns can't be edited"):
        g.build(SOURCE, SCHEMA, ["order_id"], [{"row": 1, "set": {"order_id": "9"}}], ROWS)
    with pytest.raises(ValueError, match="can't be a key"):
        g.build(SOURCE, SCHEMA, ["weight"], [{"row": 1, "delete": True}], ROWS)


def test_one_save_takes_up_to_the_cap_and_says_what_to_do_past_it():
    changes = [{"insert": {"order_id": str(i)}} for i in range(g.MAX_CHANGES + 1)]
    with pytest.raises(ValueError, match=f"Save the first {g.MAX_CHANGES}, then carry on"):
        g.build(SOURCE, SCHEMA, ["order_id"], changes, ROWS)


@pytest.mark.parametrize("changes", [
    [{"row": 9, "delete": True}],
    [{"row": True, "delete": True}],
    [{"row": 1, "delete": True}, {"row": 1, "set": {"status": "x"}}],
    [{"row": 1, "set": {"nope": "x"}}],
    [{"insert": {}}],
    ["DROP TABLE t"],
    [],
])
def test_a_change_that_names_no_row_or_column_of_the_result_is_refused(changes):
    with pytest.raises(ValueError):
        g.build(SOURCE, SCHEMA, ["order_id"], changes, ROWS)


def test_a_null_new_value_is_null_and_text_keeps_its_spaces():
    built = g.build(SOURCE, SCHEMA, ["order_id"], [{"row": 1, "set": {"status": None, "customer": "  A  "}}], ROWS)
    assert "SET [status] = NULL, [customer] = N'  A  '" in built.statements[0]


# ---- the run: built in the engine from the run's own query and snapshot, run with expect_one


def _runs(tmp_path: Path) -> se.SqlExecutions:
    return se.SqlExecutions(tmp_path / "data", token=lambda: "tok",
                            limits=lambda: {"sql_result_retention_hours": 0, "sql_max_concurrent": 2, "sql_page_rows": 100})


def _finished(runs: se.SqlExecutions, tmp_path: Path, query: str, kind: str = "warehouse", **kw) -> se.Execution:
    folder = tmp_path / "data" / "r1"
    folder.mkdir(parents=True)
    run = se.Execution(id="r1", query=query, dialect="tsql", lakehouse={}, allow=("read_only",), folder=folder,
                       target="warehouse", state="completed", **kw)
    run.warehouse = {"workspace_id": "ws", "item_id": "wh", "kind": kind, "server": "s", "database": "WH_Gold"}
    table = pa.table({"order_id": [1041, 1042], "status": ["Shipped", "Open"]})
    with pa.ipc.new_file(str(run.snapshot), table.schema) as w:
        w.write_table(table)
    run.rows, run.offsets, run.batches = 2, [0], [2]
    runs._runs[run.id] = run
    return run


def test_the_engine_builds_the_save_from_the_runs_own_values_and_runs_it_as_a_one_row_each_change(tmp_path, monkeypatch):
    runs = _runs(tmp_path)
    _finished(runs, tmp_path, "SELECT order_id, status FROM dbo.orders")
    seen = {}
    monkeypatch.setattr(runs, "start", lambda *a, **kw: seen.update(args=a, kw=kw) or {"id": "r2", "state": "queued"})
    out = runs.grid_edit("r1", ["order_id"], [{"row": 1, "set": {"status": "Shipped"}}], confirm=True, confirm_name="WH_Gold")
    assert seen["kw"]["statements"] == ["UPDATE [dbo].[orders] SET [status] = N'Shipped' WHERE [order_id] = 1042 AND [status] = N'Open'"]
    assert seen["kw"]["expect_one"] is True and seen["args"][3] == ["warehouse_write"]
    assert seen["kw"]["warehouse_ref"] == {"workspace_id": "ws", "item_id": "wh", "kind": "warehouse"}
    assert out["grid_edit"]["table"] == "dbo.orders" and out["state"] == "queued"


def test_a_dry_run_answers_the_change_plan_and_runs_nothing(tmp_path):
    runs = _runs(tmp_path)
    _finished(runs, tmp_path, "SELECT order_id, status FROM dbo.orders")
    out = runs.grid_edit("r1", ["order_id"], [{"row": 0, "delete": True}], dry_run=True)
    assert out["dry_run"] is True and out["permission"] == "warehouse_write" and out["refused"] is None
    assert out["grid_edit"]["changes"] == ["Delete the row with order_id 1041"]
    assert list(runs._runs) == ["r1"]


def test_a_save_without_the_confirm_naming_the_warehouse_is_refused(tmp_path):
    runs = _runs(tmp_path)
    _finished(runs, tmp_path, "SELECT order_id, status FROM dbo.orders")
    with pytest.raises(PermissionError):
        runs.grid_edit("r1", ["order_id"], [{"row": 0, "delete": True}])


@pytest.mark.parametrize("kind, query, why", [
    ("endpoint", "SELECT order_id, status FROM dbo.orders", "read-only"),
    ("warehouse", "SELECT order_id, UPPER(status) AS status FROM dbo.orders", "expression"),
])
def test_an_endpoint_or_an_expression_cant_be_edited(tmp_path, kind, query, why):
    runs = _runs(tmp_path)
    _finished(runs, tmp_path, query, kind=kind)
    check = runs.grid_edit_check("r1")
    assert check["editable"] is False and why in check["reason"]
    with pytest.raises(ValueError, match=why):
        runs.grid_edit("r1", ["order_id"], [{"row": 0, "delete": True}], dry_run=True)


def test_the_check_says_which_columns_can_be_keys_and_edited(tmp_path):
    runs = _runs(tmp_path)
    _finished(runs, tmp_path, "SELECT order_id, status FROM dbo.orders")
    assert runs.grid_edit_check("r1") == {"id": "r1", "editable": True, "table": "dbo.orders", "columns": [
        {"name": "order_id", "key": True, "edit": True}, {"name": "status", "key": True, "edit": True}]}


def test_a_lakehouse_run_cant_be_edited(tmp_path):
    runs = _runs(tmp_path)
    run = _finished(runs, tmp_path, "SELECT order_id, status FROM orders")
    run.target = "lakehouse"
    assert "notebook" in runs.grid_edit_check("r1")["reason"]


def test_expect_one_is_only_for_a_warehouse_change_of_statements(tmp_path):
    with pytest.raises(ValueError, match="expect_one"):
        _runs(tmp_path).start("SELECT 1", None, "tsql", target="warehouse", dry_run=True, expect_one=True,
                              warehouse_ref={"workspace_id": "w", "item_id": "i", "kind": "warehouse"})


def test_page_rows_carry_their_position_in_the_result_sorted_or_not(tmp_path):
    runs = _runs(tmp_path)
    _finished(runs, tmp_path, "SELECT order_id, status FROM dbo.orders")
    assert runs.page("r1")["row_ids"] == [0, 1]
    assert runs.page("r1", sort=[{"column": 0, "desc": True}])["row_ids"] == [1, 0]
    assert runs.page("r1", filters=[{"column": 1, "text": "Open"}])["row_ids"] == [1]


# ---- the worker: a statement that changes no row or several rolls everything back


class _Cursor:
    def __init__(self, counts):
        self.counts, self.description, self.rowcount, self.sent = list(counts), None, -1, []

    def execute(self, text, *a):
        self.sent.append(text)
        self.rowcount = self.counts.pop(0)

    def nextset(self):
        return False


class _Con:
    def __init__(self, cursor):
        self._cursor, self.committed, self.rolled_back, self.timeout = cursor, False, False, 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


def _job(tmp_path, statements):
    return {"query": warehouse.join_units(statements), "statements": statements, "parts_dir": str(tmp_path),
            "out": str(tmp_path / "out.arrow"), "writes": True, "expect_one": True,
            "warehouse": {"server": "abc.datawarehouse.fabric.microsoft.com", "database": "WH"}}


STATEMENTS = ["UPDATE [dbo].[t] SET [a] = 1 WHERE [id] = 1", "DELETE FROM [dbo].[t] WHERE [id] = 2",
              "INSERT INTO [dbo].[t] ([id]) VALUES (3)"]


@pytest.mark.parametrize("counts, found", [([1, 0, 1], "no row"), ([1, 2, 1], "2 rows")])
def test_a_statement_that_matches_no_row_or_several_rolls_back_the_whole_save(tmp_path, monkeypatch, counts, found):
    cursor = _Cursor(counts)
    con = _Con(cursor)
    monkeypatch.setattr(warehouse, "open_connection", lambda server, database, token: con)
    with pytest.raises(warehouse.Interrupted, match=f"Statement 2 of 3 .* matched {found}, not one") as err:
        warehouse.run(_job(tmp_path, STATEMENTS), lambda: "tok", lambda kind, **f: None)
    assert err.value.batch == 2 and len(cursor.sent) == 2  # the third statement was never sent
    assert con.rolled_back and not con.committed


def test_a_save_where_each_statement_changes_one_row_commits(tmp_path, monkeypatch):
    con = _Con(_Cursor([1, 1, 1]))
    monkeypatch.setattr(warehouse, "open_connection", lambda server, database, token: con)
    said = []
    warehouse.run(_job(tmp_path, STATEMENTS), lambda: "tok", lambda kind, **f: said.append((kind, f)))
    assert con.committed and not con.rolled_back
    assert said[-1][0] == "done" and said[-1][1]["affected"] == 3


def test_a_real_value_past_its_range_is_refused_and_one_inside_is_a_finite_literal():
    field = pa.field("ratio", pa.float32())
    with pytest.raises(ValueError, match="real number between"):
        g.new_value("1e39", field)
    assert g.new_value("1e38", field).sql(dialect="tsql") == "1e+38"
    assert "inf" not in g.new_value("1.5e308", pa.field("w", pa.float64())).sql(dialect="tsql")
