"""WR-351: a lambda variable of the person's own named as this PC's rewrites name theirs (kf_x, fj_j, __sf_e) stops
by name in Databricks SQL. It was taken for one of the rewrites' own and skipped the VARIANT stops, so
transform(l, kf_x -> kf_x) ordered by JSON text (10 before 9)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    _run(session, "CREATE TABLE t (n INT, l ARRAY<VARIANT>); "
                  "INSERT INTO t VALUES (1, array(parse_json('10'))), (2, array(parse_json('9')))")
    yield session
    session.close()


def _run(session, code):
    result = session.execute(CellRequest(code, "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output.get("rows")


@pytest.mark.parametrize("code", [
    "SELECT n FROM t ORDER BY transform(l, kf_x -> kf_x)",
    "SELECT n FROM t ORDER BY transform(l, KF_x -> KF_x)",
    "SELECT n FROM t ORDER BY transform(l, _kf_i -> _kf_i)",
    "SELECT n FROM t ORDER BY transform(l, fj_j -> fj_j)",
    "SELECT n FROM t ORDER BY transform(l, __sf_e -> __sf_e)",
    "SELECT n FROM t ORDER BY transform(l, `kf_x` -> `kf_x`)",
    "SELECT n FROM t WHERE exists(l, kf_x -> kf_x = kf_x)",
    "SELECT array_sort(l, (kf_a, b) -> 0) FROM t",
    "SELECT transform(array(1), kf_x -> kf_x)",
])
def test_a_reserved_lambda_variable_name_stops_by_name(session, code):
    assert "Names that start with kf_, fj_ or __sf_ are kept for this PC's own rewrites" in _run(session, code)


@pytest.mark.parametrize(("code", "want"), [
    ("SELECT transform(array(1), kfx -> kfx)", [["[1]"]]),
    ("SELECT transform(array(1), my_kf_x -> my_kf_x)", [["[1]"]]),
    ("SELECT transform(array(1), x -> x + 1)", [["[2]"]]),
    ("SELECT from_json('{\"a\": 1}', 'a INT').a", [[1]]),
    ("SELECT n FROM t ORDER BY transform(l, x -> x::int) DESC", [[1], [2]]),
])
def test_other_names_and_this_pcs_own_rewrites_run(session, code, want):
    assert _run(session, code) == want


def test_a_variable_with_another_name_is_stopped_by_the_variant_stop(session):
    assert "ORDER BY can't order a VARIANT value" in _run(session, "SELECT n FROM t ORDER BY transform(l, x -> x)")
