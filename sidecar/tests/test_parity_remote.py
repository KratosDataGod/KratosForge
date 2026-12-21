"""PAR-002 increment 3: the parity cases on a platform through the remote SQL engines, against fakes of their
documented APIs only. The dataset goes inline as a typed CTE in each platform's SQL, the records are fake
evidence that can never verify, the engines' read-only checks still run, and the CLI refuses to start
without an approval. No network: sockets are refused."""

from __future__ import annotations

import datetime as dt
import math
import socket
import types
from decimal import Decimal

import pytest
import requests
import sqlglot

from fabric_desktop import cli
from fabric_desktop import parity_harness as h
from fabric_desktop import parity_remote as r
from fabric_desktop.engines import authorization as auth
from fabric_desktop.engines import databricks_sql as dbsql
from fabric_desktop.engines import snowflake_warehouse as sw
from fabric_desktop.engines.contract import SessionConfig, Unsupported
from tests.test_databricks_sql import CONN as DBX_CONN
from tests.test_databricks_sql import FakeWorkspace, Resp, tokens
from tests.test_snowflake_sql_engine import CONN as SF_CONN
from tests.test_snowflake_sql_engine import TARGET as SF_TARGET
from tests.test_snowflake_sql_engine import FakeSnowflake, col, result
from tests.test_snowflake_sql_engine import adapter as sf_adapter


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("A parity run on a platform must not open a socket in tests.")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def case(cid: str):
    return next(c for c in h.load() if c["id"] == cid)


def custom(statement: str, dialect: str = "snowflake", columns=None, rows=None):
    return h.validate({"id": "custom", "title": "A case made here", "dataset": {
        "table": "t", "columns": columns or [["a", "int"]], "rows": [[1]] if rows is None else rows},
        "dialects": {dialect: {"statement": statement, "schema": [["a", "int"]], "rows": [[1]], "source": "test"}}})


class Warehouse(FakeWorkspace):
    """FakeWorkspace answering the inline-CTE queries (they start WITH), with a reported channel."""

    def _done(self, sid, statement):
        return super()._done(sid, "SELECT" + statement[4:] if statement.upper().startswith("WITH") else statement)

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        if url.endswith("/api/2.0/sql/warehouses/wh1"):
            self.calls.append((method, url, headers, json, params))
            return Resp(200, {"id": "wh1", "name": "Shared", "state": "RUNNING",
                              "channel": {"name": "CHANNEL_NAME_CURRENT", "dbsql_version": "2025.15"}})
        return super().request(method, url, headers, timeout, json, params)

    def sent(self):
        return [c[3]["statement"] for c in self.calls if c[0] == "POST" and c[1].endswith("/api/2.0/sql/statements")]


def dbx_adapter(ws):
    return dbsql.DatabricksSqlAdapter(client_for=lambda conn: dbsql.Client(tokens(), ws, sleep=lambda s: None),
                                      sleep=lambda s: None)


def dbx_factory(ws):
    ok = auth.confirmed("databricks-sql", "wh1", "chris")
    return lambda: dbx_adapter(ws).open_session(SessionConfig("parity", options={"connection": DBX_CONN}), ok)


def sf_factory(fake):
    ok = auth.confirmed(sw.SNOWFLAKE_SQL.id, SF_TARGET, "chris")
    return lambda: sf_adapter(fake).open_session(SessionConfig("parity", options={"connection": SF_CONN}), ok)


def sf_posts(fake):
    return [c["body"]["statement"] for c in fake.sent("POST") if c["path"].startswith("/api/v2/statements?")]


# ---------------------------------------------------------------- the dataset as a CTE


def test_the_dataset_becomes_a_values_cte_on_databricks():
    assert r.inline(case("int_division"), "databricks") == (
        "WITH t AS (SELECT * FROM VALUES (CAST(7 AS INT), CAST(2 AS INT)), (CAST(-7 AS INT), CAST(2 AS INT)) "
        "AS t(a, b)) SELECT a / b AS q FROM t ORDER BY a DESC")


def test_the_dataset_becomes_union_all_selects_on_snowflake():
    assert r.inline(case("int_division"), "snowflake") == (
        "WITH t AS (SELECT CAST(7 AS INT) AS a, CAST(2 AS INT) AS b UNION ALL SELECT CAST(-7 AS INT) AS a, "
        "CAST(2 AS INT) AS b) SELECT a / b AS q FROM t ORDER BY a DESC")


