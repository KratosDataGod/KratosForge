"""Best practice rules agree with their own advice (WR-1120..1128): code that already follows a rule's
fix isn't flagged, and the same mistake written another way is. Each case pairs a finding with clean
code the rule must stay quiet on. Read on this PC, nothing runs."""

import pytest

from fabric_desktop import notebook_practices as np_
from fabric_desktop.sqlcompat import practices as sq


def nb(source, scheduled=False):
    return [f["rule_id"] for f in np_.check([source], scheduled=scheduled)["findings"]]


def sql(query):
    return [f["rule_id"] for f in sq.check(query)["findings"]]


# WR-1120: NB005 asks for a schema; one passed as a keyword is that schema.
@pytest.mark.parametrize("source, expected", [
    ('df = spark.read.csv("Files/a.csv", schema=s, header=True)', []),
    ('df = spark.read.load("Files/a", format="json", schema=s)', []),
    ('df = spark.readStream.json("Files/in", schema=s)', []),
    ('df = spark.read.csv("Files/a.csv", header=True)', ["NB005"]),
    ('df = spark.read.load("Files/a", format="json", samplingRatio=0.1)', ["NB005"]),
])
def test_nb005_a_schema_keyword_is_a_schema(source, expected):
    assert nb(source) == expected


# WR-1121: NB003 and NB004 ask for .limit(n); a LIMIT on the query's top level is the same.
@pytest.mark.parametrize("source, scheduled, expected", [
    ('pdf = spark.sql("SELECT a FROM t LIMIT 10").toPandas()', False, []),
    ('rows = spark.sql(f"SELECT a FROM {t} LIMIT 100").collect()', False, []),
    ('display(spark.sql("SELECT a FROM t LIMIT 10"))', True, []),
    # a LIMIT only in a subquery still brings every outer row back
    ('pdf = spark.sql("SELECT a FROM t WHERE b IN (SELECT b FROM u LIMIT 5)").toPandas()', False, ["NB003"]),
    ('display(spark.sql("SELECT a FROM t"))', True, ["NB004"]),
    ('rows = spark.sql("SELECT a FROM t").collect()', False, ["NB003"]),
    # a column that starts with "top" isn't TOP n
    ('rows = spark.sql("SELECT top_score FROM t").collect()', False, ["NB003"]),
    ('rows = spark.sql("SELECT topic FROM t").collect()', False, ["NB003"]),
    ('rows = spark.sql("SELECT TOP 10 a FROM t").collect()', False, []),
    ('rows = spark.sql("SELECT TOP (10) a FROM t").collect()', False, []),
    # a LIMIT in a comment or a quoted string limits nothing
    ('rows = spark.sql("SELECT a FROM t -- LIMIT 10").collect()', False, ["NB003"]),
    ('rows = spark.sql("SELECT a FROM t /* LIMIT 10 */").collect()', False, ["NB003"]),
    ("rows = spark.sql(\"SELECT a FROM t WHERE note = 'limit 5'\").collect()", False, ["NB003"]),
])
def test_nb003_nb004_a_sql_limit_is_a_limit(source, scheduled, expected):
    assert nb(source, scheduled) == expected


# WR-1122: NB006 / SQ001 are about reading every column: EXISTS (SELECT * ...) reads none, SELECT t.* FROM reads all of t,
# and an f-string query is SQL like any other.
@pytest.mark.parametrize("source, expected", [
    ('%%sql\nSELECT a FROM s WHERE EXISTS (SELECT * FROM t WHERE t.k = s.k)', []),
    ('spark.sql("SELECT a FROM s WHERE NOT EXISTS ( SELECT * FROM t WHERE t.k = s.k)")', []),
    ('%%sql\nSELECT s.* FROM sales s', ["NB006"]),
    ('%%sql\nSELECT s.*, 1 AS flag FROM sales s', []),  # every column plus more, as a staging view does
    ('df = spark.sql(f"SELECT * FROM {table}")', ["NB006"]),
    ('df = spark.sql(f"SELECT id, amount FROM {table}")', []),
    ('%%sql\nSELECT COUNT(*) FROM sales', []),
    # an EXISTS doesn't hide a SELECT * after it
    ('%%sql\nSELECT * FROM s WHERE EXISTS (SELECT * FROM t)', ["NB006"]),
])
def test_nb006_reads_every_column(source, expected):
    assert nb(source) == expected


