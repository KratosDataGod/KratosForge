"""Mutation batch 601: notebook_versions.py, which version files are read back (docs/quality/mutation/batch-601.md):
a version's time (from 1970, never a flag or text), and a notebook with no cells list. Notebooks are written
to a temporary folder."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import notebook_versions as V

T0 = 1_800_000_000.0


def _edit(root, vid, **fields):
    path = root / "NB" / f"{vid}.json"
    rec = json.loads(path.read_text(encoding="utf-8"))
    rec.update(fields)
    path.write_bytes(json.dumps(rec).encode("utf-8"))


def test_a_version_kept_at_the_first_instant_of_1970_reads_back(tmp_path):
    out = V.record(tmp_path, "NB", {"cells": [{"cell_type": "code", "source": "a"}]}, now=0.0)
    assert V.get(tmp_path, "NB", out["id"])["t"] == 0.0
    assert [v["id"] for v in V.listing(tmp_path, "NB", None)["versions"]] == [out["id"]]


def test_a_version_without_a_cells_list_reads_back(tmp_path):
    out = V.record(tmp_path, "NB", {"metadata": {}}, now=T0)
    assert V.get(tmp_path, "NB", out["id"])["nb"] == {"metadata": {}}
    (tmp_path / "NB" / V.INDEX).unlink()
    assert [v["id"] for v in V.listing(tmp_path, "NB", None)["versions"]] == [out["id"]]


@pytest.mark.parametrize("bad", [True, "1800000000", -1, V._LAST_T])
def test_a_version_whose_time_isnt_a_time_from_1970_to_3000_isnt_read(tmp_path, bad):
    out = V.record(tmp_path, "NB", {"cells": []}, now=T0)
    _edit(tmp_path, out["id"], t=bad)
    with pytest.raises(ValueError, match="^That version isn't kept any more.$"):
        V.get(tmp_path, "NB", out["id"])


def test_a_version_whose_cells_hold_something_other_than_cells_isnt_read(tmp_path):
    out = V.record(tmp_path, "NB", {"cells": []}, now=T0)
    _edit(tmp_path, out["id"], nb={"cells": ["print(1)"]})
    with pytest.raises(ValueError, match="^That version isn't kept any more.$"):
        V.get(tmp_path, "NB", out["id"])
