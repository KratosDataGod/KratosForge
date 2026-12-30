"""Each platform's own commands and KratosForge's state on each (native_commands.py, docs/native-commands.md)."""

import copy
import json
from pathlib import Path

import pytest

from fabric_desktop import native_commands as nc
from fabric_desktop.skins import BUILT_IN

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "native-commands.md"
INVENTORY = ROOT / "docs" / "product" / "FEATURE_INVENTORY.json"
BEGIN, END = "<!-- BEGIN GENERATED: native-commands -->\n", "<!-- END GENERATED: native-commands -->"
DOC_URL = "https://learn.microsoft.com/fabric/data-engineering/author-execute-notebook"


def _data():
    return json.loads(nc.DATA.read_text(encoding="utf-8"))


def _rec(**over):
    rec = {"id": "fabric.notebook.thing", "platform": "fabric", "surface": "notebook", "menu": ["Run", "Thing"],
           "order": 1, "native": {"status": "ga", "doc": DOC_URL, "checked": "2026-12-27", "confidence": "documented"},
           "kf": {"state": "unverified", "feature": ["FEAT-NB-02"], "verify": "not compared"}}
    rec.update(over)
    return rec


def _problems(*records):
    with pytest.raises(nc.InventoryError) as e:
        nc.validate({"schema": nc.SCHEMA, "commands": list(records)})
    return " | ".join(e.value.problems)


def test_the_shipped_inventory_is_valid_and_covers_every_platform():
    rows = nc.commands()
    assert {r["platform"] for r in rows} == set(nc.PLATFORMS)
    for p in nc.PLATFORMS:
        assert {r["surface"] for r in rows if r["platform"] == p} >= {"navigation", "new_item"}


def test_docs_page_matches_the_code():
    text = DOC.read_text(encoding="utf-8")
    assert text[text.index(BEGIN) + len(BEGIN):text.index(END)] == nc.docs_table()
    for state in nc.STATES:
        assert f"`{state}`" in text


def test_every_feature_id_is_in_the_feature_inventory():
    known = {f["id"] for f in json.loads(INVENTORY.read_text(encoding="utf-8"))["features"]}
    used = {f for r in nc.commands() for f in r["kf"].get("feature", [])}
    assert used and used <= known, sorted(used - known)


def test_every_page_is_one_the_skins_know():
    pages = {p for s in BUILT_IN.values() for p in s["workflow"]["rail"]}
    used = {r["kf"]["page"] for r in nc.commands() if "page" in r["kf"]}
    assert used <= pages, sorted(used - pages)


def test_every_missing_command_names_a_gap_and_gaps_group_commands():
    missing = [r for r in nc.commands() if r["kf"]["state"] == "native_missing"]
    assert missing and all(r["kf"]["gap"].startswith("NPG-") for r in missing)
    gaps = nc.gaps()
    assert sum(len(v) for v in gaps.values()) == len(missing)
    # One missing capability on two platforms is one work item, not two.
    assert set(gaps["NPG-0041"]) == {"databricks.navigation.marketplace", "snowflake.navigation.marketplace"}


def test_nothing_is_claimed_supported_without_an_independent_check():
    for r in nc.commands():
        if r["kf"]["state"] == "native_full":
            assert r["kf"]["verified"]


def test_terminology_differences_found_by_the_audit_are_recorded():
    by_id = {r["id"]: r for r in nc.commands()}
    # Snowsight now says Projects and Catalog; the Snowflake skin still says Worksheets and Data.
    assert by_id["snowflake.navigation.projects"]["kf"]["label"] == "Worksheets"
    assert by_id["snowflake.navigation.catalog"]["kf"]["label"] == "Data"
    assert by_id["fabric.notebook.run_cells_below"]["kf"]["label"] == "Run cell and below"


def test_menu_follows_the_platforms_order():
    rows = nc.menu("fabric", "new_item")
    store = [r["menu"][-1] for r in rows if r["menu"][0] == "Store data" and r["kf"]["state"] != "exclusive"]
    assert store == sorted(store)  # Fabric sorts item types alphabetically inside each task
    with pytest.raises(ValueError):
        nc.menu("fabric", "nowhere")


def test_scorecard_keeps_every_number_apart():
    card = nc.scorecard("fabric")
    assert card["functional_parity"] == {"verified": card["states"]["native_full"], "of": card["inventoried"]}
    assert card["built_unverified"] == card["states"]["unverified"]
    assert sum(card["research_confidence"].values()) == card["inventoried"]
    with pytest.raises(ValueError):
        nc.scorecard("excel")


def test_listing_has_states_commands_and_scorecards():
    out = nc.listing()
    assert out["states"]["native_missing"] == {"letter": "C", "text": "Not yet in KratosForge"}
    assert len(out["scorecards"]) == 3 and len(out["commands"]) == len(nc.commands())


