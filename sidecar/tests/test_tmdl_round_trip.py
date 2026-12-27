"""TMDL round trips (WR-1130..1132): read, save and read again across the fixture corpus, a second save byte for
byte the same as the first, and the TMDL a save writes laid out as Microsoft's TMDL reference has it."""

from __future__ import annotations

import pytest

import ossie_corpus as oc
from fabric_desktop import tmdl

FOLDERS = [e["path"] for e in oc.manifest() if e["kind"] == "tmdl"]


def _lines(files):
    return [line.strip() for text in files.values() for line in text.splitlines()]


@pytest.mark.parametrize("path", FOLDERS, ids=[p.split("/")[-1].split(".")[0] for p in FOLDERS])
def test_every_tmdl_folder_reads_back_the_same_and_saves_byte_identical_twice(path):
    first, _ = tmdl.to_bim(oc.load(oc.entry(path)))
    saved, report = tmdl.from_bim(first)
    assert report == []
    again, _ = tmdl.to_bim(saved)
    assert tmdl.differences(first, again) == [] and tmdl.differences(again, first) == []
    assert again == first  # down to the order of every list
    assert tmdl.from_bim(again)[0] == saved


def test_a_power_bi_style_folder_reads_with_nothing_left_out():
    files = oc.load(oc.entry("tmdl/pbi_style.SemanticModel"))
    _, report = tmdl.to_bim(files)
    assert report == []
    # The files Power BI Desktop lays out the same way save back as they are.
    saved, _ = tmdl.from_bim(tmdl.to_bim(files)[0])
    for path in ("definition/cultures/fr-FR.tmdl", "definition/cultures/en-US.tmdl", "definition/roles/Admins.tmdl"):
        assert saved[path] == files[path]


def _model(**model):
    return {"compatibilityLevel": 1604, "model": {"tables": [], **model}}


def test_one_line_expressions_are_written_after_equals_not_a_colon():
    """WR-1130: an expression property is written ``key = value`` even on one line; ``:`` is for other values."""
    sales = {"name": "Sales",
             "measures": [{"name": "Margin", "expression": "[A] / [B]",
                           "kpi": {"targetExpression": "0.3", "statusExpression": "IF([Margin] > 0.3, 1, -1)",
                                   "trendExpression": "1"}}],
             "columns": [{"name": "A", "dataType": "double", "sourceColumn": "A"}],
             "partitions": [{"name": "Sales", "mode": "import",
                             "source": {"type": "m", "expression": 'Sql.Database("srv", "db")'}}],
             "refreshPolicy": {"incrementalGranularity": "day", "pollingExpression": "DateTime.LocalNow()",
                               "sourceExpression": "Sales"}}
    dates = {"name": "Date", "columns": [{"name": "Date", "dataType": "dateTime", "sourceColumn": "[Date]"}],
             "partitions": [{"name": "Date", "mode": "import",
                             "source": {"type": "calculated", "expression": "CALENDARAUTO()"}}]}
    bim = _model(tables=[sales, dates])
    files, report = tmdl.from_bim(bim)
    assert report == []
    lines = _lines(files)
    for line in ('source = Sql.Database("srv", "db")', "source = CALENDARAUTO()", "targetExpression = 0.3",
                 "statusExpression = IF([Margin] > 0.3, 1, -1)", "trendExpression = 1",
                 "pollingExpression = DateTime.LocalNow()", "sourceExpression = Sales"):
        assert line in lines, line
    keys = ("source", "targetExpression", "statusExpression", "trendExpression", "pollingExpression", "sourceExpression")
    assert not [line for line in lines if line.split(":", 1)[0] in keys]
    back, _ = tmdl.to_bim(files)
    assert tmdl.differences(bim, back) == []


def test_a_calculation_group_s_selection_expressions_are_objects_with_their_format_string():
    """WR-1131: noSelectionExpression and multipleOrEmptySelectionExpression are objects in TMSL, as is a partition's
    dataCoverageDefinition; their formatStringDefinition is a child, not more of the expression."""
    text = ("table 'Time Calc'\n"
            "\tcalculationGroup\n"
            "\t\tprecedence: 10\n"
            "\t\tnoSelectionExpression = SELECTEDMEASURE()\n"
            "\t\tmultipleOrEmptySelectionExpression = BLANK()\n"
            "\t\t\tformatStringDefinition = \"0\"\n"
            "\t\tcalculationItem Current = SELECTEDMEASURE()\n"
            "\tcolumn Period\n"
            "\t\tdataType: string\n"
            "\t\tsourceColumn: Name\n"
            "\tpartition Hot = m\n"
            "\t\tmode: directQuery\n"
            "\t\tsource = Sales\n"
            "\t\tdataCoverageDefinition = RELATED('Date'[Year]) = 2026\n")
    files = {"definition/model.tmdl": "model Model\n", "definition/tables/Time Calc.tmdl": text}
    bim, report = tmdl.to_bim(files)
    assert report == []
    table = bim["model"]["tables"][0]
    group = table["calculationGroup"]
    assert group["noSelectionExpression"] == {"expression": "SELECTEDMEASURE()"}
    assert group["multipleOrEmptySelectionExpression"] == {"expression": "BLANK()",
                                                           "formatStringDefinition": {"expression": '"0"'}}
    assert table["partitions"][0]["dataCoverageDefinition"] == {"expression": "RELATED('Date'[Year]) = 2026"}
    saved, _ = tmdl.from_bim(bim)
    assert saved["definition/tables/Time Calc.tmdl"] == text
    assert tmdl.to_bim(saved)[0] == bim