@pytest.mark.parametrize("kind, value, databricks, snowflake", [
    ("decimal(10,2)", Decimal("12.50"), "CAST(12.50 AS DECIMAL(10,2))", "CAST(12.50 AS NUMBER(10,2))"),
    ("hugeint", Decimal(10) ** 30, f"CAST({10 ** 30} AS DECIMAL(38,0))", f"CAST({10 ** 30} AS NUMBER(38,0))"),
    ("string", "it's a\\b", "CAST('it\\'s a\\\\b' AS STRING)", "CAST('it''s a\\\\b' AS VARCHAR)"),
    ("date", dt.date(2024, 2, 29), "CAST('2024-02-29' AS DATE)", "CAST('2024-02-29' AS DATE)"),
    ("timestamp", dt.datetime(2024, 3, 10, 2, 30), "CAST('2024-03-10T02:30:00' AS TIMESTAMP_NTZ)",
     "CAST('2024-03-10T02:30:00' AS TIMESTAMP_NTZ)"),
    ("timestamp_tz", dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc),
     "CAST('2024-01-01T00:00:00+00:00' AS TIMESTAMP)", "CAST('2024-01-01T00:00:00+00:00' AS TIMESTAMP_TZ)"),
    ("double", 0.1, "CAST(0.1 AS DOUBLE)", "CAST(0.1 AS DOUBLE)"),
    ("double", math.inf, "CAST('Infinity' AS DOUBLE)", "CAST('inf' AS DOUBLE)"),
    ("float", math.nan, "CAST('NaN' AS FLOAT)", "CAST('NaN' AS FLOAT)"),
    ("boolean", False, "CAST(FALSE AS BOOLEAN)", "CAST(FALSE AS BOOLEAN)"),
    ("tinyint", None, "CAST(NULL AS TINYINT)", "CAST(NULL AS TINYINT)"),
])
def test_each_value_is_a_cast_in_the_platforms_syntax(kind, value, databricks, snowflake):
    assert r.literal_sql(value, kind, "databricks") == databricks
    assert r.literal_sql(value, kind, "snowflake") == snowflake
    for platform, text in (("databricks", databricks), ("snowflake", snowflake)):
        cast = sqlglot.parse_one(f"SELECT {text}", read=platform).find(sqlglot.exp.Cast)
        assert cast is not None   # each one reads back as a CAST in that dialect


def test_every_seeded_case_inlines_and_reads_as_one_query_on_both_platforms():
    for c in h.load():
        for platform in ("databricks", "snowflake"):
            if platform in c["dialects"]:
                text = r.inline(c, platform)
                assert "CREATE" not in text.upper().split(" AS (")[0]
                assert isinstance(sqlglot.parse_one(text, read=platform), sqlglot.exp.Query)
                if platform == "snowflake":
                    assert sw.read_only_statements(text) == [text]


def test_an_empty_dataset_keeps_its_typed_columns():
    ds = {"table": "t", "columns": [("a", "int"), ("s", "string")], "rows": []}
    for platform, kind in (("databricks", "STRING"), ("snowflake", "VARCHAR")):
        assert r.dataset_cte(ds, platform) == (f"t AS (SELECT CAST(NULL AS INT) AS a, CAST(NULL AS {kind}) AS s "
                                               "FROM (SELECT 1 AS one) AS e WHERE 1 = 0)")


def test_a_statements_own_with_takes_the_dataset_first():
    c = custom("WITH u AS (SELECT a FROM t) SELECT a FROM u")
    assert r.inline(c, "snowflake") == ("WITH t AS (SELECT CAST(1 AS INT) AS a), u AS (SELECT a FROM t) "
                                        "SELECT a FROM u")


@pytest.mark.parametrize("statement, words", [
    ("DELETE FROM t", "read-only and sends queries only"),
    ("INSERT INTO t VALUES (2)", "read-only and sends queries only"),
    ("SELECT 1 AS a; SELECT 2 AS a", "has 2 statements"),
    ("WITH RECURSIVE u AS (SELECT 1 AS a) SELECT a FROM u", "WITH RECURSIVE"),
    ("WITH t AS (SELECT 2 AS a) SELECT a FROM t", "its own CTE named t"),
])
def test_a_case_that_cant_be_inlined_is_refused_by_name(statement, words):
    with pytest.raises(r.CannotInline, match=words):
        r.inline(custom(statement), "snowflake")


