"""WR-1112: a set operation rewritten for trailing spaces keeps its statement's WITH. sqlglot keeps it under
"with_"; when it was dropped, the CTE's name read a real table of that name instead, with no error."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Set operation CTE")["id"])
    e.execute("CREATE TABLE dbo.a (v VARCHAR(10))", dialect="tsql")
    e.execute("INSERT INTO dbo.a VALUES ('from_a')", dialect="tsql")
    # a real table with the CTE's name: a dropped WITH would read it silently
    e.execute("CREATE TABLE dbo.q (v VARCHAR(10))", dialect="tsql")
    e.execute("INSERT INTO dbo.q VALUES ('from_TABLE')", dialect="tsql")
    yield e
    local.close_all()


def values(engine, sql):
    return sorted(r[0] for r in engine.execute(sql, dialect="tsql")["rows"])


CTE = "WITH q AS (SELECT 'from_cte' AS v) "


@pytest.mark.parametrize("op, expected", [
    ("UNION", ["from_a", "from_cte"]),
    ("INTERSECT", []),
    ("EXCEPT", ["from_cte"]),
])
def test_the_cte_is_read_not_the_table(engine, op, expected):
    assert values(engine, f"{CTE}SELECT v FROM q {op} SELECT v FROM dbo.a") == expected


def test_a_cte_with_trailing_spaces_still_matches(engine):
    sql = "WITH q AS (SELECT 'from_a  ' AS v) SELECT v FROM q INTERSECT SELECT v FROM dbo.a"
    assert [v.rstrip() for v in values(engine, sql)] == ["from_a"]


def test_a_cte_with_no_table_of_its_name_runs(engine):
    sql = "WITH z AS (SELECT 'from_cte' AS v) SELECT v FROM z UNION SELECT v FROM z"
    assert values(engine, sql) == ["from_cte"]


def test_a_cte_under_order_by_keeps_it(engine):
    out = engine.execute(f"{CTE}SELECT v FROM q UNION SELECT v FROM dbo.a ORDER BY v DESC", dialect="tsql")["rows"]
    assert [r[0] for r in out] == ["from_cte", "from_a"]
