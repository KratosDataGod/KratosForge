"""statement_failed on the Databricks SQL engine, against its fake workspace: True only when the warehouse ran
the statement and it FAILED, on both the DatabricksError and the cell's error output. A refusal (4xx), a
CANCELED or a CLOSED statement keeps it False, so a parity case that expects an error never matches on them."""

from __future__ import annotations

import pytest

from fabric_desktop.engines.contract import CellRequest
from fabric_desktop.engines.databricks_sql import DatabricksError
from tests.test_databricks_sql import FakeWorkspace, Resp, open_session


class Ending(FakeWorkspace):
    """Statements end in ``state`` (CANCELED or CLOSED), or the submit is refused with ``submit_status``."""

    def __init__(self, state="", submit_status=0, **kw):
        super().__init__(**kw)
        self.state, self.submit_status = state, submit_status

    def _done(self, sid, statement):
        if self.state:
            return {"statement_id": sid, "status": {"state": self.state}}
        return super()._done(sid, statement)

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        if self.submit_status and method == "POST" and url.endswith("/api/2.0/sql/statements"):
            self.calls.append((method, url, headers, json, params))
            return Resp(self.submit_status, {"error_code": "BAD_REQUEST", "message": "Refused."})
        return super().request(method, url, headers, timeout, json, params)


def _error(ws):
    session = open_session(ws)
    with pytest.raises(DatabricksError) as raised:
        session._run_one("SELECT 1")
    res = open_session(ws).execute(CellRequest("SELECT 1", "sql", "databricks"))
    assert res.status == "error"
    return raised.value, res.outputs[-1]


def test_a_failed_statement_is_marked_on_the_error_and_the_output():
    err, out = _error(FakeWorkspace(fail="[DIVIDE_BY_ZERO] Division by zero."))
    assert err.statement_failed is True
    assert out["statement_failed"] is True and "DIVIDE_BY_ZERO" in out["evalue"]


@pytest.mark.parametrize("status", [400, 403, 404])
def test_a_refused_request_is_not_a_failed_statement(status):
    err, out = _error(Ending(submit_status=status))
    assert err.statement_failed is False and err.status == status
    assert "statement_failed" not in out


@pytest.mark.parametrize("state", ["CANCELED", "CLOSED"])
def test_a_canceled_or_closed_statement_is_not_a_failed_statement(state):
    err, out = _error(Ending(state=state))
    assert err.statement_failed is False
    assert "statement_failed" not in out


def test_the_reported_version_stays_out_of_what_the_person_reads():
    class Versioned(FakeWorkspace):
        def request(self, method, url, headers=None, timeout=None, json=None, params=None):
            if url.endswith("/api/2.0/sql/warehouses/wh1"):
                return Resp(200, {"id": "wh1", "name": "Shared", "state": "RUNNING",
                                  "channel": {"dbsql_version": "2025.15"}})
            return super().request(method, url, headers, timeout, json, params)
    ws = Versioned(columns=[], rows=[])
    session = open_session(ws)
    assert session.warehouse_version == "2025.15"
    res = session.execute(CellRequest("CREATE VIEW v AS SELECT 1", "sql", "databricks"))
    assert "2025.15" not in repr(res.outputs)
