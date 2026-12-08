"""semantic_view.py (cov41): a dataset's own POWER_BI extension, a dataset metric whose SQL can't be parsed,
two datasets' metrics with one name, the split with nothing to put in it, and writing without libyaml."""

from __future__ import annotations

import json

import yaml

from fabric_desktop import model_ossie as mo, semantic_view as sv
from test_model_ossie import _bim, _ossie

DAX = {"dialect": "DAX", "expression": "COUNTROWS('fact_sales')"}


def _doc(**extra):
    doc = yaml.safe_load(_ossie())
    doc.update(extra)
    return doc


def _row(report, ident):
    return next(o for o in report["objects"] if o["object"] == ident)


def test_a_datasets_own_extension_lists_its_set_aside_columns_and_hierarchies():
    doc = _doc()
    stash = {"excludedColumns": [{"name": "internal_code"}], "hierarchies": [{"name": "Calendar"}]}
    doc["datasets"][0]["custom_extensions"] = [{"vendor_name": "POWER_BI", "data": json.dumps(stash)}]
    report = sv.semantic_view(doc, view_name="V")["report"]
    col = _row(report, "table 'fact_sales' column 'internal_code'")
    assert col["key"] == ["column", "fact_sales", "internal_code"] and col["class"] == "unsupported"
    assert "lives only in the POWER_BI extension" in col["reason"]
    assert _row(report, "dataset 'fact_sales' hierarchy 'Calendar'")["key"] == ["hierarchy", "fact_sales", "Calendar"]


def test_a_dataset_metric_whose_sql_cant_be_parsed_is_kept_as_written_beside_its_dax():
    doc = _doc()
    bad = "SUM((amount"
    doc["datasets"][0]["metrics"] = [{"name": "broken sql", "expression": {"dialects": [
        DAX, {"dialect": "ANSI_SQL", "expression": bad}]}}]
    out = sv.semantic_view(doc, view_name="V")
    row = _row(out["report"], "dataset 'fact_sales' metric 'broken sql'")
    assert any("ANSI_SQL expression is kept as written" in n for n in row["notes"])
    [metric] = [m for d in map(yaml.safe_load, out["files"].values()) for m in d.get("metrics") or []]
    assert {"dialect": "ANSI_SQL", "expression": bad} in metric["expression"]["dialects"]


def test_the_schema_and_metrics_split_with_no_metrics_writes_no_metrics_list():
    doc = _doc()
    for d in doc["datasets"]:
        d.pop("metrics", None)
    doc.pop("metrics", None)
    doc.pop("relationships", None)
    out = sv.semantic_view(doc, view_name="V", split="schema_metrics")
    files = {n: yaml.safe_load(t) for n, t in out["files"].items()}
    assert any("datasets" in f for f in files.values())
    assert not any("metrics" in f or "relationships" in f for f in files.values())


def test_the_view_is_the_same_with_and_without_libyaml(monkeypatch):
    with_c = sv.semantic_view(_bim(), view_name="Sales")["files"]
    sv._dumper.cache_clear()
    monkeypatch.setattr(mo.yaml, "__with_libyaml__", False, raising=False)
    try:
        assert sv._dumper()[1] is None
        assert sv.semantic_view(_bim(), view_name="Sales")["files"] == with_c
    finally:
        sv._dumper.cache_clear()
