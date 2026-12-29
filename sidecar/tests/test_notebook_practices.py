"""Notebook best practices: read on this PC, nothing runs."""

import pytest

from fabric_desktop import notebook_practices as np_


def ids(sources, **kw):
    return [f["rule_id"] for f in np_.check(sources, **kw)["findings"]]


def test_secrets_and_ids_in_paths_are_found():
    found = np_.check(['key = "ghp_' + "a" * 36 + '"\n',
                       'df = spark.read.load("abfss://0a1b2c3d-0000-4000-8000-000000000001@onelake.dfs.fabric.microsoft.com/x")'])
    assert [(f["rule_id"], f["cell"], f["line"]) for f in found["findings"]] == [("NB001", 1, 1), ("NB002", 2, 1)]
    assert found["counts"] == {"Error": 1, "Warning": 1, "Info": 0}
    assert ids(['df = spark.read.load("Tables/sales")']) == []


def test_collect_and_topandas_need_a_limit():
    assert ids(["rows = df.collect()", "pdf = df.toPandas()"]) == ["NB003", "NB003"]
    assert ids(["rows = df.limit(10).collect()", "pdf = df.head(5)"]) == []


def test_collect_after_aggregating_first_is_fine():
    """NB003's own advice: aggregate first. A grouped, summarised or aggregate-only frame has few rows."""
    assert ids(['rows = df.groupBy("region").agg(F.sum("amount")).collect()',
                'pdf = df.groupBy("region").count().toPandas()',
                'rows = df.agg(F.max("ts")).collect()',
                'rows = df.select(F.count("*"), F.sum("amount")).collect()',
                'rows = df.selectExpr("count(*) AS n", "max(ts)").collect()',
                'pdf = df.describe().toPandas()',
                'rows = spark.sql("SELECT region, SUM(amount) FROM sales GROUP BY region").collect()',
                'rows = spark.sql("SELECT COUNT(*) FROM sales").collect()',
                'totals = df.groupBy("region").agg(F.sum("amount"))\nrows = totals.collect()']) == []
    # Not aggregated: a plain select, a non-aggregate expression, or a query with no aggregate still bring every row.
    assert ids(['rows = df.select("id", F.upper("name")).collect()',
                'rows = df.selectExpr("upper(name)").collect()',
                'rows = spark.sql("SELECT id, amount FROM sales").collect()',
                'rows = spark.sql("SELECT id FROM sales WHERE id IN (SELECT max(id) FROM s)").collect()']) == ["NB003"] * 4
    # Aggregated but not reducing: a window, a GROUP BY only in a subquery, rows brought back after the aggregate,
    # or a name reassigned to a whole frame.
    assert ids(['rows = spark.sql("SELECT id, COUNT(*) OVER (PARTITION BY region) AS n FROM sales").collect()',
                'rows = spark.sql("SELECT s.id, t.n FROM sales s JOIN (SELECT region, COUNT(*) n FROM sales GROUP BY region) t ON s.region = t.region").collect()',
                'rows = df.groupBy("r").agg(F.sum("x")).join(big, "r").collect()',
                'rows = df.groupBy("r").agg(F.collect_list("x").alias("xs")).select(F.explode("xs")).collect()',
                'rows = df.agg(F.max("ts")).union(other).collect()',
                'rows = df.selectExpr("count(*) OVER (PARTITION BY r)").collect()',
                'totals = df.groupBy("r").agg(F.sum("x"))\ntotals = spark.table("sales")\nrows = totals.collect()']) == ["NB003"] * 7


def test_csv_and_json_reads_need_a_schema():
    assert ids(['a = spark.read.option("header", True).csv("Files/a.csv")',
                'b = spark.read.format("json").load("Files/b")']) == ["NB005", "NB005"]
    assert ids(['a = spark.read.schema(s).csv("Files/a.csv")', 'p = spark.read.parquet("Files/p")',
                'c = pd.read_csv("x.csv")']) == []


def test_select_star_in_sql_cells_and_spark_sql():
    assert ids(["%%sql\nSELECT * FROM sales", 'spark.sql("select distinct * from t")']) == ["NB006", "NB006"]
    assert ids(["%%sql\nSELECT COUNT(*) FROM sales"]) == []


def test_whole_table_overwrite_unless_filtered():
    assert ids(['df.write.mode("overwrite").saveAsTable("t")', 'df.write.saveAsTable("t", mode="overwrite")']) == ["NB007"] * 2
    assert ids(['df.write.mode("overwrite").option("replaceWhere", "d > 1").saveAsTable("t")',
                'df.write.mode("append").saveAsTable("t")']) == []


def test_pip_installs():
    assert ids(["%pip install semantic-link-labs"]) == ["NB009"]
    assert ids(["%pip install -q semantic-link-labs==0.17.1 -r requirements.txt"]) == []
    assert ids(["!pip install --upgrade pandas==2.2.3 numpy"]) == ["NB009"]
    assert ids(["%pip install x==1"], scheduled=True) == ["NB008"]


