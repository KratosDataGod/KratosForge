# Local data projects (Preview)

A local data project is a SQL database on your PC that reads the data files in folders you register. Point it at a folder of CSV, JSON and Parquet files and every file is a table you can query straight away. Tables and views you create are kept, so you can close KratosForge, open it again and carry on. The project can also write Delta tables, laid out as a Fabric lakehouse lays them out, and read any Delta table as it was at an earlier version. Nothing here signs in to Fabric or uses capacity.

This is the first part of the [local data engine program](local-data-engine-plan.md). The engine works now; the screens for it come next, after the mockup is agreed. Until then the engine is reached through its calls (below), which is also how tests and external tools use it.

## What you can do

- Create several projects, each with its own database. A project kept **on disk** (the default) keeps its tables between sessions; a **memory** project keeps only its list of folders.
- Register folders. Files are found in the folder and in sub-folders (4 levels by default), and each becomes a table.
- Query with DuckDB SQL, Spark SQL or [T-SQL](#t-sql) (translated with sqlglot, as on the SQL page): joins, `GROUP BY`, CTEs, window functions, `CREATE TABLE ... AS SELECT`, `INSERT`, `UPDATE`, `DELETE`, views, and temporary tables that last until the project is closed.
- Set a memory limit, a thread count, a time limit for queries, and how much may spill to disk. With a memory limit, DuckDB writes to the project's `tmp` folder instead of running out of memory, so a query can work through more data than fits in RAM. Without one, the limit is set from the memory this PC has free when the project's database opens. It's half of the smaller of 80% of the PC's memory and three quarters of what is free.
- Cancel a running query.
- Run queries as [managed SQL runs](sql-execution.md#queries-in-a-local-data-project), with pages, export and a time limit. A `DROP`, `TRUNCATE`, `CREATE OR REPLACE`, `INSERT OVERWRITE`, or `DELETE` or `UPDATE` without a `WHERE`, runs there only when confirmed; reading other files on this PC and changing database settings are refused.
- Write [Delta tables](#delta-tables) from SQL, add to them, replace them, and read earlier versions.

## How files become tables

Files are named the way [DaffyDB](https://www.nuget.org/packages/DaffyDB/) names them:

| On disk | Table |
| --- | --- |
| `orders.parquet` | `dbo.orders` |
| `Sales.Customer.csv` | `Sales.Customer` (a dotted name sets the schema) |
| `Sales/Customer.csv` | `Sales.Customer` (a folder sets the schema) |
| `inventory/part-00000.parquet`, `part-00001.parquet` | `dbo.inventory` (a folder of part files is one table) |
| `events/year=2026/month=10/*.parquet` | `dbo.events`, with `year` and `month` columns |
| `sales/_delta_log/...` | `dbo.sales`, a Delta table at its current version |

- Formats: Parquet, CSV and TSV, JSON (an array or one object per line: `.json`, `.jsonl`, `.ndjson`), and compressed CSV and JSON (`.gz`, `.zst`). Excel workbooks are found and listed, but can't be read yet.
- A CSV file whose first lines are a title or notes, not its column names, reads as one column of whole lines, and the folder's issues name the file. No line of a file is left out without saying so. Remove those lines from the file, or save it without them, then refresh the project.
- `dbo` is the default schema, as in Fabric: `orders` and `dbo.orders` are the same table, and `CREATE TABLE t` makes `dbo.t`.
- With `naming = "flat"`, folders don't set the schema: `Sales/Customer.csv` is `dbo.Sales_Customer`. A different default schema, or a name for one file (`names = {"sales/2026.csv": "raw.sales_2026"}`), can be set per folder.
- When two files would get the same name, Parquet wins over CSV and CSV over JSON, and the other file is listed as a conflict. A file never replaces a table or view you created.
- Skipped: hidden and dot folders, `node_modules`, `bin`, `obj`, `__pycache__`, virtual environments, build folders, and configuration files such as `package.json`. Add more with `exclude`.
- Column types are inferred. Override them for a table (for example, read `id` as `VARCHAR`).
- A file that can't be read is listed with the reason; the other files still work.
- Changed files are picked up before the next query (checked at most every 2 seconds). Switch this off with `auto_refresh = false` and refresh when you choose.

Delta tables with deletion vectors or column mapping are read correctly ([Delta reader matrix](delta-reader-matrix.md)). A struct column under column mapping, a table with more than 50,000 runs of deleted rows, and other features a plain read would get wrong are listed with the reason and not queryable yet. Nothing in a registered folder is ever written or deleted: removing a folder from a project drops only its views.

## Delta tables

A project writes Delta tables into its own `Tables` folder, one folder per table, as a schema-enabled lakehouse does (`Tables\dbo\sales`). They are views in the project like any other table, and every write is one Delta commit made with delta-rs.

<!-- example: runs -->
```sql
-- Create one (fails if it exists; IF NOT EXISTS skips it, OR REPLACE gives it a new schema)
CREATE TABLE sales USING DELTA PARTITIONED BY (year) AS
SELECT *, year(order_date) AS year FROM dbo.orders;

INSERT INTO sales SELECT * FROM dbo.new_orders;      -- add rows
INSERT INTO sales BY NAME SELECT year, amount, order_date, id FROM dbo.new_orders;  -- match columns by name, not position
INSERT OVERWRITE sales SELECT * FROM sales WHERE year >= 2025;  -- replace every row
```

The same statements work in Spark SQL (`INSERT INTO TABLE sales ...`, `INSERT OVERWRITE TABLE sales ...`).

**Earlier versions.** Every write is a new version, and the old ones stay readable until the files are vacuumed:

| Dialect | Version | Time |
| --- | --- | --- |
| Spark SQL | `SELECT * FROM sales VERSION AS OF 3` | `SELECT * FROM sales TIMESTAMP AS OF '2026-10-01 14:00'` |
| DuckDB SQL | `SELECT * FROM sales AT (VERSION => 3)` | `SELECT * FROM sales AT (TIMESTAMP => '2026-10-01 14:00')` |

Times are UTC. A time picks the last version committed at or before it. To restore a version, overwrite from it: `INSERT OVERWRITE sales SELECT * FROM sales AT (VERSION => 3)`, which is a new version itself. Delta tables in registered folders can be read as of a version too.

**Fabric-safe.** Tables this engine creates are plain Delta (reader version 1, writer version 2, no table features), which every Fabric reader reads, so a later publish to OneLake needs no conversion. A write to an existing table is checked against the [Delta profile](delta-reader-matrix.md#the-profiles) first:

- `TIMESTAMP` columns are stored as UTC timestamps. (A Delta `timestamp_ntz` column would need reader version 3.)
- Unsigned integers widen to the next signed type (`UTINYINT` to `SMALLINT`, `UBIGINT` to `DECIMAL(20,0)`).
- Types Delta has no column for are refused with what to cast them to: `TIME`, `INTERVAL`, decimals over 38 digits.
- Column names can't have spaces or `,;{}()=`, and can't differ only in case.
- A table whose own protocol is outside that profile (for example one with column mapping by ID or V2 checkpoints) isn't written to.

**Schemas.** Rows added to a table must have its columns. `INSERT` matches them by position, as SQL does; `BY NAME` and the `local_write_delta` call match them by name. A value goes into another column type of the same kind (a number into any number column, a date into a timestamp column); one that doesn't fit, such as 70000 in a `SMALLINT`, stops the write. New or missing columns are a schema change: `local_write_delta` with `schema_mode = "merge"` adds them, and `CREATE OR REPLACE TABLE` (or `schema_mode = "overwrite"`) gives the table a new schema and partitioning.

**Nothing half-written.** A write that fails, is cancelled or runs out of time commits nothing, and a table that was being created leaves no folder behind. A dry run (`local_write_delta` with `dry_run = true`) runs the query and reports the rows, columns and schema change, and writes nothing.

**One query.** The rows to write come from one query. DuckDB runs a `PIVOT` that finds its own columns (`PIVOT sales ON region USING sum(amount)`) as two statements, so list the values instead: `PIVOT sales ON region IN ('EU', 'US') USING sum(amount)`.

**What stays read-only.** Delta tables in registered folders are never written: copy one into the project with `CREATE TABLE mine USING DELTA AS SELECT * FROM theirs`. Deleting a project table deletes its folder and every version, so it isn't done in SQL (`DROP TABLE` on one is refused) but with `local_drop_delta`, which only says what it would delete until it is called again with `confirm`.

**Changing rows: MERGE, UPDATE and DELETE.** The project's Delta tables take the statements Fabric and Databricks notebooks use, in either dialect, each in one commit:

<!-- example: runs -->
```sql
MERGE INTO customers AS t USING updates AS s ON t.id = s.id
  WHEN MATCHED AND s.deleted THEN DELETE
  WHEN MATCHED THEN UPDATE SET *                  -- or SET t.name = s.name, ...
  WHEN NOT MATCHED THEN INSERT *                  -- or INSERT (id, name) VALUES (s.id, s.name)
  WHEN NOT MATCHED BY SOURCE AND t.region = 'EU' THEN DELETE;  -- EU rows the source no longer has
UPDATE customers SET spend = spend * 1.1 WHERE region = 'EU';
DELETE FROM customers WHERE last_order < '2020-01-01';
```

- The source (`USING`) is any query or table in the project, and can read a table as it was (`VERSION AS OF`). Column names match without regard to case, as in Spark.
- As in Delta, a table row that `ON` matches with more than one source row stops the MERGE with Delta's error, `[DELTA_MULTIPLE_SOURCE_ROW_MATCHING_TARGET_ROW_IN_MERGE]`, and nothing changes. As in Delta, this counts every source row `ON` matches, whatever a `WHEN MATCHED AND ...` condition says, and `WHEN NOT MATCHED BY SOURCE` clauses count too. A MERGE that only inserts, or whose only `WHEN MATCHED` clause is a plain `DELETE`, is let through, as Delta lets it through. Which source row would win is undefined, so keep one row per key first (`QUALIFY row_number() OVER (PARTITION BY id ORDER BY updated DESC) = 1`). It is checked for any `ON`. A database table (one made with `CREATE TABLE` without `USING DELTA`) is checked by T-SQL's rule instead, in every dialect: only the source rows a `WHEN MATCHED` clause would act on count. See [Local T-SQL changes](sql-compatibility.md#local-t-sql-changes). A MERGE written in T-SQL follows T-SQL's rule instead, on a Delta table too, as a warehouse's tables are Delta tables. See [Local T-SQL MERGE](sql-compatibility.md#local-t-sql-merge).
- An `UPDATE` or `DELETE` without a `WHERE` on its columns (no `WHERE`, or one such as `WHERE true`) changes every row, and so does a `MERGE` whose `WHEN NOT MATCHED BY SOURCE` deletes or updates with no condition (every row the source lacks: all of them, if the source is empty). None of these run from a query. Run them with `local_change_delta` and `confirm`, or add a condition.
- A change that fails commits nothing, and the error says so. If another program committed to the table after the change read it, the change stops and says another writer changed the table; the table then shows that program's change. Run the change again to apply yours on top.
- `local_change_delta` with `dry_run` runs the statement on a copy of the table (its log copied, its data files linked, deleted afterwards) and returns exactly how many rows it would insert, update and delete. The table isn't touched.
- Conditions and values are run by delta-rs, so a subquery inside one (`WHERE id IN (SELECT ...)`) isn't supported. Join the rows in with `MERGE ... USING (SELECT ...)` instead. `UPDATE ... FROM` and `DELETE ... USING` are refused on a Delta table for the same reason. On a database table they run in DuckDB.
- `MERGE ... WITH SCHEMA EVOLUTION` (adding columns from the source) isn't supported yet.

A Delta write isn't part of a DuckDB transaction: `ROLLBACK` doesn't undo it. Only one program should write a project's Delta tables at a time, as with its database.

## T-SQL

With `dialect = "tsql"`, a project runs the T-SQL you'd write for a Fabric Warehouse: `TOP`, `[brackets]`, `ISNULL`, `IIF`, `DATEADD`, `DATEDIFF`, `CONVERT`, `CROSS APPLY` and `OUTER APPLY`, `OFFSET ... FETCH`, `SELECT ... INTO`, `#temp` tables, and `GO` between batches. It is translated to DuckDB SQL first, and where the two give different answers it follows T-SQL:

| T-SQL | Gives here, as in Fabric |
| --- | --- |
| `7 / 2`, `qty / boxes` on integer columns | `3`: integers divide as integers, truncated toward zero |
| `AVG(qty)` on an integer column, also with `OVER (...)` | An integer |
| `price * qty`, `amount / 3`, `AVG(price)` with a decimal | The precision and scale a warehouse gives, and a quotient cut at that scale (`1.0 / 3` is `0.333333`). Dividing a decimal by zero stops with T-SQL's error. A value too wide to work out exactly here, and a decimal `AVG`, are done in floating point and `translation.notes` says so; see [Local T-SQL decimals](sql-compatibility.md#local-t-sql-decimals) |
| `VAR(x)`, `STDEV(x)`, `VARP(x)`, `STDEVP(x)` | The sample variance and standard deviation, and the population's (one row: `NULL` for `VAR` and `STDEV`, `0` for `VARP` and `STDEVP`) |
| `LEN('ab  ')` | `2`: trailing spaces aren't counted |
| `SUBSTRING('abc', 0, 2)`, `STUFF('abc', 5, 1, 'x')`, `REPLICATE('ab', -1)`, `SPACE(1.7)` | `'a'`, `NULL`, `NULL`, one space: a start below 1 counts the positions before 1, `STUFF` past the end or below 1 and `REPLICATE` or `SPACE` of a negative count are `NULL` (checked against SQL Server), a count with a fraction is cut toward zero, and a negative `SUBSTRING` length is an error |
| `UPPER(N'straße')`, `UPPER(5)` | `'STRAßE'`, `'5'`: `ß` has no one-letter capital in Unicode's simple case mapping, which T-SQL follows, so `UPPER` keeps it (DuckDB alone gave `ẞ`), and a number is made text first |
| `ASCII('')`, `UNICODE('')`, `CHAR(300)`, `CHAR(65.7)` | `NULL`, `NULL`, `NULL`, `'A'`: an empty text has no first character, `CHAR` outside 0 to 255 is `NULL`, and a code with a fraction is cut toward zero. `CHAR` of 128 to 255 gives that Latin-1 character, which a warehouse's code page may not. Text such as `CHAR('66')` or `REPLICATE('ab', '3')` is made an int first, as T-SQL does, text that is empty or only spaces is 0, text that isn't a whole number, such as `'6.5'`, is a conversion error, and a value past an int is T-SQL's overflow error. `REPLICATE` takes a bigint count, as T-SQL does, so its overflow error starts past a bigint |
| `LEFT(s, -1)`, `RIGHT(s, -1)`, `TRANSLATE('abc', 'ab', 'x')` | An error, as in T-SQL: a negative length, or `TRANSLATE` lists of different lengths. With literal values the query is refused before it runs |
| `DATEPART(weekday, d)` | `1` for Sunday to `7` for Saturday (DATEFIRST 7) |
| `DATEPART(week, d)` | Week 1 is the week of 1 January; weeks start on Sunday |
| `DATEDIFF(week, a, b)` | The number of Sundays from `a` to `b`, whatever the time of day: Saturday to Sunday is `1` |
| `DATETRUNC(week, d)` | The Sunday the week starts on (`iso_week`: the Monday) |
| `DATEADD(day, 1, d)`, `DATETRUNC(month, d)` on a `DATE` | A `DATE`, not a timestamp. A time part (`hour` and smaller) on a date is an error, as in T-SQL |
| `DATEADD(day, 1, t)`, `DATEPART(year, t)` on a `TIME` | An error, as in T-SQL (9810): a time has no date part. Text written as the date is read as a `datetime2` with 1900-01-01 as its date, so `DATEPART(day, '12:10:30')` is 1 |
| `y`, `w`, `m`, `n` and the other short date parts | T-SQL's meaning: `y` is day of year, `w` weekday, `m` month, `n` minute. `DATEPART(ms, t)` and `DATEPART(mcs, t)` count within the second. A part a function doesn't take is an error, and `nanosecond` in `DATEADD`, `DATEDIFF` or `DATETRUNC` is refused, since times are kept to the microsecond here |
| `code LIKE '[A-C]1%'`, `code LIKE '[^0-9]%'` | Character ranges match as in T-SQL (`[%]` and `[_]` match the character itself, the `ESCAPE` character works inside the brackets too, and a range written backwards such as `[z-a]` matches nothing). A pattern that isn't written in the query, such as `LIKE other_column`, matches as DuckDB's `LIKE`, with no ranges, and the result's `translation.notes` says so |
| `name = 'Ann'`, `<>`, `<`, `IN (...)` on text | Trailing spaces don't count, as in T-SQL: `'Ann  ' = 'Ann'` is true. Leading spaces and case still count. An equality between a column and a value still lets a Parquet or Delta file skip row groups |
| `name + '!'` on text columns | The two strings joined |
| `'1' + 1`, `qty + '7'` | `2`, `qty + 7`: with a number, text is converted to a number (and `'x' + 1` is an error). In a comparison with an integer or a float the text is converted as a `CAST` would, so `2 = '1.5'` is an error |
| `CAST('abcdef' AS VARCHAR(3))`, `CAST('ab' AS CHAR(4))` | `'abc'`, `'ab  '`: text is cut to the length, and `CHAR` is padded. With no length, `CAST` and `CONVERT` make 30 characters. A number too long for the length is an error |
| `CAST(0.1 AS FLOAT)`, `FLOAT(24)`, `REAL` | `FLOAT` (and `FLOAT(25)` to `FLOAT(53)`) is an 8-byte float, `REAL` and `FLOAT(1)` to `FLOAT(24)` 4 bytes, as SQL Server stores them |
| `CAST(3.7 AS INT)`, `CONVERT(INT, -3.7)` | `3`, `-3`: a decimal or float cast to any integer type is cut toward zero, as T-SQL does (DuckDB rounds). Casts to `DECIMAL` still round |
| `CAST(' 5 ' AS INT)`, `CAST('3.7' AS INT)` | `5`, an error: text becomes an integer only when it's a whole number (spaces around it are fine, and `''` is `0`). `TRY_CAST` and `TRY_CONVERT` give `NULL` instead of the error |
| `CONVERT(VARCHAR(10), day, 120)` | `'2026-10-18'`: the style, then the length. `CONVERT(INT, 'x')` is an error and `TRY_CONVERT` gives `NULL`, also for a date that doesn't exist (`TRY_CONVERT(DATE, '31/02/2024', 103)`). Styles 101, 103, 112, 120, 121 and 126 are checked against T-SQL both ways; another date style runs with a note in `translation.notes`. See [Local T-SQL dates and times](sql-compatibility.md#local-t-sql-dates-and-times) |
| `DATEDIFF(millisecond, a, b)` over more than 24 days | An error, as in T-SQL: `DATEDIFF` is an `int`. `DATEDIFF_BIG` gives the `bigint` |
| `PATINDEX('%b%', s)`, `PATINDEX('%[0-9]%', s)` | Where the `LIKE` pattern first matches, from 1, or `0`. A pattern with no leading `%` must match from the start. The pattern has to be written out as text; a `NULL` pattern gives `NULL` |
| `CAST(1e0 / 3 AS VARCHAR)`, `CAST(1234567e0 AS VARCHAR)` on `float` or `real` | `'0.333333'`, `'1.23457e+006'`: at most 6 significant digits, as T-SQL's style 0. `CONCAT` and `CONCAT_WS` write a `float` the same way |
| `f + ''`, `'' + 7`, `'1.5' + 1` | `f`, `7`, an error: text added to a number becomes that number's type, `''` is 0 for an integer or a float, and text for an integer has to be a whole number |
| `CONVERT(VARCHAR(10), qty, 1)` on an integer or decimal | `'7'`: the style is ignored, as in T-SQL. A float's styles 1, 2 and 3 are refused for now |
| `GETDATE()`, `SYSDATETIME()`, `GETUTCDATE()` | The time in UTC, without a time zone, because a warehouse's clock is UTC. `GETDATE()` and `GETUTCDATE()` are a `datetime`, in 1/300-second steps, and `SYSDATETIME()` is a `datetime2(7)`. See [Local T-SQL dates and times](sql-compatibility.md#local-t-sql-dates-and-times) |
| `CAST(1 AS BIT)`, a `BIT` column | `true`: `BIT` is a boolean. `CAST('true' AS BIT)` and `CAST('2' AS BIT)` are `true`. A `BIT` column in a table made before this release keeps DuckDB's bit-string type until the table is created again |
| `CHOOSE(2, 'a', 'b')`, `ROUND(123.456, 1, 1)`, `DATALENGTH('é')` | `'b'`, `123.4` (cut, not rounded), `2` (UTF-8 bytes, as varchar; an `N'...'` literal counts 2 bytes a character, and a number is its type's size, 4 for an `int`) |
| `NCHAR(65)`, `NCHAR(143743)`, `STRING_ESCAPE(s, 'json')` | `'A'` and `'𣅿'`: any code from 0 to 1114111, NULL outside it, as `CHAR` is NULL outside 0 to 255. A code from 55296 to 57343 (half of a UTF-16 pair) is refused. `STRING_ESCAPE` escapes `"`, `\`, `/` and the control characters as its Microsoft Learn page lists them; a type other than `'json'` is refused |
| `STRING_SPLIT(tags, ',')` in `FROM` or `CROSS APPLY` | One row per part, in a `value` column; no rows for NULL text. The separator is one character, as in T-SQL. `enable_ordinal` 0 or NULL is the same split; 1 is refused, because Microsoft's page lists the ordinal column for Azure SQL and SQL Server, not for a Fabric Warehouse. A NULL separator is refused, since the page doesn't say what it does |
| `GENERATE_SERIES(start, stop [, step])` in `FROM` or `CROSS APPLY` | A `value` column of start's type, as in T-SQL: counting down when start is above stop and no step is given, no rows when the step points away from stop, and stopping before it passes stop. Decimals count exactly (`GENERATE_SERIES(0.0, 0.3, 0.1)` ends at 0.3). Refused by name: a step of 0 (as in T-SQL), `NULL`, float, start and stop of different kinds (a whole number and a decimal), and a step with more decimal places than start and stop |
| `(VALUES (1, 'a'), (2, 'b')) AS v (n, c)` | A table, as in T-SQL. Without its name or a name for each column it's refused with T-SQL's own words ("No column name was specified for column 1 of 'v'."), where DuckDB would have named them `col0`, `col1` |
| `TOP 10 PERCENT ... ORDER BY total` | A fraction of a row rounds up, as in T-SQL: 10 percent of 3 rows is 1 row. `WITH TIES` keeps the rows tied with the last. A percent outside 0 to 100 is refused with "Percent values must be between 0 and 100." |
| `POWER(2, -1)`, `POWER(qty, 2)` on an integer column | `0`, an integer: an integer base gives an integer, cut toward zero, and one too big for its type is an error. A `FLOAT` base (`POWER(2e0, -1)`) gives `0.5` |
| `CEILING(5)`, `DEGREES(1)`, `RADIANS(180)`, `SQUARE(2.5)` | `5`, `57`, `3`: `CEILING`, `FLOOR`, `DEGREES` and `RADIANS` keep an integer's type, cut toward zero. `SQUARE` is a float (`6.25`) whatever its argument. `DEGREES` and `RADIANS` of a decimal are refused (cast it to `FLOAT`) |
| `QUOTENAME('a]b')`, `QUOTENAME(s, '"')`, `STR(123.45, 6, 1)` | `'[a]]b]'` (the closing character doubled, `NULL` over 128 characters; `[`, `]`, `"` and `'` are taken), `' 123.5'` (right-aligned to the length, 10 by default, with fewer places when they don't fit and asterisks when the whole number doesn't; length and places written in the query) |
| `TIMEFROMPARTS(13, 45, 30, 500, 3)` | `13:45:30.500` (the fractions are thousandths at precision 3, tenths at 1; the precision written in the query; times here keep microseconds, so precision 7 runs only with fractions written in the query that end in 0) |
| `DATETIME2FROMPARTS(2024, 3, 6, 13, 45, 30, 5, 1)`, `SMALLDATETIMEFROMPARTS(2024, 3, 6, 13, 45)` | `2024-03-06 13:45:30.5` as a `datetime2(1)`, and a `smalldatetime`. A part that isn't valid is T-SQL's error (hour 24 isn't carried into the next day), a `NULL` part gives `NULL`; the precision is written in the query, and 7 runs only with fractions written in the query that end in 0 |
| `ISDATE('04/15/2008')`, `ISDATE('15/04/2008')` | `1`, `0`: a warehouse's `us_english` and `mdy` rules, before 1753 is `0`; a shape those rules don't settle (`'2008'`, `'4/15'`) is refused by name. See [Local T-SQL dates and times](sql-compatibility.md#local-t-sql-dates-and-times) |
| `DATE_BUCKET(WEEK, 1, CAST('2020-04-15' AS date))` | `2020-04-13`, the bucket's start, counted from 1900-01-01 or the origin you give. A date before its origin, or a month bucket from an origin that isn't a month's first day, is refused by name. See [Local T-SQL dates and times](sql-compatibility.md#local-t-sql-dates-and-times) |
| `FORMAT(day, 'D')`, `FORMAT(at, 'hh:mm tt')`, `FORMAT(1234.5, 'N2')`, `FORMAT(1234.5, '#,##0.00', 'de-DE')` | `'Sunday, October 18, 2026'`, `'02:07 PM'`, `'1,234.50'`, `'1.234,50'`: .NET's date formats (standard and custom) on a date or date-and-time; `N`, `F`, `D`, `X` and `C` (`en-US`, not below zero) and custom number formats (`'#,##0.00'`, `'000-00-0000'`, `'0.0%'`, a second section for numbers below zero) on an integer or decimal, rounded half away from zero; in `en-US` (a warehouse's default), `en-GB` or `de-DE`. The format and culture have to be written in the query. See [Local T-SQL formatting](sql-compatibility.md#local-t-sql-formatting) for what is refused, each by name |
| `PARSE('1.234,5' AS DECIMAL(10, 2) USING 'de-DE')`, `TRY_PARSE('abc' AS INT)` | `1234.50`, `NULL`: text read as a number in `en-US`, `en-GB` or `de-DE`. See [Local T-SQL formatting](sql-compatibility.md#local-t-sql-formatting) |
| `ISNUMERIC('$')`, `ISNUMERIC('1,000')`, `ISNUMERIC('1d5')`, `ISNUMERIC('e5')` | `1`, `1`, `1`, `0`: SQL Server's rules, its quirks included (a sign, point, comma or currency symbol alone is `1`). A number or `BIT` is `1`, a date `0`, `NULL` `0`. Text no source gives SQL Server's answer for, such as `'$-1'` or `'- 1'`, stops the query by name. See [Local T-SQL arithmetic and conversion](sql-compatibility.md#local-t-sql-arithmetic-and-conversion) |
| `TOP 5 WITH TIES ... ORDER BY total` | The first 5 rows and every row tied with the fifth (not with `DISTINCT`). Without `ORDER BY` it's refused, as T-SQL needs one |
| `DATEPART(quarter, '2024-03-05')` | The text read as a date, as T-SQL does |
| `#t` | A temporary table kept apart from an ordinary table `t` |

The column types come from the project, so the integer rules hold for its tables, views and temporary tables. When a division's or a `+`'s types can't be told (for example, columns of a table the query creates in the same script), it divides as DuckDB does and the result's `translation.notes` says so.

[T-SQL functions on this PC](tsql-functions.md) lists every T-SQL function, operator and statement with its status here.

`EXEC sp_rename` renames a table or a column, as in a warehouse (see [Local T-SQL procedures, functions and system procedures](sql-compatibility.md#local-t-sql-procedures-functions-and-system-procedures)).

**Refused, not half-translated:** `POWER`, `DEGREES` and `RADIANS` of a decimal such as `POWER(2.5, 2)` (T-SQL keeps the decimal's scale, so cast it to `FLOAT`), `%` of a float or real, written or from a column (cast it to a `DECIMAL`), `DELETE TOP (n)`, `UPDATE TOP (n)` and `INSERT TOP (n)` (name the rows you mean with a `WHERE`), `DELETE` with a second FROM, such as `DELETE t FROM dbo.t AS t JOIN ...` (name the rows in the WHERE, with EXISTS or IN), `SYSDATETIMEOFFSET` (use `SYSUTCDATETIME()`, since a warehouse's clock is UTC), `MONEY` and `SMALLMONEY`, and so their conversion styles (use `DECIMAL(19, 4)` and `DECIMAL(10, 4)`), a table or view column of a type a warehouse table can't hold, or with 7 digits of a second, each naming Microsoft's alternative, and the types the local engine has no form of (see [Local T-SQL data types](sql-compatibility.md#local-t-sql-data-types) for both lists), any function DuckDB doesn't have, such as `CHECKSUM` (each is named in the message), and T-SQL's built-in functions that aren't carried yet, such as `DIFFERENCE`, `FORMATMESSAGE`, `TODATETIMEOFFSET` and `CURRENT_TIMEZONE`, refused by name even where DuckDB has a function of the same name (`JARO_WINKLER_SIMILARITY` is an int from 0 to 100 in T-SQL), functions DuckDB has with another meaning: `HASHBYTES` (T-SQL's hash is bytes, DuckDB's is hex text), `CURRENT_USER`, `USER`, `SESSION_USER`, `SYSTEM_USER`, `SUSER_NAME` and `SUSER_SNAME` (they would name the local engine's user), `OBJECT_ID`, `SCHEMA_NAME` of an id, `REGEXP_SUBSTR`, `REGEXP_INSTR` with a group other than 0 or a return_option worked out from a column (write 0 or 1), `BIT_COUNT` of a value that isn't an integer or binary, `GET_BIT` and `SET_BIT` (use `&` and `|` with a power of 2), `STRING_AGG` with a separator from a column (T-SQL takes text or a variable), `ROUND` of a decimal to a length from a column (write the length as a number), variables (`DECLARE`, `@x`, `@@ROWCOUNT`), `IF`, `WHILE`, `BEGIN ... END`, `RETURN`, `BREAK`, `CONTINUE`, `GOTO`, `THROW`, `WAITFOR`, cursors (`OPEN`, `CLOSE`, `DEALLOCATE`), `GO 2` (a batch run more than once), three-part names (`otherwarehouse.dbo.t`), four-part names, `sys` catalog views, `CREATE SCHEMA ... AUTHORIZATION`, `WITH SCHEMABINDING`, `GRANT`, `DENY`, `REVOKE`, `EXECUTE AS`, row-level security, dynamic data masking and users and roles (never skipped, so a script never looks as if it set permissions), `EXEC` of a procedure, `sp_executesql` and `EXEC ('...')` (dynamic SQL), system procedures such as `sp_help` (renaming runs: see above), `PRINT`, transactions, procedures and functions (creating, changing, dropping and calling them; they wait on variables and control flow), triggers, `USE`, `COPY INTO`, `BULK INSERT` and `OPENROWSET`, which load files from cloud storage (put the file in one of the project's folders and `INSERT` from its table), `FOR JSON`, `OPENJSON` (use `JSON_VALUE` or `JSON_QUERY`), `NULL ON NULL` and `ABSENT ON NULL` in `JSON_OBJECT` and `JSON_ARRAY`, `JSON_ARRAYAGG`, `JSON_OBJECTAGG`, `PERCENTILE_DISC` with `ORDER BY ... DESC` on a date or text (run it in a Fabric Warehouse), `IDENTITY` columns (give the column its values in the `INSERT`), `DBCC`, `##global` temporary tables, which a warehouse doesn't have either (use `#temp`), `OUTPUT` (run the change, then `SELECT` the rows it changed), `CREATE TABLE ... AS CLONE OF` (a warehouse's clone is zero-copy, and here it would be a full copy with a history of its own; see [Table clones and warehouse snapshots](sql-compatibility.md#table-clones-and-warehouse-snapshots)), `ALTER DATABASE ... SET TIMESTAMP` (it moves a warehouse snapshot, which the local engine doesn't have) and `OPTION (...)` hints a warehouse doesn't list (a query label and the plan hints a warehouse lists are left out with a note: see [Local T-SQL hints, labels and statistics](sql-compatibility.md#local-t-sql-hints-labels-and-statistics)), while `OPTION (FOR TIMESTAMP AS OF ...)` reads Delta tables as they were (see [Time travel in local T-SQL](sql-compatibility.md#time-travel-in-local-t-sql)), and `JOIN ... USING`, which isn't T-SQL (write the join with ON instead). Each says so and what to do instead. `SET NOCOUNT ON`, `SET ANSI_NULLS ON` and the other options run with a warehouse's default values, and another value (`SET ANSI_NULLS OFF`, `SET DATEFORMAT dmy`, `SET DATEFIRST 1`) or another option (`SET ROWCOUNT`) is refused.

**What Fabric would say.** Every T-SQL result has `translation.fabric_check`: the [SQL compatibility check](sql-compatibility.md) of the same SQL against a Fabric Warehouse, with its outcome and up to 20 errors and warnings. A query that runs here can still be one a warehouse refuses; that check is how you find out before publishing.

**Differences that stay.** `GROUP BY`, `DISTINCT` and `UNION` keep `'a'` and `'a '` apart, where T-SQL treats them as one value, and a query that groups text says so in `translation.notes` (see [Local T-SQL text](sql-compatibility.md#local-t-sql-text)); and a comparison whose types can't be told counts trailing spaces, which `translation.notes` says. `SUM` over an integer column widens instead of failing on overflow. Strings compare by code point, as with a warehouse's default `Latin1_General_100_BIN2_UTF8` collation, not case-insensitively as in a Fabric SQL database. `CREATE TABLE` and `SELECT ... INTO` make a database table, not a Delta table; write a Delta table with `CREATE TABLE ... USING DELTA AS` in DuckDB or Spark SQL, or add rows to one with `INSERT INTO` in T-SQL.

## Why is a query slow

`local_explain` shows how DuckDB runs one query that reads, in any of the project's dialects, as a tree of operators (`plan`) and as indented text (`text`).

- Without `analyze`, it gives the plan with DuckDB's row estimates and runs nothing.
- With `analyze = true`, it runs the query and reports each operator's rows, rows scanned and time, the three slowest operators with their share of the time, and the query's totals: seconds, CPU seconds, rows, rows scanned, peak memory, bytes spilled to the project's `tmp` folder and bytes read. A query that spilled says so, with what to change.

Only a single `SELECT`, `WITH ... SELECT`, `FROM` or `VALUES` query is explained, because `analyze` runs it: statements that change data, and scripts of several statements, are refused before anything runs. Profiling is switched off again afterwards, so later queries aren't slowed by it.

## Transformations: SQL steps in order

A project's transformations are SQL files in `transforms\<schema>\<name>.sql`, one query each (`SELECT ...` or `WITH ... SELECT`). Running them makes the table `<schema>.<name>` from each query's rows, replacing the one the last run made, so every step's output stays in the project to query, compare or write on.

**Order.** A step that reads another step's table runs after it. The order comes from the tables each query reads, plus any `-- depends_on:` line; a cycle, or a `depends_on` naming no step, is refused before anything runs.

**Settings** are comment lines at the top of a file:

<!-- example: illustrative -->
```sql
-- dialect: spark
-- materialize: delta
-- depends_on: dbo.calendar
-- default: region = "EU"
SELECT region, sum(amount) AS amount FROM dbo.orders WHERE region = :region GROUP BY region
```

| Line | Means |
| --- | --- |
| `-- dialect: spark` | The query is Spark SQL (DuckDB SQL otherwise) |
| `-- materialize: delta` | Make a Fabric-safe Delta table under `Tables\` instead of a database table |
| `-- depends_on: a.b, c.d` | Run after these steps even if the query doesn't name them |
| `-- default: name = <JSON>` | A parameter's value when the run doesn't give one |

**Parameters** are `$name` in DuckDB SQL and `:name` or `${name}` in Spark SQL. They are bound as values, never pasted into the SQL, so a value can't change what a query does. A parameter with no value and no default stops the step and names it.

**What a step replaces.** Only a table an earlier transformation made. A table or view with the same name that someone made another way, a registered folder's table, or a Delta table written another way is left alone, and the step fails saying so. Deleting a step's file leaves its table as it is.

**Runs.** `local_transform_run` runs every step, or with `steps` only those and the steps that read their tables. It stops at the first failing step: later steps are reported as skipped, and the tables from earlier steps are kept. A dry run (`dry_run = true`) checks that each query compiles against the current tables and makes nothing; a step reading a table an earlier step hasn't made yet is reported as not checked. The last 50 runs are kept in `transforms\.runs\`, each step with its status, rows, time and error.

## Where it is kept

Each project is a folder under `%LOCALAPPDATA%\FabricDesktop\local-data\` (or one you choose, for example inside a Git repository):

| File | Holds |
| --- | --- |
| `project.json` | Name, settings, registered folders, type overrides and the list of discovered tables |
| `data.duckdb` | The database: your tables and views, and views over the discovered files |
| `tmp\` | Data DuckDB spills to disk under a memory limit. Spill files a killed engine left are removed when the project next opens |
| `transforms\<schema>\<name>.sql` | Transformation steps, and `transforms\.runs\` their last 50 runs |
| `Tables\<schema>\<table>\` | The project's Delta tables. Tables copied in here, and commits another writer (a notebook, another tool) makes to them, are picked up by the next statement. Before each statement the engine checks each table's `_delta_log` for the next commit's file as well as the folder's modified time, so a synced folder or a USB drive that keeps times coarsely still shows a commit. |

**What a project can reach.** A project's engine reads and writes only its own folder and the folders you registered. DuckDB itself enforces this, as well as the statement checks the engine calls make: a query can't read or write a file anywhere else on the PC, read from a URL, attach another database or install a DuckDB extension, and SQL can't turn this off. When you add or remove a folder, the engine opens the database again with the new list, so temporary tables (`CREATE TEMP TABLE`) are cleared; the project's own tables and views stay.

Only one program can write to a project's database at a time. If another KratosForge window or a notebook has it open, the project says so instead of risking the file; close it there (or close the project) and try again.

## Engine calls

| Call | Does |
| --- | --- |
| `list_local_projects` | Every project, with its settings and folders |
| `local_create_project(name, storage, folder, settings)` | A new project (`storage`: `persistent` or `memory`) |
| `local_project_settings(project, settings)` | `memory_limit` (`4GB`, `60%`), `threads`, `timeout_seconds`, `max_temp_size`, `auto_refresh` |
| `local_add_source(project, path, schema, naming, max_depth, exclude, names)` | Register a folder; returns its tables and any problems |
| `local_refresh(project, path)` / `local_remove_source(project, path)` | Look again / stop reading a folder |
| `list_local_tables(project)` | Schemas, tables, views, temporary tables and columns, with each file's format, size and status |
| `local_set_types(project, table, columns)` | Read a discovered table's columns as these types |
| `local_query(project, query, dialect, limit, timeout, confirm)` | Run SQL (`dialect`: `duckdb`, `spark` or `tsql`) and return columns, up to `limit` rows (at most 100,000), the row count, whether rows were left out, and timings per statement. When rows were left out, `note` says how many it shows of how many, and what to change: a larger `limit`, or `sql_start` with `target` `local` to page through and export every row. A `limit` above 100,000 is said in `note` too. It makes the same statement checks as a managed local run: a statement that reads files outside the project, `COPY`, `ATTACH`, `INSTALL`, `SET` and the like are refused, and `DROP`, `TRUNCATE` and the other changes that need confirming run only with `confirm`. A refused query runs nothing |
| `local_explain(project, query, dialect, analyze, timeout)` | How the engine runs one query that reads: its plan, or with `analyze` the plan as it ran (see [Why is a query slow](#why-is-a-query-slow)). It makes `local_query`'s statement checks first, since `analyze` runs the query |
| `sql_start(query, target="local", project, dialect, confirm, dry_run)` | The same, in the background, as a [managed SQL run](sql-execution.md#queries-in-a-local-data-project): `sql_status`, `sql_page`, `sql_cancel` and `sql_export` follow it. `DROP`, `TRUNCATE`, `CREATE OR REPLACE`, `INSERT OVERWRITE`, and `DELETE` or `UPDATE` without `WHERE` run only with `confirm`; file reads and `SET`/`PRAGMA` are refused; `dry_run` says what would run and runs nothing |
| `local_query_start(project, query, dialect, limit, timeout, confirm)` / `local_query_status` / `local_query_cancel` | Deprecated: forward to `sql_start` and answer as before (`state` running, done, cancelled or error, and the first `limit` rows, at most 100,000, with `note` when rows were left out) |
| `local_write_delta(project, table, query, mode, partition_by, schema_mode, dry_run)` | Write a query's rows to a Delta table in the project (`mode`: `create`, `append` or `overwrite`). The query gets `local_query`'s statement checks first |
| `local_change_delta(project, query, dialect, dry_run, confirm)` | Run one `MERGE INTO`, `UPDATE` or `DELETE` on a Delta table in the project; returns rows inserted, updated and deleted. `dry_run` changes nothing; `confirm` is needed for every row. The statement gets `local_query`'s checks first |
| `local_delta_history(project, table, limit)` | A Delta table's versions: time, operation, rows and files added |
| `local_drop_delta(project, table, confirm)` | Delete one of the project's Delta tables with every version (only with `confirm`) |
| `local_transform_plan(project)` | The project's transformation steps in run order, with what each reads, its settings and parameters, and any problems |
| `local_transform_run(project, params, steps, dry_run)` | Run the steps in order, each making its table. Each step's query gets `local_query`'s statement checks first; a refused step fails the run |
| `local_transform_runs(project, limit)` | Earlier runs, newest first |
| `local_close_project` / `local_forget_project` | Close the database / take the project off the list (its folder stays) |

In Python, `LocalEngine.execute_reader(sql)` streams a query's whole result in Arrow batches with no row limit; the SQL page's managed execution reads results that way. Read the stream to the end or close it (`with engine.execute_reader(sql) as stream:`), because the project answers one request at a time until then.

Each query and change is recorded in the [audit trail](user-guide.md#audit-trail) without its SQL text.

## Not yet

Excel, T-SQL batches with variables and control flow, `MERGE` in notebook cells (`spark.sql` on this PC still refuses it), publishing to OneLake, a SQL Server-compatible endpoint, Power BI Desktop and the screens are later steps in the [plan](local-data-engine-plan.md#4-pr-plan). Delta tables are untested against a Fabric lakehouse until a publish exists; their profile is the one the app's other writes to OneLake already use.
