"""Mutation batch 860: localdata/tsql_math.py leaves a NULL argument as written (WR-747)
(docs/quality/mutation/batch-860.md). A NULL has nothing to check, so the call isn't bound and checked."""

from __future__ import annotations

import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate


@pytest.mark.parametrize("call", ["SQRT(NULL)", "COT(NULL)", "ASIN(NULL)", "ACOS(NULL)", "LOG(NULL)"])
def test_a_null_argument_is_not_checked(call):
    [sql], _ = translate(f"SELECT {call}, SQRT(4)")
    null_call, checked = sqlglot.parse_one(sql, read="duckdb").expressions
    assert not list(null_call.find_all(exp.Lambda, exp.Cast))  # the call as written, not bound and checked
    assert list(checked.find_all(exp.Lambda))  # SQRT(4) is checked


def test_log_with_a_null_base_checks_only_its_value():
    [sql], _ = translate("SELECT LOG(8, NULL)")
    assert "__kf_math.b" not in sql  # only the value is bound, as a
    assert "__kf_math.a" in sql


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("tsqlnull") / "app" / "local-data")
    yield local.engine(local.create("Nulls")["id"])
    local.close_all()


@pytest.mark.parametrize("sql", ["SELECT SQRT(NULL)", "SELECT LOG(8, NULL)", "SELECT LOG(NULL, 2)", "SELECT COT(NULL)"])
def test_a_null_argument_gives_null(engine, sql):
    assert engine.execute(sql, dialect="tsql")["rows"] == [[None]]
