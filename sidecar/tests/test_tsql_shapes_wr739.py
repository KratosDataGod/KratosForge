"""WR-739: query shapes a Fabric Warehouse stops on as SQL Server does, which DuckDB ran and gave rows for. Each now
stops before anything runs with SQL Server's number, severity and words (Microsoft Learn's database engine errors),
and the shapes a warehouse runs still run."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

_1033 = ("Msg 1033, Level 15: The ORDER BY clause is invalid in views, inline functions, derived tables, subqueries, "
         "and common table expressions, unless TOP, OFFSET or FOR XML is also specified.")
_145 = "Msg 145, Level 15: ORDER BY items must appear in the select list if SELECT DISTINCT is specified."


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    data = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = data.engine(data.create("Shapes")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, name VARCHAR(5), boxes INT)", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, 'a', 2), (2, 'b', 3), (3, 'b', 1)", dialect="tsql")
    yield e
    data.close_all()


def _error(engine, sql):
    with pytest.raises(Exception) as said:
        engine.execute(sql, dialect="tsql")
    return str(said.value)


def _rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


@pytest.mark.parametrize("sql", [
    "SELECT * FROM (SELECT id FROM dbo.t ORDER BY id) AS s",
    "SELECT * FROM dbo.t AS a JOIN (SELECT id FROM dbo.t ORDER BY boxes) AS s ON a.id = s.id",
    "WITH c AS (SELECT id FROM dbo.t ORDER BY id) SELECT * FROM c",
    "SELECT id FROM dbo.t WHERE id IN (SELECT id FROM dbo.t ORDER BY id)",
    "SELECT (SELECT MAX(id) AS m FROM dbo.t ORDER BY m) AS x",
    "SELECT * FROM (SELECT id FROM dbo.t UNION SELECT boxes FROM dbo.t ORDER BY 1) AS s",
    "CREATE VIEW dbo.v_sorted AS SELECT id FROM dbo.t ORDER BY id",
])
def test_order_by_in_a_subquery_cte_or_view_without_top_is_1033(engine, sql):
    assert _error(engine, sql) == _1033


def test_a_refused_view_isnt_made(engine):
    _error(engine, "CREATE VIEW dbo.v_sorted AS SELECT id FROM dbo.t ORDER BY id")
    assert _error(engine, "SELECT * FROM dbo.v_sorted").startswith("Msg 208, Level 16: Invalid object name")


def test_alter_view_with_order_by_is_1033_too(engine):
    engine.execute("CREATE VIEW dbo.v_alter AS SELECT id FROM dbo.t", dialect="tsql")
    assert _error(engine, "ALTER VIEW dbo.v_alter AS SELECT id FROM dbo.t ORDER BY id") == _1033
    assert sorted(_rows(engine, "SELECT id FROM dbo.v_alter")) == [[1], [2], [3]]


@pytest.mark.parametrize("sql, want", [
    ("SELECT * FROM (SELECT TOP 2 id FROM dbo.t ORDER BY id) AS s ORDER BY id", [[1], [2]]),
    ("SELECT * FROM (SELECT TOP 100 PERCENT id FROM dbo.t ORDER BY id) AS s ORDER BY id", [[1], [2], [3]]),
    ("SELECT * FROM (SELECT id FROM dbo.t ORDER BY id OFFSET 1 ROWS) AS s ORDER BY id", [[2], [3]]),
    ("SELECT * FROM (SELECT id FROM dbo.t ORDER BY id OFFSET 0 ROWS FETCH NEXT 1 ROWS ONLY) AS s", [[1]]),
    ("SELECT id FROM dbo.t ORDER BY id", [[1], [2], [3]]),
    ("SELECT id, ROW_NUMBER() OVER (ORDER BY boxes) AS n FROM (SELECT id, boxes FROM dbo.t) AS s ORDER BY id",
     [[1, 2], [2, 3], [3, 1]]),
])
def test_order_by_with_top_or_offset_or_at_the_top_runs(engine, sql, want):
    assert _rows(engine, sql) == want


@pytest.mark.parametrize("sql", [
    "SELECT DISTINCT name FROM dbo.t ORDER BY id",
    "SELECT DISTINCT name FROM dbo.t ORDER BY name, boxes DESC",
])
def test_distinct_ordered_by_a_column_it_doesnt_select_is_145(engine, sql):
    assert _error(engine, sql) == _145


@pytest.mark.parametrize("sql, want", [
    ("SELECT DISTINCT name FROM dbo.t ORDER BY name", [["a"], ["b"]]),
    ("SELECT DISTINCT t.name FROM dbo.t ORDER BY name DESC", [["b"], ["a"]]),
    ("SELECT DISTINCT name AS n FROM dbo.t ORDER BY n", [["a"], ["b"]]),
    ("SELECT DISTINCT name AS n FROM dbo.t ORDER BY name DESC", [["b"], ["a"]]),  # Parallel QA: matches name AS n
    ("SELECT DISTINCT t.name AS n FROM dbo.t ORDER BY t.name", [["a"], ["b"]]),
    ("SELECT DISTINCT name FROM dbo.t ORDER BY 1", [["a"], ["b"]]),
])
def test_distinct_ordered_by_what_it_selects_runs(engine, sql, want):
    assert _rows(engine, sql) == want


@pytest.mark.parametrize("sql, message", [
    ("SELECT * FROM (SELECT COUNT(*) FROM dbo.t) AS s",
     "Msg 8155, Level 16: No column name was specified for column 1 of 's'."),
    ("SELECT * FROM (SELECT id, boxes + 1 FROM dbo.t) AS s",
     "Msg 8155, Level 16: No column name was specified for column 2 of 's'."),
    ("WITH c AS (SELECT MAX(id) FROM dbo.t) SELECT * FROM c",
     "Msg 8155, Level 16: No column name was specified for column 1 of 'c'."),
    ("SELECT * FROM (SELECT 1 AS a, 2 AS a) AS s", "Msg 8156, Level 16: The column 'a' was specified multiple times for 's'."),
    ("SELECT * FROM (SELECT id, boxes AS ID FROM dbo.t) AS s",
     "Msg 8156, Level 16: The column 'ID' was specified multiple times for 's'."),
    ("WITH c AS (SELECT id, id FROM dbo.t) SELECT * FROM c",
     "Msg 8156, Level 16: The column 'id' was specified multiple times for 'c'."),
    ("CREATE VIEW dbo.v_count AS SELECT COUNT(*) FROM dbo.t",
     "Msg 4511, Level 16: Create View or Function failed because no column name was specified for column 1."),
    ("CREATE VIEW dbo.v_twice AS SELECT id, boxes AS id FROM dbo.t",
     ("Msg 4506, Level 16: Column names in each view or function must be unique. Column name 'id' in view or function "
     "'v_twice' is specified more than once.")),
])
def test_a_column_with_no_name_or_a_name_twice_is_refused_with_sql_servers_error(engine, sql, message):
    assert _error(engine, sql) == message


@pytest.mark.parametrize("sql, want", [
    ("SELECT * FROM (SELECT COUNT(*) FROM dbo.t) AS s(n)", [[3]]),
    ("WITH c (m) AS (SELECT MAX(id) FROM dbo.t) SELECT * FROM c", [[3]]),
    ("SELECT * FROM (SELECT 1 AS a, 2 AS a) AS s(x, y)", [[1, 2]]),
    ("SELECT (SELECT COUNT(*) FROM dbo.t) AS n", [[3]]),
    ("SELECT n FROM (SELECT COUNT(*) AS n FROM dbo.t) AS s", [[3]]),
    ("SELECT COUNT(*) FROM (SELECT * FROM dbo.t) AS s", [[3]]),
])
def test_named_columns_and_scalar_subqueries_run(engine, sql, want):
    assert _rows(engine, sql) == want


def test_a_view_with_a_column_list_names_its_columns(engine):
    engine.execute("CREATE VIEW dbo.v_named (n) AS SELECT COUNT(*) FROM dbo.t", dialect="tsql")
    assert _rows(engine, "SELECT n FROM dbo.v_named") == [[3]]
