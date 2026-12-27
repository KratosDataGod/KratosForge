"""A COALESCE the user writes around count_if keeps Spark's 0 for no rows (WR-930, Mutation A batch 793):
spark_aggregates._counted took coalesce(count_if(x > 5), 7) for F.count_if's own coalesce(count_if(x), 0) wrapper
and left the count NULL, so the cell gave 7 where Spark gives 0. Only a fallback of the number 0, which gives the
same answer, is left as it is. regr_count already counted 0 here; it is kept as a guard."""
import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def session():
    s = local_sql.DuckDBSession(SessionConfig("nb"))
    yield s
    s.close()


def _rows(session, sql, kind):
    result = session.execute(CellRequest(sql, "sql", kind))
    assert result.status == "ok", result
    return result.outputs[-1]["rows"]


@pytest.mark.parametrize("kind", ["databricks", "spark"])
@pytest.mark.parametrize("call", ["count_if(x > 5)", "regr_count(x, x)"])
def test_a_count_first_in_the_users_own_coalesce_counts_0(session, kind, call):
    assert session.execute(CellRequest("CREATE TABLE t (x INT); INSERT INTO t VALUES (1), (2)", "sql", kind)).status == "ok"
    assert _rows(session, f"SELECT coalesce({call}, 7) FROM t WHERE false", kind) == [[0]]


@pytest.mark.parametrize("kind", ["databricks", "spark"])
@pytest.mark.parametrize(("sql", "want"), [
    ("SELECT coalesce(count_if(x > 5), 0) FROM t WHERE false", [[0]]),
    ("SELECT coalesce(count_if(x > 5), 0, 7) FROM t WHERE false", [[0]]),
    ("SELECT coalesce(count_if(x > 1), 7) FROM t", [[1]]),
    ("SELECT g, coalesce(count_if(x > 5), 7) FROM t GROUP BY g ORDER BY g", [["a", 0], ["b", 0]]),
    (("SELECT coalesce(count_if(x > 5) OVER (ORDER BY x ROWS BETWEEN CURRENT ROW AND 1 PRECEDING), 7) FROM t "
      "ORDER BY x"), [[0], [0]]),
])
def test_other_fallbacks(session, kind, sql, want):
    assert session.execute(CellRequest("CREATE TABLE t (x INT, g STRING); INSERT INTO t VALUES (1, 'a'), (2, 'b')",
                                       "sql", kind)).status == "ok"
    assert _rows(session, sql, kind) == want
