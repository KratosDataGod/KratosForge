"""Semantic findings for the shared Optimize lakehouse (OSSIE-009a, semantic_share.py): metric conflicts, duplicate
measures and duplicate tables, with no expression text and no claimed saving."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop import semantic_share as ss
from fabric_desktop.optimize import setup
from fabric_desktop.optimize.installation import Installation
from fabric_desktop.optimize.lakehouse import LocalLakehouse
from fabric_desktop.optimize.shared import Shared
from tests import ossie_corpus as oc

AT = "2026-12-03T23:30:00+00:00"
TOKEN = "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl"  # pragma: allowlist secret (made up, for redaction)


def _bim() -> dict[str, Any]:
    return copy.deepcopy(oc.load(oc.entry("tmsl/02_rich.bim")))


def _measures(bim: dict[str, Any]) -> list[dict[str, Any]]:
    return bim["model"]["tables"][0]["measures"]


def _model(item: str, bim: Any, name: str | None = None, ws: str = "w1", **extra: Any) -> dict[str, Any]:
    return {"workspace_id": ws, "item_id": item, "display_name": name or f"Model {item}", "definition": bim, **extra}


def _rules(rows: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    return [(f["item_id"], f["rule_id"], f["target"], f["severity"]) for f in rows["findings"]]


def _conflicting() -> tuple[dict[str, Any], dict[str, Any]]:
    a, b = _bim(), _bim()
    _measures(b)[0]["expression"] = "COUNT('orders'[amount])"  # order rows
    return a, b


def test_a_metric_with_two_definitions_is_one_finding_per_model():
    a, b = _conflicting()
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT)
    conflicts = [r for r in _rules(rows) if r[1] == ss.RULE_CONFLICT]
    assert conflicts == [("a", ss.RULE_CONFLICT, "order rows", "medium"), ("b", ss.RULE_CONFLICT, "order rows", "medium")]
    ev = json.loads(rows["findings"][0]["evidence"])
    assert ev["changes"][0]["changes"] == ["COUNTROWS(orders) in Model a (orders), COUNT(orders[amount]) in Model b (orders)"]
    assert rows["artifacts"] == [{"workspace_id": "w1", "item_id": i, "item_type": "SemanticModel",
                                  "display_name": f"Model {i}"} for i in ("a", "b")]


def test_the_same_metric_everywhere_is_no_finding():
    rows = ss.analysis_rows([_model("a", _bim()), _model("b", _bim())], checked_at=AT)
    assert not [r for r in _rules(rows) if r[1] != ss.RULE_DUPLICATE_TABLE]


def test_a_governed_definition_in_a_conflict_makes_it_high():
    a, b = _conflicting()
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT, governed=[("w1", "a", "orders", "order rows")])
    assert {r[3] for r in _rules(rows) if r[1] == ss.RULE_CONFLICT} == {"high"}
    assert "governed" in rows["findings"][0]["detail"]
    rec = rows["recommendations"][0]
    assert rec["kind"] == "consolidate" and rec["reason"].endswith("starting from the governed one.")


def test_governed_is_only_what_is_passed():
    a, b = _conflicting()
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT, governed=[("w2", "a", "orders", "order rows"), ("w1", "zz", "orders", "x")])
    assert {r[3] for r in _rules(rows) if r[1] == ss.RULE_CONFLICT} == {"medium"}
    metrics = json.loads(rows["findings"][0]["evidence"])["metrics"]
    assert {m["governance"] for m in metrics} == {"local"}


def test_two_names_with_one_expression_are_an_inferred_duplicate():
    a = _bim()
    _measures(a).append({"name": "Row count", "expression": "COUNTROWS('orders')"})
    rows = ss.analysis_rows([_model("a", a)], checked_at=AT)
    dup = [f for f in rows["findings"] if f["rule_id"] == ss.RULE_DUPLICATE_MEASURE]
    assert [(f["target"], f["severity"]) for f in dup] == [("order rows, Row count", "low")]
    assert "(inferred)" in dup[0]["title"] and json.loads(dup[0]["evidence"])["inferred"] is True
    rec = next(r for r in rows["recommendations"] if r["rule_id"] == ss.RULE_DUPLICATE_MEASURE)
    assert rec["confidence"] == "medium", "an L2 match is medium; text only is low"


def test_a_text_only_duplicate_is_low_confidence():
    a = _bim()
    expr = "CALCULATE(SUM('orders'[amount]), 'orders'[amount] > 0)"
    _measures(a).extend([{"name": "positive", "expression": expr}, {"name": "positive 2", "expression": expr.lower()}])
    rows = ss.analysis_rows([_model("a", a)], checked_at=AT)
    rec = next(r for r in rows["recommendations"] if r["rule_id"] == ss.RULE_DUPLICATE_MEASURE)
    assert rec["confidence"] == "low"


def test_a_table_with_the_same_columns_in_two_models_is_an_inferred_duplicate():
    a, b = _bim(), _bim()
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT)
    tables = sorted((f["item_id"], f["target"]) for f in rows["findings"] if f["rule_id"] == ss.RULE_DUPLICATE_TABLE)
    assert ("a", "orders") in tables and ("b", "orders") in tables
    b["model"]["tables"][0]["columns"].append({"name": "extra", "dataType": "string", "sourceColumn": "extra"})
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT)
    assert "orders" not in {f["target"] for f in rows["findings"] if f["rule_id"] == ss.RULE_DUPLICATE_TABLE}


def test_no_expression_text_reaches_any_row():
    a, b = _conflicting()
    secret = "SUM('orders'[amount]) * 4242.4242"
    _measures(a).append({"name": "secret", "expression": secret})
    _measures(b).append({"name": "secret", "expression": "SUM('orders'[amount]) * 1111.1111"})
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT)
    text = json.dumps(rows)
    # Each needle has a dot or a quote, which no hex run id or fingerprint holds, so only a leak can match.
    for needle in ("4242.4242", "1111.1111", "COUNTROWS('orders')", "SUM('orders'[amount])"):
        assert needle not in text


def test_secrets_in_names_are_removed():
    a = _bim()
    rows = ss.analysis_rows([_model("a", a, name=f"Sales {TOKEN}")], checked_at=AT)
    assert TOKEN not in json.dumps(rows)


def test_nothing_claims_a_saving_or_an_effort():
    a, b = _conflicting()
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT)
    assert rows["recommendations"]
    for rec in rows["recommendations"]:
        assert json.loads(rec["impact"]) == {"basis": "not estimated"} and rec["effort"] is None


def test_two_models_with_one_name_keep_their_ids_apart():
    a, b = _conflicting()
    rows = ss.analysis_rows([_model("a", a, name="Sales"), _model("b", b, name="Sales")], checked_at=AT)
    assert json.loads(rows["run"]["scope"])["models"] == ["Sales [a]", "Sales [b]"]


@pytest.mark.parametrize("names", [("Sales", "Sales", "Sales [a]"), ("Sales [a]", "Sales", "Sales"),
                                   ("Sales", "sales", "SALES [A]")], ids=["late", "early", "case"])
def test_names_that_look_like_labels_drop_no_model(names):
    a, b = _conflicting()
    models = [_model("a", a, name=names[0]), _model("b", b, name=names[1]), _model("c", _bim(), name=names[2])]
    rows = ss.analysis_rows(models, checked_at=AT)
    labels = json.loads(rows["run"]["scope"])["models"]
    assert len({lb.casefold() for lb in labels}) == 3
    assert {f["item_id"] for f in rows["findings"] if f["rule_id"] == ss.RULE_CONFLICT} == {"a", "b", "c"}


def test_one_item_id_in_two_workspaces_stays_two_models():
    a, b = _conflicting()
    rows = ss.analysis_rows([_model("a", a, name="Sales", ws="w1"), _model("a", b, name="Sales", ws="w2")],
                            checked_at=AT, governed=[("w2", "a", "orders", "order rows")])
    conflict = [(f["workspace_id"], f["severity"]) for f in rows["findings"] if f["rule_id"] == ss.RULE_CONFLICT]
    assert conflict == [("w1", "high"), ("w2", "high")]
    metrics = json.loads(rows["findings"][0]["evidence"])["metrics"]
    assert [m["governance"] for m in metrics if m["name"] == "order rows"] == ["local", "governed"]


def test_the_run_id_ignores_model_order_and_how_the_time_is_written():
    a, b = _conflicting()
    one = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT)["run"]["run_id"]
    two = ss.analysis_rows([_model("b", b), _model("a", a)], checked_at="2026-12-03T17:30:00-06:00")["run"]["run_id"]
    assert one == two


@pytest.mark.parametrize("checked_at", ["", "2026-12-03T23:30:00", "yesterday"], ids=["empty", "naive", "words"])
def test_a_check_with_no_zoned_time_isnt_shared(checked_at):
    with pytest.raises(ValueError, match="time zone"):
        ss.analysis_rows([_model("a", _bim())], checked_at=checked_at)


@pytest.mark.parametrize("missing", ["workspace_id", "item_id"], ids=["ws", "item"])
def test_a_model_with_no_ids_isnt_shared(missing):
    m = _model("a", _bim())
    m[missing] = ""
    with pytest.raises(ValueError, match="no workspace or id"):
        ss.analysis_rows([m], checked_at=AT)


def test_no_models_a_model_twice_or_too_many_are_refused():
    with pytest.raises(ValueError, match="no semantic models"):
        ss.analysis_rows([], checked_at=AT)
    with pytest.raises(ValueError, match="listed twice"):
        ss.analysis_rows([_model("a", _bim()), _model("a", _bim())], checked_at=AT)
    with pytest.raises(ValueError, match="at most"):
        ss.analysis_rows([_model(str(i), {}) for i in range(ss.MAX_MODELS + 1)], checked_at=AT)


def test_a_model_that_cant_be_read_is_named():
    with pytest.raises(ValueError, match="Model bad"):
        ss.analysis_rows([_model("a", _bim()), _model("bad", "not: [a model")], checked_at=AT)


def test_an_ossie_and_a_tmsl_side_compare():
    rows = ss.analysis_rows([_model("a", _bim()), _model("o", str(oc.load(oc.entry("ossie/v02_02_star.yaml"))))],
                            checked_at=AT)
    assert rows["run"]["status"] == "complete" and {a["item_id"] for a in rows["artifacts"]} == {"a", "o"}


def test_recorded_twice_it_adds_nothing(tmp_path: Path):
    lake = LocalLakehouse(tmp_path / "lakehouse")
    setup.initialize(lake, Installation(tmp_path / "setup" / "optimize"), approve=True)
    me = Shared(lake, Installation(tmp_path / "pc1" / "optimize"))
    a, b = _conflicting()
    rows = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at=AT)
    me.record_analysis(rows["run"], rows["artifacts"], rows["findings"], rows["recommendations"])
    me.record_analysis(rows["run"], rows["artifacts"], rows["findings"], rows["recommendations"])
    assert len(me.findings()) == len(rows["findings"])
    later = ss.analysis_rows([_model("a", a), _model("b", b)], checked_at="2026-12-04T09:00:00+00:00")
    assert later["run"]["run_id"] != rows["run"]["run_id"]
    me.record_analysis(later["run"], later["artifacts"], later["findings"], later["recommendations"])
    assert len(me.findings()) == len(rows["findings"]), "the next check's findings are the same findings"


# The engine methods: a preview and a share through the Optimize consent step.

from fabric_desktop import audit, server  # noqa: E402
from test_optimize_service import svc  # noqa: E402,F401 - the fixture is used by name


def _wire(svc, monkeypatch, models: dict[str, Any], broken: tuple[str, ...] = ()) -> list[str]:  # noqa: F811
    """The test workspace holds ``models`` (name -> model.bim); ``broken`` ones can't be read. Returns the reads."""
    reads: list[str] = []
    listed = [{"id": f"id-{n}", "displayName": n} for n in models]
    monkeypatch.setattr(svc.fake, "list_semantic_models", lambda ws: listed, raising=False)
    monkeypatch.setattr(type(svc), "_ossie_workspace",
                        lambda self, env: (None, {"workspace_id": "w1", "workspace_name": "Sales"}), raising=False)

    def bim(self, ws, m):
        reads.append(m["displayName"])
        if m["displayName"] in broken:
            raise RuntimeError("Couldn't read it (FabricError: busy). Try again.")
        return copy.deepcopy(models[m["displayName"]])

    monkeypatch.setattr(type(svc), "_model_bim", bim, raising=False)
    if not svc.optimize_registry.active():
        svc.optimize_create("w1", workspace_name="Platform")
    return reads


