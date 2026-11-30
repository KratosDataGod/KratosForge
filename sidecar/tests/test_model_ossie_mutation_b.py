"""model_ossie.py paths that the batch 540 re-score showed no test pinned: which documents libyaml may write,
how long a name in the fidelity report is before it is cut, the fidelity report's classes and changes for
columns, keys, relationships and calculation groups, a collection row's evidence, the merge's source-column
check and a carried reference to a table, and the parts updateDefinition is sent."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import model_ossie as mo


@pytest.fixture(autouse=True)
def _loaded():
    mo.require()


# --- which documents libyaml may write (_fast_writable) ---------------------------------------------------------

@pytest.mark.parametrize("doc", [{"a": [1, "x", 2.5, True, None]}, [{"b": {"c": "d"}}], "text", 3, {"k" * 100: 1}])
def test_plain_values_with_short_keys_are_writable_by_libyaml(doc):
    assert mo._fast_writable(doc) is True


@pytest.mark.parametrize("doc", [{"": 1}, {"k" * 101: 1}, {1: "a"}, {"a": "x\ry"}, {"a\r": 1}, {"a": ("t",)},
                                 [object()], {"a": [{"b": b"bytes"}]}, {"é" * 51: 1}])
def test_other_documents_are_left_to_the_pure_writer(doc):
    assert mo._fast_writable(doc) is False


# --- names in the report ---------------------------------------------------------------------------------------

def test_a_name_is_cut_after_1024_characters():
    assert mo._short("x" * 1024) == "x" * 1024
    assert mo._short("x" * 1025) == "x" * 1024 + "... (1025 characters)"


# --- the fidelity report, model.bim to Ossie --------------------------------------------------------------------

BIM = {"name": "M", "model": {
    "tables": [{"name": "A", "columns": [{"name": "x", "dataType": "int64"}, {"name": "y"}, {"name": "z", "dataType": "string"}],
                "hierarchies": [{"name": "H"}, {"name": "G"}]},
               {"name": "B", "columns": [{"name": "k"}]},
               {"name": "CG", "calculationGroup": {"calculationItems": []}}],
    "relationships": [{"name": "", "fromTable": "B", "fromColumn": "k", "toTable": "A", "toColumn": "x"}]}}
DOC = {"name": "M", "datasets": [{"name": "A", "fields": [{"name": "x", "datatype": "Integer"}, {"name": "y"}, {"name": "z"}]},
                                 {"name": "B", "fields": [{"name": "k"}]}],
       "relationships": [{"name": "R1", "from": "A", "from_columns": ["x"], "to": "B", "to_columns": ["k"]}]}


def _objects(report):
    return {o["object"]: o for o in report["objects"]}


def test_a_column_changes_only_when_its_data_type_has_no_ossie_type():
    got = _objects(mo.fidelity(BIM, DOC))
    assert got["table 'A' column 'x'"]["changes"] == []
    assert got["table 'A' column 'y'"]["changes"] == []
    assert got["table 'A' column 'z'"]["changes"] == [
        "data type string has no Ossie type; left out (kept in the POWER_BI extension)"]


def test_an_unnamed_relationship_is_named_by_its_ends_and_matched_the_other_way_round():
    got = _objects(mo.fidelity(BIM, DOC))
    assert got["relationship 'B.k -> A.x'"]["class"] == "fully_preserved"
    assert "relationship ''" not in got


def test_only_a_calculation_group_is_flagged_as_one():
    got = _objects(mo.fidelity(BIM, DOC))
    assert got["table 'CG'"]["flag"] == "calculation_group"
    assert "flag" not in got["table 'A'"] and "flag" not in got["table 'A' column 'x'"]


def test_a_row_about_a_tables_hierarchies_is_evidence_for_each_of_them():
    row = {"object": "table 'A'", "message": "hierarchies ('hierarchies') kept in the extension"}
    got = _objects(mo.fidelity(BIM, DOC, rows=[row]))
    assert got["table 'A' hierarchy 'H'"]["evidence"] == [row]
    assert got["table 'A' hierarchy 'G'"]["evidence"] == [row]
    assert got["table 'A'"]["evidence"] == []


# --- the fidelity report, Ossie to model.bim --------------------------------------------------------------------

OSSIE = {"name": "M", "datasets": [
    {"name": "A", "primary_key": ["x"], "fields": [{"name": "x", "datatype": "Integer"}, {"name": "w", "datatype": "String"}]},
    {"name": "B", "primary_key": ["k", "j"], "fields": [{"name": "k"}]}],
    "relationships": [{"name": "R", "from": "A", "from_columns": ["x", "w"], "to": "B", "to_columns": ["k"]},
                      {"name": "S", "from": "A", "from_columns": ["x"], "to": "B", "to_columns": ["k", "j"]},
                      {"name": "Q", "from": "A", "from_columns": ["x"], "to": "B", "to_columns": ["k"]}]}
TMSL = {"model": {"tables": [{"name": "A", "columns": [{"name": "x"}, {"name": "w", "dataType": "string"}]},
                             {"name": "B", "columns": [{"name": "k"}]}],
                  "relationships": [{"name": n, "fromTable": "A", "fromColumn": "x", "toTable": "B", "toColumn": "k"}
                                    for n in ("R", "S", "Q")]}}


def test_only_a_composite_primary_key_is_a_change():
    got = _objects(mo.fidelity(OSSIE, TMSL))
    assert got["dataset 'A'"]["changes"] == []
    assert got["dataset 'B'"]["changes"] == ["composite primary key not marked: Power BI has no composite key"]


def test_a_field_whose_column_has_no_data_type_says_so():
    got = _objects(mo.fidelity(OSSIE, TMSL))
    assert got["dataset 'A' field 'x'"]["changes"] == ["data type Integer has no Power BI type; left unspecified"]
    assert got["dataset 'A' field 'w'"]["changes"] == []


def test_a_composite_relationship_never_converts_and_a_single_column_one_does():
    got = _objects(mo.fidelity(OSSIE, TMSL))
    assert got["relationship 'R'"]["class"] == "unsupported"
    assert got["relationship 'S'"]["class"] == "unsupported"
    assert got["relationship 'Q'"]["class"] == "fully_preserved"


# --- the merge --------------------------------------------------------------------------------------------------

def test_a_new_source_column_drops_only_the_old_sources_properties_the_file_doesnt_set():
    current = {"model": {"tables": [{"name": "T", "columns": [
        {"name": "c", "sourceColumn": "a", "sourceLineageTag": "x", "dataType": "string"}]}]}}
    incoming = {"model": {"tables": [{"name": "T", "columns": [
        {"name": "c", "sourceColumn": "b", "sourceLineageTag": "y", "dataType": "string"}]}]}}
    report: list = []
    out = mo.merge(current, incoming, report=report)
    assert report == []
    assert out["model"]["tables"][0]["columns"][0]["sourceLineageTag"] == "y"


def test_an_alternate_of_a_table_the_model_doesnt_have_is_not_carried():
    item = {"alternateOf": {"baseTable": "Nope"}}
    report: list = []
    mo._check_references({"tables": []}, {"tables": [{"name": "T", "columns": [{"name": "c"}]}]},
                         [("T", item, "T[c]", ["alternateOf"])], report)
    assert report == [{"object": "T[c] alternateOf", "kind": "lost",
                       "message": "not kept, because the model no longer has the table Nope"}]
    assert "alternateOf" not in item


# --- export and the definition parts ----------------------------------------------------------------------------

def test_a_conversion_that_runs_out_of_stack_is_refused_in_words(monkeypatch):
    def deep(*args, **kwargs):
        raise RecursionError

    monkeypatch.setattr(mo, "_convert", deep)
    with pytest.raises(ValueError, match="nested too deeply to read. Flatten that part"):
        mo.export({"name": "M", "model": {"tables": []}})


def test_the_model_bim_part_is_json_indented_by_two():
    bim = {"name": "M", "model": {"tables": [{"name": "é"}]}}
    parts = mo.bim_parts(bim)
    assert parts["model.bim"] == json.dumps(bim, indent=2, ensure_ascii=False)
    assert '\n  "model"' in parts["model.bim"] and '\n   "model"' not in parts["model.bim"]
    assert parts["definition.pbism"] == '{\n  "version": "4.0",\n  "settings": {}\n}'