# ---------------------------------------------------------------- runs against fakes


def test_a_databricks_fake_run_matches_with_fake_evidence_and_the_reported_version():
    ws = Warehouse(columns=[{"name": "q", "type_name": "DOUBLE"}], rows=[["3.5"], ["-3.5"]])
    [rec] = r.run_remote("databricks", dbx_factory(ws), case_id="int_division")
    assert rec["outcome"] == "match" and rec["evidence_level"] == "fake"
    assert rec["platform"] == "databricks" and rec["location"] == "databricks/warehouse/wh1"
    assert rec["versions"]["databricks"] == "2025.15" and "Statement Execution" in rec["versions"]["connector"]
    assert rec["engine"] == {"id": "databricks-sql", "dialect": "databricks", "translation": "none",
                             "dataset": "inline CTE"}
    assert ws.sent() == [r.inline(case("int_division"), "databricks")]
    assert h.can_verify(rec) is False


def test_a_snowflake_fake_run_gives_fake_records_typed_from_rowtype():
    fake = FakeSnowflake({"WITH": result([col("Q", "fixed", precision=38, scale=6)], [[["3.500000"], ["-3.500000"]]])})
    [rec] = r.run_remote("snowflake", sf_factory(fake), case_id="int_division")
    assert rec["outcome"] == "unconfirmed"   # the case marks Snowflake's precision as assumed
    assert rec["actual"]["schema"] == [["Q", "decimal(38,6)"]] and rec["evidence_level"] == "fake"
    assert rec["location"] == "snowflake/warehouse/DEV_WH"
    assert rec["versions"]["snowflake"] == "not reported by the engine"
    assert sf_posts(fake) == [r.inline(case("int_division"), "snowflake")]


def test_a_difference_on_the_platform_is_reported():
    ws = Warehouse(columns=[{"name": "q", "type_name": "DOUBLE"}], rows=[["3"], ["-3"]])
    [rec] = r.run_remote("databricks", dbx_factory(ws), case_id="int_division")
    assert rec["outcome"] == "differs" and rec["differences"][0]["what"] == "values"


def test_snowflake_timestamps_in_nanoseconds_compare_to_the_microsecond():
    fake = FakeSnowflake({"WITH": result([col("M", "timestamp_ntz", scale=9)], [[["1709251200.000000000"]]])})
    [rec] = r.run_remote("snowflake", sf_factory(fake), case_id="date_trunc_month")
    assert rec["actual"]["schema"] == [["M", "timestamp"]]
    assert rec["actual"]["rows"] == [["2024-03-01 00:00:00"]]


def test_an_expected_error_matches_only_when_the_platform_fails_the_statement():
    ws = Warehouse(fail="[DIVIDE_BY_ZERO] Division by zero.")
    [rec] = r.run_remote("databricks", dbx_factory(ws), case_id="division_by_zero")
    assert rec["outcome"] == "match" and "DIVIDE_BY_ZERO" in rec["detail"]
    fake = FakeSnowflake({"WITH": None}, fail="Division by zero")
    [rec] = r.run_remote("snowflake", sf_factory(fake), case_id="division_by_zero")
    assert rec["outcome"] == "match" and "HTTP 422" in rec["detail"]
    # A refused request isn't the statement failing, so it is an error, never the expected error.
    [rec] = r.run_remote("snowflake", sf_factory(FakeSnowflake({"WITH": None}, status=403)), case_id="division_by_zero")
    assert rec["outcome"] == "error"


def test_fake_records_can_never_verify_whatever_their_outcome():
    ws = Warehouse(columns=[{"name": "q", "type_name": "DOUBLE"}], rows=[["3.5"], ["-3.5"]])
    [rec] = r.run_remote("databricks", dbx_factory(ws), case_id="int_division")
    assert rec["outcome"] == "match" and not h.can_verify(rec)
    assert not h.can_verify(rec | {"location": "databricks/warehouse/wh1", "platform": "databricks"})


