"""The Direct Lake check when one table's Delta log or Parquet footers can't be read and the others read fine:
that table is Not checked with the next step, the others keep their verdicts, and the model is Not checked
(docs/direct-lake-check.md). Local Delta tables broken on disk; nothing reaches a tenant."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fabric_desktop import model_directlake_service as mds
from tests.test_model_directlake import svc  # noqa: F401 - the service with a stand-in Fabric and local tables


def _break_log(table: Path) -> None:
    (table / "_delta_log" / "00000000000000000000.json").write_text("not json\n", encoding="utf-8")


def _break_footers(table: Path) -> None:
    for f in table.glob("*.parquet"):
        f.write_bytes(b"not parquet")


@pytest.mark.parametrize("broken", [_break_log, _break_footers], ids=["log", "footers"])
def test_one_unreadable_table_is_not_checked_and_the_others_keep_their_verdicts(svc, tmp_path, broken):  # noqa: F811
    broken(tmp_path / "lake" / "lh-gold" / "gold" / "dim_customer")
    out = svc.meta_model_directlake_check("test", "SM_Gold")
    assert out["unread"] == [{"table": "DimCustomer", "reason": mds.UNREADABLE}]
    assert mds.UNREADABLE == ("Its Delta log or Parquet footers couldn't be read. Check again, and if it still fails, "
                              "Table health shows why.")
    p = out["prediction"]
    rows = {t["table"]: t for t in p["tables"]}
    assert rows["DimCustomer"]["status"] == "not_checked" and not rows["DimCustomer"]["read"]
    assert rows["FactSales"]["status"] == "within" and rows["FactSales"]["rows"] == 3
    assert p["counts"] == {"will": 0, "might": 0, "within": 1, "not_checked": 1}
    assert p["model"] == {"verdict": "not_checked", "label": "Not checked", "table": "DimCustomer",
                          "message": "1 table wasn't read, so the model can't be judged against F2's limits."}
    assert p["by_sku"]["F64"]["model"]["verdict"] == "not_checked", "another capacity can't judge it either"
    assert p["not_checked"][0] == "1 table that couldn't be read: DimCustomer."
    assert p["read_problem"] == "", "a OneLake sign-in isn't the problem, so the card shows no sign-in banner"
    text = json.dumps(out)
    assert "DeltaError" not in text and "ArrowInvalid" not in text and "<unknown>" not in text, "no raw error"


def test_no_smallest_capacity_when_a_table_is_unread_or_when_nothing_fits():
    """Both leave smallest_today empty; the card tells them apart by whether every table was read."""
    from fabric_desktop import model_directlake as dl
    from tests.test_model_directlake_predict import _bim, _s

    unread = dl.predict(_bim(), {"FactSales": _s()}, None, "F32", endpoint_security={})
    assert [t["read"] for t in unread["tables"]] == [True, False]
    assert (unread["skus"]["smallest_today"], unread["skus"]["smallest_horizon"]) == ("", "")
    too_big = dl.predict(_bim(), {"FactSales": _s(rows=30_000_000_000), "DimCustomer": _s()}, None, "F32",
                         endpoint_security={})
    assert all(t["read"] for t in too_big["tables"])
    assert (too_big["skus"]["smallest_today"], too_big["skus"]["smallest_horizon"]) == ("", "")
