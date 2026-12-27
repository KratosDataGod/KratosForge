"""WR-1090: a read-only Databricks SQL session sends only statements that read, each judged by its
parsed root, and refuses the whole cell before anything reaches the workspace."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import databricks_read_only as ro
from fabric_desktop.engines.contract import CellRequest, Unsupported

from tests.test_databricks_sql import FakeWorkspace, open_session

READS = [
    "SELECT 1",
    "select * from main.sales.orders limit 10",
    "WITH a AS (SELECT 1 AS x) SELECT * FROM a",
    "FROM main.sales.orders SELECT region",
    "SELECT a FROM t UNION ALL SELECT b FROM u",
    "VALUES (1, 'a')",
    "SELECT * FROM t VERSION AS OF 3",
    "SELECT * FROM read_files('/Volumes/main/raw/files')",
    "SHOW TABLES IN main.sales",
    "SHOW GRANTS ON TABLE main.sales.orders",
    "SHOW CREATE TABLE main.sales.orders",
    "DESCRIBE TABLE main.sales.orders",
    "DESC main.sales.orders",
    "DESCRIBE HISTORY main.sales.orders",
    "EXPLAIN SELECT 1",
    "EXPLAIN EXTENDED SELECT * FROM t",
    "SELECT ';' AS a -- DROP TABLE t",
]

WRITES = [
    ("INSERT INTO t VALUES (1)", "INSERT"),
    ("INSERT OVERWRITE t SELECT 1", "INSERT"),
    ("WITH a AS (SELECT 1) INSERT INTO t SELECT * FROM a", "INSERT"),
    ("UPDATE t SET a = 1", "UPDATE"),
    ("DELETE FROM t WHERE a = 1", "DELETE"),
    ("MERGE INTO t USING s ON t.a = s.a WHEN MATCHED THEN DELETE", "MERGE"),
    ("COPY INTO t FROM '/Volumes/x' FILEFORMAT = CSV", "COPY"),
    ("CREATE TABLE t AS SELECT 1", "CREATE"),
    ("CREATE OR REPLACE TEMP VIEW v AS SELECT 1", "CREATE"),
    ("DROP TABLE t", "DROP"),
    ("ALTER TABLE t ADD COLUMN b INT", "ALTER"),
    ("TRUNCATE TABLE t", "TRUNCATE"),
    ("CALL main.sales.refresh_orders()", "CALL"),
    ("EXECUTE IMMEDIATE 'DROP TABLE t'", "EXECUTE IMMEDIATE"),
    ("OPTIMIZE main.sales.orders", "OPTIMIZE"),
    ("VACUUM main.sales.orders", "VACUUM"),
    ("REFRESH TABLE t", "REFRESH"),
    ("CACHE TABLE t", "CACHE"),
    ("ANALYZE TABLE t COMPUTE STATISTICS", "ANALYZE"),
    ("SET spark.sql.ansi.enabled = false", "SET"),
    ("USE CATALOG main", "USE"),
    ("DECLARE VARIABLE v INT", "DECLARE"),
    ("GRANT SELECT ON TABLE t TO `someone`", "GRANT"),
    ("RESTORE TABLE t TO VERSION AS OF 1", "RESTORE"),
    ("SELECT 1 INTO x", "SELECT ... INTO"),
]


@pytest.mark.parametrize("sql", READS)
def test_reads_pass_as_written(sql):
    ro.check_statement(sql)


@pytest.mark.parametrize(("sql", "name"), WRITES)
def test_writes_are_refused_by_name(sql, name):
    # RESTORE isn't readable to sqlglot, so it is refused as unreadable, still naming it.
    with pytest.raises(Unsupported, match="sends only (queries that read|statements it can tell are reads)") as err:
        ro.check_statement(sql)
    assert name in str(err.value)


def test_unreadable_sql_is_refused_never_guessed():
    with pytest.raises(Unsupported, match="couldn't read"):
        ro.check_statement("SELECT FROM WHERE (")


def test_http_request_is_refused_inside_a_query():
    with pytest.raises(Unsupported, match="outside the warehouse"):
        ro.check_statement("SELECT http_request(conn => 'c', method => 'GET', path => '/') AS r")


@pytest.mark.parametrize("sql", ["SELECT reflect('java.lang.System', 'exit', 0)",
                                 "SELECT java_method('java.lang.System', 'exit', 0)",
                                 "SELECT try_reflect('java.lang.System', 'exit', 0)",
                                 "SELECT x FROM t WHERE REFLECT('a', 'b') IS NULL"])
def test_java_method_calls_are_refused_inside_a_query(sql):
    with pytest.raises(Unsupported, match="calls a Java method"):
        ro.check_statement(sql)


def test_secret_is_refused_so_its_value_never_lands_in_a_result():
    with pytest.raises(Unsupported, match="secret's value"):
        ro.check_statement("SELECT secret('scope', 'key') AS s")


def test_secret_is_refused_when_sqlglot_reads_it_as_an_unknown_function(monkeypatch):
    """WR-1092: a sqlglot without exp.Secret keeps secret() as Anonymous; it's still refused."""
    from sqlglot import exp
    from sqlglot.dialects.databricks import Databricks
    monkeypatch.delattr(exp, "Secret", raising=False)
    monkeypatch.setattr(Databricks.Parser, "FUNCTIONS",
                        {k: v for k, v in Databricks.Parser.FUNCTIONS.items() if k != "SECRET"})
    with pytest.raises(Unsupported, match="secret's value"):
        ro.check_statement("SELECT SECRET('scope', 'key') AS s")