@pytest.mark.parametrize("query, expected", [
    ("CREATE VIEW dbo.v AS SELECT a FROM dbo.t WHERE EXISTS (SELECT * FROM dbo.u WHERE u.k = t.k)", []),
    ("CREATE VIEW dbo.v AS SELECT t.* FROM dbo.t", ["SQ001"]),
    ("CREATE VIEW dbo.v AS SELECT t.a, t.b FROM dbo.t", []),
    ("CREATE VIEW dbo.v AS SELECT t.*, u.x FROM dbo.t JOIN dbo.u ON u.k = t.k", []),
    ("INSERT INTO dbo.a SELECT b.* FROM dbo.b", ["SQ010"]),
    ("INSERT INTO dbo.a (x) SELECT x FROM dbo.b WHERE EXISTS (SELECT * FROM dbo.c)", []),
])
def test_sq001_sq010_every_column_not_exists(query, expected):
    assert sql(query) == expected


# WR-1123: NB007 accepts a partition overwrite only when it's dynamic: a static one rewrites the whole table.
@pytest.mark.parametrize("source, expected", [
    ('df.write.mode("overwrite").option("partitionOverwriteMode", "static").saveAsTable("t")', ["NB007"]),
    ('df.write.mode("overwrite").options(partitionOverwriteMode="static").saveAsTable("t")', ["NB007"]),
    ('df.write.mode("overwrite").option("partitionOverwriteMode", "dynamic").saveAsTable("t")', []),
    ('df.write.mode("overwrite").options(partitionOverwriteMode="DYNAMIC").saveAsTable("t")', []),
    ('df.write.mode("overwrite").option("replaceWhere", "d = 1").saveAsTable("t")', []),
])
def test_nb007_only_a_dynamic_partition_overwrite_counts(source, expected):
    assert nb(source) == expected


# WR-1124: NB012: an except whose body is ... ignores the error just as pass does.
@pytest.mark.parametrize("source, expected", [
    ("try:\n    x()\nexcept Exception:\n    ...", ["NB012"]),
    ("try:\n    x()\nexcept Exception:\n    pass\n    ...", ["NB012"]),
    ("try:\n    x()\nexcept Exception as e:\n    log.warning(e)\n    ...", []),
    ("try:\n    x()\nexcept Exception:\n    raise", []),
])
def test_nb012_an_ellipsis_body_ignores_the_error(source, expected):
    assert nb(source) == expected


# WR-1125: NB014: DataFrame.apply(func, axis): axis=1 given by position is still row by row.
@pytest.mark.parametrize("source, expected", [
    ("df['n'] = df.apply(f, 1)", ["NB014"]),
    ("df['n'] = df.apply(f, 'columns')", ["NB014"]),
    ("df['n'] = df.apply(f, 0)", []),
    ("df['n'] = df.apply(f)", []),
    ("df['n'] = df.apply(f, True)", []),  # a bool isn't an axis
])
def test_nb014_a_positional_axis(source, expected):
    assert nb(source) == expected


# WR-1126: SQ003: a varchar(max) column added later is the same column.
@pytest.mark.parametrize("query, expected", [
    ("ALTER TABLE dbo.t ADD c varchar(max)", ["SQ003"]),
    ("ALTER TABLE dbo.t ALTER COLUMN c nvarchar(max)", ["SQ003"]),
    ("ALTER TABLE dbo.t ADD c varchar(200)", []),
    ("SELECT CAST(a AS varchar(max)) FROM dbo.t", []),
])
def test_sq003_alter_table_columns(query, expected):
    assert sql(query) == expected


