"""Receipt store paths that the batch 569 re-score showed no test checked: a file named by its own hash that
holds JSON but not an object isn't returned as a receipt."""

from __future__ import annotations

import hashlib

import pytest

from fabric_desktop.receipts import ReceiptError, ReceiptStore


@pytest.mark.parametrize("data", [b"[1, 2]", b"\"text\"", b"42", b"null", b"not json"])
def test_a_file_named_by_its_hash_that_isnt_an_object_is_refused(tmp_path, data):
    rid = hashlib.sha256(data).hexdigest()
    (tmp_path / f"{rid}.json").write_bytes(data)
    with pytest.raises(ReceiptError, match=f"^Receipt {rid[:12]} isn't a receipt that can be read.$"):
        ReceiptStore(tmp_path).get(rid)


def test_a_folder_named_like_a_receipt_is_listed_as_unreadable_with_why(tmp_path):
    rid = "ab" * 32
    folder = tmp_path / f"{rid}.json"
    folder.mkdir()
    try:
        folder.read_bytes()
    except OSError as exc:
        why = exc.strerror
    rows = ReceiptStore(tmp_path).list()
    assert rows == [{"id": rid, "valid": False, "problem": f"Receipt abababababab can't be read ({why}).",
                     "created_at": ""}]


def test_an_unreadable_receipt_without_a_reason_says_error(tmp_path, monkeypatch):
    rid = "cd" * 32
    (tmp_path / f"{rid}.json").write_bytes(b"{}")

    def fails(self, wanted):
        raise OSError()
    monkeypatch.setattr(ReceiptStore, "get", fails)
    assert ReceiptStore(tmp_path).list()[0]["problem"] == "Receipt cdcdcdcdcdcd can't be read (error)."
