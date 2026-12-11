"""academy/modellab.py (WR-881): semantic model definition exercises. A small Power BI project is written to a
temporary exercise folder; change sets are applied as text and read with the TMDL reader. Nothing runs,
nothing reaches the network, and no Power BI engine is used."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

import pytest

from fabric_desktop.academy import exercises, lab, modellab
from fabric_desktop.academy.modellab import Refused

SM = "Sales.SemanticModel"
SALES = """/// Order lines
table Sales
\tmeasure 'Total Sales' = SUMX ( Sales, Sales[Quantity] * Sales[Price] )
\t\tformatString: #,0.00
\t\tdisplayFolder: Revenue
\t\tdescription: Quantity times price.
\tcolumn CustomerKey
\t\tdataType: int64
\t\tisHidden
\t\tsourceColumn: CustomerKey
\tcolumn Quantity
\t\tdataType: int64
\t\tdescription: Units sold.
\t\tsourceColumn: Quantity
\tcolumn Price
\t\tdataType: decimal
\t\tdescription: Unit price.
\t\tsourceColumn: Price
\tpartition Sales = m
\t\tmode: directQuery
\t\tsource = let s = 1 in s
"""
CUSTOMER = """/// Customers
table Customer
\tcolumn CustomerKey
\t\tdataType: int64
\t\tisHidden
\t\tsourceColumn: CustomerKey
\tcolumn Region
\t\tdataType: string
\t\tdescription: Sales region.
\t\tsourceColumn: Region
\tpartition Customer = m
\t\tmode: dual
\t\tsource = let c = 1 in c
"""
REL = """relationship SalesCustomer
\tfromColumn: Sales.CustomerKey
\ttoColumn: Customer.CustomerKey
"""
ROLE = """role West
\tmodelPermission: read
\ttablePermission Customer = [Region] = "West"
"""
PBIP = {"version": "1.0", "artifacts": [{"report": {"path": "Sales.Report"}}]}
PBIR = {"version": "4.0", "datasetReference": {"byPath": {"path": "../Sales.SemanticModel"}}}
PBISM = {"version": "4.0"}
PBIDS = {"version": "0.1", "connections": [{"details": {"protocol": "tds", "address": {
    "server": "abc.datawarehouse.fabric.microsoft.com", "database": "LH_Gold"}}, "mode": "DirectQuery"}]}

# The starter: the relationship, the role and the measure aren't there yet, and the key is visible.
START = {
    "Sales.pbip": json.dumps(PBIP),
    "Sales.Report/definition.pbir": json.dumps(PBIR),
    f"{SM}/definition.pbism": json.dumps(PBISM),
    f"{SM}/definition/model.tmdl": "model Model\n\tculture: en-US\n",
    f"{SM}/definition/tables/Sales.tmdl": SALES.split("\tmeasure")[0]
    + SALES.split("\t\tdescription: Quantity times price.\n")[1].replace("\t\tisHidden\n", "", 1),
    f"{SM}/definition/tables/Customer.tmdl": CUSTOMER,
    "source.pbids": json.dumps(PBIDS),
}
VALIDATION = [
    {"kind": "definition_reads"},
    {"kind": "objects_present", "objects": [{"kind": "table", "name": "sales"}, {"kind": "measure", "table": "Sales",
                                                                                "name": "Total Sales"},
                                            {"kind": "role", "name": "West"}],
     "absent": [{"kind": "table", "name": "Flat"}]},
    {"kind": "relationship", "from": "Sales.CustomerKey", "to": "Customer.CustomerKey", "cardinality": "many_to_one",
     "cross_filter": "single", "active": True},
    {"kind": "hidden", "hidden": ["Sales.CustomerKey", "Customer.CustomerKey"], "visible": ["Customer.Region"]},
    {"kind": "measure", "table": "Sales", "name": "Total Sales", "contains": ["SUMX(Sales,", "Sales[Price]"],
     "format_string": "#,0.00", "display_folder": "Revenue", "description": True},
    {"kind": "role", "name": "West", "filters": {"Customer": ["[Region] = \"West\""]}, "no_filter": ["Sales"]},
    {"kind": "storage_mode", "tables": {"Sales": "directQuery", "Customer": "dual"}},
    {"kind": "documented", "objects": ["Sales", "Customer", "Sales.Total Sales", "Customer.Region"],
     "display_folders": {"Sales.Total Sales": "Revenue"}},
    {"kind": "no_findings", "rules": ["SM001", "SM002", "SM004", "SM005"]},
    {"kind": "pbip_opens"},
    {"kind": "pbids", "protocol": "tds", "address": {"database": "lh_gold"}, "mode": "DirectQuery"},
]


def _section(path, text):
    return f"// file: {path}\n{text}"


SOLUTION = "// The star: a measure, the hidden key, the relationship and the West role.\n" + "".join([
    _section(f"{SM}/definition/tables/Sales.tmdl", SALES),
    _section(f"{SM}/definition/relationships.tmdl", REL),
    _section(f"{SM}/definition/roles/West.tmdl", ROLE)])


def _exercise(tmp_path: Path, validation=None, definition=None) -> tuple[Path, dict]:
    folder = Path(tempfile.mkdtemp(dir=tmp_path)) / "E900"   # a fresh exercise folder for every call
    folder.mkdir()
    files, mapping = [], {}
    for n, (path, text) in enumerate(sorted((definition or START).items())):
        name = f"f{n}.txt"
        (folder / name).write_text(text, encoding="utf-8")
        files.append(name)
        mapping[path] = name
    (folder / "changes.tmdl").write_text("// Write your change set here.\n", encoding="utf-8")
    ex = {"id": "E900", "adapter": "model_lab", "starter": "changes.tmdl", "files": files, "definition": mapping,
          "validation": validation if validation is not None else VALIDATION}
    return folder, ex


def _grade(tmp_path, text, validation=None, definition=None):
    folder, ex = _exercise(tmp_path, validation, definition)
    return modellab.grade(text, folder, ex)


def _failed(result):
    return {r["kind"]: r["detail"] for r in result["results"] if not r["passed"]}


# ---- the whole exercise

def test_the_solution_passes_every_check(tmp_path):
    got = _grade(tmp_path, SOLUTION)
    assert got["passed"], _failed(got)
    assert len(got["results"]) == len(VALIDATION)


def test_the_starter_fails(tmp_path):
    got = _grade(tmp_path, "// Write your change set here.\n")
    assert not got["passed"]
    failed = _failed(got)
    assert failed["relationship"] == "The model has no relationship from Sales.CustomerKey to Customer.CustomerKey."
    assert failed["objects_present"] == "The model has no measure Sales[Total Sales]."
    assert failed["hidden"] == "Sales.CustomerKey is visible; it should be hidden."
    assert "definition_reads" not in failed and "pbids" not in failed and "pbip_opens" not in failed


@pytest.mark.parametrize(("change", "kind", "detail"), [
    (lambda s: s.replace("toColumn: Customer.CustomerKey\n", "toColumn: Customer.CustomerKey\n\tcrossFilteringBehavior: bothDirections\n"),
     "relationship", ("The relationship from Sales.CustomerKey to Customer.CustomerKey filters in both directions; it should "
                     "filter in one direction.")),
    (lambda s: s.replace("toColumn: Customer.CustomerKey\n", "toColumn: Customer.CustomerKey\n\tisActive: false\n"),
     "relationship", "The relationship from Sales.CustomerKey to Customer.CustomerKey is inactive; it should be active."),
    (lambda s: s.replace("toColumn: Customer.CustomerKey\n", "toColumn: Customer.CustomerKey\n\ttoCardinality: many\n"),
     "relationship", "The relationship from Sales.CustomerKey to Customer.CustomerKey is many to many; it should be many to one."),
    (lambda s: s.replace("SUMX ( Sales, Sales[Quantity] * Sales[Price] )", "SUM ( Sales[Quantity] )"),
     "measure", "Total Sales's expression doesn't use SUMX(Sales,."),
    (lambda s: s.replace("formatString: #,0.00", "formatString: 0"), "measure",
     "Total Sales's format string is '0'; it should be '#,0.00'."),
    (lambda s: s.replace('[Region] = "West"', '[Region] = "East"'), "role",
     "Role West's filter on Customer doesn't use [Region] = \"West\"."),
    (lambda s: s.replace("mode: directQuery", "mode: import"), "storage_mode", "Sales is import; it should be directQuery."),
    (lambda s: s.replace("\t\tdescription: Unit price.\n", "").replace("/// Order lines\n", ""), "documented",
     "Sales has no description."),
])
def test_a_planted_mistake_fails_its_check(tmp_path, change, kind, detail):
    got = _grade(tmp_path, change(SOLUTION))
    assert not got["passed"]
    assert _failed(got)[kind] == detail


def test_quotes_around_a_table_name_in_a_reference_dont_matter(tmp_path):
    assert modellab._squash("'Sales'[Price]") == modellab._squash("Sales[Price]") == "sales[price]"
    assert modellab._squash("'Sales Order'[Amount]") == modellab._squash("Sales Order [Amount]")
    assert modellab._squash("'It''s'[A]") == "it's[a]"
    assert modellab._squash("\"'x'\"") == "\"'x'\""          # quotes not before a reference stay
    assert modellab._squash("'Store''s'[Region] + 'x'") == "store's[region]+'x'"
    assert modellab._squash("\"'a'[b]\" & 'T' [c]") == "\"'a'[b]\"&t[c]"   # a string literal is left as it is
    quoted = SOLUTION.replace("Sales[Quantity] * Sales[Price]", "'Sales'[Quantity] * 'Sales'[Price]").replace(
        '[Region] = "West"', "'Customer'[Region] = \"West\"")
    check = [VALIDATION[4], {"kind": "role", "name": "West", "filters": {"Customer": ["Customer[Region]"]}}]
    assert _grade(tmp_path, quoted, check)["passed"]


def test_squash_is_linear_on_runs_of_quotes():
    started = time.thread_time()
    for text in ("'" * 200_000, "'a''" * 50_000, "\"" * 200_000, "'x'[" * 50_000):
        modellab._squash(text)
    for line in ("// file: a" + " " * 500_000 + "x", "// file:" + " \t" * 250_000):
        with pytest.raises(Refused):
            modellab.parse(line)
    assert time.thread_time() - started < 5


def test_names_are_compared_without_case(tmp_path):
    text = SOLUTION.replace("fromColumn: Sales.CustomerKey", "fromColumn: sales.customerkey")
    assert _grade(tmp_path, text)["passed"]


def test_a_relationship_written_from_the_one_side_counts_with_its_cardinality_swapped(tmp_path):
    rel = ("relationship r\n\tfromColumn: Customer.CustomerKey\n\tfromCardinality: one\n\ttoColumn: Sales.CustomerKey\n"
           "\ttoCardinality: many\n")
    text = SOLUTION.replace(REL, rel)
    assert _grade(tmp_path, text)["passed"]


def test_an_absent_relationship(tmp_path):
    check = [{"kind": "relationship", "from": "Sales.CustomerKey", "to": "Customer.CustomerKey", "absent": True}]
    assert _failed(_grade(tmp_path, SOLUTION, check)) == {
        "relationship": "The model still relates Sales.CustomerKey to Customer.CustomerKey."}
    assert _grade(tmp_path, "", check)["passed"]


def test_no_findings_names_the_rule_and_object(tmp_path):
    text = SOLUTION.replace("\t\tisHidden\n\t\tsourceColumn: CustomerKey\n\tcolumn Quantity",
                            "\t\tsourceColumn: CustomerKey\n\tcolumn Quantity")
    failed = _failed(_grade(tmp_path, text))
    assert failed["no_findings"].startswith("SM004 Foreign keys are hidden: Sales.CustomerKey")


def test_rls_and_ols(tmp_path):
    role = ROLE + "\ttablePermission Sales\n\t\tcolumnPermission Price = none\n\ttablePermission Customer2\n"
    check = [{"kind": "role", "name": "west", "model_permission": "read", "ols": {"Sales.Price": "none", "Customer": "read"}}]
    assert _grade(tmp_path, SOLUTION.replace(ROLE, role), check)["passed"]
    check[0]["ols"] = {"Sales": "none"}
    assert _failed(_grade(tmp_path, SOLUTION.replace(ROLE, role), check)) == {"role": "Role west can see Sales; it should hide it."}


# ---- reading

def test_a_line_the_reader_does_not_understand_fails_definition_reads(tmp_path):
    text = SOLUTION.replace("\tpartition Sales = m", "\twhat is this\n\tpartition Sales = m")
    failed = _failed(_grade(tmp_path, text, [{"kind": "definition_reads"}]))
    assert failed["definition_reads"].startswith("Sales:") or "not understood" in failed["definition_reads"]


def test_tmdl_outside_a_definition_folder_is_refused(tmp_path):
    text = SOLUTION + _section("loose.tmdl", "table Loose\n")
    failed = _failed(_grade(tmp_path, text, [{"kind": "definition_reads"}, {"kind": "storage_mode", "tables": {"Sales": "import"}}]))
    assert failed["definition_reads"] == "loose.tmdl isn't in a definition folder; TMDL files go under definition/."
    assert failed["storage_mode"] == failed["definition_reads"]


def test_two_models_are_refused(tmp_path):
    text = SOLUTION + _section("Other.SemanticModel/definition/model.tmdl", "model Model\n")
    assert "2 definition folders" in _failed(_grade(tmp_path, text, [{"kind": "definition_reads"}]))["definition_reads"]


def test_bad_json_fails_definition_reads_and_pbids(tmp_path):
    text = _section("source.pbids", "{not json")
    failed = _failed(_grade(tmp_path, SOLUTION + text, [{"kind": "definition_reads"}, VALIDATION[-1]]))
    assert failed["definition_reads"].startswith("source.pbids isn't valid JSON")
    assert failed["pbids"] == failed["definition_reads"]


def test_deeply_nested_json_is_not_read(tmp_path):
    deep = "[" * 100 + "]" * 100
    got = modellab.read({"a.json": deep})
    assert got["problems"] == ["a.json nests too deeply to be read."]


def test_json_nested_past_the_parsers_stack_is_a_learner_message(tmp_path):
    assert modellab.read({"x.json": "[" * 200_000})["problems"] == ["x.json nests too deeply to be read."]
    got = _grade(tmp_path, SOLUTION + _section("x.json", "[" * 200_000), [{"kind": "definition_reads"}])
    assert _failed(got) == {"definition_reads": "x.json nests too deeply to be read."}


def test_no_tables(tmp_path):
    got = modellab.read({"definition/model.tmdl": "model Model\n"})
    assert got["problems"] == ["The model has no tables."]


# ---- the change set

def test_parse_and_apply():
    changes = modellab.parse("// a note\n//File :  definition/tables/A.tmdl \t\ntable A\n// delete: definition/tables/B.tmdl\n")
    assert changes == {"definition/tables/A.tmdl": "table A\n", "definition/tables/B.tmdl": None}
    files = modellab.apply({"definition/tables/B.tmdl": "x", "c.pbids": "{}"}, changes)
    assert files == {"definition/tables/A.tmdl": "table A\n", "c.pbids": "{}"}


@pytest.mark.parametrize(("text", "message"), [
    ("table A\n", "Line 1: start each file with a line like // file: definition/tables/Sales.tmdl."),
    ("// file: ../x.tmdl\n", "Line 1: '../x.tmdl' isn't a file path in the project"),
    ("// file: /abs.tmdl\n", "Line 1: '/abs.tmdl' isn't a file path"),
    ("// file: definition/run.exe\n", "isn't a file path"),
    ("// file: definition/CON.tmdl\n", "isn't a file path"),
    ("// file: a.tmdl\n// file: a.tmdl\n", "Line 2: a.tmdl is in the change set twice."),
    ("// file: " + "/".join(["d"] * 10) + "/a.tmdl\n", "isn't a file path"),
])
def test_parse_refuses(text, message):
    with pytest.raises(Refused, match=None) as err:
        modellab.parse(text)
    assert message in str(err.value)


def test_size_limits():
    with pytest.raises(Refused, match="over 2 MB"):
        modellab.parse("x" * (modellab.MAX_BYTES + 1))
    with pytest.raises(Refused, match="more than 500 files"):
        modellab.apply({f"definition/t{i}.tmdl": "" for i in range(501)}, {})
    with pytest.raises(Refused, match="over 5 MB"):
        modellab.apply({"definition/a.tmdl": "x" * (modellab.MAX_PROJECT_BYTES + 1)}, {})
    assert modellab.read({"big.json": " " * (modellab.MAX_JSON_BYTES + 1)})["problems"] == ["big.json is over 1 MB, so it wasn't read."]


def test_a_refused_change_set_fails_every_check_with_the_reason(tmp_path):
    got = _grade(tmp_path, "table Oops\n")
    assert not got["passed"] and {r["detail"] for r in got["results"]} == {
        "Line 1: start each file with a line like // file: definition/tables/Sales.tmdl."}


def test_backslashes_and_platform_files():
    assert modellab.project_path("Sales.SemanticModel\\definition\\model.tmdl") == "Sales.SemanticModel/definition/model.tmdl"
    assert modellab.project_path("Sales.SemanticModel/.platform") == "Sales.SemanticModel/.platform"


def test_split_ref():
    assert modellab.split_ref("Sales.Amount") == ("Sales", "Amount")
    assert modellab.split_ref("'Sales Order'.Amount") == ("Sales Order", "Amount")
    assert modellab.split_ref("'It''s.odd'.'A B'") == ("It's.odd", "A B")
    assert modellab.split_ref("Sales") == ("Sales", None)


# ---- the other checks

def test_calculation_group(tmp_path):
    calc = ("table 'Time Calc'\n\tcalculationGroup\n\t\tprecedence: 10\n"
            "\t\tcalculationItem YTD = CALCULATE ( SELECTEDMEASURE (), DATESYTD ( 'Date'[Date] ) )\n"
            "\t\t\tformatStringDefinition = \"#,0\"\n"
            "\t\tcalculationItem PY = CALCULATE ( SELECTEDMEASURE (), SAMEPERIODLASTYEAR ( 'Date'[Date] ) )\n"
            "\tcolumn Name\n\t\tdataType: string\n\t\tsourceColumn: Name\n")
    text = SOLUTION + _section(f"{SM}/definition/tables/Time Calc.tmdl", calc)
    check = {"kind": "calculation_group", "table": "Time Calc", "items": ["YTD", "PY"], "ordered": True, "precedence": 10,
             "item_contains": {"YTD": ["DATESYTD("]}, "format_items": ["YTD"]}
    assert _grade(tmp_path, text, [check])["passed"]
    for change, detail in [({"items": ["PY", "YTD"]}, "Time Calc's items aren't in the order PY, YTD."),
                           ({"precedence": 20}, "Time Calc's precedence is 10; it should be 20."),
                           ({"format_items": ["PY"]}, "Time Calc's item PY has no format string expression."),
                           ({"items": ["QTD"]}, "Time Calc has no item QTD."),
                           ({"table": "Sales"}, "The model has no calculation group Sales.")]:
        assert _failed(_grade(tmp_path, text, [{**check, **change}])) == {"calculation_group": detail}


def test_refresh_policy(tmp_path):
    policy = ("\trefreshPolicy\n\t\tpolicyType: basic\n\t\trollingWindowGranularity: year\n\t\trollingWindowPeriods: 5\n"
              "\t\tincrementalGranularity: day\n\t\tincrementalPeriods: 10\n\t\tpollingExpression = 1\n"
              "\t\tsourceExpression = let a = 1 in a\n")
    text = SOLUTION.replace(SALES, SALES + policy)
    check = {"kind": "refresh_policy", "table": "Sales", "rolling_window_granularity": "Year", "rolling_window_periods": 5,
             "incremental_granularity": "day", "incremental_periods": 10, "detect_data_changes": True, "mode": "import"}
    assert _grade(tmp_path, text, [check])["passed"]
    assert _failed(_grade(tmp_path, text, [{**check, "incremental_periods": 3}])) == {
        "refresh_policy": "Sales's incremental periods is 10; it should be 3."}
    assert _failed(_grade(tmp_path, SOLUTION, [check])) == {"refresh_policy": "Sales has no refresh policy."}


def test_format_string_expression(tmp_path):
    text = SOLUTION.replace("\t\tformatString: #,0.00\n", "\t\tformatStringDefinition = SELECTEDVALUE ( Cur[Format] )\n")
    check = {"kind": "measure", "name": "Total Sales", "format_expression": ["SELECTEDVALUE("]}
    assert _grade(tmp_path, text, [check])["passed"]
    assert _failed(_grade(tmp_path, SOLUTION, [check])) == {"measure": "Total Sales has no format string expression."}


def test_pbip_references(tmp_path):
    broken = json.dumps({"version": "4.0", "datasetReference": {"byPath": {"path": "../Gone.SemanticModel"}}})
    failed = _failed(_grade(tmp_path, SOLUTION + _section("Sales.Report/definition.pbir", broken), [{"kind": "pbip_opens"}]))
    assert failed == {"pbip_opens": "Sales.Report/definition.pbir points at '../Gone.SemanticModel', which isn't a "
                                    ".SemanticModel folder in the project."}
    failed = _failed(_grade(tmp_path, SOLUTION + f"// delete: {SM}/definition.pbism\n", [{"kind": "pbip_opens"}]))
    assert failed == {"pbip_opens": f"{SM} needs a definition.pbism with a version."}
    escape = json.dumps({"version": "4.0", "datasetReference": {"byPath": {"path": "../../../x.SemanticModel"}}})
    assert "isn't a .SemanticModel folder" in _failed(_grade(tmp_path, SOLUTION + _section("Sales.Report/definition.pbir", escape),
                                                             [{"kind": "pbip_opens"}]))["pbip_opens"]
    pbip = json.dumps({"version": "1.0", "artifacts": [{"report": {"path": "Other.Report"}}]})
    assert _failed(_grade(tmp_path, SOLUTION + _section("Sales.pbip", pbip), [{"kind": "pbip_opens"}])) == {
        "pbip_opens": "Sales.pbip names 'Other.Report', which isn't a folder in the project."}


def test_pbids(tmp_path):
    two = json.dumps({"version": "0.1", "connections": [PBIDS["connections"][0]] * 2})
    assert _failed(_grade(tmp_path, SOLUTION + _section("source.pbids", two), [VALIDATION[-1]]))["pbids"].endswith(
        "one data source per file.")
    check = {**VALIDATION[-1], "address": {"database": "LH_Silver"}}
    assert _failed(_grade(tmp_path, SOLUTION, [check])) == {"pbids": "source.pbids's database is 'LH_Gold'; it should be 'LH_Silver'."}


def test_check_problems():
    good = [c for c in VALIDATION if c["kind"] != "definition_reads"]
    assert [p for c in good for p in modellab.check_problems(c)] == []
    assert modellab.check_problems({"kind": "relationship", "from": "Sales", "to": "Customer.Key"}) == [
        "check relationship needs from and to as Table.Column"]
    assert modellab.check_problems({"kind": "no_findings", "rules": ["SM006"]}) == [
        "check no_findings needs rules, from SM001, SM002, SM003, SM004, SM005, SM007"]
    assert modellab.check_problems({"kind": "storage_mode", "tables": {"Sales": "push"}}) == [
        "check storage_mode needs tables, each import, directQuery, dual, directLake"]
    assert modellab.check_problems({"kind": "objects_present", "objects": [{"kind": "calculation_item", "name": "YTD"}]}) == [
        "check objects_present object 1: a calculation_item names its table"]
    assert modellab.check_problems({"kind": "role", "name": "R", "ols": {"T.C": "hidden"}}) == [
        "check role: ols maps Table or Table.Column to none or read"]


def test_spec_problems():
    assert modellab.spec_problems("E1", {}) == ["E1: a model_lab exercise needs definition, its files by path in the project"]
    assert modellab.spec_problems("E1", {"definition": {"../a.tmdl": "a.txt"}, "files": [], "starter": "x.sql"}) == [
        "E1: definition '../a.tmdl' isn't a file path in the project, such as definition/tables/Sales.tmdl.",
        "E1: definition takes 'a.txt', which isn't listed in files",
        "E1: a model_lab exercise starts from a change set (starter: changes.tmdl)"]


def test_run_lists_the_model_and_its_problems(tmp_path):
    folder, ex = _exercise(tmp_path)
    got = modellab.run(folder, ex, SOLUTION)
    assert got["columns"] == ["kind", "object", "detail"] and not got["more"]
    assert ["table", "Sales", "directQuery"] in got["rows"]
    assert ["relationship", "Sales[CustomerKey] to Customer[CustomerKey]", "many to one"] in got["rows"]
    assert ["role", "West", "filters Customer"] in got["rows"]
    assert ["measure", "Sales[Total Sales]", "SUMX ( Sales, Sales[Quantity] * Sales[Price] )"] in got["rows"]
    assert modellab.run(folder, ex, SOLUTION, 2)["more"] is True
    bad = modellab.run(folder, ex, SOLUTION + _section("x.json", "{"))
    assert bad["rows"][-1][0] == "problem"


def test_self_test(tmp_path):
    folder, ex = _exercise(tmp_path)
    grading = tmp_path / "grading"
    grading.mkdir()
    (grading / "solution.tmdl").write_text(SOLUTION, encoding="utf-8")
    (grading / "wrong-1-both.tmdl").write_text(SOLUTION.replace(
        "toColumn: Customer.CustomerKey\n", "toColumn: Customer.CustomerKey\n\tcrossFilteringBehavior: bothDirections\n"),
        encoding="utf-8")
    (grading / "wrong-2-no-role.tmdl").write_text(SOLUTION.split(f"// file: {SM}/definition/roles")[0], encoding="utf-8")
    got = modellab.self_test(folder, grading, ex)
    assert got["solution"]["passed"] and set(got["wrong"]) == {"wrong-1-both.tmdl", "wrong-2-no-role.tmdl"}
    assert not any(w["passed"] for w in got["wrong"].values())


# ---- wiring: exercises.py and lab.py

def test_the_adapter_is_registered():
    assert "model_lab" in exercises.ADAPTERS and "model_lab" in exercises.EXECUTING
    assert exercises.ADAPTER_CHECKS["model_lab"] == modellab.CHECKS
    assert "model_lab" in lab.LAB_ADAPTERS and "model_lab" in lab.STARTER_ADAPTERS
    assert lab._answer_file({"adapter": "model_lab", "starter": "changes.tmdl"}) == "changes.tmdl"


def test_file_problems_need_grading(tmp_path, monkeypatch):
    folder, ex = _exercise(tmp_path)
    monkeypatch.setattr(exercises, "_grading", lambda pack, eid, root: tmp_path / "grading")
    out = exercises._file_problems("dp-600", folder, ex, tmp_path)
    assert "E900: needs a reference change set at grading/E900/solution.tmdl" in out
    assert "E900: needs at least two planted wrong answers (grading/E900/wrong-*.tmdl) that validation must fail" in out


def test_lab_start_run_and_check(tmp_path, monkeypatch):
    folder, ex = _exercise(tmp_path)
    ex.update({"version": 1, "status": "draft", "title": "Star model", "objectives": ["3.1.2"], "class": "local_verified", "engine_label": "KratosForge's TMDL reader on this PC",
               "verifies": ["The model definition has the star, the key hidden and the role."],
               "does_not_verify": ["No DAX ran and no query results were checked."]})
    monkeypatch.setattr(lab.exercises, "get", lambda pack, eid, root=None: dict(ex))
    monkeypatch.setattr(lab.exercises, "file_text", lambda pack, eid, name, root=None: (folder / name).read_text(encoding="utf-8"))
    monkeypatch.setattr(lab, "_exercise_folder", lambda pack, eid: folder)
    root = tmp_path / "data"
    lab.start(root, "dp-600", "E900")
    assert (lab.workspace(root, "dp-600", "E900") / "changes.tmdl").read_text(encoding="utf-8").startswith("// Write")
    shown = lab.run(root, "dp-600", "E900", SOLUTION, 0)
    assert len(shown["rows"]) == 1 and isinstance(shown["ms"], int)
    with pytest.raises(ValueError, match="start each file"):
        lab.run(root, "dp-600", "E900", "table X\n")
    out = lab.validate(root, "dp-600", "E900", SOLUTION)
    assert out["passed"] is True and all(r["detail"] for r in out["results"])
    assert lab.validate(root, "dp-600", "E900", "// nothing\n")["passed"] is False
