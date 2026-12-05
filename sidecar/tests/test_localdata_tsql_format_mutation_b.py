"""Mutation batch 552: localdata/tsql_format.py, re-scored with --kinds all. Each test pins one answer of T-SQL's
FORMAT, PARSE or TRY_PARSE on the local engine that no earlier test checked."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def engine(tmp_path):
    local = LocalData(tmp_path / "app" / "local-data")
    e = local.engine(local.create("Formats")["id"])
    e.execute("CREATE TABLE dbo.s AS SELECT * FROM (VALUES (1, '12')) v(id, t)")
    return e


def one(engine, sql):
    return engine.execute(f"SELECT {sql} AS v", dialect="tsql")["rows"][0][0]


def refused(engine, sql):
    with pytest.raises(ValueError) as caught:
        engine.execute(f"SELECT {sql} AS v", dialect="tsql")
    assert str(caught.value).startswith("This T-SQL can't be run on the local engine: "), str(caught.value)
    return str(caught.value)


@pytest.mark.parametrize("sql, want", [
    ("FORMAT(1.25, '0.0#')", "1.25"),  # the decimals up to the last 0, then the rest
    ("FORMAT(1.20, '0.0#')", "1.2"),
    ("FORMAT(0.5, 'C')", "$0.50"),  # below one isn't below zero
    ("FORMAT(12, '0.')", "12"),  # a point as the last mark is part of the digits
    ("FORMAT(12, '0\\;0')", "1;2"),  # an escaped ';' isn't a second section
    ("FORMAT(12, '\\;0')", ";12"),  # nor at the very start
])
def test_format_gives_dotnets_answer(engine, sql, want):
    assert one(engine, sql) == want


def test_a_comma_right_before_the_point_is_refused_by_name(engine):
    says = refused(engine, "FORMAT(1234567, '#,.00')")
    assert "'#,.00' has a ',' right before the point or the end, which divides by 1,000" in says


def test_scientific_notation_after_a_hash_is_refused_by_name(engine):
    assert "scientific notation (E0, e+0)" in refused(engine, "FORMAT(12, '#E+0')")


@pytest.mark.parametrize("name", ["PARSE", "TRY_PARSE"])
def test_parse_with_no_type_after_as_is_refused_by_name(engine, name):
    says = refused(engine, f"{name}('1' AS)")
    assert says.endswith(f"{name} needs a type after AS, such as INT or DECIMAL(10, 2).")


def test_parse_names_itself_when_the_culture_isnt_carried(engine):
    says = refused(engine, "PARSE('1' AS INT USING 'fr-FR')")
    assert says.startswith("This T-SQL can't be run on the local engine: PARSE: the culture 'fr-FR' isn't carried")


@pytest.mark.parametrize("sql", ["SELECT PARSE('12' AS INT) AS v", "SELECT TRY_PARSE(t AS BIGINT) AS v FROM dbo.s"])
def test_parse_to_an_integer_adds_no_type_note(engine, sql):
    r = engine.execute(sql, dialect="tsql")
    assert r["rows"] == [[12]]
    assert r["translation"]["notes"] == []
