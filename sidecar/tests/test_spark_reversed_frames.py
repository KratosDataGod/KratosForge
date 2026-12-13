"""WR-376: Spark reads ROWS BETWEEN CURRENT ROW AND 1 PRECEDING, and 1 FOLLOWING AND CURRENT ROW, as an empty frame
(NULL, 0 for count, [] for collect_list); DuckDB stopped on both with a parser error. A frame whose bounds are the
wrong way round otherwise (2 PRECEDING AND 3 PRECEDING, 2 FOLLOWING AND 1 PRECEDING, UNBOUNDED FOLLOWING first or
UNBOUNDED PRECEDING last) Spark stops on, and DuckDB answered as empty: it now stops by name. Answers are Spark
3.5.5's for the same queries."""

from __future__ import annotations

import pytest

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
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


def _each(value):
    return [[1, value], [2, value], [3, value]]


@pytest.mark.parametrize("frame", ["ROWS BETWEEN CURRENT ROW AND 1 PRECEDING", "ROWS BETWEEN 1 FOLLOWING AND CURRENT ROW",
                                   "ROWS BETWEEN CURRENT ROW AND 2 PRECEDING", "RANGE BETWEEN CURRENT ROW AND 1 PRECEDING"])
@pytest.mark.parametrize("call, empty", [("sum(v)", None), ("count(v)", 0), ("max(v)", None), ("first(v)", None),
                                         ("collect_list(v)", "[]")])
def test_current_row_on_the_far_side_is_an_empty_frame(run, frame, call, empty):
    assert run(f"SELECT i, {call} OVER (ORDER BY i {frame}) FROM w ORDER BY i") == _each(empty)


def test_a_named_window_too(run):
    assert run("SELECT i, sum(v) OVER x FROM w WINDOW x AS (ORDER BY i ROWS BETWEEN CURRENT ROW AND 1 PRECEDING) "
               "ORDER BY i") == _each(None)


@pytest.mark.parametrize("frame", ["0 FOLLOWING AND 0 PRECEDING", "0 PRECEDING AND 0 FOLLOWING"])
def test_zero_on_either_side_is_the_current_row(run, frame):
    assert run(f"SELECT i, sum(v) OVER (ORDER BY i ROWS BETWEEN {frame}) FROM w ORDER BY i") == \
        [[1, "10"], [2, "20"], [3, "30"]]


@pytest.mark.parametrize("frame", ["1 PRECEDING AND CURRENT ROW", "1 PRECEDING AND 0 PRECEDING",
                                   "UNBOUNDED PRECEDING AND 1 FOLLOWING"])
def test_frames_the_right_way_round_answer_as_before(run, frame):
    rows = run(f"SELECT i, sum(v) OVER (ORDER BY i ROWS BETWEEN {frame}) FROM w ORDER BY i")
    assert isinstance(rows, list) and len(rows) == 3


@pytest.mark.parametrize("frame, start, end", [
    ("2 PRECEDING AND 3 PRECEDING", "2 PRECEDING", "3 PRECEDING"),
    ("3 FOLLOWING AND 2 FOLLOWING", "3 FOLLOWING", "2 FOLLOWING"),
    ("2 FOLLOWING AND 1 PRECEDING", "2 FOLLOWING", "1 PRECEDING"),
    ("1 FOLLOWING AND 1 PRECEDING", "1 FOLLOWING", "1 PRECEDING"),
])
def test_bounds_the_wrong_way_round_stop_by_name(run, frame, start, end):
    got = run(f"SELECT i, sum(v) OVER (ORDER BY i ROWS BETWEEN {frame}) FROM w ORDER BY i")
    assert got == "error: " + spark_windows.FRAME_ORDER.format(start=start, end=end, unit="ROWS")


