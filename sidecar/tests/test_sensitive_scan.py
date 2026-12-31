"""The sensitive data scan (PB-060 part A): patterns, the checks after a match, never a value in
anything it returns, logs or raises, bounded time on long values, and accept never lowering."""

import logging
import time
import types

import polars as pl
import pytest

from fabric_desktop import audit, sensitive_scan as S, server
from fabric_desktop.integrations import capabilities
from fabric_desktop.service import Service
from tests.cpu_time import gc_paused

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
    "300.1.1.1", "256.1.1.1",        # not IPv4 addresses
    "411111111117",                  # passes Luhn, but 12 digits is too short for a card
    "GB23WEST111111111111111111111111111",  # good check digits, but longer than any IBAN
    "5125550147",                    # digits only: an id, not a phone
    "123456789",                     # SSN without dashes isn't trusted
    "not an email@", "plain text",
])
def test_values_that_only_look_right_are_not_suggested(value):
    assert S.scan_column(frame_of(value), "c")["found"] is None


@pytest.mark.parametrize("value", ["5555555555554444", "378282246310005", "6011 0009 9013 9424"])
def test_cards_with_doubled_digits_over_four_pass_luhn(value):
    assert S.scan_column(frame_of(value), "c")["found"]["pattern"] == "card"


def test_luhn_takes_13_to_19_digits():
    assert S.luhn("4222222222222") and not S.luhn("411111111117") and S.luhn("0" * 19) and not S.luhn("0" * 20)


def test_spaces_around_a_value_dont_hide_it():
    assert S.scan_column(frame_of(f"  {SEEDS['email']}  "), "c")["found"]["pattern"] == "email"


def test_a_value_longer_than_the_cap_is_matched_only_as_cut():
    long_email = "a" * 64 + "@" + "b" * 190 + ".com"  # 259 characters: an email uncut, not once cut to 256
    assert S.scan_column(frame_of(long_email), "c")["found"] is None


def test_the_pattern_most_values_match_wins():
    vals = [SEEDS["email"]] + [SEEDS["ipv4"]] * 9
    assert S.scan_column(pl.DataFrame({"c": vals}), "c")["found"]["pattern"] == "ipv4"
    assert S.scan_column(pl.DataFrame({"c": vals[::-1][:1] + [SEEDS["email"]] * 9}), "c")["found"]["pattern"] == "email"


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
    if column == "ip_address":
        assert r["found"]["label"] == "IP address in the name", "an IP address, not a postal one"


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
    assert r["problem"] == "Couldn't scan c (ValueError). Try Scan again."
    with pytest.raises(S.ScanError) as err:
        S.scan_column(frame_of(secret), "c")
    assert secret not in str(err.value) and err.value.__cause__ is None and err.value.__context__ is not None
    assert err.value.__suppress_context__
    assert secret not in caplog.text and secret not in repr(r)


def test_long_values_are_cut_and_scanning_stays_linear():
    """100,000 long values that almost match: cut to 256 characters and matched in linear time."""
    nasty = ["a" * 5000 + "@" + "b." * 4000, "1-" * 3000 + "x", "+1 " + "9" * 10000 + "z", "AB12" + "C" * 9000 + "!"]
    df = pl.DataFrame({"c": [nasty[i % 4] for i in range(100_000)]})
    with gc_paused():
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
    assert svc.meta_preview("silver.customers")["total"] > 1
    assert svc.mesh_scan_sensitive("silver.customers", sample_rows=1)["rows_read"] == 1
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


@pytest.mark.parametrize("kwargs,error,text", [
    ({"name": "nope"}, LookupError, "isn't an entity"),
    ({"name": "silver.customers", "env": "qa"}, ValueError, "environment must be one of"),
    ({"name": "silver.customers", "sample_rows": 0}, ValueError, "rows must be a whole number"),
])
def test_scan_refuses_bad_input(svc, kwargs, error, text):
    with pytest.raises(error, match=text):
        svc.mesh_scan_sensitive(**kwargs)