@pytest.mark.parametrize("sql", ["WITH a AS (INSERT INTO t VALUES (1)) SELECT 1",
                                 "WITH a AS (SELECT 1), b AS (DELETE FROM t RETURNING *) SELECT * FROM a"])
def test_a_write_nested_inside_a_query_is_refused(sql):
    with pytest.raises(Unsupported, match="A query holding"):
        ro.check_statement(sql)


@pytest.mark.parametrize("sql, name", [("SELECT * FROM t FOR UPDATE", "FOR UPDATE"),
                                       ("SELECT * FROM t FOR SHARE", "FOR SHARE")])
def test_row_locks_are_refused_by_their_own_name(sql, name):
    with pytest.raises(Unsupported) as refused:
        ro.check_statement(sql)
    assert str(refused.value).startswith(f"SELECT ... {name} locks the rows it reads, so it isn't a plain read. "
                                         "KratosForge sends only queries that just read here (")
    assert "isn't a read," not in str(refused.value)


def test_every_statement_of_a_cell_is_checked():
    assert ro.read_only_statements("SELECT 1; SHOW TABLES") == ["SELECT 1", "SHOW TABLES"]
    with pytest.raises(Unsupported, match="DROP"):
        ro.read_only_statements("SELECT 1; DROP TABLE t")


def _posts(ws):
    return [c for c in ws.calls if c[0] == "POST" and c[1] == "/api/2.0/sql/statements"]


def test_a_read_only_session_sends_nothing_when_one_statement_writes():
    ws = FakeWorkspace()
    s = open_session(ws, read_only=True)
    with pytest.raises(Unsupported, match="DELETE"):
        s.execute(CellRequest("SELECT 1; DELETE FROM main.sales.orders", language="sql"))
    assert _posts(ws) == []
    assert s.execute(CellRequest("SELECT 1", language="sql")).status == "ok"
    assert len(_posts(ws)) == 1


def test_a_read_only_session_plans_only_reads():
    ws = FakeWorkspace()
    s = open_session(ws, read_only=True)
    with pytest.raises(Unsupported, match="INSERT"):
        s.plan("INSERT INTO t VALUES (1)")
    assert _posts(ws) == []
    assert "Physical Plan" in s.plan("SELECT 1")


def test_notebook_sessions_keep_running_what_the_cell_holds():
    ws = FakeWorkspace()
    s = open_session(ws)
    assert s.read_only is False
    assert s.execute(CellRequest("CREATE TABLE t AS SELECT 1", language="sql")).status == "ok"
    assert len(_posts(ws)) == 1


@pytest.mark.parametrize("value", ["true", "false", 1])
def test_any_set_read_only_value_turns_it_on(value):
    # Fail closed: a caller that set the option at all gets the check, whatever it spelled.
    assert open_session(FakeWorkspace(), read_only=value).read_only is True


@pytest.mark.parametrize("sql", [
    "PUT '/tmp/a.csv' INTO '/Volumes/main/raw/files/a.csv' OVERWRITE",
    "GET '/Volumes/main/raw/files/a.csv' TO '/tmp/a.csv'",
    "REMOVE '/Volumes/main/raw/files/a.csv'",
    "WITH a AS (SELECT 1 AS x) MERGE INTO t USING a ON t.x = a.x WHEN MATCHED THEN DELETE",
])
def test_volume_file_commands_and_a_merge_after_a_cte_are_refused(sql):
    with pytest.raises(Unsupported):
        ro.check_statement(sql)


def test_explain_of_a_write_passes_because_databricks_only_plans_it():
    ro.check_statement("EXPLAIN WITH a AS (SELECT 1) INSERT INTO t SELECT * FROM a")


def test_a_statement_read_as_a_command_is_never_quoted_on_stderr(capfd):
    with pytest.raises(Unsupported):
        ro.check_statement("OPTIMIZE t WHERE token = 'abc123'")
    ro.check_statement("SHOW TABLES LIKE 'abc123'")
    assert "abc123" not in capfd.readouterr().err