# WR-1127: SQ006: FROM a, b with no WHERE matches every row with every row, like CROSS JOIN.
@pytest.mark.parametrize("query, expected", [
    ("SELECT a FROM dbo.a, dbo.b", ["SQ006"]),
    ("SELECT a FROM (SELECT a FROM dbo.x, dbo.y) q WHERE a = 1", ["SQ006"]),
    ("SELECT a FROM dbo.a, dbo.b WHERE a.k = b.k", []),
    ("UPDATE t SET a = 1 FROM dbo.t t, dbo.u u WHERE t.k = u.k", []),
    ("SELECT a, b FROM dbo.t", []),
    ("SELECT SUBSTRING(a FROM 1 FOR 2), b FROM dbo.t", []),
    ("WITH a AS (SELECT x FROM dbo.t), b AS (SELECT y FROM dbo.u) SELECT x FROM a JOIN b ON a.x = b.y", []),
    ("DELETE FROM dbo.t; SELECT a, b FROM dbo.u", []),
    # a JOIN after the comma doesn't hide the WHERE that joins the comma's tables
    ("SELECT a FROM dbo.t1, dbo.t2 JOIN dbo.t3 ON t2.k = t3.k WHERE t1.id = t2.id", []),
    ("SELECT a FROM dbo.t1, dbo.t2 JOIN dbo.t3 ON t2.k = t3.k", ["SQ006"]),
])
def test_sq006_comma_join_with_no_where(query, expected):
    assert sql(query) == expected


# WR-1128: DM002: a surrogate key named in PascalCase (CustomerKey, CustomerSK) or bare sk.
@pytest.mark.parametrize("column, expected", [
    ("CustomerKey", ["DM002"]),
    ("DateKey", ["DM002"]),
    ("CustomerSK", ["DM002"]),
    ("sk", ["DM002"]),
    ("customer_key", ["DM002"]),
    ("Monkey", []),
    ("customer_keys", []),
    ("keyword", []),
    ("customer_id", []),
])
def test_dm002_key_names(column, expected):
    q = f"INSERT INTO dbo.dim ({column}, a) SELECT ROW_NUMBER() OVER (ORDER BY a), a FROM stg.s"
    assert sql(q) == expected
    alias = f"INSERT INTO dbo.dim SELECT ROW_NUMBER() OVER (ORDER BY a) AS {column}, a FROM stg.s"
    assert sql(alias) == expected


# WR-1270: SQ005: the FROM in EXTRACT(year FROM d), SUBSTRING(a FROM 1) or TRIM(' ' FROM a) names no table.
@pytest.mark.parametrize("query, expected", [
    ("SELECT EXTRACT(year FROM order_date) AS y FROM dbo.orders", []),
    ("SELECT SUBSTRING(name FROM 1 FOR 3) FROM dbo.t", []),
    ("SELECT TRIM(' ' FROM name) FROM dbo.t", []),
    ("SELECT a FROM dbo.t WHERE EXTRACT(month FROM d) = 1", []),
    # a subquery's FROM is still a table
    ("SELECT a FROM dbo.t WHERE b IN (SELECT b FROM u)", ["SQ005"]),
    ("SELECT EXTRACT(year FROM d) FROM orders", ["SQ005"]),
])
def test_sq005_a_function_from_names_no_table(query, expected):
    assert sql(query) == expected


# WR-1273: NB012: except ...: continue drops the error just as pass does, skipping the item without a trace.
@pytest.mark.parametrize("source, expected", [
    ("for d in days:\n    try:\n        load(d)\n    except Exception:\n        continue", ["NB012"]),
    ("while True:\n    try:\n        load()\n    except ValueError:\n        continue", ["NB012"]),
    ("for d in days:\n    try:\n        load(d)\n    except Exception as e:\n        log.warning(e)\n        continue", []),
    ("for d in days:\n    try:\n        load(d)\n    except Exception:\n        break", []),
    # a bare string is a comment, not handling
    ('try:\n    load()\nexcept Exception:\n    """the file may be missing"""', ["NB012"]),
])
def test_nb012_except_continue_ignores_the_error(source, expected):
    assert nb(source) == expected