@pytest.mark.parametrize("frame", ["CURRENT ROW AND UNBOUNDED PRECEDING", "UNBOUNDED FOLLOWING AND CURRENT ROW"])
def test_unbounded_on_the_wrong_side_stops_by_name(run, frame):
    assert run(f"SELECT i, sum(v) OVER (ORDER BY i ROWS BETWEEN {frame}) FROM w") == "error: " + spark_windows.FRAME_BOUND


@pytest.mark.parametrize("unit", ["ROWS", "RANGE"])
def test_the_wrong_order_message_names_the_frames_own_unit(run, unit):
    """The fix the message gives keeps the frame's ROWS or RANGE (UX on WR-376)."""
    error = run(f"SELECT i, sum(v) OVER (ORDER BY i {unit} BETWEEN 2 FOLLOWING AND 1 PRECEDING) FROM w ORDER BY i")
    assert str(error).startswith("error: ") and "SPECIFIED_WINDOW_FRAME_WRONG_COMPARISON" in str(error), error
    assert f"as in {unit} BETWEEN 1 PRECEDING AND 2 FOLLOWING." in str(error), error


TIMES = ("CREATE OR REPLACE TABLE wt (t TIMESTAMP, x DECIMAL(4, 1), v INT); INSERT INTO wt VALUES "
         "('2024-01-01', 1.0, 10), ('2024-01-02', 2.0, 20), ('2024-01-04', 4.0, 30)")


@pytest.mark.parametrize("order, frame, start, end", [
    ("x", "0.5 PRECEDING AND 1.5 PRECEDING", "0.5 PRECEDING", "1.5 PRECEDING"),
    ("x", "0.5 FOLLOWING AND 0.25 FOLLOWING", "0.5 FOLLOWING", "0.25 FOLLOWING"),
    ("t", "INTERVAL 1 DAY PRECEDING AND INTERVAL 2 DAY PRECEDING", "INTERVAL '1' DAY PRECEDING",
     "INTERVAL '2' DAY PRECEDING"),
    ("t", "INTERVAL '1' DAY FOLLOWING AND INTERVAL '1' DAY PRECEDING", "INTERVAL '1' DAY FOLLOWING",
     "INTERVAL '1' DAY PRECEDING"),
    ("t", "INTERVAL 1 HOUR PRECEDING AND INTERVAL 2 HOURS PRECEDING", "INTERVAL '1' HOUR PRECEDING",
     "INTERVAL '2' HOURS PRECEDING"),
    ("t", "INTERVAL 1 DAY PRECEDING AND INTERVAL 2 DAYS PRECEDING", "INTERVAL '1' DAY PRECEDING",
     "INTERVAL '2' DAYS PRECEDING"),
])
def test_decimal_and_interval_bounds_the_wrong_way_round_stop_by_name(run, order, frame, start, end):
    """WR-379: decimal and same-unit interval bounds are compared too; Spark 3.5.5 stops on each of these with
    SPECIFIED_WINDOW_FRAME_WRONG_COMPARISON, where DuckDB answered NULLs."""
    assert not str(run(TIMES)).startswith("error")
    got = run(f"SELECT {order}, sum(v) OVER (ORDER BY {order} RANGE BETWEEN {frame}) FROM wt ORDER BY {order}")
    assert got == "error: " + spark_windows.FRAME_ORDER.format(start=start, end=end, unit="RANGE")


@pytest.mark.parametrize("order, frame, want", [
    ("x", "1.5 PRECEDING AND 0.5 PRECEDING", [None, "10", None]),
    ("t", "INTERVAL 2 DAY PRECEDING AND INTERVAL 1 DAY PRECEDING", [None, "10", "20"]),
])
def test_decimal_and_interval_bounds_the_right_way_round_answer(run, order, frame, want):
    assert not str(run(TIMES)).startswith("error")
    rows = run(f"SELECT {order}, sum(v) OVER (ORDER BY {order} RANGE BETWEEN {frame}) FROM wt ORDER BY {order}")
    assert isinstance(rows, list) and [row[1] for row in rows] == want, rows
