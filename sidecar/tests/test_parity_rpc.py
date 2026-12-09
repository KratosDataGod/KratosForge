"""PAR-004: Settings > Platform parity reads parity.matrix() over RPC (parity_matrix). It reads only:
no platform is called, nothing is written and it isn't audited."""

from __future__ import annotations

import json
from pathlib import Path

from fabric_desktop import audit, parity, server
from fabric_desktop.service import Service


def test_parity_matrix_is_the_module_s_matrix_over_rpc(tmp_path: Path) -> None:
    svc = Service(client_id="x", root=tmp_path)
    reply = server.handle(svc, json.dumps({"id": 7, "method": "parity_matrix", "params": {}}))
    assert reply["id"] == 7 and "error" not in reply
    assert json.loads(json.dumps(reply["result"])) == json.loads(json.dumps(parity.matrix()))
    platforms = reply["result"]["platforms"]
    assert list(platforms) == ["fabric", "databricks", "snowflake"]
    fabric = {a["id"]: a for a in platforms["fabric"]["areas"]}
    cell = fabric["connect"]["levels"]["cloud_api"]
    assert cell["status"] == "verified" and cell["live"] and cell["tests"]
    assert fabric["connect"]["plan"]["items"] == ["PAR-003"]


def test_parity_matrix_reads_only() -> None:
    assert "parity_matrix" in server.METHODS
    assert "parity_matrix" in audit.READ_ONLY
    assert not audit.audited("parity_matrix")
    assert "parity_matrix" not in server.QUICK


def test_a_verified_cell_always_names_its_live_run() -> None:
    for p in parity.matrix()["platforms"].values():
        for a in p["areas"]:
            for lv in a["levels"].values():
                if lv["status"] == "verified":
                    assert lv["live"], a["label"]
