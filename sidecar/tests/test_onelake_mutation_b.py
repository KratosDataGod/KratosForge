"""OneLake names, ids, listings, uploads and refusals that the batch 595 mutation run showed no test
in its set pinned (docs/quality/mutation/batch-595.md). A fake HTTP session: nothing leaves this PC."""

from __future__ import annotations

import pytest
import requests

from fabric_desktop import onelake


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self.content = b""

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


class Session:
    """Answers each call with the next of ``answers`` (a Resp, or an exception to raise), and records it."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def _next(self, call):
        self.calls.append(call)
        answer = self.answers.pop(0) if self.answers else Resp(200)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def get(self, url, params=None, headers=None, timeout=None):
        return self._next(("GET", url, dict(params or {}), timeout))

    def request(self, method, url, params=None, data=None, headers=None, timeout=None):
        return self._next((method, url, dict(params or {}), timeout))


def _store(session, sleeps=None):
    return onelake.FileStore(lambda: "t", session=session, sleep=(sleeps.append if sleeps is not None else lambda s: None))


@pytest.mark.parametrize("name", ["", "a#b", "a?b", " a", "a ", ".", ".."])
def test_a_name_fabric_doesnt_allow_is_refused(name):
    with pytest.raises(ValueError, match="^Invalid table name"):
        onelake.check_name("table", name)


def test_a_name_with_an_inner_space_or_dot_is_kept():
    assert onelake.check_name("table", "my table.v2") == "my table.v2"


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b", "a b"])
def test_an_id_that_would_change_the_address_is_refused(bad):
    with pytest.raises(ValueError, match="^Invalid workspace id"):
        onelake.lakehouse_root(bad, "lh")
    with pytest.raises(ValueError, match="^Invalid lakehouse id"):
        onelake.lakehouse_root("ws", bad)


def test_a_workspace_root_is_its_container():
    assert onelake.workspace_root("ws-1") == "abfss://ws-1@onelake.dfs.fabric.microsoft.com"
    with pytest.raises(ValueError, match="workspace id"):
        onelake.workspace_root("a/b")


def test_throttling_says_to_wait():
    err = onelake._onelake_error(Resp(429), "list Files")
    assert str(err) == "OneLake didn't list Files (429). OneLake is limiting requests. Try again in a few minutes."


@pytest.mark.parametrize("body", [{"schemas": [{"name": "dbo"}, "x"]}, {"schemas": [{"name": "dbo"}, {"name": ""}]},
                                  {"schemas": [{"name": 3}]}, {"schemas": [{}]}])
def test_a_schema_listing_that_isnt_names_is_refused(body):
    catalog = onelake.TableCatalog(lambda: "t", session=Session(Resp(200, body)), sleep=lambda s: None)
    with pytest.raises(onelake.OneLakeBadReply):
        catalog.list_schemas("ws", "lh")


def test_a_schema_listing_of_names_is_read():
    catalog = onelake.TableCatalog(lambda: "t", session=Session(Resp(200, {"schemas": [{"name": "dbo"}]})),
                                   sleep=lambda s: None)
    assert catalog.list_schemas("ws", "lh") == ["dbo"]


def _listing(*paths):
    return Resp(200, {"paths": list(paths)})


def test_a_listed_file_without_a_length_is_size_zero_and_19_digits_are_fine():
    store = _store(Session(_listing({"name": "lh/Files/a.csv"}, {"name": "lh/Files/b.csv", "contentLength": "9" * 19})))
    sizes = {e["name"]: e["size"] for e in store.list("ws", "lh")}
    assert sizes == {"a.csv": 0, "b.csv": int("9" * 19)}


@pytest.mark.parametrize("entry", [{"name": "lh/Files/a", "contentLength": "1" * 20},
                                   {"name": "lh/Files/a", "contentLength": "1e3"},
                                   {"name": "lh/Files/a", "contentLength": "-1"},
                                   {"name": "no-slash", "contentLength": "1"},
                                   {"name": 7, "contentLength": "1"}])
def test_an_odd_listed_entry_is_refused(entry):
    with pytest.raises(onelake.OneLakeBadReply, match="^OneLake didn't list Files because"):
        _store(Session(_listing(entry))).list("ws", "lh")


def test_a_probe_of_the_lakehouse_root_is_allowed():
    session = Session(Resp(200, {"paths": []}))
    status, _ = _store(session).probe("ws", "lh", "")
    assert status == 200
    assert session.calls[0][2]["directory"] == "lh/"


def test_the_dropped_upload_messages_say_what_happened_to_the_file():
    replace = onelake._upload_dropped("Files/a.csv", "replace")
    other = onelake._upload_dropped("Files/a.csv", "write")
    assert isinstance(replace, onelake.UploadDropped) and isinstance(other, onelake.UploadDropped)
    assert "may have its old content or its new one" in str(replace)
    assert "Files/a.csv wasn't changed" in str(other) and "may have" not in str(other)


def test_a_create_whose_connection_keeps_dropping_is_sent_four_times_then_cleaned_up():
    drop = requests.ConnectionError("pool reset")
    session = Session(drop, drop, drop, drop, Resp(200))   # the four creates, then the clean-up delete
    sleeps: list[float] = []
    with pytest.raises(onelake.UploadDropped, match="wasn't changed"):
        _store(session, sleeps).upload("ws", "lh", "Files/a.csv", b"x")
    methods = [c[0] for c in session.calls]
    assert methods == ["PUT"] * 4 + ["DELETE"]
    assert sleeps == [2.0, 4.0, 8.0]
    delete = session.calls[-1]
    assert ".uploading" in delete[1] and delete[2] == {"recursive": "false"} and delete[3] == 300


def test_a_rename_whose_connection_drops_is_sent_once():
    session = Session(Resp(201), Resp(202), Resp(200), requests.ConnectionError("reset"), Resp(200))
    sleeps: list[float] = []
    with pytest.raises(onelake.UploadDropped, match="may have its old content or its new one"):
        _store(session, sleeps).upload("ws", "lh", "Files/a.csv", b"x")
    assert [c[0] for c in session.calls] == ["PUT", "PATCH", "PATCH", "PUT", "DELETE"]
    assert sleeps == []


def test_an_odd_entry_at_the_lakehouse_root_names_files():
    with pytest.raises(onelake.OneLakeBadReply, match="^OneLake didn't list Files because"):
        _store(Session(_listing({"name": "no-slash"}))).list("ws", "lh", directory="")