def test_a_fake_session_cant_be_called_live():
    ws = Warehouse(columns=[{"name": "q", "type_name": "DOUBLE"}], rows=[["3.5"], ["-3.5"]])
    with pytest.raises(ValueError, match="fake evidence, not live"):
        r.run_remote("databricks", dbx_factory(ws), case_id="int_division", evidence_level="live",
                     authorization=auth.confirmed("databricks-sql", "wh1", "chris"))
    assert ws.sent() == []


def test_live_needs_a_real_transport_and_a_valid_approval():
    session = types.SimpleNamespace(_client=types.SimpleNamespace(_http=requests.Session()))
    with pytest.raises(PermissionError, match="needs its approval"):
        r._evidence(session, "snowflake-sql", None, None)
    expired = auth.confirmed("snowflake-sql", SF_TARGET, "chris", now=dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc))
    with pytest.raises(auth.RemoteNotAuthorized, match="expired"):
        r._evidence(session, "snowflake-sql", None, expired)
    with pytest.raises(auth.RemoteNotAuthorized):
        r._evidence(session, "snowflake-sql", None, auth.confirmed("databricks-sql", "wh1", "chris"))
    assert r._evidence(session, "snowflake-sql", None, auth.confirmed("snowflake-sql", SF_TARGET, "chris")) == "live"
    with pytest.raises(ValueError, match="live evidence, not fake"):
        r._evidence(session, "snowflake-sql", "fake", auth.confirmed("snowflake-sql", SF_TARGET, "chris"))


def test_a_run_needs_the_engines_own_authorization():
    with pytest.raises(auth.RemoteNotAuthorized):
        r.run_remote("snowflake", lambda: sf_adapter(FakeSnowflake()).open_session(
            SessionConfig("parity", options={"connection": SF_CONN})), case_id="int_division")


# ---------------------------------------------------------------- the read-only checks still run


def test_a_write_statement_is_refused_and_nothing_is_sent():
    fake = FakeSnowflake()
    [rec] = r.run_remote("snowflake", sf_factory(fake), cases=[custom("DELETE FROM t")])
    assert rec["outcome"] == "refused" and rec["detail"].startswith("CannotInline: ")
    ws = Warehouse()
    [rec] = r.run_remote("databricks", dbx_factory(ws), cases=[custom("INSERT INTO t VALUES (2)", "databricks")])
    assert rec["outcome"] == "refused"
    assert sf_posts(fake) == [] and ws.sent() == []


def test_the_snowflake_engines_read_only_check_still_refuses_what_it_refused():
    fake = FakeSnowflake()
    [rec] = r.run_remote("snowflake", sf_factory(fake), cases=[custom("SELECT SYSTEM$CANCEL_ALL_QUERIES(1) AS a FROM t")])
    assert rec["outcome"] == "refused" and "SYSTEM$CANCEL_ALL_QUERIES" in rec["detail"]
    assert sf_posts(fake) == []
    for write in ("CREATE TABLE t (a INT)", "INSERT INTO t VALUES (1)", "DROP TABLE t"):
        with pytest.raises(Unsupported, match="changes data on Snowflake"):
            sw.read_only_statements(write)


def test_a_whole_run_sends_queries_only():
    fake = FakeSnowflake({"WITH": result([col("A", "fixed", precision=38, scale=0)], [[["1"]]])})
    records = r.run_remote("snowflake", sf_factory(fake))
    assert len(records) == sum("snowflake" in c["dialects"] for c in h.load())
    for text in sf_posts(fake):
        assert text.startswith("WITH t AS (") and sw.read_only_statements(text) == [text]
    assert {rec["evidence_level"] for rec in records} == {"fake"} and not any(h.can_verify(x) for x in records)


# ---------------------------------------------------------------- the CLI


def _cli(argv, capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["parity-check", *argv])
    out = capsys.readouterr()
    return done.value.code, out.out, out.err


def _no_adapter(_platform):
    raise AssertionError("Nothing may open a session without an approval.")


