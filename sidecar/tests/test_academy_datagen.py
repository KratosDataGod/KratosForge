"""ACP-06: the Academy enterprise dataset generator. Every industry builds; the same seed gives the same data;
planted problems are where the manifest says, at the counts row numbers fix; values are plainly synthetic;
bad input is refused before anything is made."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop.academy import datagen


@pytest.fixture
def con():
    c = duckdb.connect()
    yield c
    c.close()


def _problems(m):
    return {p["kind"]: p["rows"] for p in m["problems"]}


@pytest.mark.parametrize("industry", list(datagen.INDUSTRIES))
def test_every_industry_builds_with_every_problem(con, industry):
    m = datagen.generate(con, industry, "S", seed=7)
    assert m["industry"] == industry and m["labels"]["party"] == datagen.INDUSTRIES[industry]["party"]
    assert set(m["tables"]) == set(datagen.TABLES) and all(m["tables"].values())
    found = _problems(m)
    assert list(found) == list(datagen.PROBLEMS)
    assert all(found[k] > 0 for k in datagen.PROBLEMS)


def test_counts_fixed_by_row_number_are_exact(con):
    m = datagen.generate(con, "retail", 1000, seed=3)
    n, parties = 1000, 50
    found = _problems(m)
    assert m["tables"]["transactions"] == n + n // 97
    assert m["tables"]["parties"] == parties + parties // 5 + parties // 11
    assert found["duplicates"] == n // 97
    assert found["invalid_keys"] == n // 151
    assert found["orphans"] == n // 173
    assert found["late_arriving"] == n // 89
    assert found["scd_history"] == parties // 5
    assert found["inconsistent_sources"] == parties // 11
    assert found["missing_values"] == parties // 37 + n // 211
    assert found["currencies"] == len(datagen.REGIONS)
    assert m["tables"]["fx_rates"] == 365 * len(datagen.REGIONS)


def test_same_seed_same_data_and_another_seed_differs(con):
    datagen.generate(con, "logistics", "S", seed=11)
    first = datagen.fingerprint(con, "logistics")
    datagen.generate(con, "logistics", "S", seed=11)
    assert datagen.fingerprint(con, "logistics") == first
    datagen.generate(con, "logistics", "S", seed=12)
    assert datagen.fingerprint(con, "logistics") != first


def test_schema_drift_and_time_zones_are_what_the_manifest_says(con):
    found = _problems(datagen.generate(con, "healthcare", "S"))
    before = con.execute("SELECT count(*) FROM healthcare.transactions WHERE event_utc < "
                         f"TIMESTAMP '2025-01-01' + INTERVAL {datagen.DRIFT_DAY} DAY").fetchone()[0]
    assert found["schema_drift"] == before
    assert con.execute("SELECT count(*) FROM healthcare.transactions WHERE event_utc >= "
                       f"TIMESTAMP '2025-01-01' + INTERVAL {datagen.DRIFT_DAY} DAY AND channel IS NULL").fetchone()[0] == 0
    offsets = {r[0] for r in con.execute("SELECT DISTINCT right(event_local, 6) FROM healthcare.transactions "
                                         "WHERE regexp_matches(event_local, '[+-][0-9]{2}:[0-9]{2}$')").fetchall()}
    assert offsets == {r[2] for r in datagen.REGIONS}


def test_scd_versions_close_where_the_next_begins(con):
    datagen.generate(con, "insurance", "S")
    gaps = con.execute("""SELECT count(*) FROM insurance.parties o JOIN insurance.parties c
                          ON o.party_key = c.party_key AND c.is_current AND c.source_system = 'erp'
                          WHERE NOT o.is_current AND o.valid_to <> c.valid_from""").fetchone()[0]
    assert gaps == 0
    changed = con.execute("""SELECT count(*) FROM insurance.parties o JOIN insurance.parties c
                             ON o.party_key = c.party_key AND c.is_current AND c.source_system = 'erp'
                             WHERE NOT o.is_current AND o.region IS NOT DISTINCT FROM c.region""").fetchone()[0]
    assert changed == 0


def test_sensitive_values_are_plainly_synthetic(con):
    datagen.generate(con, "financial_services", "S")
    bad = con.execute("""SELECT count(*) FROM financial_services.parties
                         WHERE NOT email LIKE '%@example.com' OR NOT tax_id LIKE 'SYN-%'
                            OR NOT name ILIKE '%synthetic%'""").fetchone()[0]
    assert bad == 0


def test_regenerating_replaces_and_other_schemas_are_untouched(con):
    con.execute("CREATE TABLE main.keep AS SELECT 1 AS x")
    datagen.generate(con, "education", 2000)
    m = datagen.generate(con, "education", 500)
    assert m["tables"]["transactions"] == 500 + 500 // 97
    assert con.execute("SELECT x FROM main.keep").fetchone()[0] == 1


@pytest.mark.parametrize("kwargs, words", [
    ({"industry": "mining"}, "industry is one of"),
    ({"industry": "retail", "scale": "XL"}, "scale is one of"),
    ({"industry": "retail", "scale": 99}, "100 to"),
    ({"industry": "retail", "scale": datagen.MAX_CUSTOM + 1}, "100 to"),
    ({"industry": "retail", "scale": True}, "scale is S, M, L"),
])
def test_bad_input_is_refused_before_anything_is_made(con, kwargs, words):
    with pytest.raises(ValueError, match=words):
        datagen.generate(con, **kwargs)
    assert con.execute("SELECT count(*) FROM duckdb_tables() WHERE schema_name <> 'main'").fetchone()[0] == 0


def test_manifest_and_fingerprint_refuse_unknown_industries(con):
    with pytest.raises(ValueError):
        datagen.manifest(con, "mining", "S", 7)
    with pytest.raises(ValueError):
        datagen.fingerprint(con, "mining")
