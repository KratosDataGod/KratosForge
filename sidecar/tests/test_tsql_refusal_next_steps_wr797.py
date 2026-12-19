"""WR-797: refusals that say what to do next. SYSDATETIMEOFFSET names SYSUTCDATETIME(), FORMAT with more than 38
decimal places asks for 38 or fewer, and a Windows time zone written in other letter cases names the spelling the
local engine reads (whether a Fabric Warehouse matches other cases waits on a live check, so it isn't guessed)."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    yield local.engine(local.create("Next steps")["id"])
    local.close_all()


def refused(engine, sql):
    with pytest.raises(ValueError) as caught:
        engine.execute(sql, dialect="tsql")
    return str(caught.value)


@pytest.mark.parametrize("sql", ["SELECT SYSDATETIMEOFFSET()", "SELECT CAST(SYSDATETIMEOFFSET() AS VARCHAR(40))"])
def test_sysdatetimeoffset_names_what_to_use(engine, sql):
    assert ("A warehouse's clock is UTC, so use SYSUTCDATETIME() instead, which gives the same time without the "
            "offset.") in refused(engine, sql)


@pytest.mark.parametrize("sql", ["SELECT FORMAT(5, 'N39')", "SELECT FORMAT(5, 'F99')"])
def test_format_past_38_places_asks_for_fewer(engine, sql):
    assert refused(engine, sql).endswith("at most 38 decimal places. Ask for 38 or fewer.")


@pytest.mark.parametrize("zone, spelled", [("pacific standard time", "Pacific Standard Time"),
                                           ("PACIFIC STANDARD TIME", "Pacific Standard Time"), ("utc", "UTC")])
def test_a_zone_in_other_letter_cases_names_its_spelling(engine, zone, spelled):
    message = refused(engine, f"SELECT CAST(CAST('2024-06-01 12:00' AS DATETIME2(0)) AT TIME ZONE '{zone}' AS VARCHAR(40))")
    assert f"the time zone '{zone}' isn't read here" in message and f"Write '{spelled}'" in message


def test_an_unknown_zone_still_lists_the_zones(engine):
    assert "AT TIME ZONE takes a Windows time zone name" in refused(
        engine, "SELECT CAST(CAST('2024-06-01 12:00' AS DATETIME2(0)) AT TIME ZONE 'Mars Time' AS VARCHAR(40))")
