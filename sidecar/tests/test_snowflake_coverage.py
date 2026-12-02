"""The Snowflake function coverage list: every listed function, operator and statement has one status,
each one marked as running has value checks that pass, and docs/snowflake-functions.md is up to date."""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pytest

from fabric_desktop import snowflake_coverage, snowflake_sql, snowflake_sql_parity

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def rows():
    return snowflake_coverage.coverage()


def test_the_list_has_snowflakes_functions_once_each():
    data = snowflake_coverage.load()
    names = [f["name"] for f in data]
    assert len(names) == len(set(names)) and len(names) > 450
    for name in ("IFF", "DATEADD", "PARSE_JSON", "ARRAY_AGG", "LISTAGG", "HLL", "MERGE", "CREATE STREAM"):
        assert name in names
    assert all(f["group"] for f in data)
    assert all(f.get("probe") for f in data if f["group"] in ("Operators", "Statements"))


def test_every_parity_check_belongs_to_a_listed_function():
    names = {f["name"] for f in snowflake_coverage.load()}
    missing = {snowflake_coverage.case_name(c.function) for c in snowflake_sql_parity.CASES} - names
    assert not missing, f"add these to snowflake_builtins.json: {sorted(missing)}"


def test_every_function_has_one_status(rows):
    assert [r["name"] for r in rows] == [f["name"] for f in snowflake_coverage.load()]
    assert {r["status"] for r in rows} <= set(snowflake_coverage.STATUSES)


def test_every_function_marked_as_running_has_value_checks_that_pass(rows):
    cases: dict[str, list] = {}
    for c in snowflake_sql_parity.CASES:
        cases.setdefault(snowflake_coverage.case_name(c.function), []).append(c)
    for r in (r for r in rows if r["status"] == "runs"):
        assert cases.get(r["name"]), f"{r['name']} is marked as running with no value check"
        for c in cases[r["name"]]:
            assert snowflake_sql_parity.run(c)[0] == "same", c.function


def test_a_refusal_a_difference_and_a_failure_are_told_apart(rows):
    status = {r["name"]: r["status"] for r in rows}
    assert status["IFF"] == "runs"
    assert status["/"] == "runs"  # it stops on a zero divisor, as in Snowflake (SFX-010)
    assert status["SKEW"] == "differs" and status["LATERAL FLATTEN"] == "runs"  # SFD-013; SFX-001 checks
    # a refusal only the run can tell (a stored JSON number with a fraction, SFN-072) is a refusal too
    assert status["TYPEOF"] == "refused" and status["IS_DECIMAL"] == "refused"
    assert status["CREATE STREAM"] == "refused" and status["SEARCH_IP"] == "refused"  # PARSE_IP runs (WR-333)
    assert status["PARSE_IP"] == status["DECOMPRESS_BINARY"] == status["DECOMPRESS_STRING"] == "runs"
    assert status["TO_DECFLOAT"] == "refused" and status["GROUPING"] == "runs"  # SFN-018; probes need groups
    assert status["CONDITIONAL_CHANGE_EVENT"] == "runs" and status["INTERPOLATE_LINEAR"] == "runs"  # SFX-018
    assert status["SOUNDEX_P123"] == "runs" and status["PARSE_XML"] == "refused"  # SFX-015, SFN-017
    assert status["HLL"] == "runs" and status["HLL_ACCUMULATE"] == "refused"  # SFX-014, SFN-016
    assert status["RANDOM"] == "not checked"  # runs, but no check compares its value (random)
    assert status["UUID_STRING"] == "runs"  # a named UUID is the same every time


def test_sqlglot_stopping_while_it_writes_is_a_refusal_not_a_crash():
    translation = snowflake_sql.translate("SELECT TIME()")
    assert not translation.runnable and "runs only in Snowflake" in translation.first_refusal()


def _pinned_duckdb() -> str:
    [pin] = re.findall(r"^duckdb==(\S+)", (ROOT / "sidecar" / "constraints.txt").read_text(encoding="utf-8"), re.M)
    return pin


def test_what_the_docs_say_runs_still_runs(rows):
    page = (ROOT / "docs" / "snowflake-functions.md").read_text(encoding="utf-8")
    documented = {n.replace("\\|", "|") for n in re.findall(r"^\| `([^`]+)` \| Runs \|", page, re.M)}
    assert len(documented) > 90
    now = {r["name"] for r in rows if r["status"] == "runs"}
    assert documented <= now, f"no longer run as Snowflake documents: {sorted(documented - now)}"


def test_the_docs_page_is_up_to_date(rows):
    if duckdb.__version__ != _pinned_duckdb():
        pytest.skip("the page shows the pinned DuckDB's statuses; the next major only has to keep what runs")
    page = (ROOT / "docs" / "snowflake-functions.md").read_text(encoding="utf-8")
    assert page == snowflake_coverage.markdown(rows), (
        "docs/snowflake-functions.md is stale: run `python -m fabric_desktop.snowflake_coverage` in sidecar/ "
        "and commit it")


def test_the_docs_link_the_list():
    assert "snowflake-functions.md" in (ROOT / "docs" / "engines.md").read_text(encoding="utf-8")
    assert re.search(r'=\s*"snowflake-functions\.md"', (ROOT / "zensical.toml").read_text(encoding="utf-8"))


def test_every_function_that_differs_says_why_it_stays(rows):
    differs = {r["name"] for r in rows if r["status"] == "differs"}
    assert differs == set(snowflake_coverage.STAYS), "give Snowflake's value, refuse it by name, or add a STAYS reason"
    for r in rows:
        if r["status"] == "differs":
            assert r["note"].endswith(snowflake_coverage.STAYS[r["name"]] + ".")


@pytest.mark.parametrize("name", ["TO_TIMESTAMP_LTZ", "TRY_TO_TIMESTAMP_LTZ", "CURRENT_TIMESTAMP", "GETDATE",
                                  "LOCALTIMESTAMP", "SYSTIMESTAMP", "SYSDATE"])
def test_the_session_zone_functions_run_with_their_value_checks(rows, name):
    row = next(r for r in rows if r["name"] == name)
    assert row["status"] == "runs", row["note"]


def test_only_random_is_left_not_checked(rows):
    assert [r["name"] for r in rows if r["status"] == "not checked"] == ["RANDOM"]
    assert set(snowflake_coverage.NOT_CHECKED) == {"RANDOM"}


@pytest.mark.parametrize("name", ["CURRENT_USER", "CURRENT_ROLE", "CURRENT_DATABASE", "CURRENT_SCHEMA"])
def test_the_session_names_are_refused_by_name(rows, name):
    row = next(r for r in rows if r["name"] == name)
    assert row["status"] == "refused" and row["note"].startswith(f"{name}: Snowflake account and session")