def test_a_sample_that_cant_be_read_names_the_kind_of_error_only(svc, monkeypatch, caplog):
    secret = SEEDS["card"]

    class Broken:
        def head(self, n):
            return self

        def collect(self):
            raise ValueError(f"could not parse {secret!r}")

    store = svc._store(svc._project(), "dev")
    monkeypatch.setattr(type(store), "scan", lambda self, *a: Broken())
    monkeypatch.setattr(svc, "_store", lambda *a, **k: store)
    caplog.set_level(logging.DEBUG)
    with pytest.raises(RuntimeError) as err:
        svc.mesh_scan_sensitive("silver.customers")
    assert str(err.value) == ("Couldn't read a sample of silver.customers (ValueError). "
                              "Check its Dev table opens in Data, then scan again.")
    assert err.value.__suppress_context__ and secret not in caplog.text


def test_already_needs_both_the_marker_and_a_classification_as_strict(svc):
    def scan():
        out = svc.mesh_scan_sensitive("silver.customers")
        return out, {r["column"]: r for r in out["columns"]}["email"]

    out, email = scan()
    assert not email["already"] and out["found"] >= 1
    first = out["found"]
    svc.mesh_save_about("silver.customers", {"tags": "pii", "classification": "internal"}, "email")
    out, email = scan()
    assert email["markers"] == ["pii"] and not email["already"], "marked, but less strict than suggested"
    svc.mesh_save_about("silver.customers", {"tags": "finance", "classification": "restricted"}, "email")
    out, email = scan()
    assert not email["already"], "strict enough, but not marked"
    svc.mesh_save_about("silver.customers", {"tags": "pii", "classification": "restricted"}, "email")
    out, email = scan()
    assert email["already"] and out["found"] == first - 1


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


@pytest.mark.parametrize("columns", [[], [{"column": "email", "marker": "pii", "classification": "internal"}] * 2001])
def test_accept_needs_one_to_2000_columns(svc, columns):
    with pytest.raises(ValueError, match="Pick at least one column"):
        svc.mesh_accept_sensitive("silver.customers", columns)


def test_accept_with_an_unreadable_catalog_saves_nothing(svc, monkeypatch):
    svc.mesh_save_about("silver.customers", {"tags": "finance"}, "email")
    cat = svc._catalog()
    real = cat.call

    def call(op, **kw):
        if op == "enrichment":
            raise ConnectionError("The platform couldn't be reached")
        return real(op, **kw)

    monkeypatch.setattr(cat, "call", call)
    monkeypatch.setattr(svc, "_catalog", lambda: cat)
    with pytest.raises(RuntimeError, match="couldn't be reached"):
        svc.mesh_accept_sensitive("silver.customers", [{"column": "email", "marker": "pii", "classification": "confidential"}])
    monkeypatch.setattr(cat, "call", real)
    assert real("enrichment", project="crm")["crm:silver.customers#email"]["tags"] == ["finance"], "tags weren't rebuilt"


def test_markers_come_from_tags_and_the_entity_files_flags():
    from fabric_desktop.central.service import PlatformMixin
    e = types.SimpleNamespace(spec={"catalog": {"columns": {"dx": {"phi": True}, "ssn": {"pii": True, "tags": ["Finance"]}}}})
    saved = {"p:t#notes": {"tags": ["PCI", "other"]}}
    assert PlatformMixin._column_markers(e, saved, "p:t", "dx") == ["phi"]
    assert PlatformMixin._column_markers(e, saved, "p:t", "ssn") == ["pii"]
    assert PlatformMixin._column_markers(e, saved, "p:t", "notes") == ["pci"]


def test_scan_and_accept_are_audited_and_not_offered_to_tools():
    assert {"mesh_scan_sensitive", "mesh_accept_sensitive"} <= server.METHODS, "the About card calls them"
    assert "mesh_scan_sensitive" not in audit.READ_ONLY and "mesh_accept_sensitive" not in audit.READ_ONLY
    assert audit.target({"name": "silver.customers", "env": "dev", "sample_rows": 10000}) == {
        "name": "silver.customers", "env": "dev", "sample_rows": 10000}
    text = repr([c.__dict__ for c in capabilities.CAPABILITIES]) if hasattr(capabilities, "CAPABILITIES") \
        else open(capabilities.__file__, encoding="utf-8").read()
    assert "sensitive" not in text
