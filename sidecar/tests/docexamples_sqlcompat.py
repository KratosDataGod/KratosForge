"""Inline examples checked by test_docs_examples.py: see docexamples.py. Not a test module."""

from __future__ import annotations

from docexamples import Claim, Statement

P = "sql-compatibility.md"


def _nb(expr: str, **kw) -> Claim:
    """A notebook's spark.sql on this PC (the "on this PC" Spark sections)."""
    return Claim(P, expr, "notebook", **kw)


def _ts(expr: str, **kw) -> Claim:
    """A local data project's T-SQL (the "Local T-SQL" sections)."""
    return Claim(P, expr, "local-tsql", **kw)


def _column_type(select: str, table: str, column: str = "v") -> dict:
    """A query that makes ``table`` from ``select`` and reads its column's type back, as T-SQL writes it."""
    return dict(setup=(f"{select} INTO dbo.{table}",),
                query=("SELECT CASE WHEN DATA_TYPE = 'INTEGER' THEN 'int' "
                       "WHEN DATA_TYPE LIKE 'DECIMAL%' THEN CONCAT('decimal(', NUMERIC_PRECISION, ',', NUMERIC_SCALE, ')') "
                       f"ELSE DATA_TYPE END FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = '{table}' "
                       f"AND COLUMN_NAME = '{column}'"),
                note="DuckDB names T-SQL's int INTEGER")


