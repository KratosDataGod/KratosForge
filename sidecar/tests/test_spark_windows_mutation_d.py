"""Mutation batch 795: the frame bounds WR-376 rewrites, and how far WR-925 follows a chain of named windows
(docs/quality/mutation/batch-795.md). Answers are Spark's for the same frames."""

from __future__ import annotations

import pytest
import sqlglot

from fabric_desktop import spark_windows
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = "CREATE TABLE w (i INT, v INT); INSERT INTO w VALUES (1, 10), (2, 20), (3, 30)"


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        assert result.status == "ok", output
        return output.get("rows")
    run(TABLE)
    yield run
    session.close()


@pytest.mark.parametrize("frame, sums", [
    ("ROWS BETWEEN 1 FOLLOWING AND 2 FOLLOWING", [50, 30, None]),  # a start not 0 FOLLOWING stays FOLLOWING
    ("ROWS BETWEEN 2 PRECEDING AND 1 PRECEDING", [None, 10, 30]),  # an end not 0 PRECEDING stays PRECEDING
    ("ROWS BETWEEN 1 PRECEDING AND 1 PRECEDING", [None, 10, 20]),
    ("ROWS BETWEEN 1 FOLLOWING AND 1 FOLLOWING", [20, 30, None]),
    # 0 PRECEDING and 0 FOLLOWING are the current row, which DuckDB refuses after CURRENT ROW or before it
    ("ROWS BETWEEN CURRENT ROW AND 0 PRECEDING", [10, 20, 30]),
    ("ROWS BETWEEN 0 FOLLOWING AND CURRENT ROW", [10, 20, 30]),
    ("ROWS BETWEEN 0 FOLLOWING AND 0 FOLLOWING", [10, 20, 30]),
])
def test_a_frame_on_one_side_or_of_the_current_row_answers_as_spark(run, frame, sums):
    rows = run(f"SELECT i, sum(v) OVER (ORDER BY i {frame}) AS s FROM w ORDER BY i")
    assert [None if r[1] is None else int(r[1]) for r in rows] == sums


def _chain(links: int) -> str:
    """lag(x) OVER w<links>, each w<n> AS (w<n-1>), and w0 holding a frame lag can't take."""
    named = ", ".join(f"w{n} AS (w{n - 1})" for n in range(1, links + 1))
    return (f"SELECT lag(x) OVER w{links} FROM t WINDOW w0 AS (ORDER BY id ROWS BETWEEN 1 PRECEDING AND CURRENT ROW), "
            f"{named}")


def test_a_chain_of_named_windows_is_followed_for_32_links_and_no_further():
    with pytest.raises(ValueError, match="^lag can't be given a window frame"):
        spark_windows.check_windows(sqlglot.parse_one(_chain(31), read="spark"))
    try:
        spark_windows.check_windows(sqlglot.parse_one(_chain(32), read="spark"))
    except ValueError as exc:
        assert not str(exc).startswith("lag can't be given a window frame"), exc
