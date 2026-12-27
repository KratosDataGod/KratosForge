"""WR-738: the commonest T-SQL mistakes stop with SQL Server's error number, severity and words on the local engine,
as a Fabric Warehouse gives them (Microsoft Learn's database-engine-events-and-errors list). This is the contract:
what ERROR_NUMBER() and ERROR_SEVERITY() would read in a warehouse is the "Msg N, Level L" each one shows here.
SQL Server's state isn't part of it, because the list doesn't give one. Each mistake changes nothing, on a database
table and on a Delta table alike, and a mistake whose message the local engine can't give in full keeps the
local engine's words, with no number guessed."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

_GROUP_BY = ("is invalid in the select list because it is not contained in either an aggregate function or the GROUP "
             "BY clause.")
_VALUES = "The number of values in the VALUES clause must match the number of columns specified in the INSERT statement."

# (mistake, T-SQL, SQL Server's message as the local engine shows it). dbo.t has id INT NOT NULL, name VARCHAR(5) and
# boxes INT, with rows (1, 'a', 2) and (2, 'b', 3); dbo.u has id and v.
CONTRACT = [
    ("a column that isn't there", "SELECT nope FROM dbo.t", "Msg 207, Level 16: Invalid column name 'nope'."),
    ("a table that isn't there", "SELECT * FROM dbo.nope", "Msg 208, Level 16: Invalid object name 'dbo.nope'."),
    ("a column two tables have", "SELECT id FROM dbo.t JOIN dbo.u ON t.id = u.id",
     "Msg 209, Level 16: Ambiguous column name 'id'."),
    ("dividing by zero", "SELECT boxes / 0 FROM dbo.t", "Msg 8134, Level 16: Divide by zero error encountered."),
    ("text that isn't a whole number", "SELECT CAST(name AS INT) FROM dbo.t",
     "Msg 245, Level 16: Conversion failed when converting the varchar value 'a' to data type int."),
    ("an int past its largest value", "SELECT CAST(2147483647 AS INT) + boxes FROM dbo.t",
     "Msg 8115, Level 16: Arithmetic overflow error converting expression to data type int."),
    ("text that isn't a date", "SELECT CAST(name AS DATE) FROM dbo.t",
     "Msg 241, Level 16: Conversion failed when converting date and/or time from character string."),
    ("text that isn't a decimal", "SELECT CAST(name AS DECIMAL(5, 2)) FROM dbo.t",
     "Msg 8114, Level 16: Error converting data type varchar to numeric."),
    ("a column not in GROUP BY", "SELECT id, COUNT(*) FROM dbo.t", f"Msg 8120, Level 16: Column 'dbo.t.id' {_GROUP_BY}"),
    ("a column not in GROUP BY, with an alias", "SELECT a.name, SUM(a.boxes) FROM dbo.t AS a GROUP BY a.id",
     f"Msg 8120, Level 16: Column 'a.name' {_GROUP_BY}"),
    ("an aggregate in WHERE", "SELECT id FROM dbo.t WHERE COUNT(*) > 1",
     ("Msg 147, Level 15: An aggregate may not appear in the WHERE clause unless it is in a subquery contained in a "
     "HAVING clause or a select list, and the column being aggregated is an outer reference.")),
    ("too few values for the table", "INSERT INTO dbo.t VALUES (3, 'c')",
     "Msg 213, Level 16: Column name or number of supplied values does not match table definition."),
    ("more columns than values", "INSERT INTO dbo.t (id, name, boxes) VALUES (3, 'c')",
     (f"Msg 109, Level 15: There are more columns in the INSERT statement than values specified in the VALUES clause. "
     f"{_VALUES}")),
    ("fewer columns than values", "INSERT INTO dbo.t (id, name) VALUES (3, 'c', 4)",
     (f"Msg 110, Level 15: There are fewer columns in the INSERT statement than values specified in the VALUES clause. "
     f"{_VALUES}")),
    ("a SELECT with fewer items than the columns", "INSERT INTO dbo.t (id, name, boxes) SELECT id, v FROM dbo.u",
     ("Msg 120, Level 15: The select list for the INSERT statement contains fewer items than the insert list. The "
     "number of SELECT values must match the number of INSERT columns.")),
    ("a SELECT with more items than the columns", "INSERT INTO dbo.u (id) SELECT id, v FROM dbo.u",
     ("Msg 121, Level 15: The select list for the INSERT statement contains more items than the insert list. The "
     "number of SELECT values must match the number of INSERT columns.")),
    ("a table that's already there", "CREATE TABLE dbo.t (id INT)",
     "Msg 2714, Level 16: There is already an object named 't' in the database."),
    ("dropping a table that isn't there", "DROP TABLE dbo.nope",
     "Msg 3701, Level 11: Cannot drop the table 'dbo.nope', because it does not exist or you do not have permission."),
    ("a subquery with more than one row", "SELECT (SELECT id FROM dbo.t) AS x",
     ("Msg 512, Level 16: Subquery returned more than 1 value. This is not permitted when the subquery follows =, !=, "
     "<, <= , >, >= or when the subquery is used as an expression.")),
    ("a UNION of different widths", "SELECT id FROM dbo.t UNION SELECT id, v FROM dbo.u",
     ("Msg 205, Level 16: All queries combined using a UNION, INTERSECT or EXCEPT operator must have an equal number "
     "of expressions in their target lists.")),
    ("a prefix that isn't in FROM", "SELECT x.id FROM dbo.t",
     'Msg 4104, Level 16: The multi-part identifier "x.id" could not be bound.'),
    ("a schema that isn't there", "CREATE TABLE nope.w (a INT)",
     ('Msg 2760, Level 16: The specified schema name "nope" either does not exist or you do not have permission to '
     "use it.")),
    ("one alias twice", "SELECT * FROM dbo.t AS a JOIN dbo.u AS a ON a.id = a.id",
     "Msg 1011, Level 16: The correlation name 'a' is specified multiple times in a FROM clause."),
]
# Mistakes whose SQL Server message says what the local engine's doesn't: no number is guessed.
NOT_GUESSED = [
    ("a column not in GROUP BY, two tables", "SELECT t.name, COUNT(*) FROM dbo.t JOIN dbo.u ON t.id = u.id"),
    ("a missing prefix on two columns", "SELECT x.id, x.name FROM dbo.t"),
    ("dropping two tables", "DROP TABLE dbo.nope, dbo.other"),
    # Quality's review of #3850: the mistake is in an inner query, so the outer table isn't named
    ("a column not in GROUP BY, in EXISTS", "SELECT * FROM dbo.t WHERE EXISTS (SELECT id FROM dbo.u GROUP BY v)"),
    ("a column not in GROUP BY, in a CTE", "WITH c AS (SELECT id, COUNT(*) AS n FROM dbo.u) SELECT * FROM c"),
    ("a column not in GROUP BY, in IN", "SELECT * FROM dbo.t WHERE id IN (SELECT id FROM dbo.u GROUP BY v)"),
]


@pytest.fixture(params=["database", "delta"])
def engine(request, tmp_path):
    data = LocalData(tmp_path / "local-data")
    e = data.engine(data.create("Mistakes")["id"])
    if request.param == "database":
        e.execute("CREATE TABLE dbo.t (id INT NOT NULL, name VARCHAR(5), boxes INT)", dialect="tsql")
        e.execute("INSERT INTO dbo.t VALUES (1, 'a', 2), (2, 'b', 3)", dialect="tsql")
        e.execute("CREATE TABLE dbo.u (id INT, v INT)", dialect="tsql")
        e.execute("INSERT INTO dbo.u VALUES (1, 10)", dialect="tsql")
    else:
        e.execute("CREATE TABLE dbo.t USING DELTA AS SELECT * FROM (VALUES (CAST(1 AS INT), 'a', CAST(2 AS INT)), "
                  "(2, 'b', 3)) v(id, name, boxes)")
        e.execute("CREATE TABLE dbo.u USING DELTA AS SELECT * FROM (VALUES (CAST(1 AS INT), CAST(10 AS INT))) v(id, v)")
    yield e
    data.close_all()


def _error(engine, sql):
    with pytest.raises(Exception) as said:
        engine.execute(sql, dialect="tsql")
    return str(said.value)


def _rows(engine):
    return [engine.execute(f"SELECT * FROM dbo.{name} ORDER BY id", dialect="tsql")["rows"] for name in ("t", "u")]


# An INSERT with a column list into one of the project's Delta tables is refused by name before its values are
# counted (a Delta-table limit of its own, see docs/local-data.md), so these four are checked on a database table.
_COLUMN_LISTS = {"more columns than values", "fewer columns than values", "a SELECT with fewer items than the columns",
                 "a SELECT with more items than the columns"}


@pytest.mark.parametrize("sql, message", [(s, m) for _, s, m in CONTRACT], ids=[c for c, _, _ in CONTRACT])
def test_a_common_mistake_stops_with_sql_servers_number_and_words(engine, request, sql, message):
    if request.node.callspec.params["engine"] == "delta" and request.node.callspec.id.split("-", 1)[1] in _COLUMN_LISTS:
        assert "a column list isn't supported for Delta tables yet" in _error(engine, sql)
        return
    before = _rows(engine)
    assert _error(engine, sql) == message
    assert _rows(engine) == before  # nothing changed


@pytest.mark.parametrize("sql", [s for _, s in NOT_GUESSED], ids=[c for c, _ in NOT_GUESSED])
def test_a_mistake_whose_message_the_local_engine_cant_give_in_full_has_no_number(engine, sql):
    text = _error(engine, sql)
    assert not text.startswith("Msg "), text


def test_the_contract_covers_twenty_mistakes_with_their_numbers():
    numbers = [int(m.split(",", 1)[0].removeprefix("Msg ")) for _, _, m in CONTRACT]
    assert len(set(numbers)) >= 20
    assert all(m.split(": ", 1)[0].split(", Level ")[1] in ("11", "15", "16") for _, _, m in CONTRACT)


def test_drop_table_if_exists_of_a_table_that_isnt_there_runs(engine):
    engine.execute("DROP TABLE IF EXISTS dbo.nope", dialect="tsql")