def test_a_good_record_passes():
    assert nc.validate({"schema": nc.SCHEMA, "commands": [_rec()]})[0]["id"] == "fabric.notebook.thing"


@pytest.mark.parametrize("over, problem", [
    ({"kf": {"state": "native_missing", "feature": ["FEAT-NB-02"], "gap": "NPG-0001"}}, "can't point at KratosForge"),
    ({"kf": {"state": "native_missing"}}, "must name its parity gap"),
    ({"kf": {"state": "native_full", "feature": ["FEAT-NB-02"]}}, "needs verified"),
    ({"kf": {"state": "native_partial", "feature": ["FEAT-NB-02"]}}, "limits"),
    ({"kf": {"state": "unverified", "feature": ["FEAT-NB-02"]}}, "verify"),
    ({"kf": {"state": "unverified", "verify": "x"}}, "must point at what KratosForge has"),
    ({"kf": {"state": "contextual", "feature": ["FEAT-NB-02"]}}, "never stored"),
    ({"kf": {"state": "cloud", "feature": ["FEAT-NB-02"]}}, "must name it"),
    ({"kf": {"state": "unverified", "feature": ["FEAT-NB-02"], "verify": "x", "connection": "fabric"}}, "only a command that needs a connection"),
    ({"kf": {"state": "unverified", "feature": ["FEAT-NB-02"], "verify": "x", "gap": "NPG-0001"}}, "only a missing command"),
    ({"kf": {"state": "unverified", "feature": ["FEAT-NB-02"], "verify": "x", "verified": "2026-12-27"}}, "only a supported command"),
    ({"kf": {"state": "unverified", "feature": ["NB-02"], "verify": "x"}}, "FEATURE_INVENTORY ids"),
    ({"kf": {"state": "unverified", "action": "notebook.delete_everything", "verify": "x"}}, "notebook's commands"),
    ({"kf": {"state": "unverified", "feature": ["FEAT-NB-02"], "verify": "<img src=x>"}}, "control characters"),
    ({"kf": {"state": "exclusive", "feature": ["FEAT-NB-24"], "value": "x"}}, "native must be null"),
    ({"kf": {"state": "exclusive", "feature": ["FEAT-NB-24"]}, "native": None}, "what it adds"),
    ({"native": {"status": "ga", "doc": "https://example.com/fabric", "checked": "2026-12-27", "confidence": "documented"}}, "learn.microsoft.com"),
    ({"native": {"status": "ga", "doc": "http://learn.microsoft.com/x", "checked": "2026-12-27", "confidence": "documented"}}, "https page"),
    ({"native": {"status": "rumour", "doc": DOC_URL, "checked": "2026-12-27", "confidence": "guess"}}, "native.status"),
    ({"native": {"status": "ga", "doc": DOC_URL, "checked": "Dec 27", "confidence": "documented"}}, "YYYY-MM-DD"),
    ({"native": None}, "where the platform documents it"),
    ({"native": {"status": "ga", "doc": DOC_URL + "?" + "x" * 300, "checked": "2026-12-27", "confidence": "documented"}}, "at most 300"),
    ({"kf": {"state": "native_full", "feature": ["FEAT-NB-02"], "verified": "CPC check <b> 2026-12-27"}}, "control characters"),
    ({"id": "Fabric.Notebook.X"}, "lower case"),
    ({"id": "databricks.notebook.thing"}, "start with its platform"),
    ({"surface": "ribbon", "id": "fabric.ribbon.thing"}, "surface must be one of"),
    ({"menu": []}, "1 to 4 names"),
    ({"order": True}, "whole number"),
    ({"extra": 1}, "keys it can't hold"),
])
def test_validate_refuses_with_a_reason(over, problem):
    assert problem in _problems(_rec(**over))


def test_validate_refuses_duplicates_and_shared_order():
    assert "listed twice" in _problems(_rec(), _rec())
    assert "has order 1" in _problems(_rec(), _rec(id="fabric.notebook.other", menu=["Run", "Other"]))


def test_validate_refuses_a_wrong_schema_or_no_commands():
    with pytest.raises(nc.InventoryError, match="schema"):
        nc.validate({"schema": "x", "commands": [_rec()]})
    with pytest.raises(nc.InventoryError, match="list of records"):
        nc.validate({"schema": nc.SCHEMA, "commands": []})


def test_snowflake_records_cite_snowflakes_own_site():
    data = _data()
    rec = copy.deepcopy(next(r for r in data["commands"] if r["id"] == "snowflake.navigation.compute"))
    rec["native"]["doc"] = DOC_URL
    assert "docs.snowflake.com" in _problems(rec)


def test_the_engine_serves_the_inventory_read_only():
    from fabric_desktop import audit, server
    from fabric_desktop.service import Service
    assert "native_commands_list" in server.METHODS and "native_commands_list" in audit.READ_ONLY
    assert Service.native_commands_list(object()) == nc.listing()  # type: ignore[arg-type]