def test_scheduled_only_rules():
    assert ids(["display(df)"]) == []
    assert ids(["display(df)"], scheduled=True) == ["NB004"]
    assert ids(["display(df.limit(20))"], scheduled=True) == []


def test_writes_in_loops_counts_and_swallowed_errors():
    loop = 'for t in tables:\n    for d in days:\n        df.write.mode("append").saveAsTable(t)\n'
    assert ids([loop]) == ["NB010"]  # nested loops: one finding
    assert ids(["n = df.count()", "m = df.count()", "if df.count():\n    pass"]) == ["NB011"]
    assert ids(["try:\n    go()\nexcept Exception:\n    pass"]) == ["NB012"]


def test_python_udfs_but_not_pandas_udfs_or_user_data_functions():
    assert ids(['@udf("string")\ndef up(s):\n    return s.upper()\n']) == ["NB018"]  # once, not again for the decorator
    assert ids(["@udf\ndef up(s):\n    return s\n"]) == ["NB018"]
    assert ids(["up = F.udf(lambda s: s.upper())", 'spark.udf.register("up", up)']) == ["NB018", "NB018"]
    assert ids(['@pandas_udf("long")\ndef f(s):\n    return s',
                "udf = fn.UserDataFunctions()\n@udf.function()\ndef hello(name: str) -> str:\n    return name",
                'spark.udf.register("f")', "df = df.withColumn('n', F.upper('n'))"]) == []


def test_row_by_row_pandas_loops():
    assert ids(["for i, row in df.iterrows():\n    total += row.amount",
                "for r in df.itertuples():\n    out.append(r)",
                "df['net'] = df.apply(lambda r: r.gross - r.tax, axis=1)",
                "df['net'] = df.apply(net, axis='columns')"]) == ["NB014"] * 4
    assert ids(["df['net'] = df['gross'] - df['tax']", "totals = df.apply(sum)", "s = df.amount.apply(round)",
                "for k, v in d.items():\n    pass\n"]) == []


def test_polars_eager_read_then_filter():
    assert ids(['big = pl.read_csv("Files/sales.csv").filter(pl.col("region") == "EU")',
                'big = pl.read_parquet("t.parquet").select("a", "b").filter(pl.col("a") > 1)']) == ["NB015", "NB015"]
    assert ids(['eu = pl.scan_csv("Files/sales.csv").filter(pl.col("region") == "EU").collect()',
                'x = spark.read.schema(s).csv("a").filter("a > 1")']) == []  # and a lazy collect() isn't NB003
    assert ids(['eu = pl.read_csv("a.csv").lazy().filter(pl.col("r") == "EU").collect()']) == []
    assert ids(['lf = pl.scan_parquet("Files/s.parquet").filter(pl.col("r") == "EU")\neu = lf.collect()']) == []
    assert ids(['sdf = spark.read.table("t")\nrows = sdf.collect()']) == ["NB003"]


def test_polars_eager_read_kept_in_a_name_then_only_filtered():
    assert ids(['df = pl.read_csv("Files/sales.csv")\neu = df.filter(pl.col("region") == "EU")']) == ["NB015"]
    assert ids([('df = pl.read_parquet("t.parquet").select("a")\n'
                 'eu = df.filter(pl.col("a") > 1)\nus = df.filter(pl.col("a") < 0)')]) == ["NB015"]  # one finding
    assert ids(['df = pl.read_csv("a.csv")\nprint(len(df))\neu = df.filter(pl.col("r") == "EU")']) == []  # used whole
    assert ids(['df = pl.read_csv("a.csv")\ndf = df.filter(pl.col("r") == "EU")']) == []  # assigned twice
    assert ids(['df = pl.read_csv("a.csv")\nsave(df)']) == []
    assert ids(['df = pl.scan_csv("a.csv")\neu = df.filter(pl.col("r") == "EU").collect()']) == []  # lazy
    assert ids(['df = pd.read_csv("a.csv")\neu = df.filter(items=["a"])']) == []  # pandas
    # across cells: reported where it's filtered, unless another cell uses the whole frame
    assert ids(['df = pl.read_csv("small.csv")', 'eu = df.filter(pl.col("r") == "EU")']) == ["NB015"]
    assert [f["cell"] for f in np_.check(['df = pl.read_csv("a.csv")', 'x = 1',
                                           'eu = df.filter(pl.col("r") == "EU")'])["findings"]] == [3]
    assert ids(['df = pl.read_csv("a.csv")\neu = df.filter(pl.col("r") == "EU")', 'print(df.shape)']) == []
    assert ids(['df = pl.read_csv("a.csv")', 'df = df.with_columns(x=1)', 'df.filter(pl.col("x") > 0)']) == []
    # read whole by SQL, or bound again by a loop, a with block or an argument: not reported
    f = 'df = pl.read_csv("a.csv")'
    eu = 'eu = df.filter(pl.col("r") == "EU")'
    assert ids([f, eu, '%%sql\nSELECT count(*) FROM df']) == []
    assert ids([f, eu, 'n = duckdb.sql("SELECT count(*) FROM df").fetchone()']) == []
    assert ids([f, eu, 'for df in parts:\n    pass']) == []
    assert ids([f, eu, 'with open("x") as df:\n    pass']) == []
    assert ids([f, eu, 'def show(df):\n    return df']) == []
    assert ids([f, eu, 'def only_eu(df):\n    return df.filter(pl.col("r") == "EU")']) == []  # its own df
    assert ids([f, eu, 'x = "dfx"']) == ["NB015"]  # a word in a string must be the whole name