def test_the_methods_are_registered_and_sharing_is_audited():
    assert {"model_semantic_share", "model_semantic_share_preview"} <= set(server.METHODS)
    assert "model_semantic_share_preview" in audit.READ_ONLY and "model_semantic_share" not in audit.READ_ONLY
    assert audit.audited("model_semantic_share")
    assert audit.fails_closed("model_semantic_share", {"env": "test", "approve": True, "confirm": "abc"})


def test_the_preview_asks_and_the_share_writes_exactly_what_it_showed(svc, monkeypatch):  # noqa: F811
    a, b = _conflicting()
    reads = _wire(svc, monkeypatch, {"Sales": a, "Sales copy": b})
    seen = svc.model_semantic_share_preview("test")
    assert seen["rules"][ss.RULE_CONFLICT] == 2 and seen["unread"] == []
    assert "from the semantic models check" in seen["text"] and "their names and ids" in seen["text"]
    assert seen["connected"] and seen["lakehouse"] and seen["confirm"]
    assert len(svc._optimize_shared().rows("findings")) == 0, "the preview wrote nothing"
    before = len(reads)
    out = svc.model_semantic_share("test", approve=True, confirm=seen["confirm"])
    assert out["shared"] == seen["findings"] and len(reads) == before, "it shared the rows shown, not a new read"
    assert ss.RULE_CONFLICT in set(svc._optimize_shared().rows("findings")["rule_id"].to_list())