CLAIMS: list[Claim] = [
    # T-SQL fractions made a bigint and DATETRUNC by its value's type; Spark dates past the year 9999
    _ts("SUBSTRING('abcdef', 2.7, 2.9)"),
    _ts("CHARINDEX('c', 'abcabc', 3.9)"),
    _ts("DATETRUNC(month, '1998-03-04')"),
    _nb("year(date_add(DATE'9999-12-31', 1))"),
    # Local T-SQL variables and control flow (WR-705)
    _ts("SELECT @a = 1, @b = @a + 1", want="2", query="DECLARE @a INT, @b INT; SELECT @a = 1, @b = @a + 1; SELECT @b"),
    _ts("ERROR_NUMBER()", query="BEGIN TRY SELECT 1 / 0 END TRY BEGIN CATCH SELECT ERROR_NUMBER() END CATCH"),
    _ts("ERROR_PROCEDURE()", query="BEGIN TRY SELECT 1 / 0 END TRY BEGIN CATCH SELECT ERROR_PROCEDURE() END CATCH"),
    _ts("ERROR_STATE()", want="1", query="BEGIN TRY SELECT 1 / 0 END TRY BEGIN CATCH SELECT ERROR_STATE() END CATCH"),
    # DECIMAL and NUMERIC with no precision are decimal(18, 0) (WR-706)
    _ts("CAST(1.5 AS DECIMAL)"),
    _ts("CAST(2.5 AS NUMERIC(5))"),
    _ts("CAST(-2.5 AS DECIMAL)"),
    # Spark's date and time functions on this PC
    _nb("DATE'2024-01-31' + INTERVAL 1 MONTH"),
    _nb("unix_seconds(TIMESTAMP'2024-05-17 13:45:12.9')"),
    # Double rounding and text-to-number comparison (#3086), math at its edges (WR-116, #3120)
    Claim("sql-compatibility.md", "round(0.285D, 2)", "notebook"),
    Claim("sql-compatibility.md", "round(1.005D, 2)", "notebook"),
    _nb("round(0.285D, 1 + 1)"),
    # Decimals, intervals and doubles as text on this PC
    _nb("CAST(CAST(0.00000001 AS DECIMAL(9,8)) AS STRING)"),
    _nb("CAST(CAST(0 AS DECIMAL(38,10)) AS STRING)"),
    _nb("CAST(INTERVAL '5' SECOND AS STRING)"),
    _nb("CAST(make_dt_interval(1, 12, 30, 1.001001) AS STRING)"),
    _nb("CAST(INTERVAL 1 YEAR 2 MONTH AS STRING)"),
    _nb("CAST('1.5d' AS DOUBLE)"),
    _nb("CAST('1_000' AS DOUBLE)"),
    _nb("CAST(array(1.0E20D, NULL) AS STRING)"),
    Claim("sql-compatibility.md", "'1.5' = 1", "notebook"),
    Claim("sql-compatibility.md", "'1.55' = 1.6", "notebook"),
    Claim("sql-compatibility.md", "'1.0' IN (1, 2)", "notebook"),
    Claim("sql-compatibility.md", "0 = ''", "local-tsql", query="SELECT CASE WHEN 0 = '' THEN 1 ELSE 0 END = 1"),
    Claim("sql-compatibility.md", "CAST('.5' AS INT)", "notebook"),
    Claim("sql-compatibility.md", "factorial(3.7)", "notebook"),
    Claim("sql-compatibility.md", "cot(0)", "notebook", want="inf", note="Python's float('inf') renders as inf"),
    Claim("sql-compatibility.md", "atan2(0.0D, -0.0D)", "notebook"),
    Claim("sql-compatibility.md", "-2147483648", "notebook", typeof=True),
    Claim("sql-compatibility.md", "try_subtract(-2147483648, 1)", "notebook"),
    Claim("sql-compatibility.md", "typeof(raise_error(...))", "notebook", query="SELECT typeof(raise_error('x'))"),
    # Whole-number arithmetic wraps as Spark's does with ANSI off (WR-116, #3031)
    Claim("sql-compatibility.md", "2147483647 + 1", "notebook"),
    Claim("sql-compatibility.md", "CAST(100 AS TINYINT) + CAST(100 AS TINYINT)", "notebook"),
    # Comparisons and order of arrays and structs (WR-271)
    _nb("array(NULL, 5) < array(1)"),
    # Array and string functions at their edges (#3069)
    Claim("sql-compatibility.md", "substring_index('aaa', 'aa', -1)", "notebook"),
    Claim("sql-compatibility.md", "upper('ß')", "notebook"),
    Claim("sql-compatibility.md", "lower('İ')", "notebook"),
    # Values of more than one type in one call, as Spark 3.5.3 types them (spark_coercion)
    _nb("array(1, 1.5)", typeof=True),
    _nb("array_except(array(1, 2), array(1.0D))", typeof=True),
    # ANSI mode on this PC: Spark SQL here, ANSI off
    _nb("CAST(2147483648 AS INT)"),
    _nb("CAST(1e10 AS INT)"),
    # Decimal results on this PC: a notebook's spark.sql (the DuckDB engine choice gives the same, local_sql.py)
    _nb("CAST(1 AS DECIMAL(10,2)) / 3", typeof=True),
    _nb("CAST(1 AS DECIMAL(10,2)) / 3", want="0.333333"),
    # Dates and times on this PC
    _nb("add_months(DATE'2019-02-28', 1)"),
    _nb("CAST(1.23456789 AS TIMESTAMP)", query="SELECT CAST(CAST(1.23456789 AS TIMESTAMP) AS STRING)"),
    _nb("unix_millis(TIMESTAMP'1969-12-31 23:59:59.9995')"),
    _nb("unix_timestamp(TIMESTAMP'1969-12-31 23:59:59.9995')"),
    # Aggregates on this PC: the grand-total row of a ROLLUP over a NULL in the data
    _nb("grouping(a)", query="SELECT grouping(a) AS g FROM VALUES (CAST(NULL AS INT), 1) AS t(a, b) "
                             "GROUP BY a, b WITH ROLLUP ORDER BY g DESC LIMIT 1"),
    # Regular expressions and text on this PC
    _nb("regexp_count('abc', '')"),
    # Regular expressions as Java and the source dialects read them (WR-257)
    _nb("regexp_instr('xab', 'a*')"),
    _nb("regexp_instr('abc', '')"),
    _nb("regexp_instr('bcx', '(b)(c)', 2)"),
    _nb("regexp_instr('😀a', 'a')"),
    _nb("regexp_substr('xab', 'a*')"),
    _nb("regexp_extract_all('abab', '(a)\\|(b)', 2)", want="true",
        query="SELECT regexp_extract_all('abab', '(a)|(b)', 2) = array('', 'b', '', 'b')",
        note="the page escapes | for its table, and writes the array as ['', 'b', '', 'b']"),
    Claim("sql-compatibility.md", "REGEXP_LIKE('a' + CHAR(10) + 'b', '^b$', 'm')", "local-tsql",
          query="SELECT CASE WHEN REGEXP_LIKE('a' + CHAR(10) + 'b', '^b$', 'm') THEN 1 ELSE 0 END = 1"),
    # WR-747: ABS of a smallint is an int; GREATEST converts to the highest precedence (Learn's example A)
    _ts("ABS(CAST(-32768 AS SMALLINT))"),
    _ts("GREATEST('6.62', 3.1415, N'7')"),
    # WR-748: % of a decimal (a float is refused by name)
    _ts("5.5 % 2"),
    # CASE, coalesce and UNION result types (WR-259)
    _nb("coalesce(1.0D, 'x')"),
    _nb("coalesce(1L, 2.5)", typeof=True),
    _nb("chr(321)"),
    # Differential tests: fixed cases
    _nb("'24-02-29'", query="SELECT to_date('24-02-29')"),
    _nb("CAST(ceil(1.0E3D) AS STRING)"),
    # Local T-SQL ordering and window functions
    _ts("4.00", query="SELECT TOP 1 PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY x) OVER () "
                      "FROM (VALUES (1.25), (2.50), (4.00)) AS t(x)"),
    # WR-281: lag-transact-sql, the answer has the value's type; the offset is a bigint
    _ts("LAG(int_column, 1, 2.5)", query="SELECT TOP 1 LAG(int_column, 1, 2.5) OVER (ORDER BY int_column) "
                                         "FROM (VALUES (7)) AS t(int_column)"),
    _ts("1.7", query="SELECT COUNT(*) FROM (SELECT LAG(x, 1.7) OVER (ORDER BY x) AS v "
                     "FROM (VALUES (1), (2)) AS t(x)) AS a WHERE v = 1"),
    # Local T-SQL dates and times
    # WR-276: integers of different sizes, by data type precedence
    _ts("CAST(32767 AS SMALLINT) + 1"),
    _ts("CAST(255 AS TINYINT) + 1"),
    _ts("-CAST(255 AS TINYINT)"),
    _ts("DATEADD(month, 1, '2024-01-31')"),
    _ts("DATEADD(year, 1, '2024-02-29')"),
    _ts("DATEDIFF(year, '2023-12-31', '2024-01-01')"),
    # WR-270: DATENAME's parts, and a NULL argument
    _ts("DATENAME(hour, '2024-02-29 13:04:05')"),
    _ts("DATENAME(month, '2024-02-29')"),
    _ts("DATEPART(hour, NULL)"),
    _ts("DATEDIFF(day, NULL, '2024-01-01')"),
    _ts("DATEADD(day, 1, NULL)"),
    _ts("LEFT('abc', NULL)"),
    _ts("DATEDIFF(week, Saturday, Sunday)", query="SELECT DATEDIFF(week, '2024-03-02', '2024-03-03')"),
    _ts("EOMONTH('2024-01-31', 1)"),
    # WR-740: DATETIME2FROMPARTS and SMALLDATETIMEFROMPARTS
    _ts("DATETIME2FROMPARTS(2011, 8, 15, 14, 23, 44, 50, 2)",
        query="SELECT CAST(DATETIME2FROMPARTS(2011, 8, 15, 14, 23, 44, 50, 2) AS varchar(30))"),
    _ts("SMALLDATETIMEFROMPARTS(2010, 12, 31, 23, 59)",
        query="SELECT CAST(SMALLDATETIMEFROMPARTS(2010, 12, 31, 23, 59) AS varchar(30))"),
    # WR-744: DATETIMEFROMPARTS, and YEAR of a time
    _ts("DATETIMEFROMPARTS(2010, 12, 31, 23, 59, 59, 0)",
        query="SELECT CONVERT(varchar(30), DATETIMEFROMPARTS(2010, 12, 31, 23, 59, 59, 0), 121)"),
    _ts("YEAR(CAST('12:00' AS time))"),
    _ts("YEAR(0)"),
    # WR-741: ISDATE as a warehouse reads dates (us_english, mdy)
    _ts("ISDATE('04/15/2008')"),
    _ts("ISDATE('15/04/2008')"),
    _ts("ISDATE('1752-12-31')"),
    # WR-742: SOUNDEX
    _ts("SOUNDEX('Smith')"),
    _ts("SOUNDEX('Pfister')"),
    # WR-743: DATE_BUCKET from its default origin, 1900-01-01
    _ts("DATE_BUCKET(WEEK, 1, CAST('2020-04-15' AS date))"),
    _ts("DATE_BUCKET(DAY, 365, CAST('2000-01-01' AS date))"),
    _ts("datetime2(6)", query="SELECT CAST(CAST('2024-02-29 13:04:05' AS datetime2(6)) AS varchar(30))"),
    _ts("CAST('03:04:05.126' AS TIME(2))", query="SELECT CAST(CAST('03:04:05.126' AS TIME(2)) AS VARCHAR(30))"),
    _ts("DATENAME(hour, ...)", query="SELECT DATENAME(hour, CAST('2024-01-02 03:04:05.123' AS DATETIME2))"),
    _ts("DATENAME(millisecond, ...)", query="SELECT DATENAME(millisecond, CAST('2024-01-02 03:04:05.123' AS DATETIME2))"),
    # Local T-SQL formatting
    _ts("FORMAT(1234.5, 'N')"),
    _ts("FORMAT(255, 'X4')"),
    _ts("FORMAT(-1, 'X')"),
    _ts("FORMAT(1234.5, 'C')"),
    _ts("FORMAT(-0.001, 'N2')"),
    _ts("FORMAT(-1234.5, 'C')"),
    _ts("FORMAT(0.1234, 'P')"),
    _ts("PARSE('1.234,5' AS DECIMAL(10, 2) USING 'de-DE')"),
    _ts("TRY_PARSE('12.0' AS int)"),
    _ts("STR(1234.5)"),
    _ts("YEAR(5)"),
    # Local T-SQL text and numbers read as dates (WR-275)
    _ts("CAST('20240115' AS DATE)"),
    _ts("CAST('Jan 15, 2024' AS DATE)"),
    _ts("CAST('01/15/49' AS DATE)"),
    _ts("DATEADD(hour, 1, '20240131 10:30')"),
    _ts("CAST('1900-01-10' AS DATETIME) + 1.25"),
    _ts("CAST(45000 AS DATETIME)"),
    # Local T-SQL text
    _ts("'a' = 'a  '"),
    _ts("'a' = 'A'"),
    _ts("'a ' = ALL (SELECT 'a')"),
    _ts("'abc' LIKE 'abc '"),
    _ts("LEN('ab  ')"),
    _ts("DATALENGTH('ab  ')"),
    _ts("'é'", query="SELECT DATALENGTH('é')"),
    _ts("CONCAT('a', 1.50)"),
    _ts("N'a' + N'b'"),
    _ts("DATALENGTH(N'ab')"),
    _ts("DATALENGTH(N'a' + N'b')"),
    # Local T-SQL tables: CREATE TABLE AS SELECT / SELECT INTO keep the select's types
    _ts("1", **_column_type("SELECT 1 AS v", "t_int")),
    # Local T-SQL decimals
    _ts("decimal(38,10) * decimal(38,10)",
        **_column_type("SELECT CAST(1 AS DECIMAL(38,10)) * CAST(1 AS DECIMAL(38,10)) AS v", "t_mul")),
    _ts("-10.25 / 3"),
    _ts("-10.25 / CAST(3 AS INT)"),
    _ts("1.5", **_column_type("SELECT 1.5 AS v", "t_lit")),
    _ts("1.0 / 3"),
    # Local T-SQL arithmetic and conversion
    _ts("-7 / 2"),
    _ts("-7 % 2"),
    _ts("NULL / 0"),
    _ts("'1' + 1"),
    _ts("'' + 1"),
    _ts("'1' + '1'"),
    _ts("ISNULL(CAST(NULL AS VARCHAR(2)), 'abcd')"),
    _ts("ISNULL(int_column, 2.7)", query="SELECT ISNULL(int_column, 2.7) FROM (VALUES (CAST(NULL AS INT))) AS t(int_column)"),
    _ts("ROUND(150.75, 0)"),
    _ts("ROUND(748.58, -1)"),
    # WR-711 to WR-716: types and whole numbers as T-SQL's pages give them
    _ts("CAST(CAST(2.7 AS INT) AS VARCHAR(5))"),
    _ts("CAST(12345 AS VARCHAR(3))"),
    _ts("CEILING(7 / 2)"),
    _ts("FLOOR(-7 / 2)"),
    _ts("POWER(7 / 2, 2)"),
    _ts("CEILING(7 / 2) / 2"),
    _ts("SIGN(2.50)"),
    _ts("SIGN(CAST(5 AS FLOAT)) / 2"),
    _ts("CHOOSE(1.9, 'a', 'b')"),
    _ts("SUBSTRING('abcdef', 2.9, 2)"),
    _ts("REPLACE(12.5, '.', ',')"),  # WR-720
    _ts("LAG(int_column, 1, 1.5)", query="SELECT LAG(int_column, 1, 1.5) OVER (ORDER BY int_column) "
        "FROM (VALUES (7)) AS t(int_column)"),
    # ISNUMERIC with SQL Server's rules (WR-265)
    _ts("ISNUMERIC('$')"),
    _ts("ISNUMERIC(',')"),
    _ts("ISNUMERIC('1,000')"),
    _ts("ISNUMERIC('1d5')"),
    _ts("ISNUMERIC('e5')"),
    _ts("ISNUMERIC('')"),
    _ts("ISNUMERIC('1' + CHAR(9))"),
    _ts("LOWER(1)"),  # WR-278
    _ts("ABS('-1.5')"),
    _ts("REGEXP_REPLACE(12, '1', 'z')"),  # WR-280
    _ts("QUOTENAME(12)"),
    _ts("DATALENGTH(12)"),
    # Local T-SQL JSON
    _ts("ISJSON('1')"),
    _ts("ISJSON('\"text\"', SCALAR)"),
    _ts("JSON_ARRAY('a', 1, NULL)"),
    _ts("JSON_ARRAY(1, JSON_OBJECT('k': 'v'))"),
    _ts("1.50", query="SELECT JSON_VALUE('{\"a\": 1.50}', '$.a')", note="JSON_VALUE's number"),
    _ts("1.50", query="SELECT JSON_ARRAY(1.50)", want="[1.5]", note="JSON_ARRAY's decimal"),
    _ts("1e2", query="SELECT JSON_VALUE('{\"a\": 1e2}', '$.a')"),
    _ts("9223372036854775807 + 1"),  # WR-247: a whole number past an int is a decimal of its digits
    _ts("ABS(-2147483648)"),
    _ts("CONCAT('a', NULL)"),
    _ts("CONCAT(NULL, NULL)"),
    _ts("CONCAT_WS('-', 'a', NULL, 'b')"),
    _ts("'a ' BETWEEN 'a' AND 'a'", query="SELECT CASE WHEN 'a ' BETWEEN 'a' AND 'a' THEN 1 ELSE 0 END = 1"),
    _ts("'a '", query="SELECT CASE WHEN 'a ' IN (SELECT 'a') THEN 1 ELSE 0 END", want="1",
        note="WR-246: IN (SELECT ...) ignores trailing spaces"),
    _ts("NULLIF('a ', 'a')"),
    _ts("UPPER('é')"),
    # WR-241: datetimeoffset, SWITCHOFFSET, AT TIME ZONE and DATENAME's tzoffset
    _ts("datetimeoffset(0)", query="SELECT LEN(CAST(CAST('2024-01-01 10:00 +01:00' AS DATETIMEOFFSET(0)) AS VARCHAR(34)))",
        note="its text's length"),
    _ts("2025-12-10 12:32:10.1237 +01:00",
        query="SELECT CAST(CAST('2025-12-10 12:32:10.1237 +01:00' AS DATETIMEOFFSET) AS DATE)"),
    _ts("DATEPART(tzoffset, '2007-05-10 00:00:01.1234567 +05:10')"),
    _ts("DATENAME(tzoffset, ...)", query="SELECT DATENAME(tzoffset, '2007-05-10 00:00:01.1234567 +05:10')"),
    _ts("1998-09-20 07:45:50.71345 -05:00",
        query="SELECT CAST(SWITCHOFFSET(CAST('1998-09-20 07:45:50.71345 -05:00' AS DATETIMEOFFSET), '-08:00') "
              "AS VARCHAR(34))"),
    _ts("2024-12-31 23:30 +00:00",
        query="SELECT CONCAT(LEFT(v, 16), ' ', RIGHT(v, 6)) FROM (SELECT CAST(SWITCHOFFSET(CAST('2024-12-31 23:30 +00:00' "
              "AS DATETIMEOFFSET(0)), '+14:00') AS VARCHAR(34)) AS v) AS t", note="written without seconds"),
    _ts("2026-03-08 02:30",
        query="SELECT CONCAT(SUBSTRING(v, 12, 5), ' ', RIGHT(v, 6)) FROM (SELECT CAST(CAST('2026-03-08 02:30' AS "
              "DATETIME2(0)) AT TIME ZONE 'Pacific Standard Time' AS VARCHAR(34)) AS v) AS t",
        note="the skipped hour"),
    _ts("2026-11-01 01:30",
        query="SELECT CONCAT(SUBSTRING(v, 12, 5), ' ', RIGHT(v, 6)) FROM (SELECT CAST(CAST('2026-11-01 01:30' AS "
              "DATETIME2(0)) AT TIME ZONE 'Pacific Standard Time' AS VARCHAR(34)) AS v) AS t",
        note="the repeated hour"),
]