def test_print_logging_only_in_a_scheduled_notebook():
    assert ids(['print("loaded", n)']) == []
    assert ids(['print("loaded", n)', 'log.info("loaded %s", n)'], scheduled=True) == ["NB017"]
    assert [r["scheduled_only"] for r in np_.rules() if r["id"] == "NB017"] == [True]


def test_spark_reading_a_web_address():
    assert ids(['df = spark.read.parquet("https://example.com/a.parquet")',
                'df = spark.read.format("parquet").load("HTTP://example.com/a")']) == ["NB019", "NB019"]
    assert ids(['pdf = pd.read_csv("https://example.com/a.csv")', 'df = spark.read.parquet("Files/a")',
                'df = spark.read.parquet("abfss://ws@onelake.dfs.fabric.microsoft.com/lh/Files/a")']) == []


def test_vacuum_with_short_retention():
    short = ['spark.sql("VACUUM sales RETAIN 0 HOURS")', "%%sql\nSELECT 1;\nvacuum sales retain 24.5 hours",
             'DeltaTable.forName(spark, "t").vacuum(0)', "dt.vacuum(retention_hours=1, enforce_retention_duration=False)"]
    found = np_.check(short)["findings"]
    assert [(f["rule_id"], f["cell"], f["line"]) for f in found] == [("NB020", 1, 1), ("NB020", 2, 3), ("NB020", 3, 1),
                                                                     ("NB020", 4, 1)]
    assert ids(['spark.sql("VACUUM sales RETAIN 168 HOURS")', "%%sql\nVACUUM sales", "dt.vacuum()",
                "dt.vacuum(200)", "dt.vacuum(dry_run=True)", "dt.vacuum(True)"]) == []


def test_magics_and_broken_cells_dont_stop_the_check():
    assert ids(["%run other\nrows = df.collect()"]) == ["NB003"]
    assert ids(["def broken(:\n", "rows = df.collect()"]) == ["NB003"]
    assert ids(["%%spark\nval x = df.collect()"]) == []
    assert ids(["%%pyspark\nrows = df.collect()"]) == ["NB003"]  # a Python cell under its magic


def test_settings_turn_rules_off_and_change_severity():
    out = np_.check(["rows = df.collect()", "pdf = df.toPandas()"],
                    settings={"NB003": {"severity": "Error"}})
    assert {f["severity"] for f in out["findings"]} == {"Error"}
    assert np_.check(["rows = df.collect()"], settings={"NB003": {"enabled": False}})["findings"] == []
    assert ids(["rows = df.collect()"], settings={"NB003": "off"}) == ["NB003"]  # not a dict: ignored


def test_rules_list_and_bad_input():
    listed = np_.rules()
    assert len(listed) == 18 and len({r["id"] for r in listed}) == 18
    assert all(r["kind"] == "notebook" and r["severity"] in np_.SEVERITIES for r in listed)
    with pytest.raises(ValueError):
        np_.check("rows = df.collect()")  # type: ignore[arg-type]


def test_sql_top_level_flattening_keeps_its_meaning():
    assert np_._top_level("SELECT a, f(b) FROM (SELECT x FROM (t)) t") == "SELECT a, f\x01 FROM \x01 t"
    assert np_._top_level("(a(b)") == "(a\x01"           # an unclosed "(" stays; the part inside still goes
    assert np_._top_level("a)b(c)") == "a)b\x01"         # a ")" with no "(" stays
    assert np_._top_level("(a))(b)") == "\x01)\x01"
    assert np_._top_level("no parens") == "no parens"


def test_sql_top_level_flattening_is_one_pass_over_deep_nesting():
    # Deep nesting is flattened in one pass: work grows with the text's length, not with length times depth.
    n = 100_000
    sql = "SELECT count" + "(" * n + "1" + ")" * n + " FROM t"
    assert np_._top_level(sql) == "SELECT count\x01 FROM t"
    assert np_._sql_aggregated(sql)