# WR-1274: SQ006 reads a comma after a JOIN's ON as another table, and the commas of FOR JSON/XML, WINDOW,
# LATERAL VIEW and LIMIT as no join at all.
@pytest.mark.parametrize("query, expected", [
    ("SELECT a FROM dbo.t1 JOIN dbo.t2 ON t1.k = t2.k, dbo.t3", ["SQ006"]),
    ("SELECT a FROM dbo.t1 JOIN dbo.t2 ON t1.k = t2.k, dbo.t3 WHERE t3.k = t1.k", []),
    ("SELECT a FROM dbo.t FOR JSON PATH, ROOT('x')", []),
    ("SELECT a FROM dbo.t FOR XML PATH('r'), TYPE", []),
    ("SELECT a FROM dbo.t JOIN dbo.u ON t.k = u.k FOR JSON PATH, INCLUDE_NULL_VALUES", []),
    ("SELECT a FROM dbo.t WINDOW w AS (PARTITION BY a), w2 AS (ORDER BY b)", []),
    ("SELECT k, v FROM dbo.t LATERAL VIEW explode(m) x AS k, v", []),
    ("SELECT a FROM dbo.t LIMIT 5, 10", []),
    ("SELECT a FROM dbo.a, dbo.b FOR JSON PATH", ["SQ006"]),
])
def test_sq006_commas_after_the_from_list(query, expected):
    assert [r for r in sql(query) if r == "SQ006"] == expected


# WR-1275: SQ012: a NOT IN subquery that selects ISNULL(b, 0) or COALESCE(b, 'x') can't return NULL.
@pytest.mark.parametrize("query, expected", [
    ("SELECT a FROM dbo.t WHERE a NOT IN (SELECT ISNULL(b, 0) FROM dbo.u)", []),
    ("SELECT a FROM dbo.t WHERE a NOT IN (SELECT COALESCE(b, c, 'none') AS k FROM dbo.u)", []),
    ("SELECT a FROM dbo.t WHERE a NOT IN (SELECT COALESCE(b, c) FROM dbo.u)", ["SQ012"]),  # both can be NULL
    ("SELECT a FROM dbo.t WHERE a NOT IN (SELECT ISNULL(b, 0) + c FROM dbo.u)", ["SQ012"]),  # c can be NULL
    ("SELECT a FROM dbo.t WHERE a NOT IN (SELECT b FROM dbo.u)", ["SQ012"]),
])
def test_sq012_a_null_fallback_drops_nulls(query, expected):
    assert [r for r in sql(query) if r == "SQ012"] == expected


# WR-1276: SQ008: TOP 100 PERCENT returns every row, so no ORDER BY is needed to say which.
@pytest.mark.parametrize("query, expected", [
    ("SELECT TOP 100 PERCENT a FROM dbo.t", []),
    ("SELECT TOP (100) PERCENT a FROM dbo.t", []),
    ("SELECT TOP 10 PERCENT a FROM dbo.t", ["SQ008"]),
    ("SELECT TOP 100 a FROM dbo.t", ["SQ008"]),
])
def test_sq008_top_100_percent_is_every_row(query, expected):
    assert [r for r in sql(query) if r == "SQ008"] == expected


# WR-1277: NB010: a write in a comprehension, or an INSERT/MERGE/UPDATE/DELETE through spark.sql, inside a loop is
# still one write per pass.
@pytest.mark.parametrize("source, expected", [
    ("[d.write.saveAsTable(n) for n, d in frames.items()]", ["NB010"]),
    ("list(d.write.mode('append').saveAsTable(n) for n, d in frames.items())", ["NB010"]),
    ('for t in ts:\n    spark.sql(f"INSERT INTO {t} SELECT * FROM src")', ["NB010", "NB006"]),
    ('for t in ts:\n    spark.sql(f"MERGE INTO {t} USING s ON s.k = {t}.k WHEN MATCHED THEN DELETE")', ["NB010"]),
    ('for t in ts:\n    spark.sql(f"SELECT COUNT(*) FROM {t}").show()', []),
    ('for t in ts:\n    spark.sql("-- INSERT is done elsewhere\\nSELECT 1")', []),
    ("names = [n for n in frames]", []),
])
def test_nb010_writes_in_comprehensions_and_sql(source, expected):
    assert sorted(nb(source)) == sorted(expected)


