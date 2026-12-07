"""The sensitive data scan (PB-060 part A): patterns, the checks after a match, never a value in
anything it returns, logs or raises, bounded time on long values, and accept never lowering."""

import logging
import time

import polars as pl
import pytest

from fabric_desktop import audit, sensitive_scan as S, server
from fabric_desktop.integrations import capabilities
from fabric_desktop.service import Service

# Values that pass every check, so a leak of any of them is easy to find.
SEEDS = {
    "email": "zq7seed.person@example.org",
    "phone": "+1 (512) 555-0147",
    "us_ssn": "219-09-9999",
    "card": "4111 1111 1111 1111",
    "iban": "GB82 WEST 1234 5698 7654 32",
    "ipv4": "192.168.201.77",
}


def frame_of(value, n=20, column="c"):
    return pl.DataFrame({column: [value] * n})


@pytest.mark.parametrize("pattern,value", sorted(SEEDS.items()))
def test_each_pattern_finds_its_values(pattern, value):
    r = S.scan_column(frame_of(value), "c")
    assert r["found"]["pattern"] == pattern and r["found"]["by"] == "values"
    assert r["found"]["matched"] == 20 and r["found"]["ratio"] == 1.0 and r["sampled"] == 20


@pytest.mark.parametrize("value", [
    "4111 1111 1111 1112",          # fails Luhn
    "GB82 WEST 1234 5698 7654 33",  # fails mod-97
    "000-12-3456", "666-12-3456", "912-12-3456", "123-00-4567", "123-45-0000",  # numbers the SSA never issues
    "300.1.1.1",                     # not an IPv4 address
    "5125550147",                    # digits only: an id, not a phone
    "123456789",                     # SSN without dashes isn't trusted
    "not an email@", "plain text",
])
def test_values_that_only_look_right_are_not_suggested(value):
    assert S.scan_column(frame_of(value), "c")["found"] is None


def test_numbers_that_happen_to_pass_luhn_stay_under_the_threshold():
    ids = pl.DataFrame({"c": [str(4000000000000000 + i) for i in range(1000)]})
    assert S.scan_column(ids, "c")["found"] is None  # about 1 in 10 passes Luhn


def test_the_threshold_counts_non_empty_values_only():
    vals = [SEEDS["email"]] * 8 + ["nope"] * 2 + [None] * 50 + [""] * 10
    r = S.scan_column(pl.DataFrame({"c": vals}), "c")
    assert r["sampled"] == 10 and r["found"]["ratio"] == 0.8
    r = S.scan_column(pl.DataFrame({"c": [SEEDS["email"]] * 7 + ["nope"] * 3}), "c")
    assert r["found"] is None


@pytest.mark.parametrize("column,marker,cls", [
    ("email", "pii", "confidential"), ("customerEmail", "pii", "confidential"), ("tax_id", "pii", "restricted"),
    ("SSN", "pii", "restricted"), ("date_of_birth", "pii", "confidential"), ("ip_address", "pii", "confidential"),
    ("card_number", "pci", "restricted"), ("patient_id", "phi", "restricted"), ("email_address", "pii", "confidential"),
])
def test_column_names_suggest_when_values_dont(column, marker, cls):
    r = S.scan_column(frame_of("x", column=column), column)
    assert (r["found"]["marker"], r["found"]["classification"], r["found"]["by"]) == (marker, cls, "name")


@pytest.mark.parametrize("column", ["segment", "zip", "shipping", "description", "tipping_point", "recipient"])
def test_plain_column_names_suggest_nothing(column):
    assert S.scan_column(frame_of("x", column=column), column)["found"] is None


def test_values_win_over_the_name():
    r = S.scan_column(frame_of(SEEDS["card"], column="email"), "email")
    assert r["found"]["pattern"] == "card"


def test_numbers_dates_and_nested_columns_scan_without_failing():
    df = pl.DataFrame({"n": [1, 2], "d": [None, None], "l": [[1], [2]], "s": [{"a": 1}, {"a": 2}],
                       "b": [b"x", b"y"]})
    out = {r["column"]: r for r in S.scan(df, ["n", "d", "l", "s", "b", "missing"])}
    assert set(out) == {"n", "d", "l", "s", "b"}
    assert all(r["found"] is None and "problem" not in r for r in out.values())


def _everything(obj):
    return repr(obj)


def test_no_value_is_in_what_the_scan_returns():
    df = pl.DataFrame({k: [v] * 5 for k, v in SEEDS.items()})
    text = _everything(S.scan(df, df.columns))
    for v in SEEDS.values():
        assert v not in text and v.replace(" ", "") not in text


def test_a_failing_column_names_the_column_and_kind_but_never_the_value(monkeypatch, caplog):
    secret = SEEDS["us_ssn"]

    def boom(values, p):
        raise ValueError(f"could not convert {secret!r} to a number")

    monkeypatch.setattr(S, "_matched", boom)
    caplog.set_level(logging.DEBUG)
    [r] = S.scan(frame_of(secret), ["c"])
    assert r["problem"] == "Couldn't scan column c (ValueError)."
    with pytest.raises(S.ScanError) as err:
        S.scan_column(frame_of(secret), "c")
    assert secret not in str(err.value) and err.value.__cause__ is None and err.value.__context__ is not None
    assert err.value.__suppress_context__
    assert secret not in caplog.text and secret not in repr(r)


