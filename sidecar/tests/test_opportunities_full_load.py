"""OE-FULL-LOAD: a scheduled Copy that reads a whole table every run (OE-024)."""

from __future__ import annotations

from test_opportunities import _copy, _daily, _pl, _run


def _full(r: dict) -> list[dict]:
    return [o for o in r["opportunities"] if o["rule"] == "OE-FULL-LOAD"]


def _table_copy(name: str = "Load", table: str = "orders", schema: str | None = "dbo", **sink) -> dict:
    tp = {"table": table} | ({"schema": schema} if schema else {})
    return {"name": name, "type": "Copy", "dependsOn": [], "typeProperties": {
        "source": {"type": "SqlServerSource", "datasetSettings": {"typeProperties": tp}},
        "sink": {"type": "LakehouseTableSink"} | sink}}


def _one(acts: list[dict], jobs=None) -> dict:
    return _run([("p1", "DataPipeline", "Nightly", _pl("Nightly", acts), _daily(30, 900) if jobs is None else jobs)])


def test_a_scheduled_copy_with_no_where_reads_the_whole_table_with_no_saving_claimed():
    (o,) = _full(_one([_copy("Copy sales")]))
    assert o["title"] == "Nightly reads whole tables on every scheduled run"
    assert o["current"] == ("Nightly ran 30 times on a schedule in the last 30 days, and its Copy activity Copy sales "
                            "reads a whole table each time.")
    assert (o["category"], o["action"], o["confidence"]) == ("full_refresh", "optimize_in_place", "low")
    ev = o["evidence"][0]
    assert ev["kind"] == "whole_table_read" and ev["detail"]["activity"] == "Copy sales"
    assert ev["text"] == ("Copy activity Copy sales runs on every scheduled run, and its query has no WHERE or row limit: SELECT * "
                          "FROM dbo.sales. Its sink appends, so check that the table isn't getting the same rows "
                          "again on every run")
    assert o["impact"]["basis"] == "part of the workload" and o["impact"]["realizable"] is False
    assert o["impact"]["run_seconds_per_month"]["value"] is None and o["affects"] == ["p1"]


def test_a_table_source_and_a_truncating_sink_are_named_and_counted():
    (o,) = _full(_one([_table_copy(preCopyScript="TRUNCATE TABLE orders"), _copy("Copy sales")]))
    assert "2 of its Copy activities read a whole table" in o["current"]
    assert o["evidence"][0]["text"] == ("Copy activity Load runs on every scheduled run, and it reads table dbo.orders "
                                        "whole. Its sink empties the table first, so each run reloads every row")


def test_a_filtered_or_dynamic_query_a_procedure_or_a_file_source_isnt_flagged():
    assert _full(_one([_copy("C", query="SELECT * FROM dbo.sales WHERE modified > '2026-01-01'")])) == []
    # a WHERE only in a comment or a string doesn't filter
    assert len(_full(_one([_copy("C", query="SELECT 'where' AS w FROM dbo.sales /* where */ -- where")]))) == 1
    assert _full(_one([_copy("C", query="@concat('SELECT * FROM t WHERE m > ', pipeline().parameters.w)")])) == []
    proc = _copy("C")
    proc["typeProperties"]["source"] = {"type": "SqlServerSource", "sqlReaderStoredProcedureName": "dbo.load"}
    assert _full(_one([proc])) == []
    files = _copy("C")
    files["typeProperties"]["source"] = {"type": "DelimitedTextSource", "storeSettings": {"wildcardFileName": "*.csv"}}
    assert _full(_one([files])) == []


def test_an_overwriting_copy_is_left_to_full_refresh_and_unscheduled_pipelines_arent_flagged():
    r = _one([_copy("C", action="Overwrite")])
    assert _full(r) == [] and "OE-FULL-REFRESH" in [o["rule"] for o in r["opportunities"]]
    assert _full(_one([_copy("C")], jobs=_daily(30, 900, invoke="Manual"))) == []
    assert _full(_run([("p1", "DataPipeline", "P", _pl("P", [_copy("C")]), None)])) == []
    inactive = _copy("C") | {"state": "Inactive"}
    assert _full(_one([inactive])) == []


def test_api_and_non_sql_queries_and_row_limits_arent_judged():
    def src(source: dict) -> dict:
        c = _copy("C")
        c["typeProperties"]["source"] = source
        return c
    fetch = "<fetch><entity name='account'><filter><condition attribute='x' operator='eq' value='1'/></filter></entity></fetch>"
    assert _full(_one([src({"type": "CommonDataServiceForAppsSource", "query": fetch})])) == []
    assert _full(_one([src({"type": "ODataSource", "query": "$filter=Modified gt 2026-01-01"})])) == []
    assert _full(_one([src({"type": "CosmosDbMongoDbApiSource", "filter": "{}", "query": "{}"})])) == []
    assert _full(_one([src({"type": "AzureDataExplorerSource", "query": "sales | take 100"})])) == []
    assert _full(_one([src({"type": "SqlServerSource", "sqlReaderQuery": "SELECT TOP 100 * FROM t ORDER BY id"})])) == []
    assert _full(_one([src({"type": "PostgreSqlV2Source", "query": "SELECT * FROM t LIMIT 10"})])) == []
    assert _full(_one([src({"type": "SqlServerSource", "sqlReaderQuery": "EXEC dbo.load"})])) == []
    assert len(_full(_one([src({"type": "AzureSqlSource", "sqlReaderQuery": "WITH a AS (SELECT * FROM t) SELECT * FROM a"})]))) == 1