# (page, expression) -> why it isn't run here
ILLUSTRATIVE: dict[tuple[str, str], str] = {
    (P, "GROUPING(x)"): "a rule, not a value: test_tsql_grouping_values checks it on rolled-up rows (WR-746)",
    (P, "GROUPING_ID(a, b)"): "a formula, not a value: test_tsql_grouping_values checks 1, 2 and 3 (WR-746)",
    (P, "SELECT *"): "a fragment: a view made with SELECT *, not a statement",
    (P, "SELECT 2147483647 + 1"): "an error example: it stops with Msg 8115 (test_tsql_arithmetic_errors)",
    (P, "regexp_replace('aaa', 'a*', 'X')"): "Spark's answer; this PC refuses that pattern by name (WR-257)",
    (P, "coalesce(int_column, '3000000000')"): "names a column: test_databricks_text_branch_types runs it as "
    "COALESCE(CAST(NULL AS INT), '3000000000'), Spark's bigint 3000000000 (WR-933)",
    # Local T-SQL variables and control flow (WR-705): fragments that need a DECLARE before them
    (P, "SELECT @x ="): "a fragment: the start of an assignment, not a statement",
    (P, "SELECT @x = value"): "a fragment: an assignment with no FROM (test_tsql_interpreter_rowcount)",
    (P, "SELECT @s = @s + name FROM dbo.t"): "needs DECLARE @s first; refused by name (test_tsql_interpreter_variables)",
}

# Inline `SELECT ...` statements run as written (see Statement)
STATEMENTS: list[Statement] = [
    Statement(P, "SELECT 1L UNION ALL SELECT 1.5 UNION ALL SELECT 'x'", "notebook",
              note="WR-259: one string column, '1.0', '1.5', 'x'"),
    Statement(P, "SELECT 1 EXCEPT SELECT ' 1'", "local-tsql", note="WR-259: empty, ' 1' is the int 1"),
    Statement(P, "SELECT * FROM t", "local-tsql", setup=("CREATE TABLE dbo.t (a INT)",),
              note="a name without a schema reads dbo.t"),
]