# WR-1279: SQ005/SQ006: the FROM in a IS [NOT] DISTINCT FROM b compares two values; no table follows it.
@pytest.mark.parametrize("query, expected", [
    ("SELECT a FROM dbo.t WHERE a IS DISTINCT FROM b", []),
    ("SELECT a FROM dbo.t WHERE a IS NOT DISTINCT FROM b", []),
    ("SELECT CASE WHEN a IS DISTINCT FROM b THEN 1 END FROM dbo.t", []),
    ("SELECT DISTINCT a FROM t", ["SQ005"]),
])
def test_sq005_is_distinct_from_names_no_table(query, expected):
    assert sql(query) == expected


# WR-1129: NB007: partitionBy with an overwrite rewrites the whole table unless the session's
# partitionOverwriteMode is dynamic (static is Spark's default).
@pytest.mark.parametrize("cells, expected", [
    (['df.write.partitionBy("d").mode("overwrite").saveAsTable("t")'], ["NB007"]),
    (['spark.conf.set("spark.sql.sources.partitionOverwriteMode", "dynamic")',
      'df.write.partitionBy("d").mode("overwrite").saveAsTable("t")'], []),
    (['%%sql\nSET spark.sql.sources.partitionOverwriteMode=dynamic',
      'df.write.partitionBy("d").mode("overwrite").saveAsTable("t")'], []),
    (['spark.conf.set("spark.sql.sources.partitionOverwriteMode", "static")',
      'df.write.partitionBy("d").mode("overwrite").saveAsTable("t")'], ["NB007"]),
    (['df.write.partitionBy("d").mode("append").saveAsTable("t")'], []),
])
def test_nb007_partition_by_needs_dynamic_mode(cells, expected):
    assert [f["rule_id"] for f in np_.check(cells)["findings"]] == expected


# WR-1278: NB007: insertInto with overwrite, writeTo(...).createOrReplace() and a SQL INSERT OVERWRITE with no
# PARTITION also replace the whole table.
@pytest.mark.parametrize("source, expected", [
    ('df.write.mode("overwrite").insertInto("t")', ["NB007"]),
    ('df.write.insertInto("t", overwrite=True)', ["NB007"]),
    ('df.write.insertInto("t")', []),
    ('df.write.insertInto("t", True)', ["NB007"]),
    ('df.write.insertInto("t", False)', []),
    ('df.writeTo("t").createOrReplace()', ["NB007"]),
    ('df.writeTo("t").overwritePartitions()', []),
    ('name = name.replace("a", "b")', []),
    ('spark.sql("INSERT OVERWRITE TABLE t SELECT a FROM s")', ["NB007"]),
    ('%%sql\nINSERT OVERWRITE t SELECT a FROM s', ["NB007"]),
    ("%%sql\nINSERT OVERWRITE t PARTITION (d = '2026-01-01') SELECT a FROM s", []),
    # a name longer than one letter with PARTITION is still partial
    ("%%sql\nINSERT OVERWRITE sales PARTITION (d = '2026-01-01') SELECT a FROM s", []),
    ('spark.sql("INSERT OVERWRITE TABLE dbo.sales PARTITION (d) SELECT a, d FROM s")', []),
    ('spark.sql("INSERT OVERWRITE TABLE dbo.sales SELECT a FROM s")', ["NB007"]),
    # a directory is files, not a table
    ("%%sql\nINSERT OVERWRITE DIRECTORY '/tmp/x' USING parquet SELECT a FROM s", []),
    ("%%sql\nINSERT OVERWRITE LOCAL DIRECTORY '/tmp/x' SELECT a FROM s", []),
    ('spark.conf.set("spark.sql.sources.partitionOverwriteMode", "dynamic")\nspark.sql("INSERT OVERWRITE t SELECT a FROM s")', []),
    ('%%sql\n-- INSERT OVERWRITE t was the old way\nINSERT INTO t SELECT a FROM s', []),
])
def test_nb007_other_whole_table_overwrites(source, expected):
    assert nb(source) == expected