def test_without_the_confirm_it_reads_again_asks_and_writes_nothing(svc, monkeypatch):  # noqa: F811
    a, b = _conflicting()
    _wire(svc, monkeypatch, {"Sales": a, "Sales copy": b})
    with pytest.raises(PermissionError, match="Confirm to continue"):
        svc.model_semantic_share("test")
    with pytest.raises(PermissionError, match="changed since you looked"):
        svc.model_semantic_share("test", approve=True, confirm="not-the-one")
    assert len(svc._optimize_shared().rows("findings")) == 0


def test_a_preview_is_used_once(svc, monkeypatch):  # noqa: F811
    a, b = _conflicting()
    reads = _wire(svc, monkeypatch, {"Sales": a, "Sales copy": b})
    seen = svc.model_semantic_share_preview("test")
    svc.model_semantic_share("test", approve=True, confirm=seen["confirm"])
    assert svc._semantic_share_shown is None
    before = len(reads)
    try:
        svc.model_semantic_share("test", approve=True, confirm=seen["confirm"])
    except PermissionError:
        pass  # a later second: a new run, so it asks again; the same second: the same rows, which add nothing
    assert len(reads) == before + 2, "the second share read the models again"


def test_a_model_that_cant_be_read_is_named_and_the_run_is_partial(svc, monkeypatch):  # noqa: F811
    a, b = _conflicting()
    _wire(svc, monkeypatch, {"Sales": a, "Sales copy": b, "Broken": _bim()}, broken=("Broken",))
    seen = svc.model_semantic_share_preview("test")
    assert seen["unread"] == ["Broken"] and seen["items"] == 2
    rows, unread = svc._semantic_share_rows("test", None)
    assert unread == ["Broken"] and rows["run"]["status"] == "partial"
    assert json.loads(rows["run"]["scope"])["unread"] == ["Broken"]