def test_roles_and_perspectives_keep_model_tmdl_s_order():
    """WR-1132: ``ref role`` and ``ref perspective`` lines order those collections, and a save writes them."""
    files = {"definition/model.tmdl": ("model Model\n\tculture: en-US\n"
                                       "ref role Zeta\nref role Alpha\n"
                                       "ref perspective Sales\nref perspective Finance\n"),
             "definition/roles/Alpha.tmdl": "role Alpha\n\tmodelPermission: read\n",
             "definition/roles/Zeta.tmdl": "role Zeta\n\tmodelPermission: read\n",
             "definition/perspectives/Finance.tmdl": "perspective Finance\n",
             "definition/perspectives/Sales.tmdl": "perspective Sales\n"}
    bim, report = tmdl.to_bim(files)
    assert report == []
    assert [r["name"] for r in bim["model"]["roles"]] == ["Zeta", "Alpha"]
    assert [p["name"] for p in bim["model"]["perspectives"]] == ["Sales", "Finance"]
    saved, _ = tmdl.from_bim(bim)
    model = saved["definition/model.tmdl"].splitlines()
    assert [line for line in model if line.startswith("ref ")] == [
        "ref role Zeta", "ref role Alpha", "ref perspective Sales", "ref perspective Finance"]
    assert tmdl.to_bim(saved)[0] == bim
    # One role or perspective needs no order, so none is written, as Microsoft's serializer does.
    one, _ = tmdl.from_bim(_model(roles=[{"name": "Only", "modelPermission": "read"}]))
    assert "ref role" not in one["definition/model.tmdl"]


def test_keywords_property_names_and_enum_values_read_in_any_case():
    """WR-1134: Microsoft's TMDL reader takes any case, so ``Table`` is a table, not a line left out."""
    files = {"definition/model.tmdl": "Model Model\n\tCulture: en-US\nREF TABLE t\n",
             "definition/tables/t.tmdl": ("Table t\n\tMeasure m = 1\n\t\tFormatString: 0\n"
                                          "\tColumn c\n\t\tDataType: Int64\n\t\tISHIDDEN\n\t\tSourceColumn: c\n"
                                          "\t\tSummarizeBy: None\n")}
    bim, report = tmdl.to_bim(files)
    assert report == []
    assert bim["model"]["culture"] == "en-US"
    table = bim["model"]["tables"][0]
    assert table["measures"] == [{"name": "m", "expression": "1", "formatString": "0"}]
    assert table["columns"] == [{"name": "c", "dataType": "int64", "isHidden": True, "sourceColumn": "c",
                                 "summarizeBy": "none"}]
    camel = {"definition/model.tmdl": "model Model\n\tculture: en-US\nref table t\n",
             "definition/tables/t.tmdl": ("table t\n\tmeasure m = 1\n\t\tformatString: 0\n"
                                          "\tcolumn c\n\t\tdataType: int64\n\t\tisHidden\n\t\tsourceColumn: c\n"
                                          "\t\tsummarizeBy: none\n")}
    assert tmdl.to_bim(camel)[0] == bim
    # Names keep their case: only keywords, property names and enum values are read in any case.
    assert tmdl.to_bim({"definition/tables/T.tmdl": "TABLE Sales\n\tCOLUMN Amount\n\t\tsourceColumn: Amount\n"})[0][
        "model"]["tables"][0]["columns"][0]["name"] == "Amount"


def test_an_object_s_value_after_equals_is_kept_or_named_never_dropped():
    """WR-1135: ``member <name> = <type>`` and ``dataSource <name> = <type>`` keep the type; on any other object a
    value after ``=`` is named in the report instead of vanishing."""
    files = {"definition/model.tmdl": "model Model\n",
             "definition/roles/r.tmdl": ("role r\n\tmodelPermission: read\n"
                                         "\tmember 'Sales readers' = activeDirectory\n"
                                         "\tmember 'a@contoso.com'\n\t\tidentityProvider: AzureAD\n"),
             "definition/dataSources.tmdl": "dataSource 'SQL/srv;db' = structured\n\toptions: {}\n"}
    bim, report = tmdl.to_bim(files)
    assert report == []
    assert bim["model"]["roles"][0]["members"] == [
        {"memberType": "activeDirectory", "memberName": "Sales readers"},
        {"identityProvider": "AzureAD", "memberName": "a@contoso.com"}]
    assert bim["model"]["dataSources"][0]["type"] == "structured"
    saved, _ = tmdl.from_bim(bim)
    assert "\tmember 'Sales readers' = activeDirectory" in saved["definition/roles/r.tmdl"].splitlines()
    assert saved["definition/dataSources.tmdl"].startswith("dataSource 'SQL/srv;db' = structured\n")
    assert tmdl.to_bim(saved)[0] == bim
    _, report = tmdl.to_bim({"definition/tables/t.tmdl": "table t = what\n\tcolumn c\n\t\tsourceColumn: c\n"})
    assert [r["object"] for r in report] == ["table 't' = what"]
