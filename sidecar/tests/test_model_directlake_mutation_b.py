"""Direct Lake fallback predictor paths that the batch 554 re-score showed no test checked: the forecast's
history window and flat segments, the behavior's meaning, a table's Delta name, the forecast picked, the order of
a table's checks, the fixes for rows, the model's size and the verdict's wording."""

from __future__ import annotations

from fabric_desktop import model_directlake as dl

GB = 1024 ** 3
DAY = 86_400_000
SQL = 'let\n    database = Sql.Database("abc", "SQL1")\nin\n    database'


def _bim(names=("FactSales", "DimCustomer"), behavior=None, schema="gold"):
    def table(n):
        src = {"type": "entity", "entityName": n.lower(), "expressionSource": "Q"}
        if schema:
            src["schemaName"] = schema
        return {"name": n, "columns": [{"name": "k", "dataType": "int64", "sourceColumn": "k"}],
                "partitions": [{"name": n, "mode": "directLake", "source": src}]}
    model = {"tables": [table(n) for n in names], "expressions": [{"name": "Q", "kind": "m", "expression": SQL}]}
    if behavior:
        model["directLakeBehavior"] = behavior
    return {"name": "Sales", "model": model}


def _s(rows=1_000, files=10, row_groups=10, size=GB // 10):
    return dl.TableStats([("k", "long")], rows=rows, files=files, bytes=size, row_groups=row_groups)


def _t(out, name):
    return next(t for t in out["tables"] if t["table"] == name)


def test_three_commits_over_exactly_seven_days_are_enough():
    g = dl.growth([(0, 10), (3 * DAY, 20), (7 * DAY, 30)])
    assert g["status"] == "growing" and g["days"] == 7.0
    assert dl.growth([(0, 10), (3 * DAY, 20), (7 * DAY - 1, 30)])["status"] == "not_enough"


def test_two_flat_commits_after_a_compaction_are_no_growth():
    g = dl.growth([(0, 10), (3 * DAY, 20), (6 * DAY, 5), (9 * DAY, 5)])
    assert g["status"] == "no_growth" and g["compacted"] is True and g["used"] == 2


def test_growth_compares_values_not_times():
    # values larger than the times (milliseconds from 0) still grow
    g = dl.growth([(0, 10 ** 12), (4 * DAY, 10 ** 12 + 4), (8 * DAY, 10 ** 12 + 8)])
    assert g["status"] == "growing" and round(g["per_day"], 6) == 1.0


def test_directquery_only_and_automatic_mean_different_things():
    assert dl.behavior_meaning("DirectQueryOnly", "sql")[1] == "Every query goes to DirectQuery, whatever the limits."
    assert dl.behavior_meaning("Automatic", "sql")[1].startswith("Past a limit, every query on the model goes to")


def test_a_table_is_named_with_its_schema_only_when_it_has_one():
    with_schema = dl.predict(_bim(), {"FactSales": _s(), "DimCustomer": _s()}, None, "F64", endpoint_security={})
    assert _t(with_schema, "FactSales")["delta_table"] == "gold.factsales"
    without = dl.predict(_bim(schema=None), {"FactSales": _s(), "DimCustomer": _s()}, None, "F64",
                         endpoint_security={})
    assert _t(without, "FactSales")["delta_table"] == "factsales"


def test_a_number_already_past_the_limit_is_past_even_while_growing():
    g = {"status": "growing", "commits": 5, "days": 10.0, "per_day": 3.0, "compacted": False}
    out = dl._forecast_text(g, 6000, 5000, "Parquet file", "F64", 90)
    assert out == {"status": "past", "message": "Already past F64's Parquet file limit."}


def test_one_commit_is_singular():
    g = {"status": "not_enough", "commits": 1, "days": 0.0, "per_day": 0.0, "compacted": False}
    assert dl._forecast_text(g, 10, 5000, "Parquet file", "F64", 90)["message"].startswith(
        "Not enough history (1 commit over 0 days).")


def test_a_past_forecast_is_picked_over_no_growth():
    picked = dl._pick_forecast([("files", {"status": "no_growth", "message": "a"}),
                                ("rows", {"status": "past", "message": "b"})], None)
    assert picked["status"] == "past" and picked["metric"] == "rows"


def test_checks_are_ordered_over_near_within_then_not_checked():
    stats = {"FactSales": _s(rows=1_600_000_000, files=4_600, row_groups=10), "DimCustomer": _s()}
    checks = _t(dl.predict(_bim(), stats, None, "F64", endpoint_security={}), "FactSales")["checks"]
    assert [c["level"] for c in checks] == ["over", "near", "within"]
    assert [c["check"] for c in checks] == ["Rows", "Parquet files", "Row groups"]
    unknown = {"FactSales": _s(row_groups=None), "DimCustomer": _s()}
    checks = _t(dl.predict(_bim(), unknown, None, "F64", endpoint_security={}), "FactSales")["checks"]
    assert [c["check"] for c in checks] == ["Parquet files", "Rows", "Row groups"]
    assert [c["level"] for c in checks] == ["within", "within", ""]


def test_too_many_rows_are_fixed_by_filtering_and_too_many_files_by_compacting():
    stats = {"FactSales": _s(rows=1_600_000_000, files=6_000), "DimCustomer": _s()}
    checks = {c["check"]: c for c in _t(dl.predict(_bim(), stats, None, "F64", endpoint_security={}),
                                          "FactSales")["checks"]}
    assert checks["Rows"]["fix"] is None and checks["Rows"]["fix_text"].startswith("Filter or aggregate the rows")
    assert checks["Parquet files"]["fix"] == "compact" and checks["Parquet files"]["fix_text"] == "Compact the table."


def test_a_checked_table_gives_no_reason():
    out = dl.predict(_bim(), {"FactSales": _s(), "DimCustomer": _s()}, None, "F64", endpoint_security={})
    assert _t(out, "FactSales")["reason"] == ""
    unpicked = dl.predict(_bim(), {"FactSales": _s(), "DimCustomer": _s()}, None, "", endpoint_security={})
    assert _t(unpicked, "FactSales")["reason"] == "Pick the capacity to compare it with."


def test_the_model_size_counts_only_tables_with_bytes():
    out = dl.predict(_bim(), {"FactSales": _s(size=3 * GB), "DimCustomer": None}, None, "F2", endpoint_security={})
    assert out["size"]["bytes"] == 3 * GB


def test_a_view_sends_queries_to_directquery_or_fails_as_the_behavior_says():
    stats = {"FactSales": _s(), "DimCustomer": None}
    auto = dl.predict(_bim(), stats, None, "F64", endpoint_security={})["model"]["message"]
    assert auto == "DimCustomer's source is a SQL view, so every query that reads it will go to DirectQuery."
    only = dl.predict(_bim(behavior="DirectLakeOnly"), stats, None, "F64", endpoint_security={})["model"]["message"]
    assert only == "DimCustomer's source is a SQL view, so every query that reads it will fail."


def test_a_repeated_value_is_not_a_compaction():
    g = dl.growth([(0, 10), (3 * DAY, 20), (6 * DAY, 20), (9 * DAY, 30)])
    assert g["status"] == "growing" and g["compacted"] is False and g["used"] == 4


def test_near_files_say_each_append_adds_one_and_row_groups_are_compacted_larger():
    stats = {"FactSales": _s(files=4_600, row_groups=6_000), "DimCustomer": _s()}
    checks = {c["check"]: c for c in _t(dl.predict(_bim(), stats, None, "F64", endpoint_security={}),
                                          "FactSales")["checks"]}
    files, groups = checks["Parquet files"], checks["Row groups"]
    assert files["message"] == "Within the limit now, but 401 more Parquet files would pass it. Each small append adds one."
    assert files["fix_text"] == "Compact the table, and batch the appends."
    assert groups["fix_text"] == "Compact the table so its row groups are larger."
    near_rows = {"FactSales": _s(rows=1_400_000_000), "DimCustomer": _s()}
    rows = {c["check"]: c for c in _t(dl.predict(_bim(), near_rows, None, "F64", endpoint_security={}),
                                        "FactSales")["checks"]}["Rows"]
    assert rows["message"] == "Within the limit now, but 100,000,001 more rows would pass it."


def test_more_than_ten_unread_tables_are_counted_after_the_first_ten():
    names = tuple(f"T{i:02}" for i in range(11))
    out = dl.predict(_bim(names), {}, None, "F64", endpoint_security={})
    assert out["not_checked"][0] == ("11 tables that couldn't be read: " + ", ".join(names[:10]) + " and 1 more.")
    ten = dl.predict(_bim(names[:10]), {}, None, "F64", endpoint_security={})
    assert ten["not_checked"][0] == "10 tables that couldn't be read: " + ", ".join(names[:10]) + "."