def test_named_models_only_and_a_missing_name_is_refused(svc, monkeypatch):  # noqa: F811
    a, b = _conflicting()
    reads = _wire(svc, monkeypatch, {"Sales": a, "Sales copy": b, "Other": _bim()})
    seen = svc.model_semantic_share_preview("test", names=["Sales", "Sales copy"])
    assert seen["items"] == 2 and "Other" not in reads
    with pytest.raises(LookupError, match="Not in Sales: Nope"):
        svc.model_semantic_share_preview("test", names=["Sales", "Nope"])
    with pytest.raises(LookupError, match="Not in Sales: 7"):
        svc.model_semantic_share_preview("test", names=["Sales", 7])  # not a name: refused by name, not a crash


def test_no_models_none_readable_or_too_many_are_refused(svc, monkeypatch):  # noqa: F811
    _wire(svc, monkeypatch, {})
    with pytest.raises(LookupError, match="no semantic models"):
        svc.model_semantic_share_preview("test")
    _wire(svc, monkeypatch, {"Broken": _bim()}, broken=("Broken",))
    with pytest.raises(RuntimeError, match="None of the semantic models"):
        svc.model_semantic_share_preview("test")
    many = {f"M{i}": {} for i in range(ss.MAX_MODELS + 1)}
    reads = _wire(svc, monkeypatch, many)
    with pytest.raises(ValueError, match="Choose the models to check"):
        svc.model_semantic_share_preview("test")
    assert reads == [], "nothing is read past the cap"


def test_a_check_with_nothing_found_has_nothing_to_share(svc, monkeypatch):  # noqa: F811
    _wire(svc, monkeypatch, {"Only": _bim()})
    seen = svc.model_semantic_share_preview("test")
    assert seen["findings"] == 0 and "confirm" not in seen and seen["text"] == ""
