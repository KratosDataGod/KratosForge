"""WR-794: errors 174, 189 and 10759 print Level 15, the severity Microsoft Learn's Database Engine events and
errors lists give them (0 to 999, and 10000 to 10999). 4112 keeps Level 16, as the 4000 to 4999 list gives it."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData, tsql_errors


@pytest.mark.parametrize("message, shown", [
    ("The left function requires 2 argument(s).", "Msg 174, Level 15: "),
    ("The round function requires 2 to 3 arguments.", "Msg 189, Level 15: "),
    ("Use of DISTINCT is not allowed with the OVER clause.", "Msg 10759, Level 15: "),
    ("The function 'ROW_NUMBER' must have an OVER clause with ORDER BY.", "Msg 4112, Level 16: "),
])
def test_each_error_prints_its_own_level(message, shown):
    assert tsql_errors.numbered(message) == shown + message


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Error levels")["id"])
    e.execute("CREATE TABLE dbo.t (i INT)", dialect="tsql")
    yield e
    local.close_all()


@pytest.mark.parametrize("sql, shown", [
    ("SELECT LEN('a', 'b')", "Msg 174, Level 15: The len function requires 1 argument(s)."),
    ("SELECT ROUND(1)", "Msg 189, Level 15: The round function requires 2 to 3 arguments."),
    ("SELECT COUNT(DISTINCT i) OVER () FROM dbo.t", "Msg 10759, Level 15: Use of DISTINCT is not allowed with the OVER clause."),
    ("SELECT ROW_NUMBER() OVER () FROM dbo.t", "Msg 4112, Level 16: The function 'ROW_NUMBER' must have an OVER clause with ORDER BY."),
])
def test_a_query_stops_with_the_level_sql_server_prints(engine, sql, shown):
    with pytest.raises(Exception) as caught:
        engine.execute(sql, dialect="tsql")
    assert shown in str(caught.value)
