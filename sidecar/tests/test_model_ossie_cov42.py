"""Ossie conversion: the branches the other tests leave. Names the converter never loaded, text that isn't text,
a model of the wrong shape inside, an Ossie file with no datasets, carried properties naming what can't be read,
merges over a column of another kind or a model setting that isn't a list, and the fidelity report's matching
of relationships, measures and set-aside objects. Pure conversions on dicts and text; nothing is read or written."""

import copy
import json

import pytest

from fabric_desktop import model_ossie as mo
from tests.test_model_ossie import _bim


def _pbi(data):
    return [{"vendor_name": "POWER_BI", "data": json.dumps(data)}]


# ---- loaded names, text, shapes

def test_a_loaded_name_the_converter_doesnt_provide_is_an_attribute_error(monkeypatch):
    monkeypatch.delattr(mo, "OSSIE_VERSION")
    monkeypatch.setattr(mo, "_load", lambda: None)  # a converter that loads without it
    with pytest.raises(AttributeError, match="has no attribute 'OSSIE_VERSION'"):
        mo.OSSIE_VERSION  # noqa: B018


@pytest.mark.parametrize("value", [b"version: 1", None, 12, ["datasets"]])
def test_an_ossie_file_that_isnt_text_is_refused(value):
    with pytest.raises(ValueError, match=r"^An Ossie file is text \(YAML or JSON\)$"):
        mo.load_text(value)


