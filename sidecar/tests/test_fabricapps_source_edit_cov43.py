"""Ask for a change in a Fabric App (fabricapps/source_edit.py): the branches the other tests leave. Paths that are
folders, links or lead out of the app; the list of editable files when an area is a link or the list is full;
which files' text can be sent; edits that are binary, empty or make the CSS build load code; the Undo history's
length; and the request's own checks. Nothing is sent anywhere; every file here is made up."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fabric_desktop.fabricapps import source_edit as se

from tests.test_fabricapps_source_edit import _app


def why_left_out(root, edit):
    got = se.check_edits(root, {"edits": [edit]})
    assert got["edits"] == []
    return got["left_out"][0]["why"]


# ---------------------------------------------------------------- paths

def test_a_path_that_is_a_folder_is_refused(tmp_path):
    root = _app(tmp_path)
    (root / "src" / "pages" / "Gifts.tsx").mkdir()  # a folder named like a file
    with pytest.raises(se.EditError, match="is a folder"):
        se.check_path(root, "src/pages/Gifts.tsx")


def test_a_path_that_resolves_outside_the_app_is_refused(tmp_path, monkeypatch):
    root = _app(tmp_path)
    real = Path.resolve

    def elsewhere(self, *a, **k):
        return Path(tmp_path / "other" / self.name) if self.name == "Gifts.tsx" else real(self, *a, **k)
    monkeypatch.setattr(Path, "resolve", elsewhere)
    with pytest.raises(se.EditError, match="isn't inside the app"):
        se.check_path(root, "src/pages/Gifts.tsx")


def test_a_path_that_cant_be_checked_for_a_link_counts_as_one(tmp_path, monkeypatch):
    root = _app(tmp_path)

    def refused(self):
        raise PermissionError(13, "Access is denied", str(self))
    monkeypatch.setattr(Path, "is_symlink", refused)
    assert se._is_link(root / "src") is True
    with pytest.raises(se.EditError, match="goes through a link"):
        se.check_path(root, "src/App.tsx")


@pytest.mark.skipif(os.name == "nt", reason="making a symbolic link needs a privilege on Windows")
def test_an_area_that_is_a_link_lists_nothing_from_it(tmp_path):
    root = _app(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "data").mkdir(parents=True)
    (elsewhere / "data" / "Secret.ts").write_text("export const s = 1;\n", encoding="utf-8")
    import shutil
    shutil.rmtree(root / "rayfin" / "data")
    (root / "rayfin" / "data").symlink_to(elsewhere / "data", target_is_directory=True)
    listed = se.editable(root)
    assert listed and not any(p.startswith("rayfin/data/") for p in listed)
    assert "src/App.tsx" in listed


def test_the_editable_list_stops_at_its_limit(tmp_path, monkeypatch):
    root = _app(tmp_path)
    monkeypatch.setattr(se, "MAX_LISTED", 2)
    assert len(se.editable(root)) == 2


# ---------------------------------------------------------------- what's sent

def test_only_small_utf8_text_is_read_to_be_sent(tmp_path, monkeypatch):
    root = _app(tmp_path)
    (root / "src" / "logo.svg").write_bytes(b"<svg>\x00</svg>")  # a NUL: not text
    (root / "src" / "latin.md").write_bytes("café".encode("latin-1"))  # not UTF-8
    (root / "src" / "big.md").write_text("x" * (se.CONTEXT_FILE_BYTES + 1), encoding="utf-8")
    got = se.context(root, ["src/logo.svg", "src/latin.md", "src/big.md", "src/App.tsx"])
    assert [t["path"] for t in got["data"]["FILES"]] == ["src/App.tsx"]

    real = open

    def locked(path, *a, **k):
        if str(path).endswith("App.tsx"):
            raise PermissionError(13, "The file is in use", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr("builtins.open", locked)
    assert se._read_text(root / "src" / "App.tsx", se.CONTEXT_FILE_BYTES) is None


def test_files_too_big_to_send_or_that_cant_be_sized_are_not_chosen(tmp_path, monkeypatch):
    root = _app(tmp_path)
    (root / "src" / "pages" / "Gifts.tsx").write_text("x" * (se.CONTEXT_FILE_BYTES + 1), encoding="utf-8")
    chosen = se.context_files(root, "gifts page")
    assert "src/pages/Gifts.tsx" not in chosen and "src/App.tsx" in chosen

    real = Path.stat

    def refused(self, *a, **k):
        if self.name == "App.tsx":
            raise PermissionError(13, "Access is denied", str(self))
        return real(self, *a, **k)
    monkeypatch.setattr(se, "editable", lambda r: ["src/App.tsx", "src/pages/HomePage.tsx"])  # listed a moment ago
    monkeypatch.setattr(Path, "stat", refused)
    assert se.context_files(root, "app") == ["src/pages/HomePage.tsx"]


# ---------------------------------------------------------------- edits

def test_a_file_that_is_binary_now_isnt_changed(tmp_path):
    root = _app(tmp_path)
    (root / "src" / "icon.svg").write_bytes(b"<svg>\x00</svg>")
    assert why_left_out(root, {"path": "src/icon.svg", "action": "write", "content": "<svg/>"}) == \
        "isn't a text file the AI can change"


def test_a_file_over_the_size_limit_and_a_change_over_its_limit_are_left_out(tmp_path, monkeypatch):
    root = _app(tmp_path)
    big = "x" * (se.MAX_FILE_BYTES + 1)
    assert why_left_out(root, {"path": "src/pages/Big.tsx", "action": "write", "content": big}) == \
        f"is over {se.MAX_FILE_BYTES // 1024} KB"
    monkeypatch.setattr(se, "MAX_CHANGE_BYTES", 30)
    got = se.check_edits(root, {"edits": [{"path": "src/pages/A.tsx", "action": "write", "content": "export const A = 1;\n"},
                                          {"path": "src/pages/B.tsx", "action": "write", "content": "export const B = 2;\n"}]})
    assert [e["path"] for e in got["edits"]] == ["src/pages/A.tsx"]  # the first fits, the second takes it over
    assert got["left_out"] == [{"path": "src/pages/B.tsx", "why": "makes the change too large"}]


def test_a_write_that_leaves_the_file_as_it_is_is_left_out(tmp_path):
    root = _app(tmp_path)
    same = (root / "src" / "App.tsx").read_text(encoding="utf-8")
    assert why_left_out(root, {"path": "src/App.tsx", "action": "write", "content": same}) == "doesn't change"


@pytest.mark.parametrize("content", [None, 12, "a\x00b"])
def test_a_write_without_text_is_left_out(tmp_path, content):
    assert why_left_out(_app(tmp_path), {"path": "src/pages/Gifts.tsx", "action": "write", "content": content}) == "has no text"


def test_css_that_makes_the_build_load_code_is_left_out(tmp_path):
    root = _app(tmp_path)
    (root / "src" / "app.css").write_text("body { color: black; }\n", encoding="utf-8")
    why = why_left_out(root, {"path": "src/app.css", "action": "write", "content": '@plugin "./steal.js";\nbody { color: black; }\n'})
    assert why.startswith("makes the build load a script")
    ok = se.check_edits(root, {"edits": [{"path": "src/app.css", "action": "write", "content": "body { color: navy; }\n"}]})
    assert [e["path"] for e in ok["edits"]] == ["src/app.css"]  # the contrast: plain CSS goes through


def test_undo_keeps_only_the_newest_changes(tmp_path):
    root = _app(tmp_path)
    store = se.undo_store(tmp_path / "data", root)
    for i in range(se.UNDO_KEPT + 2):
        got = se.check_edits(root, {"edits": [{"path": "src/pages/Gifts.tsx", "action": "write", "content": f"export const G = {i};\n"}]})
        se.apply(root, got["edits"], f"change {i}", store)
    assert len(se._steps(store)) == se.UNDO_KEPT
    assert se.undo(root, store)["note"] == f"change {se.UNDO_KEPT + 1}"  # the newest is the one undone


# ---------------------------------------------------------------- the request

def test_the_request_is_tidied_and_must_say_something_short_enough():
    assert se.describe_request("  add   a\n gifts page ") == "add a gifts page"
    for empty in ("", "   ", None):
        with pytest.raises(se.EditError, match="Say what to change first"):
            se.describe_request(empty)
    with pytest.raises(se.EditError, match=f"under {se.MAX_REQUEST} characters"):
        se.describe_request("x" * (se.MAX_REQUEST + 1))
    assert se.describe_request("x" * se.MAX_REQUEST) == "x" * se.MAX_REQUEST
