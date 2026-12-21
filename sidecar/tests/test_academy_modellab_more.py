"""model_lab follow-up checks (DP-600 E106, E109, E124 and synonyms): hierarchy level order, perspective
contents, synonyms from cultures/*.tmdl, field parameter NAMEOF rows and aggregation alternateOf. The model
is read with the TMDL reader; nothing runs."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.academy import modellab

D = "definition/"
FILES = {
    D + "model.tmdl": "model Model\n\tculture: en-US\n",
    D + "tables/Sales.tmdl": "table Sales\n\n\tmeasure Total = SUM(Sales[Amount])\n\n\tcolumn Amount\n\t\tdataType: decimal\n"
                             "\t\tsourceColumn: Amount\n\n\tcolumn Cost\n\t\tdataType: decimal\n\t\tsourceColumn: Cost\n\n"
                             "\tpartition Sales = m\n\t\tmode: import\n\t\tsource = 1\n",
    D + "tables/Sales Agg.tmdl": "table 'Sales Agg'\n\n\tcolumn Total\n\t\tdataType: decimal\n\t\tsourceColumn: Total\n\n"
                                 "\t\talternateOf\n\t\t\tbaseColumn: Sales.Amount\n\t\t\tsummarization: sum\n\n"
                                 "\tpartition 'Sales Agg' = m\n\t\tmode: import\n\t\tsource = 1\n",
    D + "tables/Date.tmdl": "table Date\n\n\tcolumn Year\n\t\tdataType: int64\n\t\tsourceColumn: Year\n\n"
                            "\tcolumn Month\n\t\tdataType: int64\n\t\tsourceColumn: Month\n\n\thierarchy Calendar\n\n"
                            "\t\tlevel Year\n\t\t\tcolumn: Year\n\n\t\tlevel Month\n\t\t\tcolumn: Month\n\n"
                            "\tpartition Date = m\n\t\tmode: import\n\t\tsource = 1\n",
    D + "tables/Metric.tmdl": "table Metric\n\n\tcolumn Metric\n\t\tdataType: string\n\t\tsourceColumn: [Value1]\n\n"
                              "\t\textendedProperty ParameterMetadata =\n\t\t\t\t{\n\t\t\t\t  \"version\": 3,\n\t\t\t\t  \"kind\": 2\n\t\t\t\t}\n\n"
                              "\tpartition Metric = calculated\n\t\tmode: import\n\t\tsource =\n\t\t\t\t{\n"
                              "\t\t\t\t    (\"Total\", NAMEOF('Sales'[Total]), 0),\n"
                              "\t\t\t\t    (\"Amount\", NAMEOF(Sales[Amount]), 1)\n\t\t\t\t}\n",
    D + "perspectives/Sales view.tmdl": "perspective 'Sales view'\n\n\tperspectiveTable Sales\n\n\t\tperspectiveMeasure Total\n\n"
                                        "\t\tperspectiveColumn Amount\n",
    D + "cultures/en-US.tmdl": "cultureInfo en-US\n\n\tlinguisticMetadata =\n\t\t\t{\n\t\t\t  \"Version\": \"1.0.0\",\n"
                               "\t\t\t  \"Language\": \"en-US\",\n\t\t\t  \"Entities\": {\n\t\t\t    \"sales.amount\": {\n"
                               "\t\t\t      \"Definition\": {\"Binding\": {\"ConceptualEntity\": \"Sales\", \"ConceptualProperty\": \"Amount\"}},\n"
                               "\t\t\t      \"Terms\": [{\"amount\": {}}, {\"revenue\": {\"State\": \"Authored\"}}]\n\t\t\t    },\n"
                               "\t\t\t    \"sales\": {\n\t\t\t      \"Definition\": {\"Binding\": {\"ConceptualEntity\": \"Sales\"}},\n"
                               "\t\t\t      \"Terms\": [{\"orders\": {}}]\n\t\t\t    }\n\t\t\t  }\n\t\t\t}\n\t\tcontentType: json\n",
}


def check(c: dict, files: dict[str, str] | None = None) -> dict:
    assert modellab.check_problems(c) == [], modellab.check_problems(c)
    files = FILES if files is None else files
    return modellab._check(c, modellab.read(files), files)


def edit(path: str, old: str, new: str) -> dict[str, str]:
    assert old in FILES[D + path]
    return {**FILES, D + path: FILES[D + path].replace(old, new)}


def test_the_project_reads_cleanly() -> None:
    assert check({"kind": "definition_reads"})["passed"]


# ---- hierarchy (E124)

def test_hierarchy_levels_in_order() -> None:
    c = {"kind": "hierarchy", "table": "Date", "name": "calendar", "levels": ["Year", "Month"]}
    assert check(c)["passed"]
    out = check({**c, "levels": ["Month", "Year"]})
    assert not out["passed"] and "wrong order" in out["detail"]
    assert "needs 1 levels" in check({**c, "levels": ["Year"]})["detail"]
    assert "no hierarchy" in check({**c, "name": "Fiscal"})["detail"]


# ---- perspective (E124)

def test_perspective_contents() -> None:
    c = {"kind": "perspective", "name": "Sales view", "includes": ["Sales", "Sales.Total", "Sales.Amount"], "excludes": ["Sales.Cost", "Date"]}
    assert check(c)["passed"]
    assert "doesn't include Sales.Cost" in check({"kind": "perspective", "name": "Sales view", "includes": ["Sales.Cost"]})["detail"]
    assert "still includes Sales.Amount" in check({**c, "excludes": ["Sales.Amount"]})["detail"]
    assert "no perspective" in check({**c, "name": "Finance"})["detail"]


# ---- synonyms (cultures/*.tmdl)

def test_synonyms_from_linguistic_metadata() -> None:
    c = {"kind": "synonyms", "terms": {"Sales.Amount": ["Revenue"], "Sales": ["orders"]}}
    assert check(c)["passed"] and check({**c, "culture": "en-US"})["passed"]
    out = check({"kind": "synonyms", "terms": {"Sales.Amount": ["turnover", "takings"]}})
    assert not out["passed"] and "no synonym 'turnover' (1 more missing)" in out["detail"]
    assert "no synonym" in check({"kind": "synonyms", "terms": {"Sales.Cost": ["spend"]}})["detail"]
    assert "no linguistic metadata for fr-FR" in check({**c, "culture": "fr-FR"})["detail"]
    no_culture = {k: v for k, v in FILES.items() if "cultures/" not in k}
    assert "no linguistic metadata" in check(c, no_culture)["detail"]


def test_synonyms_never_take_the_table_terms_for_a_column() -> None:
    assert not check({"kind": "synonyms", "terms": {"Sales.Amount": ["orders"]}})["passed"]


# ---- field parameter (E106)

def test_field_parameter_nameof_rows() -> None:
    c = {"kind": "field_parameter", "table": "Metric", "fields": ["Sales.Total", "'Sales'.Amount"]}
    assert check(c)["passed"]
    out = check({**c, "fields": ["Sales.Amount", "Sales.Total"]})
    assert not out["passed"] and "another order" in out["detail"]
    assert "not the same set" in check({**c, "fields": ["Sales.Total", "Sales.Cost"]})["detail"]
    assert "no NAMEOF rows" in check({**c, "table": "Sales"})["detail"]
    plain = edit("tables/Metric.tmdl", "extendedProperty ParameterMetadata", "extendedProperty Other")
    assert "ParameterMetadata" in check(c, plain)["detail"]


def test_nameof_scan_is_linear_on_long_learner_text() -> None:
    long = edit("tables/Metric.tmdl", "(\"Total\", NAMEOF('Sales'[Total]), 0),", "(\"Total\", NAMEOF(" + "'" * 40000 + "a" * 40000 + "), 0),")
    start = time.thread_time()
    modellab._check({"kind": "field_parameter", "table": "Metric", "fields": ["Sales.Amount"]}, modellab.read(long), long)
    assert time.thread_time() - start < 2.0


def test_nameof_scan_is_linear_on_runs_of_spaces() -> None:
    start = time.thread_time()
    assert list(modellab._NAMEOF.finditer("NAMEOF(" + " " * 200_000)) == []
    assert list(modellab._NAMEOF.finditer("NAMEOF(" + " " * 100_000 + "a" + " " * 100_000)) == []
    assert time.thread_time() - start < 1.0
    got = [(m.group(1), m.group(2)) for m in modellab._NAMEOF.finditer("NAMEOF( Sales Table [Amount] ) NAMEOF('it''s'[x]) NAMEOF(T[c])")]
    assert got == [("Sales Table", "Amount"), ("'it''s'", "x"), ("T", "c")]


# ---- aggregation (E109)

def test_aggregation_alternate_of() -> None:
    c = {"kind": "aggregation", "table": "Sales Agg", "columns": {"Total": {"base": "Sales.Amount", "summarization": "sum"}}}
    assert check(c)["passed"]
    assert "should be max" in check({**c, "columns": {"Total": {"base": "Sales.Amount", "summarization": "max"}}})["detail"]
    assert "should stand for Sales.Cost" in check({**c, "columns": {"Total": {"base": "Sales.Cost", "summarization": "sum"}}})["detail"]
    assert "no column Count" in check({**c, "columns": {"Count": {"base": "Sales.Amount", "summarization": "count"}}})["detail"]
    plain = edit("tables/Sales Agg.tmdl", "\t\talternateOf\n\t\t\tbaseColumn: Sales.Amount\n\t\t\tsummarization: sum\n\n", "")
    assert "no alternateOf" in check(c, plain)["detail"]


@pytest.mark.parametrize(("c", "says"), [
    ({"kind": "hierarchy", "table": "Date", "name": "Calendar"}, "check hierarchy needs"),
    ({"kind": "perspective", "name": "P"}, "check perspective needs"),
    ({"kind": "perspective", "name": "P", "includes": ["Sales"], "excludes": "Date"}, "excludes is a list"),
    ({"kind": "synonyms", "terms": {"Sales": "orders"}}, "check synonyms needs terms"),
    ({"kind": "synonyms", "terms": {"Sales": [f"t{i}" for i in range(51)]}}, "at most 50"),
    ({"kind": "synonyms", "terms": {"Sales": ["x"]}, "culture": ""}, "culture is a name"),
    ({"kind": "field_parameter", "table": "Metric", "fields": ["Total"]}, "check field_parameter needs"),
    ({"kind": "aggregation", "table": "Sales Agg", "columns": {"Total": {"base": "Amount", "summarization": "sum"}}}, "check aggregation needs"),
    ({"kind": "aggregation", "table": "Sales Agg", "columns": {"Total": {"base": "Sales.Amount", "summarization": "average"}}}, "check aggregation needs"),
])
def test_check_problems(c: dict, says: str) -> None:
    assert any(says in p for p in modellab.check_problems(c)), modellab.check_problems(c)


def test_every_new_kind_is_a_check() -> None:
    assert {"hierarchy", "perspective", "synonyms", "field_parameter", "aggregation"} <= set(modellab.CHECKS)