def test_long_values_are_cut_and_scanning_stays_linear():
    """100,000 long values that almost match: cut to 256 characters and matched in linear time."""
    nasty = ["a" * 5000 + "@" + "b." * 4000, "1-" * 3000 + "x", "+1 " + "9" * 10000 + "z", "AB12" + "C" * 9000 + "!"]
    df = pl.DataFrame({"c": [nasty[i % 4] for i in range(100_000)]})
    start = time.thread_time()
    r = S.scan_column(df, "c")
    assert time.thread_time() - start < 10
    assert r["found"] is None and r["sampled"] == 100_000


def test_patterns_have_no_nested_repetition():
    for p in S.PATTERNS:
        assert p.regex.startswith("^") and p.regex.endswith("$"), p.id
        assert ")*" not in p.regex and ")+" not in p.regex and ")?" not in p.regex and "){" not in p.regex, p.id


@pytest.mark.parametrize("rows", [0, -1, 100_001, "lots", None])
def test_the_sample_size_is_bounded(rows):
    with pytest.raises(ValueError):
        S.sample_rows(rows)


def test_stricter_never_lowers():
    assert S.stricter("restricted", "confidential") == "restricted"
    assert S.stricter("", "internal") == "internal"
    assert S.stricter("public", "confidential") == "confidential"


# --------------------------------------------------------------------------- the engine calls


@pytest.fixture
def svc(tmp_path):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "crm"), "3")
    assert [r["status"] for r in s.meta_run()] == ["ok"] * 6
    s.platform_save_domain({"name": "Sales"})
    s.mesh_set_project({"domain": "sales"})
    return s


def test_the_scan_finds_the_email_column_and_reads_only_the_sample(svc):
    out = svc.mesh_scan_sensitive("silver.customers", sample_rows=3)
    assert out["rows_read"] == 3 and out["rows_asked"] == 3 and out["problem"] is None
    cols = {r["column"]: r for r in out["columns"]}
    assert "_run_id" not in cols and set(cols) >= {"customer_id", "email", "name"}
    assert cols["email"]["found"]["pattern"] == "email" and cols["email"]["found"]["by"] == "values"
    assert cols["customer_id"]["found"] is None
    assert out["found"] == sum(1 for r in out["columns"] if r["found"])
    assert "@example.com" not in repr(out)


def test_a_scan_before_the_first_run_says_so(svc):
    svc.meta_set_environment("test", target="local")
    out = svc.mesh_scan_sensitive("silver.customers", env="test")
    assert out["rows_read"] == 0 and "no table in Test" in out["reason"]


@pytest.mark.parametrize("kwargs,error", [
    ({"name": "nope"}, LookupError), ({"name": "silver.customers", "env": "qa"}, ValueError),
    ({"name": "silver.customers", "sample_rows": 0}, ValueError),
])
def test_scan_refuses_bad_input(svc, kwargs, error):
    with pytest.raises(error):
        svc.mesh_scan_sensitive(**kwargs)


def test_accept_adds_the_marker_and_raises_but_never_lowers(svc):
    svc.mesh_save_about("silver.customers", {"classification": "restricted", "tags": "finance"}, "email")
    about = svc.mesh_accept_sensitive("silver.customers", [
        {"column": "email", "marker": "pii", "classification": "confidential"},
        {"column": "name", "marker": "pii", "classification": "confidential"}])
    cols = {c["name"]: c for c in about["columns"]}
    assert cols["email"]["classification"] == "restricted", "accept never lowers a classification"
    assert cols["name"]["classification"] == "confidential"
    scan = {r["column"]: r for r in svc.mesh_scan_sensitive("silver.customers")["columns"]}
    assert scan["email"]["markers"] == ["pii"] and scan["email"]["already"]
    saved = svc._catalog().call("enrichment", project="crm")
    assert sorted(saved["crm:silver.customers#email"]["tags"]) == ["finance", "pii"]


@pytest.mark.parametrize("item,error", [
    ({"column": "nope", "marker": "pii", "classification": "confidential"}, LookupError),
    ({"column": "email", "marker": "secret", "classification": "confidential"}, ValueError),
    ({"column": "email", "marker": "pii", "classification": "top"}, ValueError),
])
def test_accept_refuses_bad_input_and_saves_nothing(svc, item, error):
    good = {"column": "name", "marker": "pii", "classification": "confidential"}
    with pytest.raises(error):
        svc.mesh_accept_sensitive("silver.customers", [good, item])
    assert "crm:silver.customers#name" not in svc._catalog().call("enrichment", project="crm")


def test_accept_needs_a_column(svc):
    with pytest.raises(ValueError):
        svc.mesh_accept_sensitive("silver.customers", [])


def test_scan_and_accept_are_audited_and_not_offered_to_tools():
    assert {"mesh_scan_sensitive", "mesh_accept_sensitive"} <= server.METHODS, "the About card calls them"
    assert "mesh_scan_sensitive" not in audit.READ_ONLY and "mesh_accept_sensitive" not in audit.READ_ONLY
    assert audit.target({"name": "silver.customers", "env": "dev", "sample_rows": 10000}) == {
        "name": "silver.customers", "env": "dev", "sample_rows": 10000}
    text = repr([c.__dict__ for c in capabilities.CAPABILITIES]) if hasattr(capabilities, "CAPABILITIES") \
        else open(capabilities.__file__, encoding="utf-8").read()
    assert "sensitive" not in text
