"""statement_failed on the Snowflake SQL engine, against its fake SQL API: only Snowflake's 422 (it ran the
statement and the statement failed) marks the cell's error output. A refusal of the request doesn't."""

from __future__ import annotations

import pytest

from tests.test_snowflake_sql_engine import FakeSnowflake, open_session, run


def test_a_failed_statement_422_is_marked():
    res = run(open_session(FakeSnowflake(fail="Division by zero")), "SELECT 1 / 0")
    assert res.status == "error" and res.outputs[-1]["statement_failed"] is True
    assert "HTTP 422" in res.outputs[-1]["evalue"]


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500, 503])
def test_a_refused_request_is_not_marked(status):
    res = run(open_session(FakeSnowflake(status=status)), "SELECT 1")
    assert res.status == "error" and "statement_failed" not in res.outputs[-1]