# WR-1340: NB001: password = getSecret(...) is where the advice says to read it from, not a secret, and
# f"...Pwd={pw}" fills it in at run time. A password written in the code or in a string still is.
@pytest.mark.parametrize("source, expected", [
    ('password = notebookutils.credentials.getSecret("https://kv.vault.azure.net/", "sql-pw")', []),
    ('password = mssparkutils.credentials.getSecret("kv", "pw")', []),
    ('pwd = os.environ["SQL_PWD"]', []),
    ('conn = f"Server=x;Uid=a;Pwd={pw};"', []),
    ('conn = f"Server=x;Uid=a;Pwd={secrets[\'sql\']}"', []),
    ('conn = "Server=x;Password=Secret123"', ["NB001"]),
    ('conn = f"Server={host};Pwd=Secret123"', ["NB001"]),
    ('password = "hunter2abc"', ["NB001"]),  # pragma: allowlist secret
    ('connect(password="hunter2abc")', ["NB001"]),  # pragma: allowlist secret
    ('conn = """Server=x\nPassword=Secret123"""', ["NB001"]),
    # a comment, the middle of a triple-quoted string, and a magic cell are text, not code
    ("# conn: Server=x;Password=Secr3t!\npw = getSecret('kv', 'pw')", ["NB001"]),
    ('conn = """\nServer=x\nPassword=S3cretValue;Server=x\n"""', ["NB001"]),
    ("%%sql\nCREATE CONNECTION c OPTIONS (Password=Secret123)", ["NB001"]),
    ("%%configure\n{\"conf\": \"Password=Secret123\"}", ["NB001"]),
    ('conn = """Server=x;\nPassword=Pa55wordValue;\nUser ID=sa"""', ["NB001"]),  # pragma: allowlist secret
    ('q = """\nDriver={ODBC};Server=x;Pwd=Pa55wordValue;\n"""', ["NB001"]),  # pragma: allowlist secret
    ("# Password=Pa55wordValue", ["NB001"]),  # pragma: allowlist secret
    ("Password=Pa55wordValue", ["NB001"]),  # pragma: allowlist secret
    # a cell that doesn't tokenize keeps the finding
    ('password = getSecret("kv", "pw"\nx = (', ["NB001"]),
])
def test_nb001_a_password_read_at_run_time_isnt_a_secret(source, expected):
    assert nb(source) == expected


# WR-1341: WH001: DELETE FROM t with no WHERE, then INSERT INTO t, is a full reload just like TRUNCATE.
@pytest.mark.parametrize("query, expected", [
    ("DELETE FROM dbo.t; INSERT INTO dbo.t SELECT a FROM dbo.s", ["WH001"]),
    ("DELETE dbo.t; INSERT INTO dbo.t SELECT a FROM dbo.s", ["WH001"]),
    ("DELETE FROM dbo.t WHERE d >= '2026-01-01'; INSERT INTO dbo.t SELECT a FROM dbo.s", []),
    ("DELETE t FROM dbo.t t JOIN dbo.s s ON s.k = t.k; INSERT INTO dbo.t SELECT a FROM dbo.s", []),
    ("DELETE FROM dbo.t; INSERT INTO dbo.u SELECT a FROM dbo.s", []),
])
def test_wh001_delete_without_where_then_reload(query, expected):
    assert [r for r in sql(query) if r == "WH001"] == expected


# WR-1342: SQ016: LIKE '_abc%' starts with a wildcard too (one character, any value), so no prefix can be used.
@pytest.mark.parametrize("query, expected", [
    ("SELECT a FROM dbo.t WHERE code LIKE '_X%'", ["SQ016"]),
    ("SELECT a FROM dbo.t WHERE code LIKE 'X_%'", []),
    ("SELECT a FROM dbo.t WHERE code LIKE '%X'", ["SQ016"]),
])
def test_sq016_underscore_is_a_leading_wildcard(query, expected):
    assert [r for r in sql(query) if r == "SQ016"] == expected


# WR-1343: NB015: pl.read_delta(...).filter(...) loads the whole table; pl.scan_delta can push the filter down.
@pytest.mark.parametrize("source, expected", [
    ('pl.read_delta("Tables/sales").filter(pl.col("year") == 2026)', ["NB015"]),
    ('pl.scan_delta("Tables/sales").filter(pl.col("year") == 2026).collect()', []),
])
def test_nb015_read_delta(source, expected):
    assert nb(source) == expected