def test_the_cli_refuses_a_platform_run_without_an_approval(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_parity_connection", lambda key: (SF_CONN, {}, "Work"))
    monkeypatch.setattr(cli, "_parity_adapter", _no_adapter)
    code, out, err = _cli(["--on", "snowflake", "--connection", "profile:work:sf"], capsys)
    assert code == 2 and out == ""
    assert "needs an approval, because it may resume or start a warehouse that bills" in err and "Nothing was sent." in err
    assert "--approve" in err
    monkeypatch.setattr(cli, "_parity_connection", lambda key: (DBX_CONN, {"remote_compute": "never"}, "Work"))
    code, _out, err = _cli(["--on", "databricks", "--connection", "profile:work:dbx"], capsys)
    assert code == 2 and "doesn't allow remote compute" in err
    # A policy mode the app doesn't know is refused the same way, even with --approve.
    monkeypatch.setattr(cli, "_parity_connection", lambda key: (DBX_CONN, {"remote_compute": "sometimes"}, "Work"))
    code, _out, err = _cli(["--on", "databricks", "--connection", "profile:work:dbx", "--approve"], capsys)
    assert code == 2 and "Unknown remote_compute policy" in err and "Nothing was sent." in err


@pytest.mark.parametrize("platform", ["databricks", "snowflake"])
@pytest.mark.parametrize("value", ["it's", "''", "a\\'b", "\\", "end\\", "'; DROP TABLE t; --"])
def test_a_string_reads_back_as_itself_on_each_platform(platform, value):
    # Databricks joins 'a''b' into "ab", so a quote there is \'; Snowflake doubles it. Both escape a backslash.
    import sqlglot
    tokens = sqlglot.tokenize(r.literal_sql(value, "string", platform), read=platform)
    assert [t.text for t in tokens if t.token_type.name == "STRING"] == [value]


@pytest.mark.parametrize("argv, words", [
    (["--on", "snowflake"], "Name the Snowflake connection with --connection"),
    (["--connection", "profile:work:sf"], "go with --on"),
    (["--approve"], "go with --on"),
    (["--on", "snowflake", "--connection", "x", "--dialect", "spark"], "runs the snowflake statements"),
])
def test_the_cli_says_what_a_platform_run_needs(argv, words, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_parity_connection", lambda key: (SF_CONN, {}, "Work"))
    monkeypatch.setattr(cli, "_parity_adapter", _no_adapter)
    code, _out, err = _cli(argv, capsys)
    assert code == 2 and words in err


def test_the_cli_refuses_a_connection_of_another_platform(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_parity_connection", lambda key: (DBX_CONN, {}, "Work"))
    monkeypatch.setattr(cli, "_parity_adapter", _no_adapter)
    code, _out, err = _cli(["--on", "snowflake", "--connection", "x", "--approve"], capsys)
    assert code == 2 and "not Snowflake" in err


def test_the_cli_runs_on_a_fake_snowflake_once_approved(monkeypatch, capsys, tmp_path):
    fake = FakeSnowflake({"WITH": result([col("Q", "fixed", precision=38, scale=6)], [[["3.500000"], ["-3.500000"]]])})
    monkeypatch.setattr(cli, "_parity_connection", lambda key: (SF_CONN, {}, "Work"))
    monkeypatch.setattr(cli, "_parity_adapter", lambda platform: sf_adapter(fake))
    code, out, err = _cli(["--on", "snowflake", "--connection", "profile:work:sf", "--approve", "--case",
                           "int_division", "--out", str(tmp_path)], capsys)
    assert code == 0 and "int_division" in out and "unconfirmed" in out
    assert "Evidence level fake" in out and "can't mark a platform Verified" in out
    assert list(tmp_path.glob("parity-run-*.json"))


def test_the_cli_takes_a_policy_approval_for_databricks(monkeypatch, capsys):
    ws = Warehouse(columns=[{"name": "q", "type_name": "DOUBLE"}], rows=[["3.5"], ["-3.5"]])
    policy = {"remote_compute": "policy", "allowed_remote_engines": ["databricks-sql"]}
    monkeypatch.setattr(cli, "_parity_connection", lambda key: (DBX_CONN, policy, "Work"))
    monkeypatch.setattr(cli, "_parity_adapter", lambda platform: dbx_adapter(ws))
    code, out, _err = _cli(["--on", "databricks", "--connection", "profile:work:dbx", "--case", "int_division"],
                           capsys)
    assert code == 0 and "match" in out and "Evidence level fake" in out
    assert ws.sent() == [r.inline(case("int_division"), "databricks")]
