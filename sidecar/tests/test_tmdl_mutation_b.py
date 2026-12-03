"""Mutation batch 582 (docs/quality/mutation/batch-582.md): tmdl.py's nesting limit, the refusals of input that
isn't a model, a column reference with an empty side, a culture with no translations, and file names."""

from __future__ import annotations

import pytest

from fabric_desktop import tmdl


def _nested(levels: int):
    value: dict = {}
    for _ in range(levels):
        value = {"a": value}
    return value


def test_too_deep_is_past_64_levels_and_a_plain_bool():
    assert tmdl.MAX_DEPTH == 64
    assert tmdl.too_deep(_nested(64)) is False
    assert tmdl.too_deep(_nested(65)) is True
    assert tmdl.too_deep({"a": [1, 2]}) is False


def test_from_bim_refuses_a_model_nested_too_deep():
    with pytest.raises(ValueError, match="nested too deeply to be a semantic model"):
        tmdl.from_bim({"model": _nested(70)})


@pytest.mark.parametrize("files", [["model.tmdl"], {"definition/model.tmdl": 3}, {1: "model Model\n"}])
def test_to_bim_refuses_what_isnt_a_folder_of_files(files):
    with pytest.raises(ValueError, match="A model's TMDL is a folder of files"):
        tmdl.to_bim(files)


@pytest.mark.parametrize("ref", [".x", "t.", " .x"])
def test_column_ref_with_an_empty_side_is_refused(ref):
    with pytest.raises(ValueError, match="not a column reference"):
        tmdl.column_ref(ref)


def test_a_culture_without_translations_is_kept():
    bim, report = tmdl.to_bim({"definition/model.tmdl": "model Model\n\tculture: en-US\n",
                               "definition/cultures/en-US.tmdl": "cultureInfo en-US\n"})
    assert bim["model"]["cultures"] == [{"name": "en-US"}]
    assert report == []


def test_file_name_counts_up_past_names_taken():
    taken: set[str] = set()
    assert [tmdl.file_name("Sales", taken) for _ in range(3)] == ["Sales", "Sales (2)", "Sales (3)"]
    assert tmdl.file_name("SALES", taken) == "SALES (4)"


def _table_text(table: dict) -> str:
    files, report = tmdl.from_bim({"name": "M", "compatibilityLevel": 1604, "model": {"tables": [table]}})
    assert report == []
    return files["definition/tables/T.tmdl"]


def test_a_true_property_is_written_as_its_bare_name():
    text = _table_text({"name": "T", "columns": [{"name": "c", "dataType": "int64", "isHidden": True,
                                                  "sourceColumn": "c"}]})
    assert text == "table T\n\tcolumn c\n\t\tdataType: int64\n\t\tisHidden\n\t\tsourceColumn: c\n"


def test_a_multi_line_format_string_expression_is_indented_under_its_property():
    text = _table_text({"name": "T", "measures": [{"name": "m", "expression": "1",
                                                   "formatStringDefinition": {"expression": 'IF(1,\n"0")'}}]})
    assert text == ('table T\n\tmeasure m = 1\n\t\tformatStringDefinition = ```\n\t\t\tIF(1,\n\t\t\t"0")\n'
                    '\t\t\t```\n')


@pytest.mark.parametrize("bim", [[], {"model": "x"}, {"model": ["t"]}])
def test_from_bim_refuses_what_isnt_a_model(bim):
    with pytest.raises(ValueError, match="isn't a semantic model"):
        tmdl.from_bim(bim)


def test_a_culture_whose_translations_arent_an_object_is_kept_and_reported():
    bim, report = tmdl.to_bim({"definition/model.tmdl": "model Model\n\tculture: en-US\n",
                               "definition/cultures/en-US.tmdl": "cultureInfo en-US\n\ttranslations: x\n"})
    assert bim["model"]["cultures"] == [{"name": "en-US"}]
    assert [(r["object"], r["kind"]) for r in report] == [("culture 'en-US' translations", "lost")]


def test_a_translated_description_over_several_lines_is_indented_under_it():
    bim = {"name": "M", "compatibilityLevel": 1604, "model": {
        "tables": [{"name": "T", "columns": [{"name": "c", "dataType": "int64", "sourceColumn": "c"}]}],
        "cultures": [{"name": "fr-FR", "translations": {"model": {"name": "Model", "tables": [
            {"name": "T", "translatedDescription": "ligne un\nligne deux"}]}}}]}}
    files, report = tmdl.from_bim(bim)
    assert report == []
    assert files["definition/cultures/fr-FR.tmdl"] == (
        "cultureInfo fr-FR\n\n\ttranslations\n\t\tmodel Model\n\t\t\ttable T\n\t\t\t\tdescription = ```\n"
        "\t\t\t\t\tligne un\n\t\t\t\t\tligne deux\n\t\t\t\t\t```\n\n")
