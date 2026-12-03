"""Snowflake query credits from the engine picker (EnginesMixin.snowflake_query_credits): paths the
batch 583 mutation run showed no test pinned (docs/quality/mutation/batch-583.md). Fakes only: no
Snowflake account, nothing leaves this PC."""

from __future__ import annotations

import pytest

from test_snowflake_query_credits import CONN, Svc


class Signer:
    def __init__(self, who):
        self.who = who

    def signed_in_user(self):
        return self.who


def test_with_no_warehouse_anywhere_it_asks_for_one(tmp_path):
    svc = Svc(tmp_path, conn={k: v for k, v in CONN.items() if k != "warehouse"})
    with pytest.raises(ValueError, match="^Pick a Snowflake warehouse to read query history with.$"):
        svc.snowflake_query_credits("profile:p:sf", tags=["kf:x"], confirmed=True)
    assert svc.adapter.log == []


def test_a_confirmed_read_is_authorized_by_the_signed_in_user(tmp_path):
    svc = Svc(tmp_path)
    svc._auth = Signer("ana@contoso.example")
    assert svc.snowflake_query_credits("profile:p:sf", tags=["kf:x"], confirmed=True)["ok"]
    authorization = svc.adapter.log[0][2]
    assert (authorization.reason, authorization.by) == ("confirmed", "ana@contoso.example")


@pytest.mark.parametrize("signer", [None, Signer(None), object()])
def test_without_a_signed_in_user_it_is_this_pcs_user(tmp_path, signer):
    svc = Svc(tmp_path)
    if signer is not None:
        svc._auth = signer
    assert svc.snowflake_query_credits("profile:p:sf", tags=["kf:x"], confirmed=True)["ok"]
    assert svc.adapter.log[0][2].by == "this PC's user"