def test_a_model_part_the_converter_cant_read_is_refused_by_name(monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("sourceColumn")
    monkeypatch.setitem(mo._VENDORED, "build", broken)
    monkeypatch.setattr(mo, "_to_ossie", broken)
    with pytest.raises(ValueError, match=r"couldn't be converted to Ossie, because part of it isn't the shape .*'sourceColumn'"):
        mo.export(_bim())


def test_an_ossie_file_with_no_named_datasets_stashes_nothing():
    assert mo.stashed({"version": mo.OSSIE_VERSION, "name": "m", "datasets": []}) == set()
    assert mo.stashed({"version": mo.OSSIE_VERSION, "name": "m", "datasets": [{"description": "no name"}]}) == set()


# ---- merge

def _model(**model):
    return {"name": "SM", "compatibilityLevel": 1604, "model": model}


def _table(name, columns=(), measures=(), **kw):
    t = {"name": name, **kw}
    if columns:
        t["columns"] = list(columns)
    if measures:
        t["measures"] = list(measures)
    return t


def test_a_column_the_file_makes_another_kind_carries_nothing_and_says_why():
    current = _model(tables=[_table("t", [{"name": "c", "dataType": "int64", "sourceColumn": "c",
                                           "formatString": "0", "isHidden": True}])])
    incoming = _model(tables=[_table("t", [{"name": "c", "type": "calculated", "dataType": "int64",
                                            "expression": "1"}])])
    report = []
    out = mo.merge(current, incoming, report=report)
    col = out["model"]["tables"][0]["columns"][0]
    assert "formatString" not in col and "isHidden" not in col
    assert {(r["object"], r["message"]) for r in report} == {
        ("t[c] formatString", "not kept, because the file makes it a calculated column, not data"),
        ("t[c] isHidden", "not kept, because the file makes it a calculated column, not data")}


def test_a_kept_model_setting_that_isnt_a_list_leaves_the_files_own():
    current = _model(tables=[_table("t")], queryGroups={"folder": "made up"})
    incoming = _model(tables=[_table("t")], queryGroups=[{"name": "q1"}])
    out = mo.merge(current, incoming)
    assert out["model"]["queryGroups"] == [{"name": "q1"}]  # nothing from the model's to add by name


@pytest.mark.parametrize("key, value, what", [
    ("variations", ["not a variation"], "not a variation"),
    ("relatedColumnDetails", "t[c]", "t[c]"),
    ("alternateOf", ["t", "c"], '["t", "c"]'),
])
def test_a_carried_reference_that_cant_be_read_is_taken_out_and_named(key, value, what):
    current = _model(tables=[_table("t", [{"name": "c", "dataType": "int64", "sourceColumn": "c", key: value}])])
    incoming = _model(tables=[_table("t", [{"name": "c", "dataType": "int64", "sourceColumn": "c"}])])
    report = []
    out = mo.merge(current, incoming, report=report)
    assert key not in out["model"]["tables"][0]["columns"][0]
    assert report == [{"object": f"t[c] {key}", "kind": "lost",
                       "message": f"not kept, because the model no longer has what {what} names, which KratosForge can't tell"}]


def test_dax_written_as_a_list_of_lines_is_read_for_names_the_merge_took_out():
    kpi = {"targetExpression": ["CALCULATE(", "  SUM('gone'[x])", ")"]}
    current = _model(tables=[_table("t", measures=[{"name": "m", "expression": "1", "kpi": kpi}]),
                             _table("gone", [{"name": "x", "dataType": "int64", "sourceColumn": "x"}])])
    incoming = _model(tables=[_table("t", measures=[{"name": "m", "expression": "1"}])])
    report = []
    out = mo.merge(current, incoming, remove=["gone"], report=report)
    assert "kpi" not in out["model"]["tables"][0]["measures"][0]
    assert report == [{"object": "t[m] kpi", "kind": "lost", "message": "not kept, because the model no longer has the table gone"}]
    kept = mo.merge(current, incoming)  # the contrast: with the table still there, the KPI is carried
    assert kept["model"]["tables"][0]["measures"][0]["kpi"] == kpi


# ---- the fidelity report

def _doc(datasets, relationships=(), metrics=(), pbi=None):
    doc = {"version": mo.OSSIE_VERSION, "name": "m", "datasets": datasets}
    if relationships:
        doc["relationships"] = list(relationships)
    if metrics:
        doc["metrics"] = list(metrics)
    if pbi is not None:
        doc["custom_extensions"] = _pbi(pbi)
    return doc


def _field(name):
    return {"name": name, "expression": {"dialects": [{"dialect": "ANSI_SQL", "expression": name}]}}


def _metric(name, dax="1", **kw):
    return {"name": name, "expression": {"dialects": [{"dialect": "DAX", "expression": dax}]}, **kw}


def _obj(report, ident):
    return next(o for o in report["objects"] if o["object"] == ident)


def _classes(report, kind):
    return {o["object"]: o["class"] for o in report["objects"] if o["kind"] == kind}


def test_a_relationship_claimed_by_name_isnt_matched_again_by_its_ends():
    rel = {"from": "f", "from_columns": ["k"], "to": "d", "to_columns": ["k"]}
    doc = _doc([{"name": "f", "fields": [_field("k")]}, {"name": "d", "fields": [_field("k")]}],
               [rel | {"name": "a", "custom_extensions": _pbi({"name": "named"})}, rel | {"name": "b"}])
    ends = {"fromTable": "f", "fromColumn": "k", "toTable": "d", "toColumn": "k"}
    bim = _model(tables=[_table("f", [{"name": "k"}]), _table("d", [{"name": "k"}])],
                 relationships=[ends | {"name": "named"}, dict(ends)])
    report = mo.fidelity(bim, doc)
    assert _classes(report, "relationship") == {"relationship 'named'": "fully_preserved",
                                                "relationship 'f.k -> d.k'": "fully_preserved"}
    alone = copy.deepcopy(doc)
    alone["relationships"] = alone["relationships"][:1]  # the contrast: only the claimed one has those ends
    assert _classes(mo.fidelity(bim, alone), "relationship")["relationship 'f.k -> d.k'"] == "unsupported"


def test_a_dataset_metric_a_model_metric_already_names_is_left_out_and_said():
    doc = _doc([{"name": "f", "fields": [_field("k")], "metrics": [_metric("total", "2")]}],
               metrics=[_metric("total")])
    bim = _model(tables=[_table("f", [{"name": "k"}], [{"name": "total", "expression": "1"}])])
    report = mo.fidelity(doc, bim)
    left = _obj(report, "dataset 'f' metric 'total'")
    assert left["class"] == "unsupported"
    assert left["notes"] == ["a model-level metric has the same name, so this one was left out"]
    assert _obj(report, "metric 'total'")["class"] == "fully_preserved"


def test_a_metric_placed_away_from_its_recorded_table_is_a_change():
    doc = _doc([{"name": "f", "fields": [_field("k")]}],
               metrics=[_metric("total", custom_extensions=_pbi({"table": "gone"}))])
    bim = _model(tables=[_table("f", [{"name": "k"}], [{"name": "total", "expression": "1"}])])
    obj = _obj(mo.fidelity(doc, bim), "metric 'total'")
    assert obj["changes"] == ["placed on 'f', not 'gone', which isn't in the model"]
    assert obj["class"] == "partially_converted"


def test_set_aside_columns_and_measures_are_classed_by_what_reached_the_model():
    stash = {"excludedColumns": [{"name": "kept"}, {"name": "lost"}]}
    doc = _doc([{"name": "f", "fields": [_field("k")], "custom_extensions": _pbi(stash)}],
               pbi={"excludedMeasures": [{"table": "f", "measure": {"name": "back"}},
                                         {"measure": {"name": "nowhere"}},  # no table: can't be found
                                         {"table": "f", "measure": "not a measure"},
                                         {"table": "f", "measure": {"name": 7}}]})
    bim = _model(tables=[_table("f", [{"name": "k"}, {"name": "kept"}], [{"name": "back", "expression": "1"},
                                                                         {"name": "nowhere", "expression": "1"}])])
    report = mo.fidelity(doc, bim)
    assert _obj(report, "table 'f' column 'kept'")["class"] == "fully_preserved"
    assert _obj(report, "table 'f' column 'lost'")["class"] == "unsupported"
    measures = _classes(report, "measure")
    assert measures["table 'f' measure 'back'"] == "fully_preserved"
    assert measures["table 'None' measure 'nowhere'"] == "unsupported"
    assert len(measures) == 2  # the two that aren't measures are left out


def test_a_set_aside_relationship_already_claimed_isnt_claimed_twice():
    rel = {"fromTable": "f", "fromColumn": "k", "toTable": "d", "toColumn": "k", "isActive": False}
    doc = _doc([{"name": "f", "fields": [_field("k")]}, {"name": "d", "fields": [_field("k")]}],
               pbi={"excludedRelationships": [rel, rel]})
    bim = _model(tables=[_table("f", [{"name": "k"}]), _table("d", [{"name": "k"}])], relationships=[dict(rel)])
    report = mo.fidelity(doc, bim)
    rows = [o for o in report["objects"] if o["kind"] == "relationship"]
    assert [o["class"] for o in rows] == ["fully_preserved", "unsupported"]  # one came back, one didn't


def test_a_view_column_the_model_doesnt_have_isnt_said_to_be_declared():
    rel = {"name": "r", "from": "f", "from_columns": ["k"], "to": "d", "to_columns": ["k"]}
    doc = _doc([{"name": "f"}, {"name": "d"}], [rel])  # Semantic View datasets: no fields
    assert mo.view_columns(doc) == [("f", "k", "r"), ("d", "k", "r")]
    bim = _model(tables=[_table("f", [{"name": "k"}]), _table("d")],
                 relationships=[{"name": "r", "fromTable": "f", "fromColumn": "k", "toTable": "d", "toColumn": "k"}])
    obj = _obj(mo.fidelity(doc, bim), "relationship 'r'")
    assert obj["class"] == "fully_preserved"
    assert obj["notes"] == [f"its end column 'f'[k] was {mo.VIEW_COLUMN}"]  # d[k] isn't in the model


def test_a_model_relationship_matched_by_name_isnt_matched_again_by_its_ends():
    ends = {"from": "f", "from_columns": ["k"], "to": "d", "to_columns": ["k"]}
    doc = _doc([{"name": "f", "fields": [_field("k")]}, {"name": "d", "fields": [_field("k")]}],
               [ends | {"name": "a"}, ends | {"name": "c"}])
    model_ends = {"fromTable": "f", "fromColumn": "k", "toTable": "d", "toColumn": "k"}
    bim = _model(tables=[_table("f", [{"name": "k"}]), _table("d", [{"name": "k"}])],
                 relationships=[model_ends | {"name": "a"}, model_ends | {"name": "other"}])
    assert _classes(mo.fidelity(doc, bim), "relationship") == {"relationship 'a'": "fully_preserved",
                                                               "relationship 'c'": "fully_preserved"}
    one = copy.deepcopy(bim)
    one["model"]["relationships"] = one["model"]["relationships"][:1]  # the contrast: 'a' can't also be 'c'
    assert _classes(mo.fidelity(doc, one), "relationship") == {"relationship 'a'": "fully_preserved",
                                                               "relationship 'c'": "unsupported"}
