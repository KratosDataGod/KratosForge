"""Linking a repository to Fabric workspaces (fabric_git.py), mutation batch 704
(docs/quality/mutation/batch-704.md): a re-score after junk replies from Fabric are refused by name. No link file
doesn't exist, one that can't be read still does, and Get Status' fingerprint is 16 hex characters."""

from __future__ import annotations

import re

from fabric_desktop import fabric_git as fg
from tests.test_fabric_git import STATUS


def test_no_link_file_doesnt_exist_and_one_that_cant_be_read_does(tmp_path):
    got = fg.read_links(tmp_path)
    assert got["exists"] is False and got["problem"] is None
    (tmp_path / fg.LINK_FILE).write_bytes(b"[workspaces.dev\nworkspace_id = \n")
    got = fg.read_links(tmp_path)
    assert got["exists"] is True and got["problem"].startswith(f"{fg.LINK_FILE} can't be read")


def test_the_fingerprint_is_sixteen_hex_characters():
    assert re.fullmatch(r"[0-9a-f]{16}", fg.status(STATUS)["fingerprint"])
