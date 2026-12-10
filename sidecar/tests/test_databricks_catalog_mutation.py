"""Kill tests for engines/databricks_catalog.py (mutation testing batch 634).

Each test pins a limit, a refusal, a field or a fallback the module's other tests left open."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest

from fabric_desktop.engines import databricks_catalog as uc
from fabric_desktop.engines.databricks_auth import DatabricksAuthError
from fabric_desktop.engines.databricks_discovery import OddReply
from fabric_desktop.engines.databricks_sql import DatabricksError
from tests.test_databricks_catalog import HOST


class Stub:
    """A client for Browser: answers each GET from ``answer(path, params)`` and records it."""

    host = HOST

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[str, Any]] = []

    def get(self, path: str, params: Any = None) -> Any:
        self.calls.append((path, params))
        return self.answer(path, params)


def volume_stub(files: list[Any], volume: dict[str, Any] | None = None, **listing: Any) -> Stub:
    def answer(path: str, params: Any) -> Any:
        if path.startswith(uc.DIRECTORIES):
            return {"contents": files} | listing
        return {"name": "landing", "owner": "o"} if volume is None else volume
    return Stub(answer)


def volume(stub: Stub) -> dict[str, Any]:
    return uc.Browser(stub).volume("main", "sales", "landing")


# ---- names

def test_a_name_of_exactly_255_characters_is_allowed():
    assert uc.check_part("a" * 255, "table") == "a" * 255
    with pytest.raises(uc.BadName, match="longer than 255"):
        uc.check_part("a" * 256, "table")


def test_split_name_refuses_what_isnt_text_and_an_unclosed_backtick():
    with pytest.raises(uc.BadName, match="A name is text, like main.default.orders. Give the name as text."):
        uc.split_name(5)  # type: ignore[arg-type]
    with pytest.raises(uc.BadName, match="has a backtick that isn't closed"):
        uc.split_name("main.`default")


def test_a_full_name_cant_be_changed_once_checked():
    full = uc.FullName("main", "default", "t")
    with pytest.raises(dataclasses.FrozenInstanceError):
        full.name = "x/y"  # type: ignore[misc]


# ---- the browser

def test_a_cap_of_one_is_allowed():
    assert uc.Browser(Stub(lambda p, q: {}), cap=1).cap == 1


@pytest.mark.parametrize("path, key, most", [(uc.CATALOGS, "catalogs", 1000), (uc.SCHEMAS, "schemas", 1000),
                                             (uc.VOLUMES, "volumes", 10_000)])
def test_a_large_cap_asks_for_no_more_than_each_api_allows(path, key, most):
    stub = Stub(lambda p, q: {key: []})
    uc.Browser(stub, cap=50_000)._list(path, key, {})
    assert stub.calls == [(path, {"max_results": str(most)})]


def test_a_page_whose_items_arent_a_list_is_an_odd_reply_named_for_its_list():
    result = uc.Browser(Stub(lambda p, q: {"catalogs": {"a": 1}})).catalogs()
    assert not result["ok"] and result["signed_in"] is True and result["status"] is None
    assert "(the catalogs in a page aren't a list)" in result["error"]


def test_a_value_of_the_wrong_type_says_so_in_general_words():
    def read() -> Any:
        raise TypeError("secret detail")

    result = uc.Browser(Stub(lambda p, q: {}))._read("x", read)
    assert result["error"] == ("Databricks answered in a shape KratosForge doesn't know (a value isn't the type the "
                               "API documents). Try again, or check it in Catalog Explorer in Databricks.")
    assert result["signed_in"] is True


def test_each_way_a_read_fails_says_whether_the_person_is_signed_in():
    b = uc.Browser(Stub(lambda p, q: {}))

    def raises(exc: Exception) -> Any:
        def read() -> Any:
            raise exc
        return read

    assert b._read("x", raises(uc.BadName("bad")))["signed_in"] is True
    signed_out = b._read("x", raises(DatabricksAuthError("no")))
    assert signed_out["ok"] is False and signed_out["signed_in"] is False and signed_out["error"] == "no"
    assert b._read("x", raises(OddReply("odd")))["signed_in"] is True
    ok = b._read("x", lambda: ([], False))
    assert ok["ok"] is True and ok["signed_in"] is True and ok["truncated"] is False and ok["note"] == ""
    refused = b._read("x", raises(DatabricksError("no", status=403)))
    assert refused["signed_in"] is True and refused["status"] == 403


def test_a_tables_columns_are_never_cut_and_its_location_keeps_2000_characters():
    detail = {"name": "t", "table_type": "MANAGED", "columns": [], "storage_location": "s" * 2000}
    result = uc.Browser(Stub(lambda p, q: detail)).columns("main.default.t")
    assert result["truncated"] is False and result["value"]["location"] == "s" * 2000
    detail["storage_location"] = "s" * 2001
    assert uc.Browser(Stub(lambda p, q: detail)).columns("main.default.t")["value"]["location"] == "s" * 1999 + "…"


def test_a_tables_columns_that_arent_a_list_are_an_odd_reply():
    result = uc.Browser(Stub(lambda p, q: {"name": "t", "columns": {"a": 1}})).columns("main.default.t")
    assert not result["ok"] and "(the columns aren't a list)" in result["error"]


# ---- a volume

def test_a_volumes_files_that_arent_a_list_are_an_odd_reply():
    result = volume(volume_stub({"a": 1}))  # type: ignore[arg-type]
    assert not result["ok"] and "(the volume's files aren't a list)" in result["error"]


def test_a_volume_asks_for_200_files_and_shows_200():
    files = [{"name": f"f{i:03}", "file_size": 1} for i in range(201)]
    stub = volume_stub(files)
    result = volume(stub)
    assert stub.calls[1][1] == {"page_size": "200"}
    assert len(result["value"]["files"]) == 200 and result["truncated"] is True


def test_exactly_200_files_and_no_next_page_is_the_whole_top():
    result = volume(volume_stub([{"name": f"f{i:03}", "file_size": 1} for i in range(200)]))
    assert len(result["value"]["files"]) == 200 and result["truncated"] is False


def test_a_file_without_a_name_is_named_by_the_last_part_of_its_path_and_an_empty_file_has_size_0():
    result = volume(volume_stub([{"path": "/Volumes/main/sales/landing/in/a.csv", "file_size": 0},
                                 {"name": "b.csv", "path": "/elsewhere/z.csv", "file_size": 1},
                                 {"file_size": 2}]))
    assert [(f["name"], f["size"]) for f in result["value"]["files"]] == [("", 2), ("a.csv", 0), ("b.csv", 1)]


def test_a_volume_without_a_name_in_the_reply_is_named_as_asked_and_its_location_keeps_2000_characters():
    v = volume(volume_stub([], {"owner": "o", "storage_location": "s" * 2000}))["value"]
    assert v["name"] == "landing" and v["location"] == "s" * 2000
    v = volume(volume_stub([], {"owner": "o", "storage_location": "s" * 2001}))["value"]
    assert v["location"] == "s" * 1999 + "…"
    v = volume(volume_stub([], {"name": "Landing", "owner": "o"}))["value"]
    assert v["name"] == "Landing"


# ---- times

def test_the_first_millisecond_after_the_epoch_is_a_time():
    assert uc._when(1) == "1970-01-01T00:00:00Z"
    assert uc._when(0) == ""

