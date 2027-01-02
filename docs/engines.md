# Engines and connection profiles (Preview)

KratosForge is growing from "this PC or Fabric" into one place to develop for Microsoft Fabric,
Azure Databricks and Snowflake, alone or together. This page describes the two foundations that work is built on, what
they can do today, and what is planned. With Preview features shown, a notebook picks its engine
from the [engine picker](#engine-picker-preview); connection profiles have no screen of their own
yet, and a Databricks connection comes from a saved profile or the Databricks CLI.

- An **engine** is what runs a notebook cell: Python on this PC, DuckDB, SQLite and Polars, and,
  as Preview engines tested against fakes, a Databricks SQL warehouse, Databricks Connect on a
  cluster, a Fabric Spark session and a Snowflake SQL warehouse (read-only).
- A **connection profile** says which platforms a piece of work uses, where, how it signs in,
  which engine it runs on by default, and whether it may start remote compute.

## What each engine can do

Every engine states each capability at one of five levels, with the evidence behind it. KratosForge
refuses to register an engine that claims more than it has an adapter and tests for.

| Level | Meaning |
| --- | --- |
| Native | The engine does it itself, as the platform does. |
| Partial | It does it, with gaps the note names. |
| Simulated | A stand-in runs on this PC. PySpark here is DuckDB's PySpark API, not Spark. |
| Translated | The code is rewritten for another engine first. Spark SQL and Snowflake SQL on DuckDB are translated by sqlglot. |
| Unsupported | Not available. Anything not listed is unsupported. |

Which Spark SQL built-in functions a notebook can use on this PC is in
[Spark functions on this PC](spark-functions.md): every Spark 3.5 built-in, each checked against
Apache Spark's own value for its documented example, and kept current by CI.
The PySpark DataFrame API (DataFrame, Column, GroupedData, reader and writer methods) is listed the
same way in [PySpark DataFrame API on this PC](spark-dataframe-api.md), and the options `spark.read.json`,
`csv` and `parquet` honour or refuse in [Spark read options on this PC](spark-read-options.md).

### Compatibility matrix

"Tested" means automated tests in this repository, on Linux and Windows CI, with no cloud. Nothing
here has run against a Fabric tenant or a Databricks workspace yet: the Databricks SQL warehouse,
Databricks Connect and Fabric Spark engines are tested against fakes of the platforms' documented
APIs and clients, and stay Preview until they have. The same goes for the Snowflake SQL warehouse
engine, which hasn't run against a Snowflake account yet.

| Engine | Where it runs | Languages | SQL | Cancel | Plan | Variables | Whole result | Billed | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Python (this PC) | This PC, its own process | Python native; PySpark simulated | (use a SQL engine) | Partial (DuckDB queries stop, also on a notebook's own duckdb.connect; Polars, and queries on connections opened in threads the cell starts, finish first) | No | Native | No | Nothing | Tested |
| DuckDB (this PC) | This PC | SQL | DuckDB native; Spark SQL, Databricks SQL and Snowflake SQL translated | Native | Native | No | Native | Nothing | Tested |
| SQLite (this PC) | This PC | SQL | SQLite native | Native | Native | No | Native | Nothing | Tested |
| Polars SQL (this PC) | This PC | SQL | Polars SQL partial | **No** (the query finishes) | Native | No | No | Nothing | Tested |
| Apache Spark (this PC) | This PC | none yet | none yet | | | | Nothing | Planned |
| Fabric Spark (remote) | A Spark session on your Fabric capacity | PySpark, Python, Spark SQL, Scala native | Spark SQL native | Native | No (df.explain) | No | Partial (SQL cells) | Fabric capacity | Preview, tested against fakes |
| Databricks Connect (remote) | Your Databricks cluster (Python on this PC) | PySpark native; Python partial | (use spark.sql) | Partial (Spark jobs) | No (df.explain) | No | No | DBUs | Preview, tested against fakes |
| Databricks SQL warehouse (remote) | Your Databricks SQL warehouse | SQL | Databricks SQL native | Native | Partial (EXPLAIN on the warehouse) | No | Partial (up to 25 MB) | DBUs | Preview, tested against fakes |
| Snowflake SQL warehouse (remote) | Your Snowflake warehouse | SQL | Snowflake SQL native, read-only statements only | Native | Partial (EXPLAIN USING TEXT) | No | Partial (every partition) | Snowflake credits | Preview, tested against fakes |
| Snowpark (this PC, simulated) | This PC, its own process, no network | Python (Snowpark) simulated by Snowflake's local testing framework | (session.sql refused) | Partial (ends the process) | No | No | No | Nothing | Preview, tested against a fake of Snowpark |
| Snowpark Connect (remote) | Your Snowflake warehouse | none yet | none yet | | | | Snowflake credits | Planned, Preview |

Engines on this PC bill nothing themselves. **Reading or writing OneLake from this PC still uses
Fabric capacity**, so "runs on this PC" never means "uses no capacity".

**Whole result** means the engine can hand back every row of a result, not just the preview, so
two engines' answers can be compared (below).

A session's database file (an existing DuckDB or SQLite file) is opened read-only. Each session is
its own in-memory database or Python process: two notebooks never see each other's tables or
variables, and closing a session frees everything it held.

A SQL session never reaches past its own database. DuckDB refuses COPY, EXPORT, ATTACH, INSTALL and
LOAD before anything in the cell runs (the same statements the SQL query page refuses), and its
connection can't read or write files on this PC, load extensions or reach the network at all.
SQLite refuses ATTACH and DETACH, so a cell can't create or open another database file. Polars
reads the files a cell names with read_parquet or read_csv, and never writes one.

The Python engine uses the notebook's own session (the same process **Stop** ends), so it needs
**Run notebooks in their own process** (on by default in Settings). With it off every notebook shares one
kernel, and a notebook sharing another notebook's session shares its process too; in both cases the
engine says what to change instead of running.

## T-SQL on this PC

Warehouse T-SQL runs on this PC's DuckDB engine after translation. What it refuses, by name, is the
"Refused, not half-translated" list in [Local data: T-SQL](local-data.md#t-sql); a test runs a query
for each item in that list and fails when the list and the code differ (#1666). [T-SQL functions on this PC](tsql-functions.md) lists every T-SQL
function, with common operators and statements, and whether each runs, differs, is refused or fails
here, kept current by CI.

## Snowflake SQL on this PC (Preview)

The DuckDB engine runs Snowflake SQL translated, so Snowflake queries can be tried on this PC without
a Snowflake account or a running warehouse. No screen can pick Snowflake SQL yet: this is the engine
underneath, and the Snowflake screens come with the warehouse work (SF-02). **DuckDB is not Snowflake**: nothing here has
been compared with a Snowflake account, and "it ran" never means "Snowflake gives the same answer".

Every statement in the cell gets a label, and the label is the cell's first output, before the
result:

- **Translated**: no known difference applies. It matches Snowflake's documented behaviour as far
  as KratosForge knows.
- **Runs, with a difference**: it runs, and the note says what differs and what to do about it.
- **Runs only in Snowflake**: streams, tasks, dynamic tables, Snowflake Scripting, time travel,
  clones, stages and the rest below. The note says why.

A cell runs whole or not at all: if any statement runs only in Snowflake, nothing in the cell runs.
A cell that can't be read as Snowflake SQL at all shows only the error, with no label.
The same session rules apply as for any DuckDB cell (no files, extensions or network). **Plan**
shows DuckDB's plan for the translated SQL, not Snowflake's. A result column that is or holds a VARIANT,
such as an ARRAY, shows its values as JSON, as Snowflake does (`[1,"a"]`).

The rules and differences come from a probe of 29 common Snowflake statements on the pinned sqlglot
and DuckDB versions, and from the function checks against Snowflake's documented values (below);
each is a test. [Snowflake functions on this PC](snowflake-functions.md) lists every Snowflake SQL
function, with common operators and statements, and whether each runs, differs, is refused or fails
here, kept current by CI.

<!-- Generated from snowflake_sql.docs_table(); a test keeps this table equal to the code. -->
Rules 2026.12.20.

| Id | What | Applies to |
| --- | --- | --- |
| SFX-001 | Rewritten | LATERAL FLATTEN and TABLE(FLATTEN(...)) become DuckDB's json_each, with Snowflake's columns: KEY is NULL for an array element and INDEX for an object field, PATH is written as Snowflake writes it (b, b[0], c.d), THIS is the value flattened, OUTER gives one row of NULLs for a value with nothing to flatten, and PATH => takes plain names and [n]. A scalar has nothing to flatten (no row, or the OUTER row). A key that isn't a plain name is written in PATH as it is, since Snowflake's docs don't show how it writes one. MODE => 'OBJECT' or 'ARRAY' flattens only that kind of value. RECURSIVE => TRUE reads DuckDB's json_tree: a row for every value at every level, with its parent as THIS and its PATH from the input (c.d, b[1][0]), as in Snowflake's example. SEQ isn't rewritten, and RECURSIVE with another MODE is SFN-091; SFD-005 is retired. The columns are named KEY, PATH, INDEX, VALUE and THIS (SFX-073). |
| SFX-002 | Rewritten | TO_VARCHAR and TO_CHAR with a date or time format written in the query become strftime. Elements with no equivalent (quarter, week) aren't rewritten. |
| SFX-003 | Runs only in Snowflake | TO_VARCHAR and TO_CHAR with a number format other than SFX-033's: TM, TM9, TME, EE, X, B, quoted text, or a sign or $ in another place. |
| SFX-004 | Rewritten | OBJECT_CONSTRUCT drops a pair whose value is SQL NULL and keeps JSON null, as Snowflake does. OBJECT_CONSTRUCT(*) isn't rewritten. |
| SFX-005 | Rewritten | A VALUES list in FROM gets Snowflake's column names COLUMN1, COLUMN2..., unless its alias names the columns. |
| SFX-006 | Rewritten | SOUNDEX becomes American Soundex in DuckDB SQL (the first letter and three digits). Text that starts with a non-letter comes back as it is, as in Spark; Snowflake doesn't document that case. |
| SFX-007 | Rewritten | RATIO_TO_REPORT(x) OVER (PARTITION BY ...) becomes x divided by the partition's sum, null when x is null or the sum is 0. An ORDER BY in its window is dropped, as it doesn't change the result. x is worked out twice, which matters only when it isn't deterministic (RANDOM(), for example). |
| SFX-008 | Rewritten | HAVERSINE becomes the great-circle distance in kilometres on a sphere of radius 6,371 km. |
| SFX-009 | Rewritten | TYPEOF gives Snowflake's type names: NULL_VALUE, BOOLEAN, VARCHAR, ARRAY and OBJECT for JSON; INTEGER, DECIMAL or DOUBLE for a JSON number by how PARSE_JSON reads it (an exponent makes it DOUBLE; otherwise INTEGER or DECIMAL while it fits NUMBER); INTEGER, DECIMAL, DOUBLE, VARCHAR, BOOLEAN, DATE, TIME, TIMESTAMP_NTZ, BINARY and ARRAY for other values; TIMESTAMP_TZ and TIMESTAMP_LTZ for TO_TIMESTAMP_TZ, TO_TIMESTAMP_LTZ (and TRY_), a cast to either, and CURRENT_TIMESTAMP (LTZ); SQL NULL for SQL NULL. A whole number is always INTEGER here, where Snowflake notes it may say DECIMAL. A JSON number with a fraction whose writing isn't known stops the query (SFN-072), and so does another timestamp with a time zone (SFN-073). A type with no Snowflake name is SFD-007. The argument is worked out more than once, which matters only when it isn't deterministic. |
| SFX-010 | Rewritten | a / b stops with Snowflake's "Division by zero" error when b is 0, where DuckDB gives infinity or NULL. DIV0 and DIV0NULL still give 0. A divisor that isn't a column or a number is worked out twice, which matters only when it isn't deterministic. |
| SFX-011 | Rewritten | IS_<type> and AS_<type> (INTEGER, DECIMAL, NUMBER, DOUBLE, REAL, BOOLEAN, CHAR, VARCHAR, ARRAY, OBJECT, BINARY, DATE, DATE_VALUE, TIME, TIMESTAMP_NTZ) test and read the type a VARIANT holds, as Snowflake names it: a PARSE_JSON value by its JSON type, a TO_VARIANT value by the type it was made from. AS_<type> gives NULL for any other type. A JSON integer too big for 64 bits is DOUBLE here. |
| SFX-012 | Rewritten | A JSON value cast to text (v:a::string, v['a']::string, TO_VARCHAR(v:a), PARSE_JSON(...)::varchar, GET(o, 'key')::varchar, STRIP_NULL_VALUE(...)::varchar) gives a string without its JSON quotes, and JSON null gives SQL NULL, as in Snowflake: DuckDB's cast keeps the quotes and writes 'null'. A table's column whose type the statement doesn't show is cast as written. |
| SFX-013 | Rewritten | [i] on a value read from PARSE_JSON stays 0-based, and [i] with an integer column on an ARRAY becomes 1-based, as DuckDB needs. Where the type can't be told from the statement (a table's column), [i] is taken for an ARRAY. |
| SFX-014 | Rewritten | HLL becomes APPROX_COUNT_DISTINCT, DATASKETCHES_HLL the same estimate as a DOUBLE (its max_log_k is dropped), and APPROX_PERCENTILE returns a DOUBLE, as in Snowflake. HLL(*) and HLL of more than one value aren't rewritten. BITMAP_BUCKET_NUMBER and BITMAP_BIT_POSITION run as arithmetic on 32,768-bit buckets. |
| SFX-015 | Rewritten | OCTET_LENGTH counts bytes (a column is taken for text; a BINARY column stops with DuckDB's error). MD5_NUMBER_LOWER64 and MD5_NUMBER_UPPER64 read MD5's last and first 64 bits. WIDTH_BUCKET gives 0 below min_value, num_buckets + 1 at or above max_value, and NULL when any argument is NULL; min_value at or above max_value stops with an error. TRY_BASE64_DECODE_STRING, TRY_BASE64_DECODE_BINARY, TRY_HEX_DECODE_STRING and TRY_HEX_DECODE_BINARY give NULL where the text doesn't decode; an alphabet argument isn't rewritten. SOUNDEX_P123 keeps the second letter's number (Pfister is P123). GETBIT reads a bit of a whole number (0 to 127). BITAND_AGG, BITOR_AGG and BITXOR_AGG round a decimal to a whole number first. Arguments are worked out more than once, which matters only when they aren't deterministic. |
| SFX-016 | Rewritten | OBJECT_DELETE, OBJECT_PICK, OBJECT_INSERT, OBJECT_AGG, TO_OBJECT and ARRAYS_TO_OBJECT run on DuckDB JSON with Snowflake's NULL rules: a SQL NULL key or value is left out and JSON null is kept; an existing key in OBJECT_INSERT without updateFlag, a repeated key in OBJECT_AGG and arrays of unequal length stop with an error (OBJECT_AGG's text is DuckDB's "Map keys must be unique"). OBJECT_INSERT of a SQL NULL value leaves the object as it is, an existing key too, as the docs don't say otherwise; OBJECT_AGG of no rows is NULL. OBJECT_PICK with one argument takes it for an array only when it is written as one ([...], ARRAY_CONSTRUCT or PARSE_JSON); a column is a key. OBJECT_AGG(DISTINCT ...) isn't rewritten. Objects keep their keys in order, as Snowflake does, and an object constant ({'a': 1}) reads its keys as text. Arguments are worked out more than once, which matters only when they aren't deterministic. |
| SFX-017 | Rewritten | TIME(x) is a cast to TIME, as TO_TIME(x) is: the time of a string or a timestamp. CURRENT_TIMESTAMP and a cast to TIMESTAMP_TZ or TIMESTAMP_LTZ go through TIMESTAMP, the local time; a TIMESTAMP_TZ column stops with DuckDB's cast error, since its type isn't known here. TIMESTAMP_FROM_PARTS and TIMESTAMP_NTZ_FROM_PARTS carry a part outside its range over (seconds of -3600 is an hour earlier). TO_TIMESTAMP and TO_TIMESTAMP_NTZ of a number are seconds since 1970, with no time zone; of a column, a number is read that way, text holding a whole number by its size, and anything else is cast to TIMESTAMP, with a UTC offset in text dropped. A TIMESTAMP_TZ column gives the session time zone's wall clock, since DuckDB doesn't keep a value's own offset, where Snowflake gives the value's own local time. TIMESTAMP_TZ_FROM_PARTS with no time zone argument is in the session's time zone. |
| SFX-018 | Rewritten | CONDITIONAL_TRUE_EVENT and CONDITIONAL_CHANGE_EVENT count events from each partition's first row in ORDER BY order (a NULL is neither true nor a change), and INTERPOLATE_FFILL, INTERPOLATE_BFILL and INTERPOLATE_LINEAR fill a NULL from the rows before and after it. CONDITIONAL_CHANGE_EVENT, and CONDITIONAL_TRUE_EVENT of a LAG or LEAD, are worked out in a subquery over the SELECT's FROM and WHERE, so they are rewritten only in a SELECT from one table or subquery without JOIN, GROUP BY, HAVING or an aggregate. A window frame isn't allowed, as in Snowflake, and INTERPOLATE_LINEAR needs one ORDER BY expression: a number, DATE or timestamp. |
| SFX-019 | Rewritten | ARRAY_DISTINCT keeps each value where it first appears, and one NULL, as Snowflake does. ARRAY_FLATTEN of an array with a NULL in place of an array is NULL. ARRAY_INSERT past the end fills the gap with NULLs, where Snowflake leaves empty elements. |
| SFX-020 | Rewritten | ALTER SESSION SET TIMEZONE = '...' becomes DuckDB's SET TimeZone, for the statements after it. |
| SFX-021 | Rewritten | REGEXP_SUBSTR and REGEXP_SUBSTR_ALL with the 'e' parameter and no group number, or group 0, give the first group, as in Snowflake, when the pattern is written in the query and has a group. |
| SFX-022 | Rewritten | TO_TIMESTAMP of a string written in the query that holds a whole number reads it as seconds, milliseconds, microseconds or nanoseconds by its size, as Snowflake does. A column is read as before. |
| SFX-023 | Rewritten | GET and the : path read a VARIANT made with TO_VARIANT or a cast to VARIANT as JSON, as Snowflake does. |
| SFX-025 | Rewritten | MERGE with WHEN MATCHED ... UPDATE stops when a target row matches more than one source row, as Snowflake does by default (here also when those rows would give the same values, or a DELETE clause would take the row). PIVOT ... IN ('a', ...) names its columns 'a' with the quotes. $name reads the session variable, and IDENTIFIER($name) the name the same cell sets it to. ARRAY_SIZE of a JSON or VARIANT value is NULL when it isn't an array. A VARIANT column holding an object or array, cast to text, is JSON text. SAMPLE ROW and SAMPLE BLOCK are BERNOULLI and SYSTEM sampling. |
| SFX-024 | Rewritten | An ARRAY column or cast becomes a list of VARIANT values, so it holds what ARRAY_CONSTRUCT makes and can read a JSON array. An OBJECT column or cast becomes JSON. |
| SFX-026 | Rewritten | REGEXP_SUBSTR is NULL when nothing matches. CEIL and FLOOR with a written scale stay exact for a NUMBER. EDITDISTANCE with a negative maximum is 0. NEXT_DAY and PREVIOUS_DAY read the first two letters of the day, after any leading spaces. CONTAINS with NULL is NULL. TIME_SLICE counts slices from 1970-01-01 (weeks from Monday 1969-12-29). TO_DATE and a cast to DATE of a string written in the query read MM/DD/YYYY and DD-MON-YYYY, and TO_DATE of a string holding a whole number reads it as epoch seconds, milliseconds, microseconds or nanoseconds by its size. |
| SFX-027 | Rewritten | CREATE TABLE makes a table as Snowflake does: PRIMARY KEY, UNIQUE and FOREIGN KEY aren't enforced, so they are dropped, and a PRIMARY KEY column keeps NOT NULL, which the constraint implies. AUTOINCREMENT and IDENTITY columns take their DEFAULT from a sequence that starts and steps as written (1 and 1 unless given); Snowflake's values are unique but not always one after another, so these are among those it could give. The sequence stays in the session when the table is replaced or dropped. TRANSIENT and CLUSTER BY are dropped, as they don't change what a query reads. In MERGE, UPDATE SET target.column = ... names the target's column. START TRANSACTION is BEGIN. |
| SFX-028 | Rewritten | The regular expression parameters m (^ and $ match at each line) and s (. matches a line break) are read as Snowflake reads them, also together ('sm'), in REGEXP_LIKE, RLIKE, REGEXP_REPLACE, REGEXP_SUBSTR and REGEXP_SUBSTR_ALL. The c parameter is taken in REGEXP_COUNT and REGEXP_INSTR too. An empty pattern matches nothing, except in REGEXP_LIKE and its aliases, where it matches only an empty subject. |
| SFX-029 | Rewritten | A timestamp or time cast to text (::VARCHAR, CAST, TRY_CAST, and TO_VARCHAR or TO_CHAR with no format), or joined with || or CONCAT, is written in Snowflake's default output formats: TIMESTAMP_NTZ as YYYY-MM-DD HH24:MI:SS.FF3, TIMESTAMP_LTZ and TIMESTAMP_TZ with the session time zone's offset as TZHTZM after it, and TIME as HH24:MI:SS. |
| SFX-030 | Rewritten | TO_TIMESTAMP_LTZ of a column reads it by its type when the query runs: a number is seconds since 1970 UTC, text holding a whole number is read by its size, and text with no time zone, a DATE or a TIMESTAMP_NTZ is a time in the session's time zone. Text with an offset (after a space too) and a value with a time zone keep their instant. |
| SFX-031 | Rewritten | LEFT, RIGHT and SUBSTR of a number, date, time, timestamp or boolean cut its text, as Snowflake converts it to VARCHAR: a timestamp as YYYY-MM-DD HH24:MI:SS.FF3 (with +HHMM for TIMESTAMP_LTZ and TIMESTAMP_TZ), a time as HH24:MI:SS, and a FLOAT without a trailing .0. A VARIANT holding a string cuts that string, and an ARRAY, an OBJECT or another VARIANT its JSON text. |
| SFX-032 | Rewritten | A FLOAT written as text (TO_VARCHAR, TO_CHAR with no format, a cast to VARCHAR) has no trailing zeros and up to 15 significant digits, with an exponent past them, as Snowflake writes it: 100 is '100', 1e15 is '1e+15', 1/3 is '0.333333333333333', and inf, -inf and NaN. A column is written so when it holds a DOUBLE when the query runs. |
| SFX-033 | Rewritten | TO_VARCHAR and TO_CHAR of a number with a fixed-position format of 9, 0, '.', D, ',', G, $, S or MI at the start or end, and FM: a 9 leaves a leading or trailing zero blank (a zero whole part is one 0), a place is kept for the sign before the first digit, and the value is rounded to the format's places. More whole digits than places stop the query (SFN-037). |
| SFX-034 | Rewritten | REAL and FLOAT4 are 64-bit, as every Snowflake FLOAT is. A cast to INT, INTEGER, BIGINT, SMALLINT, TINYINT or BYTEINT reads the value as NUMBER(38, 0): hexadecimal text is not a number, and a FLOAT or a fraction rounds half away from zero (2.5 is 3). The value is a 64-bit BIGINT (SFX-080), and one past 64 bits stops the query (SFN-036). |
| SFX-035 | Rewritten | /, DIV0 and DIV0NULL of two NUMBER values the statement shows (numbers written in the query, casts to NUMBER or a whole-number type, and arithmetic on them) give a NUMBER with the numerator's scale plus 6, at most 12, rounded half away from zero (2 / 7 is 0.285714); * keeps at most 12 places unless an input has more; whole numbers written in the query whose arithmetic passes 32 bits are NUMBER(38, 0). Division of a column of unknown type is SFD-003. |
| SFX-036 | Rewritten | ROUND with a negative scale works on a value widened to 128 bits first, so ROUND(2147483647, -1) is 2147483650. |
| SFX-070 | Rewritten | TO_JSON writes an object's keys in sorted order at every level, as Snowflake keeps an OBJECT's keys, and writes an object a VARIANT column holds as JSON (DuckDB 1.x's TO_JSON wrote it as quoted text). SFD-014 is retired. |
| SFX-071 | Rewritten | TO_TIMESTAMP_TZ and TRY_TO_TIMESTAMP_TZ of a column run as a cast to TIMESTAMP_TZ. A cast to TIMESTAMP_TZ (and TO_TIMESTAMP_TZ, TRY_TO_TIMESTAMP_TZ) of text with no offset, or with the session zone's own offset at that time, gives Snowflake's value; text with another offset stops the query (SFN-071). |
| SFX-072 | Rewritten | CREATE TABLE, CREATE TEMPORARY TABLE, CREATE VIEW, CREATE SCHEMA and ALTER TABLE store an unquoted name in upper case, as Snowflake does (MyCol becomes MYCOL): the object and the schema it is made in (mysch.tab), its columns, a column list (CREATE VIEW v (a, b) AS), a column or alias of CREATE ... AS and CREATE VIEW, an alias column list of VALUES (AS t(c1, c2), SFX-073), a renamed table or column, an added column. A quoted name keeps its case. |
| SFX-073 | Rewritten | A query's result names a column, or an unquoted alias, in upper case, as Snowflake resolves an unquoted name (SELECT last_name gives LAST_NAME, AS area_of_circle gives AREA_OF_CIRCLE): in each SELECT, in * RENAME and * REPLACE, and in an alias column list (AS v(a, b), WITH c(a) AS). A quoted name keeps its case. A column made by an expression with no alias keeps DuckDB's name (SFD-001). |
| SFX-074 | Rewritten | INSERT, UPDATE and MERGE check each value they write to a TIMESTAMP_TZ column that a Snowflake cell in this session made (this cell or an earlier one), as SFX-071 checks a cast: text with no offset, or the session zone's own, is stored as Snowflake stores it; text with another offset stops the query (SFN-071). Any other value, and a column whose Snowflake type isn't known here, is SFD-002. INSERT ... SELECT * reads the query's columns by place. |
| SFX-075 | Rewritten | An array written with two of text, numbers and booleans in it (ARRAY_CONSTRUCT, ARRAY_CONSTRUCT_COMPACT, and ARRAY_INSERT, ARRAY_PREPEND or ARRAY_APPEND of the other kind to one) is a list of VARIANT values, as an ARRAY column is (SFX-024), so each element keeps its own type. So is one with whole and fractional numbers written side by side (ARRAY_CONSTRUCT(1, 2.5)), so 1 stays 1 and isn't read back as 1.0. SFN-025, which refused it, is retired. |
| SFX-076 | Rewritten | CURRENT_TIME(p) and LOCALTIME(p), with p a whole number from 0 to 9, give the time cut to p digits after the second; DuckDB keeps 6, so 6 to 9 keep them all. |
| SFX-077 | Rewritten | ::BOOLEAN, CAST, TRY_CAST, TO_BOOLEAN and TRY_TO_BOOLEAN of text read it as Snowflake does, with case ignored. 'true', 't', 'yes', 'y', 'on' and '1' are TRUE, 'false', 'f', 'no', 'n', 'off' and '0' are FALSE, and other text stops the query (NULL with TRY_CAST and TRY_TO_BOOLEAN). A number is FALSE for 0 and TRUE for any other, as before. |
| SFX-078 | Rewritten | DATE_PART and EXTRACT with epoch_second (or epoch, epoch_seconds), epoch_millisecond, epoch_microsecond and epoch_nanosecond give a whole number, with the fraction of the unit cut off, as Snowflake's DATE_PART example shows. epoch_millisecond, epoch_microsecond and epoch_nanosecond of a DATE stop the query, as Snowflake doesn't support them for a DATE. A time before 1970 with a fraction of the unit is SFN-077. |
| SFX-080 | Rewritten | INT, INTEGER, BIGINT, SMALLINT, TINYINT and BYTEINT are Snowflake's NUMBER(38, 0). A cast to one rounds as a cast to NUMBER does, half away from zero (2.5::FLOAT::INT and PARSE_JSON('2.5')::INT are 3, where DuckDB rounded a DOUBLE half to even), and a column or cast of one is a 64-bit BIGINT, so 3000000000::INT and an INT column hold 3000000000. Past 64 bits it stops (SFN-036). |
| SFX-081 | Rewritten | MONTHS_BETWEEN counts the time of day in the fraction of a month, as Snowflake does (a month is 31 days). Before, it was worked out from the dates alone. |
| SFX-082 | Rewritten | ROUND(x, scale, 'HALF_TO_EVEN') of a NUMBER rounds a value exactly half way to the even neighbor in decimal arithmetic, on both DuckDB versions (DuckDB 1.x went through DOUBLE). A FLOAT with a rounding mode stops, as Snowflake doesn't take one (SFN-081). |
| SFX-083 | Rewritten | ARRAY_CAT with a NULL argument is NULL, also when the first is written with ARRAY_CONSTRUCT. ARRAY_AGG of no rows, or of only NULLs, is an empty array. LISTAGG with no delimiter joins with an empty string (DuckDB's default is a comma), and of no rows or only NULLs is an empty string. |
| SFX-087 | Rewritten | =, <>, <, >, BETWEEN, GREATEST, LEAST, MIN, MAX and ORDER BY of VARIANT values compare numbers as numbers (10 > 9, 10 = 10.0), strings by their text and booleans false before true; DuckDB compared their JSON text. Values of different types stop (SFN-086), but = and <> call them unequal. Two arrays or objects are equal when their JSON text is, so an object's keys count in the order they're written. A whole number past 2^53 compared with a decimal is compared as a DOUBLE. |
| SFX-088 | Rewritten | An ARRAY (an ARRAY column, a cast to ARRAY, an element that is itself an array such as arr[0], or a function's result) cast to text (::VARCHAR, TO_VARCHAR, ||, CONCAT) is its JSON text, as Snowflake writes it (["a","b"], [2,1]), for an array of whole numbers, text, booleans, dates or VARIANT values; DuckDB wrote [a, b]. A VARIANT value holding a string (FLATTEN's VALUE) cast to text is the string without its quotes. Other arrays stop (SFN-087). |
| SFX-089 | Rewritten | A VARIANT (a path such as v:tags, PARSE_JSON, a cast to VARIANT) given to an ARRAY function where it takes an array (ARRAY_CONTAINS, ARRAY_POSITION, ARRAY_SLICE, ARRAY_TO_STRING, ARRAY_CAT, ARRAYS_OVERLAP, TRANSFORM, FILTER and the rest) is cast to ARRAY, as Snowflake casts it; DuckDB stopped with a binder error, and ARRAY_SLICE cut the JSON text. ARRAY_CONTAINS and ARRAY_POSITION over such an array find a number whatever its type (2 finds the JSON 2). One that holds an object, string, number or boolean stops (SFN-088). A VARIANT column of a table this session made counts too. ARRAY_SORT, ARRAY_MIN and ARRAY_MAX of such an array, an ARRAY column or a cast to ARRAY order numbers, text or booleans by value (DuckDB put -1 after 7); other arrays stop (SFN-092). [n] on an ARRAY or VARIANT column of such a table, and GET(v, n), read from 0, and a negative n is NULL. |
| SFX-090 | Rewritten | INSERT OVERWRITE INTO t [(columns)] query runs as one MERGE that removes every row of t and inserts the query's rows, so it is all or nothing, as Snowflake's is: a query that stops, a value that won't convert or a NOT NULL column left NULL leaves the table as it was, and the query reads the table as it was before. Columns left out of a column list take their DEFAULT. It counts the rows it removed too (SFD-015). |
| SFX-091 | Rewritten | CREATE TABLE t (a NUMBER(38, 0), b VARCHAR) AS query gives the query's columns the listed names and types, in order (a column with no type keeps the query's); DuckDB takes no types there. It stays one statement, so a query that stops leaves an old table as it was. |
| SFX-092 | Rewritten | CREATE TABLE and CREATE VIEW leave out SECURE, COPY GRANTS, DATA_RETENTION_TIME_IN_DAYS, MAX_DATA_EXTENSION_TIME_IN_DAYS and CHANGE_TRACKING, which change nothing a query here answers. A COMMENT on the table or view, or on a table's column, and ALTER TABLE ... SET COMMENT, become COMMENT ON, as DuckDB keeps comments; DuckDB keeps none on a view's column, so that one is left out. |
| SFX-093 | Rewritten | CREATE SEQUENCE is DuckDB's, with Snowflake's defaults (START 1, INCREMENT 1) and 64-bit range; ORDER and NOORDER change nothing here, as each value comes in order, and a COMMENT becomes COMMENT ON. seq.NEXTVAL is nextval('SEQ'), also in a column's DEFAULT; a NEXTVAL column of a table the query reads stays that column. |
| SFX-094 | Rewritten | PIVOT ... FOR c IN (ANY [ORDER BY c]) pivots on every value c holds, as DuckDB's own PIVOT statement in a subquery: the rest of the table's columns group the rows, and each new column is named as Snowflake names one written out ('2023_Q1' with its quotes for text, and an aggregate's alias after an underscore), in ascending order. DEFAULT ON NULL (x) gives x for a NULL result, with ANY or a list of values. What still runs only in Snowflake is SFN-024. |
| SFX-095 | Rewritten | A VARIANT given to a string function where it takes text (UPPER, LOWER, INITCAP, LENGTH, TRIM, SUBSTR, REPLACE, LEFT, RIGHT, SPLIT_PART, STARTSWITH, ENDSWITH, CONTAINS, POSITION, LPAD, RPAD, REGEXP_LIKE, REGEXP_REPLACE, REGEXP_SUBSTR, REPEAT, REVERSE, ASCII, SOUNDEX, TRANSLATE) is cast to VARCHAR first, as Snowflake casts it: UPPER(v:name) of "pine" is PINE and LENGTH 4, without the JSON quotes. A path, PARSE_JSON, a cast to VARIANT and FLATTEN's VALUE and THIS are such values; a table's column whose type the statement doesn't show is read as it is (SFD-009). INITCAP of anything but a name or a literal reads its argument once. |
| SFX-086 | Rewritten | $1, $2, ... read a column of the FROM clause by its position (SELECT $1, $2 FROM VALUES (1, 'one')), in the SELECT list, WHERE and ON. A bare $1 in the SELECT list is named $1, as in Snowflake. |
| SFX-000 | Runs only in Snowflake | Anything else sqlglot can't write for DuckDB. |
| SFD-001 | Runs, with a difference: A column made by an expression keeps DuckDB's name | Snowflake stores and resolves an unquoted name in upper case, and so does this PC (SFX-072, SFX-073). A column made by an expression with no alias (a + 1) gets a name Snowflake writes its own way, and here it keeps DuckDB's. It's raised for CREATE TABLE ... AS and CREATE VIEW, where the name is stored. A query's result shows such a column under DuckDB's name too. |
| SFD-002 | Runs, with a difference: TIMESTAMP_TZ loses its offset | DuckDB stores TIMESTAMP_TZ as TIMESTAMPTZ, an instant, so the offset Snowflake keeps with each value is lost. Raised for a TIMESTAMP_TZ column, a TIMESTAMP_TZ made from a number, and an INSERT, UPDATE or MERGE that writes a value other than text to a TIMESTAMP_TZ column (or to a timestamp column with a time zone that no Snowflake cell in this session made). TO_TIMESTAMP_TZ, TRY_TO_TIMESTAMP_TZ, a cast to TIMESTAMP_TZ and text written to a TIMESTAMP_TZ column check the offset instead (SFX-071, SFX-074, SFN-071). |
| SFD-003 | Runs, with a difference: Division returns DOUBLE | DuckDB returns DOUBLE for / of a value whose type the statement doesn't show (a function's result, or a column of a table this session didn't make or can't see), where Snowflake returns NUMBER with its own scale rules. Division of numbers written in the query, of casts to NUMBER and of NUMBER columns of tables the session knows gives Snowflake's NUMBER (SFX-035). |
| SFD-004 | Runs, with a difference: Local time zone is this PC's | TIMESTAMP_LTZ and CURRENT_TIMESTAMP use the session's time zone. ALTER SESSION SET TIMEZONE sets it here as in Snowflake; until a cell sets it, it is this PC's zone, where Snowflake uses the account's TIMEZONE parameter (America/Los_Angeles unless the account changes it). SYSDATE is UTC in both. |
| SFD-006 | Runs, with a difference: Date arithmetic on a DATE returns a TIMESTAMP | DATEADD and TIMESTAMPADD by a date unit (day and longer), and DATE_TRUNC, of a value whose type isn't known here keep a DATE as a DATE in Snowflake; here the result is a TIMESTAMP at midnight. The date is the same. Raised when the value may be a DATE (a column's type isn't known here); a value that is plainly a DATE (a cast, TO_DATE, CURRENT_DATE) is cast back to DATE instead, and a TIMESTAMP cast or function raises nothing. |
| SFD-007 | Runs, with a difference: TYPEOF can't always name Snowflake's type | TYPEOF gives Snowflake's type names here (SFX-009). A JSON number with a fraction or an exponent that isn't read from PARSE_JSON of text written in the query stops the query (SFN-072), and so does a timestamp with a time zone whose Snowflake type isn't known (SFN-073). A type with no Snowflake name keeps DuckDB's name (INTERVAL, UUID, STRUCT, MAP). Raised when the value's type isn't known here: a column, a path or a computed value. |
| SFD-009 | Runs, with a difference: [i] on a value whose type isn't known | [i] is 0-based in Snowflake. Here [i] on a table's column whose type the statement doesn't show is taken for an ARRAY: a literal index such as [0] is moved to DuckDB's 1-based lists, and an integer column or expression as the index isn't. On a JSON (VARIANT) column [0] then reads the second element, and v['a']::string keeps the JSON quotes ('"Pine"', not 'Pine'). |
| SFD-010 | Runs, with a difference: Approximate answers use DuckDB's estimators | APPROX_COUNT_DISTINCT, HLL and DATASKETCHES_HLL run as DuckDB's approx_count_distinct, and APPROX_PERCENTILE as approx_quantile. Snowflake uses its own estimators, so an estimate can be a little different: APPROX_PERCENTILE(c1, 0.5) over 0 to 10 is 5.5 in Snowflake and 5.0 here, and DATASKETCHES_HLL gives 2.000000005 there where 2.0 is given here. DuckDB's distinct estimate can be off even for a few values: 11 distinct values can count as 12. |
| SFD-011 | Runs, with a difference: INTERPOLATE_LINEAR gives a DOUBLE | Snowflake's INTERPOLATE_LINEAR returns the input's type; here the filled value is a DOUBLE, because the input's type isn't known when the SQL is rewritten. Snowflake's docs don't say how it rounds a filled value for a whole-number column, so no rounding is done here. |
| SFD-013 | Runs, with a difference: SKEW and STDDEV_POP can differ from the seventh digit | SKEW and STDDEV_POP give the exact sample skewness and population standard deviation here. Snowflake's reference shows values that differ from about the seventh significant digit: STDDEV_POP of 6, 10 and 14 is 3.265986375 there and 3.265986324 (the square root of 32/3) here; SKEW of 1, 2, 2, 2, 2 is -2.236069766 there and -2.236067977 here. No Snowflake account was used, so which digits Snowflake returns today isn't known. |
| SFD-015 | Runs, with a difference: INSERT OVERWRITE counts the rows it removed too | Snowflake's INSERT OVERWRITE gives the number of rows it inserted. Here it runs as one MERGE that empties the table and inserts the rows together (SFX-090), and DuckDB counts the rows it removed as well as the rows it inserted. |
| SFN-001 | Runs only in Snowflake | Streams. |
| SFN-002 | Runs only in Snowflake | Tasks. |
| SFN-003 | Runs only in Snowflake | Dynamic tables (their SELECT can be tried on its own). |
| SFN-004 | Runs only in Snowflake | Snowflake Scripting, procedures, user-defined functions and CALL. |
| SFN-005 | Runs only in Snowflake | EXECUTE IMMEDIATE. |
| SFN-006 | Runs only in Snowflake | Time travel: AT and BEFORE. |
| SFN-007 | Runs only in Snowflake | UNDROP and zero-copy CLONE. |
| SFN-008 | Runs only in Snowflake | Stages: @stage references, COPY INTO, PUT, GET, LIST, REMOVE. |
| SFN-009 | Runs only in Snowflake | USE, SHOW and DESCRIBE. |
| SFN-010 | Runs only in Snowflake | GRANT, REVOKE, and ALTER of Snowflake settings (policies, tags, suspend and resume). |
| SFN-011 | Runs only in Snowflake | Snowflake-only objects: stages, pipes, warehouses, roles, users, shares, integrations, file formats, policies, tags. Sequences run (SFX-093). |
| SFN-012 | Runs only in Snowflake | Cortex AI functions. |
| SFN-013 | Runs only in Snowflake | TIMESTAMP_TZ text with an offset after a space; DuckDB reads it as a time zone name. |
| SFN-014 | Runs only in Snowflake | Context functions about the Snowflake account, session or client: CURRENT_ACCOUNT, CURRENT_ACCOUNT_NAME, CURRENT_AVAILABLE_ROLES, CURRENT_CLIENT, CURRENT_IP_ADDRESS, CURRENT_ORGANIZATION_NAME, CURRENT_REGION, CURRENT_ROLE_TYPE, CURRENT_SECONDARY_ROLES, CURRENT_SESSION, CURRENT_STATEMENT, CURRENT_TRANSACTION, CURRENT_WAREHOUSE and LAST_QUERY_ID, and CURRENT_USER, CURRENT_ROLE, CURRENT_DATABASE and CURRENT_SCHEMA, for which DuckDB would name its own session. |
| SFN-015 | Runs only in Snowflake | IS_TIMESTAMP_LTZ, IS_TIMESTAMP_TZ, AS_TIMESTAMP_LTZ and AS_TIMESTAMP_TZ: DuckDB keeps one kind of timestamp with a time zone. |
| SFN-016 | Runs only in Snowflake | Sketch and bitmap states in Snowflake's own format: HLL_ACCUMULATE, HLL_COMBINE, HLL_ESTIMATE, HLL_EXPORT, HLL_IMPORT, the DATASKETCHES_HLL_ACCUMULATE, _COMBINE and _ESTIMATE functions, APPROX_TOP_K and its _ACCUMULATE, _COMBINE and _ESTIMATE, the APPROX_PERCENTILE_ACCUMULATE, _COMBINE and _ESTIMATE functions, MINHASH, MINHASH_COMBINE, APPROXIMATE_SIMILARITY, APPROXIMATE_JACCARD_INDEX, BITMAP_CONSTRUCT_AGG, BITMAP_COUNT and BITMAP_OR_AGG. |
| SFN-017 | Runs only in Snowflake | SEARCH and SEARCH_IP (Snowflake's search analyzers), COLLATE (Snowflake collation specifications), HASH and HASH_AGG (Snowflake's own hash), and XML: CHECK_XML, PARSE_XML, XMLGET, TO_XML. |
| SFN-018 | Runs only in Snowflake | DECFLOAT, TO_DECFLOAT and TRY_TO_DECFLOAT: DuckDB has no decimal floating-point type. |
| SFN-019 | Runs only in Snowflake | MATCH_RECOGNIZE: DuckDB has no row pattern matching. |
| SFN-020 | Runs only in Snowflake | INSERT OVERWRITE with a column list and a query whose number of columns isn't plain from the SQL (SELECT *), or isn't the list's: the rewrite (SFX-090) names the query's columns in order. |
| SFN-021 | Runs only in Snowflake | UNIFORM with a generator other than RANDOM() (a number, a column or a seeded RANDOM): Snowflake's series from it can't be reproduced here. |
| SFN-022 | Runs only in Snowflake | ALTER SESSION, other than SET TIMEZONE: other session parameters and UNSET change how Snowflake itself reads or prints values. |
| SFN-023 | Runs only in Snowflake | IDENTIFIER($name) where the same cell doesn't set the variable to a string first: its value isn't known here. |
| SFN-024 | Runs only in Snowflake | PIVOT ... IN (subquery): DuckDB's PIVOT takes a list of values. IN (ANY) runs (SFX-094), except in a view, beside other values, ordered by anything but the pivot column ascending, and it stops by name when the column holds NULL (Snowflake gives NULL its own column) or, with ORDER BY, a value that isn't text (DuckDB would put 10 before 2). |
| SFN-026 | Runs only in Snowflake | INSERT ALL and INSERT FIRST: DuckDB has no multi-table INSERT, and separate INSERTs wouldn't be one statement. |
| SFN-027 | Runs only in Snowflake | CREATE TABLE ... LIKE: Snowflake copies the other table's defaults and constraints, which the rewrite can't see. |
| SFN-028 | Runs only in Snowflake | TRUNCATE TABLE IF EXISTS: DuckDB's TRUNCATE has no IF EXISTS. |
| SFN-029 | Runs only in Snowflake | ALTER TABLE with more than one column, and ALTER TABLE ... SWAP WITH: DuckDB's ALTER TABLE changes one column at a time and has no SWAP. |
| SFN-030 | Runs only in Snowflake | CREATE, ALTER or DROP after BEGIN in the same cell: Snowflake commits the open transaction first, and DuckDB doesn't. |
| SFN-031 | Runs only in Snowflake | A regular expression written with a non-greedy quantifier ('*?', '+?', '??') or a backreference ('\1') in the pattern, which Snowflake doesn't support, or with what RE2 can't read or reads another way: a lookahead or lookbehind, an atomic group ('(?>'), a quantifier right after another ('a**'), '\Z', '\C', a word start or end ('\<', '\>'), a repeat with no lower bound ('{,3}'), or a collating element or equivalence class ('[[.x.]]', '[[=x=]]'). With DuckDB 1.x, also REGEXP_COUNT, REGEXP_INSTR, REGEXP_SUBSTR_ALL and REGEXP_SUBSTR with an occurrence, with a pattern that can match empty text at ^, $, \b or \B, whose empty matches DuckDB 1.x counts twice. See Regular expressions in Snowflake SQL. |
| SFN-032 | Runs only in Snowflake | A UNION, INTERSECT or MINUS with text written in one SELECT and a number in another in the same column: Snowflake converts the text to a number (and stops on text that isn't one), and DuckDB makes the column text. |
| SFN-033 | Runs only in Snowflake | Nanoseconds: text with a nonzero digit of a second past the sixth cast to a timestamp or time, DATEADD, TIMEADD or TIMESTAMPADD by NANOSECOND, a nanosecond part of TIMESTAMP_FROM_PARTS or TIME_FROM_PARTS, and TO_TIMESTAMP with scale 7 to 9, unless the nanoseconds are written as whole microseconds. Snowflake keeps nanoseconds; DuckDB keeps microseconds. |
| SFN-034 | Runs only in Snowflake | LEFT, RIGHT and SUBSTR of a BINARY value: Snowflake cuts its bytes, and DuckDB's functions take only text. A BINARY column stops when the query runs. |
| SFN-035 | Runs only in Snowflake | TO_NUMBER, TO_DECIMAL, TO_NUMERIC and their TRY_ forms with a format: Snowflake's rules for reading text by a format aren't rewritten. |
| SFN-036 | Runs only in Snowflake | A cast to INT, INTEGER, BIGINT, SMALLINT, TINYINT or BYTEINT of a whole number past 64 bits (the query stops at that row). Snowflake's NUMBER(38, 0) holds 38 digits, so cast to NUMBER(38, 0) instead. |
| SFN-037 | Runs only in Snowflake | TO_CHAR of a number with more whole digits than its format has places (the query stops at that row), which Snowflake prints as #. |
| SFN-070 | Runs only in Snowflake | JAROWINKLER_SIMILARITY: Snowflake doesn't document its score, and DuckDB's differs from it for pairs in Snowflake's own example. SFD-012 is retired. |
| SFN-071 | Runs only in Snowflake | TIMESTAMP_TZ from text with a UTC offset other than the session zone's (the query stops at that row; also text written to a TIMESTAMP_TZ column, SFX-074), and TO_TIMESTAMP_TZ with TZH or TZM in its format, because DuckDB keeps the instant, not the offset. |
| SFN-072 | Runs only in Snowflake | TYPEOF, IS_DECIMAL, AS_DECIMAL and AS_NUMBER of a JSON number with a fraction or exponent read from a column or a path (the query stops at that row), because Snowflake's answer depends on how the number was written, which DuckDB doesn't keep. Of PARSE_JSON(text) itself, of a path into PARSE_JSON of text in the query, or of a TO_VARIANT value, they run. SFD-008 is retired. |
| SFN-073 | Runs only in Snowflake | TYPEOF of a timestamp with a time zone from a column or a computed value (the query stops at that row), because Snowflake names TIMESTAMP_TZ and TIMESTAMP_LTZ apart, and DuckDB keeps one type for both. TYPEOF of TO_TIMESTAMP_TZ, TO_TIMESTAMP_LTZ, a cast to either, or CURRENT_TIMESTAMP runs (SFX-009). |
| SFN-074 | Runs only in Snowflake | CURRENT_VERSION: it gives Snowflake's version, and DuckDB's own version would come back in its place. |
| SFN-075 | Runs only in Snowflake | CURRENT_SCHEMAS: Snowflake gives its session's search path as JSON text of database.schema names; DuckDB's is a list of its own search path. |
| SFN-076 | Runs only in Snowflake | RANDOM with a seed: Snowflake's series for a seed comes from its own generator (MT19937-64), which DuckDB doesn't reproduce. RANDOM() runs. |
| SFN-077 | Runs only in Snowflake | DATE_PART and EXTRACT with epoch_second (epoch) or epoch_millisecond of a time before 1970 with a fraction of the unit (the query stops at that row), because Snowflake doesn't document whether the fraction goes toward 0 or down there. A whole number of the unit runs (SFX-078). |
| SFN-081 | Runs only in Snowflake | ROUND with a rounding mode other than 'HALF_AWAY_FROM_ZERO' or 'HALF_TO_EVEN' as written there, or given by a column; 'HALF_TO_EVEN' with a scale that isn't a whole number written in the query; and a FLOAT with a rounding mode, which Snowflake doesn't take (the query stops at that row). |
| SFN-082 | Runs only in Snowflake | REGR_SLOPE where VAR_POP(x) is 0 (the query stops at that row). Snowflake's page doesn't say what it gives, and DuckDB gives NaN. |
| SFN-083 | Runs only in Snowflake | LN or LOG of 0 or a negative number, LOG to base 1, and SQRT of a negative number (the query stops at that row). Snowflake's pages don't say what they give, and the two DuckDB versions give an error or -inf and NaN. |
| SFN-084 | Runs only in Snowflake | MOD or % by zero (the query stops at that row). Snowflake's page doesn't say what it gives, and the two DuckDB versions give NULL or an error. |
| SFN-085 | Runs only in Snowflake | $1 in ORDER BY, GROUP BY, HAVING or QUALIFY, where DuckDB reads a column position as the SELECT list's, not the FROM clause's (SFX-086). Also t.$1, the position of one named table's column, which DuckDB has no way to write. |
| SFN-086 | Runs only in Snowflake | <, >, BETWEEN, GREATEST, LEAST, MIN, MAX or ORDER BY of VARIANT values of different types, or of arrays and objects: Snowflake documents no order between them (SFX-087), so the query stops on the first such pair. |
| SFN-087 | Runs only in Snowflake | An ARRAY cast to text (::VARCHAR, TO_VARCHAR, ||, CONCAT) that holds an SQL NULL, which Snowflake writes as undefined, or decimals, floats, timestamps or nested arrays, whose JSON text in Snowflake can differ (SFX-088): the query stops at the first such array. |
| SFN-088 | Runs only in Snowflake | A VARIANT holding an object, string, number or boolean given to an ARRAY function where it takes an array: Snowflake's cast of it to ARRAY fails (SFX-089), so the query stops at the first such value. |
| SFN-089 | Runs only in Snowflake | CREATE TABLE ... AS with a constraint or comment in its column list, or with a query whose number of columns isn't plain from the SQL (SELECT *) or isn't the list's: the rewrite (SFX-091) names the query's columns in order and keeps no constraint. |
| SFN-090 | Runs only in Snowflake | ALTER TABLE ... SET of a Snowflake table property only (Time Travel's retention, change tracking, a clustering key): DuckDB has no statement for them, and they change nothing a query here answers. SET COMMENT runs (SFX-092). |
| SFN-091 | Runs only in Snowflake | FLATTEN with RECURSIVE => TRUE and MODE => 'OBJECT' or 'ARRAY': Snowflake then skips the values of the other kind at every level, with all they hold. RECURSIVE runs with MODE => 'BOTH' (SFX-001). |
| SFN-092 | Runs only in Snowflake | ARRAY_SORT, ARRAY_MIN or ARRAY_MAX of a VARIANT array (an ARRAY column, a cast to ARRAY, a VARIANT) that mixes numbers, text and booleans, or holds JSON nulls, nested arrays, objects or dates, whose order in Snowflake may differ (SFX-089): the query stops at the first such array. |
| SFN-099 | Runs only in Snowflake | Any other Snowflake command sqlglot can't read as a statement. |

### Regular expressions in Snowflake SQL

Snowflake's regular expressions follow "most of the POSIX ERE (Extended Regular Expression) syntax", plus the Perl sequences `\d`, `\D`, `\s`, `\S`, `\w`, `\W`, `\b` and `\B` (Snowflake's [regular expression functions](https://docs.snowflake.com/en/sql-reference/functions-regexp) page, read 2026-11-30). On this PC DuckDB runs them with RE2. Each construct below is checked in `sidecar/tests/test_snowflake_regex_differences.py`. A pattern taken from a column isn't checked, so RE2 reads it as it is.

| Construct | Snowflake (POSIX ERE) | RE2 | On this PC |
| --- | --- | --- | --- |
| Literals, `.`, `*`, `+`, `?`, `{n}`, `{n,}`, `{n,m}`, `\|`, `( )`, `^`, `$`, brackets with ranges and `^` | POSIX ERE | The same | Runs, with the same answer |
| `\d \D \s \S \w \W \b \B` | Perl's, as Snowflake lists them | The same | Runs |
| POSIX classes such as `[[:alpha:]]` and `[[:digit:]]` | POSIX | The same | Runs |
| `.` and a line break, and the `m`, `s`, `i`, `c` parameters | `.` doesn't match `\n` unless `s`; `m` makes `^` and `$` match at each line | Read through `(?s)`, `(?m)` and `(?i)` (SFX-028) | Runs, with the same answer |
| An empty pattern | Matches nothing, except in REGEXP_LIKE and its aliases, where it is `^$` | Matches at every position | Rewritten (SFX-028) |
| Non-greedy `*?`, `+?`, `??` | Not supported | Supported | Refused by name (SFN-031) |
| A backreference `\1` in the pattern | Not supported | Not supported | Refused by name (SFN-031) |
| Lookahead and lookbehind `(?=`, `(?!`, `(?<=`, `(?<!` | Not stated | Not supported | Refused by name (SFN-031) |
| An atomic group `(?>` | Not in POSIX | Not supported | Refused by name (SFN-031) |
| A quantifier right after another (`a**`, `a*+`, `a{2}{3}`) | Not defined by POSIX | An error | Refused by name (SFN-031). Write `(a*)*` |
| A repeat with no lower bound `{,3}` | Not defined by POSIX | The characters `{,3}` themselves | Refused by name (SFN-031). Write `{0,3}` |
| Collating elements `[[.x.]]` and equivalence classes `[[=x=]]` | The character x | `[.x` and then a literal `]` | Refused by name (SFN-031). Write `[x]` |
| `\<` and `\>` (word start and end) | Not in POSIX ERE (a GNU extension) | The characters `<` and `>` | Refused by name (SFN-031). Use `\b` |
| `\Z` | Not listed | Not supported | Refused by name (SFN-031). Use `\z` |
| `\C` | Not listed | Any one byte, which can split a character | Refused by name (SFN-031). Use `.` |
| REGEXP_COUNT, REGEXP_INSTR, REGEXP_SUBSTR_ALL, and REGEXP_SUBSTR with an occurrence, with a pattern that can match empty text at `^`, `$`, `\b` or `\B` | Each empty match counts once, so `REGEXP_COUNT('one two', '\\b')` is 4 | DuckDB 1.x counts some of them twice (6); DuckDB 2.0 counts them once | Refused by name with DuckDB 1.x (SFN-031), unless the pattern can only match at the start. Runs with DuckDB 2.0 |

These can still differ, and aren't refused, because Snowflake's page doesn't say how it reads them:

| Construct | POSIX ERE | RE2, on this PC |
| --- | --- | --- |
| Alternation, as in `REGEXP_SUBSTR('ab', 'a\|ab')` | The longest match at the leftmost place: `ab` | The first alternative that matches: `a` |
| A backslash inside brackets, as in `[\d]` | A backslash or `d` | A digit |
| Perl syntax Snowflake doesn't list: `(?i)`, `\A`, `\z`, `\x41`, `\p{L}`, `\Q...\E`, named groups `(?P<n>...)` | Not POSIX | Read as Perl reads them |

### Snowflake functions checked value by value

Each check runs a Snowflake function through the same rules and DuckDB and compares the answer
with the value Snowflake's SQL reference documents for it. A function that answers differently is
always labelled as a difference when it runs, never as translated.

<!-- Generated from snowflake_sql_parity.table_markdown(); a test keeps this table equal to the code. -->
Of 737 checks on commonly used Snowflake functions, against the values Snowflake's SQL reference documents (no Snowflake account was used), these don't answer the same way on this PC.

| Function | Group | On this PC | What to know |
| --- | --- | --- | --- |
| `IS_DECIMAL (vartab)` | Semi-structured | Runs only in Snowflake | Refused by SFN-072 when the query reaches row 5: how 123.12 and 1.912e2 were written isn't kept in a stored VARIANT here. IS_DECIMAL(PARSE_JSON('1.912e2')) is FALSE, as in Snowflake. |
| `TYPEOF (stored value with an exponent)` | Semi-structured | Runs only in Snowflake | Refused by SFN-072 when the query reaches the value: DuckDB doesn't keep how a stored JSON number was written. TYPEOF of PARSE_JSON, or of a path into PARSE_JSON of text in the query, is exact. |
| `DATASKETCHES_HLL (docs example)` | Aggregate | Different result | SFD-010: DuckDB's estimate is 4.0, where Snowflake's sketch gives 4.00000003. |
| `APPROX_PERCENTILE (docs example, 0.1)` | Aggregate | Different result | SFD-010: DuckDB's approx_quantile gives 1.0. |
| `APPROX_PERCENTILE (docs example, 0.5)` | Aggregate | Different result | SFD-010: DuckDB's approx_quantile gives 5.0. |
| `APPROX_PERCENTILE (docs example, 0.999)` | Aggregate | Different result | SFD-010: DuckDB's approx_quantile gives 10.0, the largest value; Snowflake's estimate goes past it. |
| `JAROWINKLER_SIMILARITY` | String | Runs only in Snowflake | Refused by SFN-070: Snowflake doesn't document its score, and DuckDB's gives 57 for this pair from Snowflake's example, 94 for 'Ich weiß nicht' and 'Ich weiss nicht' (97), and 72 for 'święta' and 'swieta' (77). EDITDISTANCE runs here. |
| `SKEW` | Aggregate | Different result | Snowflake's reference shows 0.05240788515; the exact sample skewness is 0.05240784322 (SFD-013). |
| `SKEW (k)` | Aggregate | Different result | Snowflake's reference shows -2.236069766; the exact sample skewness is -2.236067977 (SFD-013). |
| `STDDEV_POP` | Aggregate | Different result | Snowflake's reference shows 3.265986375; the square root of 32/3 is 3.265986324 (SFD-013). |
| `INSERT FIRST` | Statements | Runs only in Snowflake | Refused by SFN-026. Write one INSERT ... SELECT for each table. |
| `CREATE TABLE LIKE` | Statements | Runs only in Snowflake | Refused by SFN-027. Write the column definitions out. |
| `DDL INSIDE BEGIN` | Statements | Runs only in Snowflake | Refused by SFN-030. Put COMMIT before the CREATE. |
| `TRUNCATE TABLE IF EXISTS` | Statements | Runs only in Snowflake | Refused by SFN-028. Leave out IF EXISTS. |
| `ALTER TABLE DROP COLUMN A, B` | Statements | Runs only in Snowflake | Refused by SFN-029. Write one ALTER TABLE for each column. |
| `INSERT (TIMESTAMP_TZ column, text with an offset)` | Statements | Runs only in Snowflake | Refused by SFN-013: DuckDB can't keep the +00:00 Snowflake keeps with the value (SFX-074). Text with another offset and no space stops the query (SFN-071). |
| `INSERT (TIMESTAMP_TZ column, another session zone)` | Statements | Different result | SFD-002: in Snowflake the value keeps -08:00. Here it's an instant, shown in the session's new zone (19). In the zone it was written in, it reads as in Snowflake. |

These 720 checks answer as Snowflake documents: `IFF`, `NVL`, `NVL2 (NULL)`, `NVL2 (value)`, `IFNULL`, `NULLIF`, `ZEROIFNULL`, `NULLIFZERO`, `DIV0`, `DIV0NULL`, `DECODE`, `DECODE (NULL matches NULL)`, `EQUAL_NULL`, `COALESCE`, `GREATEST`, `GREATEST (any NULL)`, `LEAST (any NULL)`, `CONCAT (any NULL)`, `|| (NULL)`, `CONCAT_WS (any NULL)`, `SPLIT_PART`, `SPLIT_PART (negative part)`, `SPLIT_PART (part 0)`, `SPLIT`, `STRTOK`, `REGEXP_SUBSTR`, `REGEXP_COUNT`, `REGEXP_REPLACE (every match)`, `REGEXP_LIKE (whole string)`, `RLIKE (whole string)`, `LEFT`, `RIGHT`, `LENGTH`, `LEN`, `UPPER`, `INITCAP`, `TRIM`, `LTRIM (characters)`, `LPAD`, `REPLACE`, `REVERSE`, `REPEAT`, `SPACE`, `INSERT`, `CONTAINS`, `STARTSWITH`, `ENDSWITH`, `POSITION`, `CHARINDEX`, `SUBSTR`, `TRANSLATE`, `ASCII`, `CHR`, `EDITDISTANCE`, `SOUNDEX`, `SOUNDEX (same code for similar names)`, `SOUNDEX (adjacent same codes)`, `SOUNDEX (first letter's code)`, `SOUNDEX (H between same codes)`, `SOUNDEX (padded with zeros)`, `TIME`, `TIME (fraction)`, `TIMESTAMPADD (years)`, `TIMESTAMPADD (hours on a date)`, `TIMESTAMPADD (month end)`, `TIMESTAMPADD (hours on a time)`, `SOUNDEX_P123 (docs example)`, `SOUNDEX_P123 (same first two codes)`, `OCTET_LENGTH`, `OCTET_LENGTH (two-byte letter)`, `OCTET_LENGTH (binary)`, `TRY_BASE64_DECODE_STRING`, `TRY_BASE64_DECODE_STRING (garbage)`, `TRY_BASE64_DECODE_BINARY`, `TRY_HEX_DECODE_STRING`, `TRY_HEX_DECODE_STRING (garbage)`, `TRY_HEX_DECODE_BINARY`, `MD5_NUMBER_LOWER64`, `MD5_NUMBER_UPPER64`, `WIDTH_BUCKET (docs example)`, `WIDTH_BUCKET (below min)`, `WIDTH_BUCKET (at max)`, `WIDTH_BUCKET (NULL)`, `MD5`, `SHA2 (256 by default)`, `ABS`, `CEIL`, `FLOOR`, `ROUND (half away from zero)`, `ROUND (negative half)`, `TRUNC`, `MOD (negative dividend)`, `% (modulo)`, `SQUARE`, `SQRT`, `POWER`, `SIGN`, `BITAND`, `/ (by zero)`, `/ (by a zero column)`, `TO_NUMBER (scale 0)`, `TRY_TO_NUMBER`, `TRY_CAST`, `TO_VARCHAR`, `TO_BOOLEAN`, `TO_DATE`, `TO_DATE (format)`, `TO_TIME`, `DATE_FROM_PARTS`, `DATE_TRUNC (DATE)`, `DATEADD (DATE, month end)`, `ADD_MONTHS (month end)`, `LAST_DAY`, `DATEDIFF (day)`, `DATEDIFF (month boundary)`, `TIMESTAMPDIFF (hour)`, `TIMEADD`, `TIME_SLICE`, `DAYOFWEEK (Sunday is 0)`, `YEAR`, `HOUR`, `DATE_PART`, `MONTHNAME`, `DAYNAME`, `PARSE_JSON path`, `PARSE_JSON path (cast to a string)`, `PARSE_JSON path (a number cast to a string)`, `TO_VARCHAR (a JSON string)`, `PARSE_JSON path (brackets cast to a string)`, `TO_VARCHAR (a JSON null)`, `PARSE_JSON path ([1] on a stored array)`, `ARRAY_CONSTRUCT ([i] with an index column)`, `ARRAY_SIZE`, `ARRAY_CONTAINS`, `ARRAY_TO_STRING`, `ARRAY_SLICE`, `ARRAY_CAT`, `OBJECT_KEYS`, `OBJECT_CONSTRUCT (constant)`, `OBJECT_DELETE`, `OBJECT_DELETE (nested path)`, `OBJECT_PICK`, `OBJECT_PICK (array of keys)`, `OBJECT_INSERT (docs example)`, `OBJECT_INSERT (update)`, `OBJECT_INSERT (existing key)`, `OBJECT_AGG (docs example)`, `TO_OBJECT`, `TO_OBJECT (JSON null)`, `ARRAYS_TO_OBJECT`, `ARRAYS_TO_OBJECT (NULL key)`, `ARRAYS_TO_OBJECT (NULL value)`, `ARRAY_EXCEPT`, `ARRAY_EXCEPT (copies)`, `ARRAY_EXCEPT (NULLs)`, `ARRAY_EXCEPT (NULL argument)`, `ARRAY_INTERSECTION`, `ARRAY_INTERSECTION (NULLs)`, `ARRAY_INTERSECTION (objects in another order)`, `FILTER`, `FILTER (objects)`, `REDUCE`, `REDUCE (plus 10)`, `REDUCE (squares)`, `REDUCE (skip NULL)`, `REDUCE (text)`, `REDUCE (IFF)`, `REDUCE (column)`, `REDUCE (empty)`, `REDUCE (NULL)`, `TRANSFORM`, `TRANSFORM (objects)`, `MAP_CAT`, `MAP_CAT (the second map wins)`, `IS_NULL_VALUE`, `IS_NULL_VALUE (vartab)`, `IS_BOOLEAN (vartab)`, `IS_INTEGER (vartab)`, `IS_DOUBLE (vartab)`, `IS_REAL (vartab)`, `IS_VARCHAR (vartab)`, `IS_CHAR (vartab)`, `IS_ARRAY (vartab)`, `IS_OBJECT (vartab)`, `IS_DECIMAL (PARSE_JSON with an exponent)`, `IS_DECIMAL (PARSE_JSON with a fraction)`, `IS_DECIMAL`, `IS_DECIMAL (a DOUBLE)`, `IS_DECIMAL (an integer)`, `IS_INTEGER (a DECIMAL)`, `IS_INTEGER (a DOUBLE)`, `IS_DOUBLE (a BOOLEAN)`, `IS_DOUBLE (a DECIMAL)`, `IS_REAL`, `IS_DATE`, `IS_DATE_VALUE`, `IS_TIME`, `IS_TIMESTAMP_NTZ`, `IS_BINARY`, `AS_REAL (vartab)`, `AS_DOUBLE`, `AS_ARRAY`, `AS_BOOLEAN`, `AS_CHAR`, `AS_VARCHAR`, `AS_VARCHAR (not a string)`, `AS_DECIMAL`, `AS_NUMBER`, `AS_DECIMAL (a DOUBLE)`, `AS_INTEGER`, `AS_INTEGER (a DECIMAL)`, `AS_OBJECT`, `AS_OBJECT (an array)`, `AS_INTEGER (of an AS_OBJECT path)`, `IS_INTEGER (of AS_INTEGER)`, `AS_DATE`, `AS_TIME`, `AS_TIMESTAMP_NTZ`, `AS_BINARY`, `TYPEOF`, `TYPEOF (JSON null)`, `TYPEOF (SQL NULL)`, `TYPEOF (BOOLEAN)`, `TYPEOF (INTEGER)`, `TYPEOF (DECIMAL)`, `TYPEOF (DOUBLE)`, `TYPEOF (VARCHAR)`, `TYPEOF (ARRAY)`, `TYPEOF (OBJECT)`, `TYPEOF (VARCHAR cast to VARIANT)`, `TYPEOF (TIMESTAMP cast to VARIANT)`, `TYPEOF (path to an exponent)`, `TYPEOF (path to a fraction)`, `TYPEOF (TIMESTAMP_TZ)`, `TYPEOF (TIMESTAMP_LTZ)`, `TYPEOF (TIMESTAMP_NTZ)`, `TYPEOF (DATE)`, `LISTAGG`, `ARRAY_AGG`, `COUNT_IF`, `MEDIAN`, `BOOLOR_AGG`, `ANY_VALUE`, `GROUPING (grouping sets, docs example)`, `GROUPING (rollup, docs example)`, `GROUPING_ID (docs example)`, `APPROX_COUNT_DISTINCT`, `HLL`, `HLL (DISTINCT has no effect)`, `BITMAP_BUCKET_NUMBER`, `BITMAP_BUCKET_NUMBER (last of bucket 1)`, `BITMAP_BUCKET_NUMBER (first of bucket 2)`, `BITMAP_BIT_POSITION`, `BITMAP_BIT_POSITION (last of bucket 1)`, `BITMAP_BIT_POSITION (first of bucket 2)`, `STDDEV_SAMP`, `RATIO_TO_REPORT`, `RATIO_TO_REPORT (docs example)`, `RATIO_TO_REPORT (null value)`, `RATIO_TO_REPORT (sum is 0)`, `RATIO_TO_REPORT (by partition)`, `HAVERSINE`, `HAVERSINE (docs example)`, `LATERAL FLATTEN (docs example)`, `LATERAL FLATTEN (PATH, docs example)`, `LATERAL FLATTEN (empty array, docs example)`, `LATERAL FLATTEN (OUTER, docs example)`, `LATERAL FLATTEN (nested, docs example)`, `CONDITIONAL_CHANGE_EVENT (docs example)`, `CONDITIONAL_CHANGE_EVENT (of a condition)`, `CONDITIONAL_CHANGE_EVENT (power changes)`, `CONDITIONAL_TRUE_EVENT (docs example)`, `CONDITIONAL_TRUE_EVENT (of a condition)`, `CONDITIONAL_TRUE_EVENT (of LAG)`, `INTERPOLATE_FFILL (docs example)`, `INTERPOLATE_BFILL (docs example)`, `INTERPOLATE_LINEAR (between two values)`, `BIT_LENGTH`, `BIT_LENGTH (two-byte character)`, `RPAD`, `RPAD (cut to length)`, `RPAD (two-character pad)`, `RTRIM`, `RTRIM (spaces)`, `RTRIM (characters)`, `RTRIMMED_LENGTH`, `STRTOK_TO_ARRAY`, `STRTOK_TO_ARRAY (two delimiters)`, `UNICODE`, `UNICODE (snowflake)`, `UNICODE (first character)`, `UNICODE (empty)`, `LOWER`, `LOWER (accents)`, `LOWER (Cyrillic)`, `SUBSTRING`, `SUBSTRING (to the end)`, `BASE64_ENCODE`, `BASE64_ENCODE (HELLO)`, `BASE64_DECODE_STRING`, `HEX_ENCODE`, `HEX_ENCODE (lower case)`, `HEX_DECODE_STRING`, `HEX_DECODE_STRING (lower case)`, `TIME_FROM_PARTS`, `TIME_FROM_PARTS (seconds over 59)`, `TIMESTAMP_FROM_PARTS`, `TIMESTAMP_NTZ_FROM_PARTS`, `EXTRACT`, `QUARTER`, `MONTH`, `DAY`, `DAYOFMONTH`, `DAYOFYEAR`, `WEEK`, `WEEKISO`, `WEEKOFYEAR`, `YEAROFWEEK`, `YEAROFWEEKISO`, `DAYOFWEEKISO`, `MINUTE`, `SECOND`, `MONTHS_BETWEEN`, `MONTHS_BETWEEN (month ends)`, `MONTHS_BETWEEN (backwards)`, `TIMEDIFF`, `TIMEDIFF (months)`, `DATE`, `DATE (format)`, `DATE (month first)`, `TO_TIMESTAMP (milliseconds)`, `TO_TIMESTAMP (seconds as text)`, `TO_TIMESTAMP_NTZ`, `TO_TIMESTAMP_NTZ (seconds)`, `BOOLAND`, `BOOLAND (zero and NULL)`, `BOOLAND (NULL)`, `BOOLAND (rounded to zero)`, `BOOLNOT`, `BOOLNOT (non-zero)`, `BOOLNOT (rounded to zero)`, `BOOLOR`, `BOOLOR (non-zero and NULL)`, `BOOLOR (NULL)`, `BOOLOR (rounded to zero)`, `BOOLXOR`, `BOOLXOR (both true)`, `BOOLXOR (NULL)`, `BOOLXOR (rounded to zero)`, `GREATEST_IGNORE_NULLS`, `GREATEST_IGNORE_NULLS (float)`, `LEAST_IGNORE_NULLS`, `LEAST_IGNORE_NULLS (float)`, `MAX_BY`, `MAX_BY (top 3)`, `MIN_BY`, `MIN_BY (bottom 3)`, `MODE`, `MODE (NULL)`, `PERCENTILE_CONT`, `PERCENTILE_CONT (four values)`, `PERCENTILE_DISC`, `PERCENTILE_DISC (five values)`, `BITAND_AGG`, `BITAND_AGG (decimals)`, `BITOR_AGG`, `BITOR_AGG (decimals)`, `BITXOR_AGG`, `BITXOR_AGG (decimals)`, `BOOLAND_AGG`, `BOOLAND_AGG (all true)`, `BOOLXOR_AGG`, `BOOLXOR_AGG (two true)`, `KURTOSIS`, `KURTOSIS (k)`, `REGR_AVGX`, `REGR_SLOPE`, `REGR_INTERCEPT`, `REGR_R2`, `CORR`, `COVAR_POP`, `COVAR_SAMP`, `VAR_POP`, `VAR_POP (one value)`, `VAR_SAMP`, `VAR_SAMP (one value)`, `STDDEV`, `AVG`, `AVG (decimals)`, `BITNOT`, `BITNOT (large)`, `BITOR`, `BITXOR`, `BITSHIFTLEFT`, `BITSHIFTRIGHT`, `GETBIT`, `GETBIT (zero bit)`, `GETBIT (high bit)`, `MD5_HEX`, `SHA1`, `SHA1_HEX`, `SHA2_HEX`, `CBRT`, `CBRT (negative)`, `FACTORIAL`, `FACTORIAL (0)`, `FACTORIAL (10)`, `LOG`, `LOG (fraction)`, `LOG (base 10)`, `LN`, `LN (1)`, `COT`, `ATAN2`, `DEGREES`, `DEGREES (1)`, `TRY_TO_BOOLEAN`, `TRY_TO_BOOLEAN (not valid)`, `TO_DECIMAL`, `TO_DECIMAL (scale)`, `TO_NUMERIC`, `TO_NUMERIC (scale)`, `TRY_TO_DATE`, `TRY_TO_DATE (not a date)`, `TRY_TO_DATE (format)`, `TRY_TO_DATE (other format)`, `TO_DOUBLE`, `TO_DOUBLE (decimal)`, `CHAR`, `CHAR (snowflake)`, `COUNT`, `COUNT (star)`, `COUNT (distinct)`, `MIN`, `MAX`, `SUM`, `VARIANCE`, `REGR_COUNT`, `REGR_AVGY`, `REGR_SXX`, `REGR_SXY`, `REGR_SYY`, `EXP`, `EXP (of LN)`, `POW`, `POW (fraction)`, `POW (negative)`, `ACOS`, `ACOS (1)`, `ASIN`, `ATAN`, `SIN`, `SIN (90 degrees)`, `COS`, `COS (0)`, `TAN`, `SINH`, `COSH`, `TANH`, `ASINH`, `ACOSH`, `ATANH`, `RADIANS`, `RADIANS (720)`, `PI`, `TRUNCATE`, `TRUNCATE (scale)`, `TRUNCATE (negative scale)`, `RANK`, `PERCENT_RANK`, `CUME_DIST`, `NTILE`, `NTILE (more buckets than rows)`, `NTILE (partition)`, `DENSE_RANK`, `LAG`, `LAG (default)`, `NTH_VALUE`, `MD5_BINARY`, `SHA1_BINARY`, `SHA2_BINARY`, `HEX_DECODE_BINARY`, `TO_BINARY`, `ARRAY_MAX`, `ARRAY_MIN`, `ARRAY_REMOVE`, `PARSE_URL`, `PARSE_URL (port, path, query)`, `PARSE_URL (mailto)`, `PARSE_URL (empty path)`, `PARSE_URL (NULL)`, `PARSE_URL (WHERE port)`, `PARSE_URL (WHERE host)`, `PARSE_URL (no scheme)`, `PARSE_URL (permissive)`, `PARSE_IP`, `PARSE_IP (second row)`, `PARSE_IP (IPv6)`, `PARSE_IP (IPv4 lookup)`, `PARSE_IP (IPv6 lookup)`, `PARSE_IP (no mask)`, `PARSE_IP (permissive)`, `PARSE_IP (NULL)`, `DECOMPRESS_BINARY`, `DECOMPRESS_STRING`, `DECOMPRESS_STRING (method case, level)`, `DECOMPRESS_BINARY (NULL)`, `< (VARIANT numbers)`, `= (VARIANT 10 and 10.0)`, `BETWEEN (VARIANT)`, `MAX (VARIANT)`, `MIN (VARIANT)`, `GREATEST (VARIANT)`, `LEAST (VARIANT)`, `ARRAY_UNION_AGG`, `ARRAY_UNION_AGG (values)`, `ARRAY_UNION_AGG (NULLs)`, `ARRAY_UNION_AGG (none)`, `ARRAY_UNION_AGG (text)`, `ARRAY_UNION_AGG (window)`, `MAP_INSERT`, `MAP_INSERT (update)`, `MAP_INSERT (update adds)`, `MAP_INSERT (NULL key)`, `MAP_INSERT (key there)`, `MAP_SIZE`, `MAP_CONTAINS_KEY`, `MAP_DELETE`, `VARIANCE_SAMP`, `VARIANCE_SAMP (one row)`, `VARIANCE_POP`, `VARIANCE_POP (one row)`, `FIRST_VALUE (IGNORE NULLS)`, `FIRST_VALUE (RESPECT NULLS)`, `LAST_VALUE`, `LEAD`, `LEAD (IGNORE NULLS)`, `ROW_NUMBER`, `REGR_VALX`, `REGR_VALX (NULL y)`, `REGR_VALY`, `REGR_VALY (NULL x)`, `BETWEEN (decimal)`, `BETWEEN (text)`, `CASE`, `CASE (no ELSE)`, `LIKE`, `LIKE (NOT LIKE '')`, `LIKE (ESCAPE)`, `ILIKE`, `ILIKE (ESCAPE)`, `LIKE ANY`, `LIKE ALL`, `ILIKE ANY`, `REGEXP`, `REGEXP (whole string)`, `IS DISTINCT FROM`, `:: (to a decimal)`, `CAST`, `CAST (number to integer)`, `QUALIFY`, `PIVOT`, `PIVOT (a missing cell)`, `UNPIVOT`, `UNPIVOT (row count)`, `UNPIVOT (INCLUDE NULLS)`, `GENERATOR`, `SEQ4`, `UNIFORM`, `WITH (RECURSIVE)`, `VALUES ($1, $2)`, `VALUES ($1 summed)`, `UNION ALL (BY NAME)`, `MERGE`, `MERGE (values)`, `UPDATE`, `UPDATE FROM`, `DELETE`, `DELETE USING`, `TRUNCATE TABLE`, `MERGE (UPDATE SET target.column)`, `MERGE (NOT MATCHED, source duplicates)`, `MERGE (NOT MATCHED AND)`, `CREATE SEQUENCE`, `CREATE TABLE (stored names)`, `CREATE TEMPORARY TABLE (stored names)`, `CREATE VIEW (stored names)`, `CREATE SCHEMA (stored name)`, `ALTER TABLE ADD COLUMN (stored name)`, `ALTER TABLE RENAME (stored name)`, `CREATE TABLE AS (column list)`, `CREATE TRANSIENT TABLE`, `AUTOINCREMENT`, `PRIMARY KEY (not enforced)`, `START TRANSACTION`, `BEGIN (COMMIT)`, `ALTER TABLE RENAME (column and table)`, `ARRAY_APPEND`, `ARRAY_APPEND (ARRAY column)`, `ARRAY_APPEND (element types)`, `ARRAY_COMPACT`, `ARRAY_INSERT (docs example)`, `ARRAY_INSERT (negative position, docs example)`, `ARRAY_PREPEND (docs example)`, `ARRAY_CONSTRUCT_COMPACT (docs example)`, `ARRAY_DISTINCT`, `ARRAY_DISTINCT (NULL)`, `ARRAY_FLATTEN`, `ARRAY_FLATTEN (a NULL element)`, `ARRAY_FLATTEN (a NULL inside)`, `ARRAY_GENERATE_RANGE`, `ARRAY_GENERATE_RANGE (step)`, `ARRAY_GENERATE_RANGE (negative step)`, `ARRAY_POSITION`, `ARRAY_POSITION (first)`, `ARRAY_POSITION (missing)`, `ARRAY_REMOVE_AT`, `ARRAY_REMOVE_AT (from the end)`, `ARRAY_REMOVE_AT (past the end)`, `ARRAY_REVERSE`, `ARRAY_SORT`, `ARRAY_SORT (descending)`, `ARRAY_SORT (NULLs first)`, `UUID_STRING (named)`, `TO_JSON`, `PARSE_JSON`, `TO_ARRAY`, `OBJECT_CONSTRUCT_KEEP_NULL`, `GET`, `GET_IGNORE_CASE`, `GET_IGNORE_CASE (case)`, `GET_IGNORE_CASE (missing)`, `GET_PATH`, `STRIP_NULL_VALUE`, `STRIP_NULL_VALUE (a value)`, `BASE64_DECODE_BINARY`, `REGEXP_INSTR`, `REGEXP_INSTR (start)`, `REGEXP_INSTR (occurrence)`, `REGEXP_INSTR (after the match)`, `REGEXP_INSTR (no such occurrence)`, `REGEXP_INSTR (word boundary)`, `REGEXP_INSTR (POSIX class)`, `REGEXP_SUBSTR_ALL`, `REGEXP_SUBSTR_ALL (start)`, `REGEXP_SUBSTR_ALL (occurrence)`, `REGEXP_SUBSTR_ALL (i)`, `REGEXP_SUBSTR_ALL (group)`, `REGEXP_SUBSTR (group)`, `REGEXP_SUBSTR_ALL (no match)`, `REGEXP_EXTRACT_ALL`, `TO_TIMESTAMP_LTZ`, `TO_TIMESTAMP_LTZ (no offset)`, `TO_TIMESTAMP_LTZ (to TIME)`, `TRY_TO_TIMESTAMP_LTZ`, `TRY_TO_TIMESTAMP_LTZ (not a timestamp)`, `CURRENT_TIMESTAMP`, `CURRENT_TIMESTAMP (to TIME)`, `GETDATE`, `LOCALTIMESTAMP`, `SYSTIMESTAMP`, `CURRENT_DATE`, `CURRENT_TIME`, `LOCALTIME`, `SYSDATE`, `TIMESTAMP_LTZ_FROM_PARTS`, `TIMESTAMP_TZ_FROM_PARTS`, `CONVERT_TIMEZONE`, `CONVERT_TIMEZONE (to UTC)`, `TO_CHAR`, `TRY_TO_BINARY`, `TRY_TO_DECIMAL`, `TRY_TO_DECIMAL (scale)`, `TRY_TO_DECIMAL (out of range)`, `TRY_TO_DECIMAL (not a number)`, `TRY_TO_NUMERIC`, `TRY_TO_DOUBLE`, `TRY_TO_DOUBLE (not a number)`, `TRY_TO_TIME`, `TRY_TO_TIME (not a time)`, `INSERT (TIMESTAMP_LTZ column)`, `INSERT (TIMESTAMP_LTZ column, another session zone)`, `INSERT (TIMESTAMP_TZ column)`, `TO_TIMESTAMP_TZ`, `TO_TIMESTAMP_TZ (its instant)`, `TO_TIMESTAMP_TZ (format)`, `TO_TIMESTAMP_TZ (day first)`, `TRY_TO_TIMESTAMP_TZ`, `TRY_TO_TIMESTAMP_TZ (not a timestamp)`, `TRY_TO_TIMESTAMP`, `TRY_TO_TIMESTAMP (not a timestamp)`, `TO_TIMESTAMP (milliseconds in a string)`, `TO_TIMESTAMP (nanoseconds in a string)`, `TO_TIMESTAMP (scale)`, `ARRAYS_OVERLAP`, `ARRAYS_OVERLAP (none)`, `ARRAYS_OVERLAP (NULLs match)`, `ARRAYS_ZIP`, `ARRAYS_ZIP (NULL)`, `MAP_KEYS`, `MAP_PICK`, `MAP_ENTRIES`, `MAP_ENTRIES (NULL)`, `NEXT_DAY`, `PREVIOUS_DAY`, `INSERT INTO`, `INSERT INTO (SELECT)`, `TO_VARIANT`, `CHECK_JSON`, `TRY_PARSE_JSON`, `TRY_TO_TIMESTAMP_NTZ`, `TRY_TO_TIMESTAMP_NTZ (not a timestamp)`, `JSON_EXTRACT_PATH_TEXT`, `JSON_EXTRACT_PATH_TEXT (two levels)`, `JSON_EXTRACT_PATH_TEXT (array index)`, `ARRAY_UNIQUE_AGG`, `SAMPLE (ROW 0)`, `SAMPLE (TABLESAMPLE 100)`, `DROP TABLE`, `DROP TABLE (IF EXISTS)`.

## Snowpark API compatibility check (Preview)

KratosForge can read a Python cell that uses Snowpark and check each Snowpark call against the
signatures of one pinned Snowpark Python version, **1.58.0**, without running the cell or reaching
Snowflake. It is an **API compatibility check**. It says whether a call, method or keyword exists in
that version, never what the code does or returns. There's no screen for it in the app yet, so for
now it is an engine call (`snowpark_api_check`).

- **What it reports.** A method or attribute a Snowpark class doesn't have (`df.selec`), a function a
  Snowpark module doesn't have (`F.no_such_fn`, or importing it), a keyword the method doesn't take,
  and more positional arguments than it takes. Each finding gives the line, the column and the version.
- **What it flags.** Calls that need Snowflake's own servers, so nothing on this PC can check them
  further: **Cortex AI** (`ai_*` and `snowflake_cortex_*` functions, `df.ai`, `snowflake.cortex`),
  **external access** (`external_access_integrations`, `secrets`, `_snowflake`), **stages**
  (`session.file`, `@stage` paths, `copy_into_location`, `copy_into_table`, `add_import`,
  `stage_location`) and **pandas on Snowflake** (`modin`, `snowflake.snowpark.modin`). A flag doesn't
  make the cell incompatible. It marks where the check stops.
- **What it can't see.** Python doesn't say which object a variable holds, so the check follows
  Snowpark's own return types from `session`, `Session.builder...create()`,
  `get_active_session()`, imports and annotated arguments. A call it can't place is counted, never
  guessed at. `session` is taken to be a Snowpark session, as in a Snowflake notebook, until the cell
  gives the name to something else. `%` and `!` lines are skipped, and a `%%` cell isn't checked.
- **Where the signatures come from.** `sidecar/fabric_desktop/snowpark_api.json` ships with the app.
  It is written by hand with `sidecar/tools/capture_snowpark_api.py`, from the Snowpark wheel installed
  in a scratch environment of its own, never the app's: Snowpark isn't a dependency of KratosForge for
  this check.

## Snowpark on this PC (Preview)

Python cells that use Snowpark can run in Snowflake's own local testing framework, with no Snowflake
account. Everything a cell does is **simulated by Snowflake's local testing framework**: tables live in
the session's memory, nothing is billed, and no result has been compared with Snowflake. A cell that
works here may still behave differently on Snowflake.

- **Its own environment.** Snowpark brings the Snowflake connector and a large tree of its own, so it
  never loads inside KratosForge. KratosForge installs `snowflake-snowpark-python[localtest]` 1.58
  into a folder of its own, `runtimes\snowpark-1.58`, and runs each session as a separate process
  there. Opening a session never installs anything.
- **Pinned packages only.** A lock file in the app names every package, its exact version and its hash
  (`sidecar/fabric_desktop/engines/snowpark_locks/1.58.txt`, listed below). pip installs only those
  files, as prebuilt wheels, and refuses any whose hash differs. Your organization can point the
  download at its own package mirror (`snowpark_index_url`) or turn installs off
  (`allow_snowpark_install`) in the [policy file](azure-setup.md).
- **No network, telemetry off.** Before Snowpark loads, the session's process refuses every name
  lookup and every network connection, to this PC's own addresses too, so no Python code in the
  session's process, a cell's or a library's, can reach Snowflake or anywhere else. A program a cell
  starts as a child process (with `subprocess` or `os.system`) isn't covered by this. The session
  always opens with `local_testing` and `disable_local_testing_telemetry` set, and doesn't start if
  Snowpark's telemetry service is still on. Snowflake, Snowpark and proxy variables set on this PC
  are left out of the process.
- **What's refused.** `session.sql` is refused, because the local testing framework can't run SQL.
  Whether KratosForge translates it here is still open. A call the framework doesn't implement
  (Snowflake raises `NotImplementedError`) comes back as **Refused**, saying it can't be simulated on
  this PC and that nothing was sent to Snowflake. Snowflake lists what local testing supports in
  [its local testing guide](https://docs.snowflake.com/en/developer-guide/snowpark/python/testing-locally).
- **Limits.** Python cells only. `session` is the local session, and `get_active_session()` returns it.
  Results show the first rows, taken with `collect()`. `to_pandas` needs pyarrow, which the pinned
  runtime doesn't include. Cancel ends the session's process, so its tables and variables are lost.
  Anything that opens a network connection fails, including asyncio on Windows, where
  `socket.socketpair()` connects over this PC's loopback address, so it is refused and an asyncio
  event loop can't start in the session. Use the
  [API compatibility check](#snowpark-api-compatibility-check-preview) to see which calls need
  Snowflake's own servers.

### Snowpark runtime packages and licenses

Every package the Snowpark lock file installs, for Python 3.12 on Windows x64, with the license its
package metadata declares (PyPI's, for tzdata). "Needed by" is what pulls it in. The connector and its
tree come in even though a local session never connects to Snowflake.

| Package | Version | License | Needed by |
| --- | --- | --- | --- |
| asn1crypto | 1.5.1 | MIT | snowflake-connector-python |
| boto3 | 1.44.10 | Apache-2.0 | snowflake-connector-python |
| botocore | 1.44.10 | Apache-2.0 | boto3, s3transfer, snowflake-connector-python |
| certifi | 2026.11.20 | MPL-2.0 | requests, snowflake-connector-python |
| cffi | 2.1.1 | MIT-0 | cryptography |
| charset-normalizer | 3.5.3 | MIT | requests, snowflake-connector-python |
| cloudpickle | 3.1.2 | BSD-3-Clause | snowflake-snowpark-python |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | pyopenssl, snowflake-connector-python |
| filelock | 4.3.1 | MIT | snowflake-connector-python |
| idna | 3.20 | BSD-3-Clause | requests, snowflake-connector-python |
| jmespath | 1.1.0 | MIT | boto3, botocore |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | pandas |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | snowflake-connector-python, wheel |
| pandas | 3.1.1 | BSD-3-Clause | snowflake-snowpark-python |
| platformdirs | 4.14.8 | MIT | snowflake-connector-python |
| protobuf | 6.33.6 | BSD-3-Clause | snowflake-snowpark-python |
| pycparser | 3.12 | BSD-3-Clause | cffi |
| pyjwt | 2.15.1 | MIT | snowflake-connector-python |
| pyopenssl | 26.4.0 | Apache-2.0 | snowflake-connector-python |
| python-dateutil | 2.9.0.post0 | Apache-2.0 OR BSD-3-Clause | botocore, pandas, snowflake-snowpark-python |
| pytz | 2026.6 | MIT | snowflake-connector-python |
| pyyaml | 6.0.4 | MIT | snowflake-snowpark-python |
| requests | 2.34.2 | Apache-2.0 | snowflake-connector-python, snowflake-snowpark-python |
| s3transfer | 0.19.3 | Apache-2.0 | boto3 |
| setuptools | 84.2.1 | MIT | snowflake-snowpark-python |
| six | 1.17.0 | MIT | python-dateutil |
| snowflake-connector-python | 4.8.1 | Apache-2.0 | snowflake-snowpark-python |
| snowflake-snowpark-python | 1.58.0 | Apache-2.0 | (top level) |
| sortedcontainers | 2.4.0 | Apache-2.0 | snowflake-connector-python |
| tomlkit | 0.15.3 | MIT | snowflake-connector-python |
| typing-extensions | 4.16.0 | PSF-2.0 | pyopenssl, snowflake-connector-python, snowflake-snowpark-python |
| tzdata | 2026.6 | Apache-2.0 | pandas, tzlocal |
| tzlocal | 5.4.5 | MIT | snowflake-snowpark-python |
| urllib3 | 2.8.0 | MIT | botocore, requests |
| wheel | 0.48.0 | MIT | snowflake-snowpark-python |

## Databricks SQL warehouse (Preview)

SQL cells can run on a Databricks SQL warehouse in your workspace, through Databricks' documented
Statement Execution API. A cell may hold several statements; they run in order and the last one's
result is shown, with the warehouse's exact row count. **Cancel** stops the statement on the
warehouse. **Catalog** lists Unity Catalog catalogs, schemas and tables without starting the
warehouse. **Plan** runs EXPLAIN on the warehouse.

- **It bills DBUs.** A statement sent to a stopped warehouse starts it, and a running warehouse
  bills Databricks units until its own auto-stop. KratosForge never stops your warehouse and never
  sends a cell there without your confirmation or your profile's policy.
- **Sign-in** comes from where you already keep it: a Databricks CLI profile (signed in with
  `databricks auth login`, or holding a service principal or personal access token), browser
  sign-in through the Databricks CLI, or a service principal whose secret is an `env:` or `credman:`
  reference. The token stays in memory for the session and is never written anywhere.
- **Cells can change data.** Once the session is open, a cell's CREATE, INSERT, MERGE or DROP runs
  on the warehouse with no further confirm, as in a Databricks notebook. The confirm is for starting
  the session, not for each statement.
- **Read-only sessions.** A caller that promises only to read opens the session read-only. Then
  every statement of a cell, and the one Plan explains, is read with sqlglot before anything is sent,
  judged by what it is rather than its first word (`WITH ... INSERT INTO` is an INSERT). Queries
  (SELECT, WITH, FROM ... SELECT, UNION and the other set operations, VALUES), SHOW, DESCRIBE and
  EXPLAIN go through (EXPLAIN only plans its statement, so it may name a write). Anything else is refused by name and nothing in the cell is sent: INSERT,
  UPDATE, DELETE, MERGE, COPY INTO, CREATE, DROP, ALTER, CALL, EXECUTE IMMEDIATE, OPTIMIZE, VACUUM,
  REFRESH, CACHE, ANALYZE, SET, USE and DECLARE. A query that calls `http_request`, `reflect`,
  `java_method`, `try_reflect` or `secret` is refused, and so is SQL that can't be read. The check
  only reads the SQL. What your sign-in may do on the warehouse is still up to Databricks. Notebook sessions aren't read-only.
- **Try it on this PC first.** The DuckDB engine runs Databricks SQL translated by sqlglot, so you can
  write and test a warehouse query against local tables without starting the warehouse. The local
  session is the catalog `main` (`workspace`, `hive_metastore` and `spark_catalog` name it too) with
  the schema `default`, so `main.default.orders`, `USE CATALOG main`, `USE SCHEMA sales` and
  `current_schema()` answer as on Databricks. A name in any other Unity Catalog catalog is refused by
  name, and Delta-only commands don't run there.
- **Busy or briefly unavailable:** checking on a statement, and cancelling one, is tried up to four
  times through throttling (HTTP 429), gateway errors (502, 503, 504) and a dropped connection,
  waiting as Databricks' `Retry-After` says (at most 30 seconds in all). A statement is sent again
  only after a 429, because the warehouse turned it away unread; after any other failure it is never
  resent, so it can't run twice. An error after the last try says how many times it was tried.
- **If the connection stays down mid-cell:** the statement is cancelled on the warehouse, so it doesn't
  keep the warehouse busy with no one watching. If the cancel can't get through either, the error
  says the statement may still be running; stop it in Databricks' query history. The two-hour limit
  and a **Cancel** pressed while the statement is being sent report the same way: "stopped" only
  when the warehouse accepted the cancel.
- **If a send may have reached the warehouse:** a statement whose submit got a server error (5xx), a
  dropped connection or a reply that can't be read is never sent again, since it may have started. The
  error says so: check Databricks' query history before you run the cell again. A refusal (4xx), or a
  connection that never opened (name lookup, refused, connect timeout), means nothing ran, and the
  error says nothing was sent.
- **Answers the engine doesn't trust:** a result sent as download links instead of inline rows, a
  result chunk that holds fewer rows than it says or starts at the wrong row, a whole result shorter
  than the warehouse's own row count, or a reply that isn't a JSON object is an error, never a short
  table. A statement cancelled in Databricks (not from here) or closed by the warehouse says so and
  asks you to run the cell again.
- **Limits:** a statement still running after two hours is cancelled. One still waiting to start
  (PENDING, while the warehouse starts or queues it) at that point is cancelled too, and the error
  says it never started. Results come back inline, so the warehouse refuses one over 25 MB (add a LIMIT), and
  only the first result chunk is previewed. Billed DBUs are in Databricks' system billing tables,
  per warehouse and hour, so the engine reports measured seconds only.
- **Whole results, to compare engines.** When a comparison asks for the whole result, the cell's last
  statement runs with a row limit one above the rows asked for, and every result chunk is read in
  order. Values are typed from the warehouse's schema: numbers, decimals, booleans, strings, dates
  and timestamps (read as UTC, kept without a zone, as the Fabric Spark engine keeps them). Arrays,
  maps, structs, binary and intervals come back as text, and the output names those columns. More
  rows than asked for is an error, never a cut table. The rows are copied onto this PC, so a
  comparison asks for them only after its own confirm.

### Databricks SQL functions on this PC

The DuckDB engine's own translation (sqlglot, then DuckDB) runs each check against the value
Databricks gives: its documented example, or one worked by hand where the reference gives none. A
test runs them again, so the table changes when an upgrade fixes or breaks one.
[Databricks SQL functions on this PC](databricks-functions.md) lists every built-in Databricks SQL
shares with Spark 3.5 the same way, each run through a Databricks SQL cell's translation and kept
current by CI.

`current_user()`, `user()`, `session_user()` and `version()` are refused by name in a Databricks SQL cell, as in a
Spark SQL or Snowflake cell, because on Databricks they name the signed-in user and the Spark build, and DuckDB would name
itself. `user` written without brackets, where no column has that name, still gives `duckdb`. `current_catalog()`
gives `main`, the session's catalog here, as in a workspace whose default catalog is main.

Translated Spark SQL and Databricks SQL run with the session time zone set to UTC, the default for Spark sessions in Fabric and Databricks, so a timestamp reads the same here as there whatever this PC's time zone. DuckDB SQL cells keep the session's own zone.

Casts to STRING write a timestamp as Spark does, in the session time zone with no offset (`2026-01-02 03:04:05`), and a double or float as Java writes it (`1.0E20`), in Spark SQL, Databricks SQL and `F.expr`. `Column.cast("string")` writes both the same way. `concat` and `||` with a text literal in them write their other parts the same way (`'at ' || ts` is `at 2026-01-02 03:04:05`); a `concat` of columns alone, which may join arrays, writes a timestamp with DuckDB's `+00`: cast it to STRING first.

Casts to TINYINT, SMALLINT, INT or BIGINT answer as Spark does, in Spark SQL, Databricks SQL, `F.expr` and `Column.cast`: a fraction is truncated (`CAST(3.7 AS INT)` is 3, not 4), and text is read as Spark reads it (`CAST('1.9' AS INT)` is 1 with ANSI off, NULL for `try_cast`, and stops in Databricks SQL's ANSI `CAST`).

`from_json` runs here when its schema is written out as text, such as `'a INT, b STRING'` or `'ARRAY<STRUCT<n: BIGINT>>'`, with fields of INT, BIGINT, SMALLINT, TINYINT, DOUBLE, FLOAT, DECIMAL, STRING, BOOLEAN, DATE, TIMESTAMP, ARRAY and STRUCT. JSON keys match field names case-sensitively, as in Databricks. Values are read as Databricks' JSON reader reads them: DOUBLE also takes "NaN" and "Infinity", DECIMAL also takes a number written as text ("1,000.5"), and TIMESTAMP also takes a whole number of seconds since 1970. A value that doesn't fit its field (text in an INT field, for example) gives NULL for that field, as Databricks does with partial results on; text that isn't JSON gives a struct of NULLs. An object that repeats one of the schema's keys stops with a message, since Databricks keeps the last value. A number read into a STRING field is written as DuckDB writes it, which can differ from Databricks for very large or very small numbers (1e20). A schema with MAP or TIMESTAMP_NTZ fields, a schema that isn't written-out text, from_json options, and a JSON array read with a struct schema are refused with a message, so nothing runs with a different answer. `str_to_map` splits on regular expressions, as Databricks does. `schema_of_json` of JSON written out as text is worked out when the query is translated, as Databricks infers it with default options, so `from_json(x, schema_of_json('...'))` runs too; options, a whole number too big for BIGINT, and a repeated key are refused.

When more than one row would stop a query, it stops here too, but the error named can differ from Databricks'. Databricks stops at the first bad row in row order, while DuckDB checks a whole batch of rows at a time. So with a NULL map key in one row and an out-of-range `element_at` index in a later row, Databricks names `NULL_MAP_KEY` and this PC can name `INVALID_ARRAY_INDEX_IN_ELEMENT_AT`.

<!-- Generated from databricks_sql_parity.table_markdown(); a test keeps this table equal to the code. -->
Of 209 checks on commonly used Databricks SQL built-in functions, these are the functions the DuckDB engine doesn't answer the same way.

| Function | Group | On this PC | What to know |
| --- | --- | --- | --- |
| `json_tuple` | JSON | Doesn't run | json_tuple runs in the select list here, not in FROM. Write SELECT json_tuple(...) or use get_json_object for each field. |

These 208 checks answer the same as on Databricks: `concat`, `concat_ws`, `upper`, `lower`, `length`, `substring`, `substr`, `trim`, `ltrim`, `rtrim`, `lpad`, `rpad`, `replace`, `instr`, `locate`, `position`, `split`, `split_part`, `regexp_replace`, `regexp_extract`, `regexp_like`, `initcap`, `reverse`, `repeat`, `left`, `right`, `startswith`, `endswith`, `contains`, `md5`, `sha2`, `base64`, `ascii`, `chr`, `translate`, `format_number`, `levenshtein`, `soundex`, `abs`, `round`, `round (negative half)`, `bround`, `ceil`, `floor`, `mod (%)`, `pmod`, `div`, `power`, `sqrt`, `ln`, `log10`, `log`, `greatest`, `least`, `sign`, `try_divide`, `hex`, `bin`, `conv`, `factorial`, `date_add`, `date_sub`, `datediff`, `add_months`, `last_day`, `year`, `month`, `dayofmonth`, `dayofweek`, `weekofyear`, `quarter`, `date_format`, `to_date`, `to_timestamp`, `date_trunc`, `trunc`, `make_date`, `next_day`, `months_between`, `array`, `size`, `array_contains`, `element_at`, `array_distinct`, `array_sort`, `sort_array`, `array_join`, `array_max`, `array_min`, `flatten`, `slice`, `sequence`, `array_position`, `arrays_overlap`, `array_union`, `array_intersect`, `array_except`, `transform`, `filter`, `aggregate`, `exists`, `explode`, `map_keys`, `map_values`, `coalesce`, `nvl`, `ifnull`, `nullif`, `nvl2`, `if`, `iff`, `decode`, `get_json_object`, `to_json`, `json_array_length`, `count_if`, `collect_list`, `collect_set`, `array_agg`, `max_by`, `min_by`, `bool_and`, `bool_or`, `median`, `percentile`, `percentile_approx`, `approx_count_distinct`, `stddev`, `variance`, `any_value`, `sort_array (descending)`, `arrays_overlap (only NULL could match)`, `array_union (NULLs)`, `pmod (negative divisor)`, `pmod (both negative)`, `dayofweek (Sunday)`, `array_intersect (order and NULL)`, `array_except (order and NULL)`, `array_distinct (order and NULL)`, `bround (one argument, odd)`, `bround (negative places)`, `conv (negative to a signed base)`, `conv (negative to an unsigned base)`, `conv (stops at an invalid digit)`, `conv (base out of range)`, `soundex (H and W keep a run)`, `soundex (not a letter first)`, `format_number (no decimals)`, `format_number (half-even)`, `exists (NULL and no match)`, `transform (with index)`, `filter (with index)`, `filter (drop NULLs)`, `exists (looking for NULL)`, `forall`, `forall (all match)`, `forall (NULL and a miss)`, `forall (NULL and no miss)`, `aggregate (finish)`, `aggregate (struct accumulator)`, `reduce`, `reduce (finish)`, `array_sort (comparator)`, `array_sort (descending comparator)`, `zip_with`, `zip_with (strings)`, `zip_with (unequal lengths)`, `map_filter`, `transform_keys`, `transform_keys (key and value)`, `transform_values`, `transform_values (key and value)`, `map_from_arrays`, `map_concat`, `map_from_entries`, `map_entries`, `str_to_map`, `str_to_map (no value)`, `element_at (map)`, `element_at (map, missing key)`, `element_at (negative index)`, `try_element_at`, `map_contains_key`, `map_contains_key (missing key)`, `get_json_object (nested)`, `get_json_object (array index)`, `get_json_object (every element)`, `get_json_object (bracket name)`, `get_json_object (no match)`, `from_json`, `from_json (name case)`, `to_json (array of structs)`, `to_json (map)`, `json_tuple (in the select list)`, `schema_of_json`, `lag`, `lag (default)`, `lag (offset 2)`, `lead`, `lead (default)`, `nth_value`, `nth_value (too few rows)`, `ntile`, `percent_rank`, `cume_dist`, `rank`, `dense_rank`, `row_number`.

`array_sort` with a comparator compares every pair of elements, so it sorts up to 3,000 elements per array on this PC; a longer array stops with a message (use `array_sort` or `sort_array` without a comparator, or run it on Databricks).

### Databricks SQL table statements on this PC

A table a Databricks SQL cell makes on this PC is a DuckDB table in the session. It answers queries as a Delta table does, and what only a Delta table can do is refused by name, so nothing runs with another answer.

- **USING DELTA** is Databricks' default format, so it makes the table as if it were left out. Another format (`USING PARQUET`) is refused.
- **QUALIFY** and **PIVOT** answer as on Databricks, with the same column names.
- **Identity columns** (`GENERATED ALWAYS AS IDENTITY` or `GENERATED BY DEFAULT AS IDENTITY`, with `START WITH` and `INCREMENT BY`, 1 unless given) number new rows from the start by the step. Databricks' values are unique but may skip numbers; here they don't skip. A write that gives a value to a `GENERATED ALWAYS` column is refused, as Databricks refuses it, and so is an INSERT with no column list or `INSERT *`, so list the columns and leave the identity column out. An identity column must be BIGINT, as on Databricks. Dropping or replacing the table drops the sequence that numbers it.
- **Generated columns** (`GENERATED ALWAYS AS (expression)`) are worked out on every write. Databricks also takes a value written into one when it equals the expression. This PC refuses any write that names the column, before anything runs, so leave the column out.
- **PARTITIONED BY** and **CLUSTER BY** lay out a Delta table's files but don't change what a query reads, so the table is made without them. A `PARTITIONED BY` that declares new columns with their types is refused. A table or column `COMMENT` is kept, as DuckDB's own comment.
- **CHECK constraints** written in CREATE TABLE stop a write that breaks them, as Databricks does. `ALTER TABLE ... ADD CONSTRAINT` and `DROP CONSTRAINT` are refused, since DuckDB can't change a table's constraints after it is made.
- **TBLPROPERTIES** (such as `delta.appendOnly`), in CREATE TABLE or `ALTER TABLE ... SET` or `UNSET`, are refused, because a DuckDB table has no table properties. `LOCATION` is refused too.
- **MERGE WITH SCHEMA EVOLUTION** is refused: add the source's extra columns with `ALTER TABLE ... ADD COLUMN` first. Without it, `UPDATE SET *` and `INSERT *` from a source with columns the target lacks stop with an error, as Databricks' MERGE INTO reference says.
- **MERGE with more than one source row for a target row** stops with `DELTA_MULTIPLE_SOURCE_ROW_MATCHING_TARGET_ROW_IN_MERGE` and changes nothing, as on Databricks. The `WHEN MATCHED` conditions count, as on Databricks after 15.4 LTS. The check reads the source once more than the MERGE does, so a source whose rows change between reads (such as one with `rand()`) can be checked against other rows than it merges. Databricks allows the matches when the only `WHEN MATCHED` clause is an unconditional `DELETE`; this PC deletes them too on DuckDB 1.x, while DuckDB 2.0 stops that MERGE with its own error.
- **UPDATE ... FROM** is refused, as Databricks refuses it, since Databricks' UPDATE has no FROM clause, so write it as `MERGE INTO ... USING ... WHEN MATCHED THEN UPDATE`.
- **INSERT OVERWRITE** and **INSERT INTO ... REPLACE WHERE** are refused, because DuckDB has neither. Empty the table (or `DELETE FROM ... WHERE` the condition), then `INSERT INTO`.
- **DESCRIBE TABLE** answers with Databricks' columns, `col_name`, `data_type` and `comment`, and its type names (`int`, `string`, `decimal(10,2)`, `timestamp`, `timestamp_ntz`). A column of an array, map, struct or other type it doesn't name the same way stops it by name, and so do `DESCRIBE TABLE EXTENDED` and a DESCRIBE of one column or partition. A partitioned table shows no partition section, since the table is made without its partitions.
- **ALTER TABLE ... ADD COLUMNS (a, b)** and **DROP COLUMNS (a, b)** change each column in turn, and an added column's `COMMENT` is kept. Added columns are NULL in the rows already there. `ADD COLUMN ... DEFAULT` is refused, because Databricks takes no default when it adds a column to a Delta table (the rows already there stay NULL) and DuckDB would fill them. Add the column, then `ALTER COLUMN ... SET DEFAULT`, which changes new rows only, as on Databricks. `FIRST` and `AFTER` are refused, since DuckDB adds a column at the end only.
- **Session variables** (`DECLARE VARIABLE`, `SET VAR`) are refused, because a query reads a Databricks variable by its name and DuckDB can't, so write the value into the query.
- **CACHE TABLE**, **UNCACHE TABLE**, **OPTIMIZE** (with or without `ZORDER BY`) and **VACUUM** are refused by name, because they work on Apache Spark's cache or a Delta table's files, which a table here doesn't have. Leave them out. For `CACHE TABLE name AS query`, write `CREATE TEMPORARY VIEW name AS query`.

### Unity Catalog browser (Preview)

The engine can list what you may see in a workspace's Unity Catalog (`engines/databricks_catalog.py`),
and **Workspaces > Databricks > Catalog** shows it (below). There is no command for it yet.

- **Read only.** It reads the Unity Catalog API the warehouse's **Catalog** already reads: catalogs,
  the schemas in a catalog, the tables and views in a schema (each marked table or view from its
  table type, and unknown for a type this version doesn't know), the volumes in a schema, and a
  table's or view's columns. Nothing is started or changed, so it bills no DBUs.
- **Long lists say so.** Each list is read a page at a time, up to 1,000 items. A longer list says
  it was cut, and Catalog Explorer in Databricks shows the rest.
- **Names are checked first.** A one- or two-part name is completed with the session's catalog and
  schema (`main` and `default` unless the connection names others). A name Unity Catalog can't hold
  (a period, a space, a slash or a control character in one part, or more than three parts) is
  refused before anything is sent. Backticks quote a part, and two backticks stand for one.
- **The workspace's table isn't this PC's.** `main.default.orders` in the workspace and the same
  name on this PC are two different things. There is no Unity Catalog on this PC, and nothing listed
  here is read into a local table or taken for one.
- **Refusals say what to do.** A refused sign-in or a missing privilege gives Databricks' own reason
  and the next step. It never shows the token.

It's tested against fakes of the Unity Catalog API, not yet against a live workspace.

## Snowflake SQL warehouse (Preview)

SQL cells can run on a Snowflake warehouse through Snowflake's documented SQL API, with the role,
database, schema and warehouse of a Snowflake connection in your connection profile. Only read-only
statements run for now. A cell may hold several statements, they run in order, and the last one's
result is shown with Snowflake's row count. **Cancel** cancels the statement on Snowflake. **Catalog**
lists databases, schemas, or the tables and views of the connection's schema, with SHOW commands that
don't use the warehouse. **Plan** runs EXPLAIN USING TEXT, which doesn't use the warehouse either.

This engine is built and tested, but the notebook's engine picker doesn't offer it yet, because the
picker lists Databricks connections only. It shows the engine under **More** as planned until it
lists Snowflake connections.

- **It uses credits.** A statement on a suspended warehouse resumes it, and a running warehouse uses
  Snowflake credits until its own auto-suspend. KratosForge never suspends your warehouse and never
  sends a cell there without your confirmation, for that account and warehouse, or your profile's policy.
- **Read-only first.** Before anything is sent, every statement in the cell is read with sqlglot as
  Snowflake SQL. SELECT, WITH, UNION and the other set operations, VALUES, SHOW, DESCRIBE and EXPLAIN
  run. Anything else is refused by name, for example "INSERT changes data on Snowflake, and this engine
  runs read-only statements for now". Run such a statement in Snowsight. SELECT ... INTO and SYSTEM$
  functions are refused too, because some of those change state. SQL that sqlglot can't read is
  refused rather than guessed at, so check its syntax. The check reads the SQL only, so a
  user-defined function a query calls still runs whatever it holds. What your role may do is still
  up to Snowflake.
- **Never another engine.** A cell that's refused, or fails on Snowflake, is reported as it is. It
  never moves to DuckDB, and this engine doesn't use the Snowflake SQL translator on this PC
  ([above](#snowflake-sql-on-this-pc-preview)).
- **Sign-in** is key pair or a programmatic access token, as in
  [Checking a Snowflake connection](#checking-a-snowflake-connection-preview). A refused sign-in
  keeps Snowflake's error code and says what to check, and never repeats the token.
- **Errors keep Snowflake's code.** A statement Snowflake refuses (HTTP 422) shows its code and
  message, for example "code 002003" for an object that doesn't exist or that your role can't see.
  Check the name, or ask for the privilege, then run the cell again.
- **Busy or briefly unavailable.** Looking at a statement, reading a result partition and cancelling
  are tried again through throttling (HTTP 429), gateway errors and a dropped connection, as for the
  connection check. A statement is never sent twice after a server error, because it may have started.
- **Results.** Values are typed from Snowflake's result metadata. NUMBER is an integer, or a decimal
  with its scale, FLOAT is a float, and BOOLEAN, DATE, TIME and the three timestamp types are typed
  too. TIMESTAMP_TZ values are shown in UTC, without their offset. VARIANT, OBJECT, ARRAY and
  BINARY come back as text. A value that won't read as its type keeps its column as text. The
  preview reads only the result partitions it needs for its rows.
- **Whole results, to compare engines.** Every partition is read, in order. More rows than asked for,
  or more than 256 MB, is an error, never a cut table. Snowflake's own row count is checked before
  any further partition is read. The rows are copied onto this PC, so a comparison asks for them only
  after its own confirm.
- **Limits.** Snowflake stops a statement after two hours, and this PC stops following it a minute
  later and cancels it. Credits are metered per warehouse, so the engine reports measured seconds only.
- **Not confirmed yet.** This engine follows Snowflake's SQL API documentation and is tested against
  a fake of it, not a live account. How TIME and TIMESTAMP_TZ values look on the wire, and that
  EXPLAIN runs without a warehouse, come from the documentation and haven't been checked live.

### Snowflake objects and query history (Preview)

Two engine calls read a Snowflake connection's objects and your own recent queries. Workspaces >
Snowflake and Monitor > Snowflake show them (see
[Snowflake in Workspaces, Monitor and Optimize > Cost](#snowflake-in-workspaces-monitor-and-optimize-cost-preview)).

- **Objects** (`engines/snowflake_objects.py`) lists databases, schemas, tables and views, and the
  columns of a table or view you pick, with `SHOW` commands as the connection's role. They never send
  a warehouse, so none resumes and no warehouse credits are used. Each list is a page of up to 1,000
  rows (200 unless asked), and the next page starts after the last name shown, with `SHOW`'s
  `LIMIT ... FROM`. A prefix filter uses `STARTS WITH`, which is case sensitive. A name you type is
  matched as Snowflake lists it, ignoring case when only one object matches. A name your role can't see
  says so and what to ask for, for example USAGE on the database. Snowflake returns at most 10,000
  columns of a table, and they are paged on this PC.
- **Query history** (`engines/snowflake_history.py`) reads your own queries from
  `INFORMATION_SCHEMA.QUERY_HISTORY_BY_USER`, which needs no grant on `ACCOUNT_USAGE`. It covers 1 hour
  to just under 7 days (24 hours unless asked) and up to 1,000 queries (100 unless asked), newest first,
  with each query's id, status, run time, warehouse and rows. Query text is cut to 500 characters unless
  asked (2,000 at most), after anything that looks like a password or token is removed. Queries still
  running are included. The query that reads the history is left out.
- **Query history uses credits.** It's a query, so it runs on the connection's warehouse and needs a
  database for its `INFORMATION_SCHEMA`. A suspended warehouse resumes, and a running one uses credits
  until its own auto-suspend. So it needs the same confirmation, for that account and warehouse, as the
  [Snowflake SQL warehouse](#snowflake-sql-warehouse-preview), or your profile's policy.
- **Not confirmed yet.** Both follow Snowflake's documentation and are tested against a fake of the SQL
  API, not a live account. Whether `LIMIT ... FROM` includes the named row isn't documented, so a row
  with that exact name is never shown twice either way. Query profiles come later.

### Snowflake warehouse credits (Preview)

An engine call (`engines/snowflake_credits.py`) reads the credits each warehouse used per day from
`SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY`. Optimize > Cost and savings shows the last 30
days in its Snowflake credits section.

- **What you get.** One row per warehouse per UTC day, newest first, with credits used and their
  compute and cloud services split, and totals. It covers 1 to 31 days, today included (7 unless asked),
  and up to 5,000 rows (500 unless asked). A cut list says so, and its totals cover the rows shown.
- **Credits only.** Figures stay Snowflake credits. They are never turned into money, never added to
  DBUs or Fabric capacity units, and never called savings. They are credits used before Snowflake's
  daily cloud services adjustment, so they may be more than the credits billed.
- **Up to 3 hours behind.** Snowflake documents up to 3 hours of latency for the view, and up to 6 hours
  for its cloud services credits, so the latest hours may be missing or low. Every result says so.
- **It uses credits.** Reading the view is a query, so it runs on the connection's warehouse, which
  resumes if it is suspended. It needs the same confirmation, for that account and warehouse, as the
  [Snowflake SQL warehouse](#snowflake-sql-warehouse-preview), or your profile's policy. Before you
  confirm, it can show what it would run, without sending anything.
- **Who can read it.** Your role needs IMPORTED PRIVILEGES on the `SNOWFLAKE` database, or the
  `SNOWFLAKE.USAGE_VIEWER` database role. Without either, the read is refused, naming your role and
  those two grants for a Snowflake admin.
- **Not confirmed yet.** Tested against a fake of the SQL API, not a live account. The error codes for a
  role that can't read `ACCOUNT_USAGE` come from Snowflake's usual "does not exist or not authorized"
  and "insufficient privileges" errors, not from a live run.

### Snowflake in Workspaces, Monitor and Optimize > Cost (Preview)

Three screens use a Snowflake connection from Settings > Connections. With no Snowflake connection, each
says so and points to Settings > Connections.

- **Workspaces > Snowflake.** Pick a connection to see its databases, schemas, tables and views as a
  tree, read with `SHOW` as the connection's role. No warehouse is used, so nothing resumes, no credits
  are used and nothing asks first. Long lists are paged (More...). The filter is Snowflake's
  `STARTS WITH`, so it is case sensitive, and it applies to tables and views when you press Enter or
  Refresh. A table shows its rows, size, owner, created date, clustering key and columns. A view shows
  its owner, whether it is secure, its definition (up to 4,000 characters, with anything that looks like
  a password or token removed) and its columns. Copy name copies the quoted name. Copy a SELECT
  copies `SELECT * FROM <name> LIMIT 100;` to paste into a Snowflake worksheet. A database your role can't see
  says so, and what to ask for.
- **Monitor > Snowflake.** Your own queries from the last 24 hours or 7 days, newest first. Reading
  runs one query on the connection's warehouse, so Read history... first asks, naming the warehouse,
  the account, the role and the warehouse's own auto-suspend. Nothing but `SHOW WAREHOUSES` is sent
  before you confirm. The confirm can remember your answer for that account and warehouse on this PC
  (Don't ask again). Even then it asks again whenever `SHOW WAREHOUSES` says the warehouse is suspended,
  or its state can't be read, because reading would resume it. Ask again before reading, beside Read
  history..., undoes it. Credits always ask. Pick a query to see its warehouse, role, database, full text and, for a failed query, Snowflake's own
  error.
- **Optimize > Cost and savings > Snowflake credits.** Credits each warehouse used per day for the last
  30 days, Measured, from Snowflake's metering. Read credits... asks first in the same way. Credits stay
  credits: no price is applied and nothing is called a saving.
- **Your profile's policy decides too.** A profile whose policy never allows remote compute refuses the
  read before anything is sent. A policy that allows the Snowflake SQL engine reads without asking.
  Results stay on screen for this session only.
- **Not confirmed yet.** The screens are tested against fakes of the engine calls, which are tested
  against a fake of the SQL API, not a live account.

### Snowflake tasks, dynamic tables and loads

Monitor > Snowflake has Tasks, Dynamic tables and Loads beside Queries. They only read: nothing on them
runs, resumes, suspends or refreshes a task or a dynamic table, and no task's or table's SQL is read.

- **Tasks.** Every task your role sees, from `SHOW TASKS`, with its schedule, state and what it runs on
  (a warehouse, or Serverless). `SHOW` needs no running warehouse. **Read run history…** reads
  `TASK_HISTORY` for the last 24 hours with one `SELECT` on the connection's warehouse, so it asks first,
  as query history does. Then Last run shows each task's latest run and Next run its next scheduled one.
  Select a run to see how long it ran and Snowflake's error.
- **Dynamic tables.** Every dynamic table your role sees, from `SHOW DYNAMIC TABLES`, with its target lag,
  how far behind it is now, refresh mode and scheduling state. **Read refresh history…** reads
  `DYNAMIC_TABLE_REFRESH_HISTORY` the same way. A table whose latest refresh failed says so, with
  Snowflake's error.
- **Loads.** Name a table as `DATABASE.SCHEMA.TABLE` and pick the last 24 hours or 7 days. **Read loads…**
  reads `COPY_HISTORY` for that table: each file's load time, rows loaded and parsed, errors, status and
  first error.
- **Text from Snowflake.** Error text has anything that looks like a password or token removed, then is
  cut to 1,000 characters. Lists stop at 1,000 tasks or dynamic tables.

### Snowflake compute

**Workspaces > Snowflake > Compute**, beside Objects, lists the warehouses the connection's role can see
(`engines/snowflake_compute.py`, read by the `snowflake_warehouses` call). It uses the same Connection
picker as Objects, and the Snowflake tab opens the view you were last on.

- **Read only, no credits.** One `SHOW WAREHOUSES`, sent as the connection's role with no warehouse, so
  nothing resumes and no warehouse credits are used. Nothing here starts, stops, resizes or changes a
  warehouse. Use Snowflake for that. Your role sees only the warehouses it has a privilege on. When it
  sees none, the page says what to ask for.
- **The list** shows each warehouse's state, size, type, auto-suspend, auto-resume, queries running and
  queued now, and owner. Select a name for its clusters and scaling policy, resource monitor and comment.
  For a Standard warehouse the size shows Snowflake's published credits per hour while it runs, per
  cluster for a multi-cluster warehouse. Other types are billed at their own rates, so none is shown. What a warehouse used is on Optimize > Cost and
  savings > Snowflake credits.
- **Open in SQL editor** is on the connection's own warehouse and opens the SQL page there
  ([SQL on Databricks and Snowflake](user-guide.md#sql-on-databricks-and-snowflake-preview)). To run on
  another warehouse, pick it for the connection in Settings > Connections.
- **Not confirmed yet.** Tested against a fake of the SQL API, not a live account.

## Snowflake tasks, streams and dynamic tables (Preview)

CREATE TASK, CREATE STREAM and CREATE DYNAMIC TABLE statements can be checked on this PC before they go
to Snowflake. This is validation only: nothing runs, refreshes or is scheduled here, nothing is sent to
Snowflake, and every result is labeled as a local check, not Snowflake's own. No screen offers it yet,
and deploying the checked statements through the Snowflake SQL warehouse engine, after a confirm,
comes in a later increment (SF-008).

For each statement the check gives its kind, its name, the properties it sets and its findings. An
error is something Snowflake's documentation says it refuses, and a warning is something worth a look.
Each finding is a sentence that says what to do next. What it checks, from Snowflake's reference pages:

- **Names** are valid Snowflake identifiers. An unquoted name starts with a letter or an underscore
  and holds letters, digits, underscores and dollar signs. A quoted name may hold anything, and each
  part is at most 255 characters.
- **Tasks** name a WAREHOUSE or a serverless USER_TASK_MANAGED_INITIAL_WAREHOUSE_SIZE (up to
  XXLARGE), not both. A SCHEDULE is 10 to 691,200 seconds, 1 to 11,520 minutes or 1 to 192 hours, or
  USING CRON with five fields (minute, hour, day of month, month, day of week) and a time zone. A child
  task (AFTER) has no SCHEDULE, and a finalizer (FINALIZE) has neither. WHEN takes only
  SYSTEM$STREAM_HAS_DATA, SYSTEM$GET_PREDECESSOR_RETURN_VALUE, SYSTEM$PREDECESSORS_STATE and
  SYSTEM$TASK_COMPLETION_STATE, with constants, casts, comparisons, AND, OR and NOT. The body after AS
  is read as Snowflake SQL, one statement or a CALL. A Snowflake Scripting block gets a warning,
  because it isn't read here.
- **Task graphs** across the statements. Each AFTER name is found among the statements, or reported as
  a task that must already exist on Snowflake. A cycle is an error, and so are more than 100
  predecessors or 100 children for one task, or more than 1,000 tasks in one graph.
- **Streams** are on a TABLE, VIEW, EXTERNAL TABLE, STAGE, DYNAMIC TABLE or EVENT TABLE, with only the
  options that source takes. APPEND_ONLY, SHOW_INITIAL_ROWS and AT or BEFORE are for tables and views,
  and an external table's stream needs INSERT_ONLY = TRUE.
- **Dynamic tables** name a WAREHOUSE and a TARGET_LAG of at least 60 seconds, or DOWNSTREAM. Their
  REFRESH_MODE and INITIALIZE take the documented values, and the query after AS is read as Snowflake SQL.

A statement that passes may still be refused by Snowflake. The check doesn't know your objects, roles
or privileges, nor whether a stream named in SYSTEM$STREAM_HAS_DATA exists. Cron forms Snowflake's
documentation doesn't list, such as a question mark or a hash, get a warning rather than a verdict.

## Snowflake stages, file formats and COPY INTO (Preview)

CREATE STAGE, CREATE FILE FORMAT and COPY INTO statements can be checked on this PC before they go to
Snowflake, the same way as tasks, streams and dynamic tables above and with the same label. This is
validation only: nothing loads or unloads, no file moves, nothing is sent to Snowflake, and no screen
offers it yet. Running the checked statements through the Snowflake SQL warehouse engine, after a
confirm, comes in a later increment (SF-009).

For each statement the check gives its kind, its name, the properties it sets and its findings, each a
sentence that says what to do next. What it checks, from Snowflake's reference pages:

- **Stages.** An internal stage (no URL) takes SNOWFLAKE_FULL or SNOWFLAKE_SSE encryption and a
  directory table. An external stage's URL is quoted and is an s3, s3gov, s3china, gcs, azure or
  s3compat address. Each cloud gets its own credentials, encryption types and directory options, and
  a STORAGE_INTEGRATION and CREDENTIALS are alternatives. A folder path without a closing slash gets a
  warning, because it matches every name with that prefix. COPY_OPTIONS on a stage gets a warning,
  since Snowflake's reference asks for them on each COPY INTO, and a temporary stage gets one too.
- **File formats.** TYPE is CSV, JSON, AVRO, ORC, PARQUET or XML (CSV when left out), and each option
  belongs to the types Snowflake documents it for. SKIP_HEADER on a JSON format, for example, is an
  error that names the types that take it. Values are checked too, as are SKIP_HEADER with
  PARSE_HEADER and delimiters that overlap.
- **COPY INTO a table** reads from a stage, an external location or a SELECT from a stage. FILES (at
  most 1,000), PATTERN (which must compile as a regular expression), every ON_ERROR form, SIZE_LIMIT,
  PURGE, MATCH_BY_COLUMN_NAME, ENFORCE_LENGTH and TRUNCATECOLUMNS, FORCE, LOAD_UNCERTAIN_FILES and
  VALIDATION_MODE are checked, with the combinations Snowflake refuses, such as MATCH_BY_COLUMN_NAME
  with a transform or with VALIDATION_MODE.
- **COPY INTO a location** unloads CSV, JSON or Parquet only and refuses loading options. PARTITION BY
  can't go with SINGLE or OVERWRITE, and MAX_FILE_SIZE is at most 5 GB.
- **PUT and GET** are named as client commands. Snowflake's SQL API doesn't run them, so neither can
  the engine here. Run them from the Snowflake CLI or a driver.
- **Across statements**, a COPY, PUT or GET naming a stage, and a COPY or stage naming a file format,
  resolve to one created in the same set. Any other name gets a warning that it must already exist on
  Snowflake. A file format found this way also drives the type checks, and PUT or GET on an external
  stage is an error.

Keys in a statement, such as AWS_KEY_ID, AWS_SECRET_KEY, AWS_TOKEN, AZURE_SAS_TOKEN or a MASTER_KEY,
are an error that asks for a storage integration (a warning for a MASTER_KEY, and for keys on
S3-compatible storage, which has none). Their values never come back from the check. The statement
text, the properties and the messages show `[removed]` in their place, and a query string on a storage
address, where a SAS token travels, is removed too. When a key's name isn't followed by one value, or the
SQL can't be read, everything after the name is removed.

The check reads up to 1,000,000 characters of SQL, and up to 50 credentials in one statement.

A statement that passes may still be refused by Snowflake. The check doesn't know your stages, file
formats, integrations or privileges unless the same set creates them, and it reads PATTERN with
Python's regular expressions, which differ from Snowflake's in places.

## Unity Catalog volumes on this PC (Preview)

Databricks notebooks and Databricks SQL cells that run on this PC can use managed Unity Catalog volumes. A
volume is a folder on this PC, in the app's data folder:
`%LOCALAPPDATA%\FabricDesktop\volumes\main\<schema>\<volume>`. Nothing in it is uploaded to
Databricks, and nothing here reaches cloud storage. They are made and used from code, and shown on
**Workspaces > Databricks > Volumes on this PC**. The design and its sources are in
[databricks-volumes-local.md](product/databricks-volumes-local.md).

- **The screen:** Workspaces > Databricks has two views, **Synced folders** and **Volumes on this PC**
  (Preview; Settings can hide it with the other preview features). The list on the left shows each volume
  under its schema with how many items its folder holds. A volume shows its `/Volumes` path and its folder on
  this PC, with **Copy path** and **Show on this PC**, and the files in the folder you are in, folders first.
  **New volume** makes one (a schema, a name and an optional comment, as `CREATE VOLUME` does); the **...**
  menu beside a volume renames it, sets or removes its comment, or drops it. **Upload** copies a file you pick
  on this PC into the folder you are in, and asks before replacing a file of that name. **New folder** makes
  a folder there. **Download** copies the ticked files to a file (one) or a folder (several) you pick on this
  PC; it never saves into OneDrive or into the app's own data folder. **Delete** removes the ticked files and
  folders, and **Drop volume** removes a volume with everything in it; both ask first, in red, because
  nothing on this PC keeps a copy. A folder lists its first 2,000 entries; `LIST` in a SQL cell reads the
  rest. Every path the screen sends gets the same checks as a path in code (below).

- **Paths** are written as on Databricks: `/Volumes/<catalog>/<schema>/<volume>/<path>` or
  `dbfs:/Volumes/...`. The catalog is the session's, `main` (`workspace`, `hive_metastore` and
  `spark_catalog` name it too); any other catalog is refused by name, and so is the schema `main`, as for
  tables. Names are kept in lowercase, as Unity Catalog keeps them.
- **SQL cells (Databricks SQL on DuckDB):** `CREATE VOLUME [IF NOT EXISTS] [catalog.][schema.]volume
  [COMMENT '...']`, `DROP VOLUME [IF EXISTS]`, `SHOW VOLUMES [IN|FROM schema] [[LIKE] 'pattern']` (columns
  `database`, `volumeName`), `DESCRIBE VOLUME` (columns `name`, `catalog`, `database`, `owner`,
  `storageLocation`, `volumeType`, `comment`), `ALTER VOLUME ... RENAME TO`, `COMMENT ON VOLUME` and
  `LIST '/Volumes/...' [LIMIT n]` (columns `path`, `name`, `size`, `modification_time`). A volume that is
  already there stops CREATE with `VOLUME_ALREADY_EXISTS`; a schema that isn't there stops it with
  `SCHEMA_NOT_FOUND`. Each statement runs in its place in the cell.
- **Reading files in SQL:** `SELECT * FROM read_files('/Volumes/main/default/v/x.csv', format => 'csv')`
  reads csv, json and parquet files, or every data file below a folder. It takes `format`, `header` and
  `sep` (csv), `inferColumnTypes` (csv), `multiLine` (json) and `schemaEvolutionMode`; any other option is
  refused by name. As on Databricks, a CSV file's first line is its header and a `_rescued_data` column is
  added unless `schemaEvolutionMode => 'none'`. Here that column is always NULL: a value that doesn't fit
  stops the read instead of being rescued. Integer columns are read as `bigint`, where Databricks may infer
  `int`. `csv.`/Volumes/...`` (and `json.`, `parquet.`) reads as Spark's reader does by default. A cell
  reads its files when it starts.
- **Notebooks:** `dbutils.fs` and `%fs` (`ls`, `head`, `put`, `cp`, `mv`, `rm`, `mkdirs`) work on a volume,
  and `ls` gives each entry's `dbfs:/Volumes/...` path, as Databricks' Python `dbutils.fs.ls` does, never
  its folder on this PC. The volume's own folder can't be removed or moved with them: use `DROP VOLUME`.
  `spark.read...load('/Volumes/...')` and `df.write...save('/Volumes/...')` read and write files in a
  volume as they do any folder on this PC. Python's own `open()` and `os` calls don't map `/Volumes` paths
  yet. For those files, use `dbutils.fs` or the Volumes on this PC screen.
- **Refused by name:** external volumes (`CREATE EXTERNAL VOLUME`, `LOCATION`), `ALTER VOLUME ... OWNER TO`,
  `SET TAGS` and `UNSET TAGS`, `UNDROP VOLUME`, `LIST ... WITH (CREDENTIAL ...)`, `LIST` or `read_files` of
  any other URL, and `PUT INTO`, `GET` and `REMOVE` (Databricks runs those only through its SQL connectors).
- **DROP VOLUME removes the files at once.** Databricks keeps a dropped managed volume's files for 7 days so
  `UNDROP` can bring them back; this PC keeps no copy.
- **Nothing leaves the volume's folder.** A path that holds `..`, `.`, a backslash, a colon (a drive or a
  stream), a name Windows changes (a final dot or space, a device name such as `NUL`) is refused before
  anything is read, and so is a path whose real location, links and junctions followed, is outside the
  volume. A folder that holds a link isn't copied, moved, removed or read whole.

### Unity Catalog in Workspaces (Preview)

**Workspaces > Databricks** has five views: **Catalog**, [Compute](#databricks-compute-preview),
[Jobs](#databricks-job-authoring-preview), **Synced folders** and [Volumes on this PC](#unity-catalog-volumes-on-this-pc-preview). The tab opens the
one you last used.

- **The workspace's catalog, not this PC's.** Pick a workspace connection from Settings > Connections.
  A banner says it's the catalog of the Databricks workspace, read with your sign-in, and that a notebook
  on this PC reads the attached lakehouse, never these tables. This PC's `main.default` never appears here.
- **A tree.** Catalogs, then schemas, then each schema's Tables, Views and Volumes. Every request is a
  GET, so nothing starts and no DBUs are billed. Refresh reads the tree again.
- **A table or view** shows its type and format (for example Managed table and Delta), owner, storage
  location, when it was last updated, and its columns with their types and comments (the first 100 on
  screen). Copy name copies the name with each part in backticks. Copy a SELECT copies
  `SELECT * FROM <name> LIMIT 100;` to paste into a Databricks SQL editor.
- **A volume** shows its type, its `/Volumes/...` path and owner, and the files and folders at its top
  (up to 200), read with the Files API's directory listing.
- **No access.** A catalog you can see but not read says so and what to ask for: USE CATALOG on it,
  from the catalog's owner.
- **Not confirmed yet.** Tested against fakes of the Unity Catalog and Files APIs, not a live workspace.

## Databricks workspace discovery (Preview)

To find a SQL warehouse or a cluster without copying IDs from the Databricks UI, ask the workspace
what you can use: **Settings > Connections > Check workspace** in the app (below), or the command:

```
fabric-desktop databricks-discover --profile dev
fabric-desktop databricks-discover --host https://adb-1234567890123456.7.azuredatabricks.net --json
```

It lists who you're signed in as, the SQL warehouses (state, size, auto-stop), the all-purpose
clusters (job clusters are left out), the Unity Catalog metastore and its catalogs, and then a
warehouse and a cluster to try first.

- **Nothing starts.** Every request is a read of a documented Databricks REST API, so discovery never
  starts a warehouse or a cluster and bills no DBUs. It needs no confirm for that reason.
- **Databricks Connect, before you try it.** Each cluster says whether Databricks Connect can use it
  and, if not, why: its runtime line (16.4 or 17.3 in this version) or an access mode without Unity
  Catalog (Connect needs Dedicated or Standard). Installing the client is a separate step.
- **No auto-stop is called out.** A warehouse or cluster that never stops on its own bills DBUs until
  someone stops it, so it's flagged and never suggested.
- **Each part stands alone.** A part you can't read (a 403 on clusters, say) says why, and the rest
  still come back. The command exits 0 when every part was read, 1 when one couldn't be, and 2 when
  it couldn't sign in. Use `--no-catalogs` to leave the catalogs out.

It's tested against fakes of those APIs, not yet against a live workspace.

### Databricks compute (Preview)

**Workspaces > Databricks > Compute** lists a workspace's all-purpose clusters and SQL warehouses
(`engines/databricks_compute.py`, read by the `databricks_compute` call). It uses the same Workspace
picker as Catalog. Select a cluster's name to see its detail. There is no command for it.

- **Read only.** It reads the Clusters API list and the SQL Warehouses API list, a page at a time, up
  to 1,000 of each. A longer list says it was cut. Nothing is started, stopped or changed, so it bills
  no DBUs. Starting compute will always ask you to confirm first.
- **What each shows.** Its ID, name, state and what the state means for billing, its size (node type
  and workers, or the warehouse size), its auto-termination or auto-stop, and its runtime. Job
  clusters are left out, as discovery leaves them out.
- **Databricks Connect, by runtime.** Each cluster gets one verdict from the same rule Databricks
  Connect uses here (runtime lines 16.4 and 17.3 in this version): compatible, needs a newer runtime
  (with the lowest line that works), or unknown when the runtime can't be read (a custom image, a
  missing version) or is newer than this version knows. It never guesses. An access mode without
  Unity Catalog is a separate note. A SQL warehouse runs SQL, not Databricks Connect.
- **Refusals say what to do.** A refused sign-in or a missing permission gives Databricks' own reason
  and the next step, and never the token. A list you can't read doesn't hide the other one.
- **On screen.** A banner says the view only reads. Each cluster's Databricks Connect column says
  Works with Databricks Connect, Needs Runtime 16.4 or later (or whichever line works), Can't tell, or
  Needs another access mode, and the cluster's detail says why. A cluster that works says to pick it in
  the notebook's engine picker. Copy cluster ID copies its ID.
- **Not confirmed yet.** Tested against fakes of the Clusters and SQL Warehouses APIs, not a live workspace.

## Connection profiles in Settings (Preview)

**Settings > Connections** lists the connection profiles on this PC and adds a connection to one.

- **Sign in with the CLI first.** A Databricks connection uses a profile of the Databricks CLI
  (`databricks auth login --host <workspace URL> --profile dev`); a Snowflake one uses a connection
  of the Snowflake CLI (`snow connection add`). You pick it by name: the workspace address or account
  and the sign-in are read from the CLI's own file, so the app never types or keeps a token. A CLI
  profile that keeps a personal access token in plain text says so.
- **Check workspace** runs discovery for the CLI profile you picked and lists the warehouses, the
  clusters Databricks Connect can use, and the catalogs, with the suggested ones already picked.
  Nothing starts and nothing bills DBUs.
- **Save connection** adds it to a profile, or to a new one, with the warehouse, cluster, catalog and
  schema you picked. The engine picker lists it at once. A profile with connections to two platforms
  becomes a hybrid profile. A value that looks like a token is refused and nothing is written.
- **Remove** takes one connection out of a profile, after you confirm. The CLI's own profile or
  connection stays as it is.

Checking a Snowflake account from Settings, and switching the profile in use, come later.

## Databricks jobs and Lakeflow in Monitor (Preview)

**Monitor > Databricks** lists the job runs and Lakeflow pipeline updates in the workspace of a
Databricks connection: yours by default, or everyone's, for the last 24 hours or 7 days, newest first.

- **Nothing starts.** Runs are read with the Jobs and Pipelines REST APIs, GET requests only, so
  reading them starts no job, pipeline, warehouse or cluster and bills no DBUs.
- **Why a run failed.** Pick a job run to see each task, how long it took, its notebook, and the
  failed task's error. **Open in Databricks** opens the run's own page, only when it is on that
  workspace.
- **Each list stands alone.** If the pipelines can't be read (a 403, say), the job runs still show,
  with a line that says why.
- **DBUs per run** come from billing, which Optimize > Cost reads after asking first: reading billing
  runs a query on a SQL warehouse.

Repair run and opening a failed task's notebook on this PC come later: repair starts compute, so it
will confirm first and say which cluster.

## Databricks job authoring (Preview)

**Workspaces > Databricks > Jobs** makes a Databricks job from a Jobs API 2.2 spec, in three steps:
Validate on this PC, Create (paused) and Run now. Paste the spec or open a `.json` file. It uses the
same Workspace picker as Catalog and Compute. Tested against fakes of the Jobs API 2.2, not a live
workspace.

- **Validate and plan send nothing.** A job spec is checked on this PC against the fields this
  version supports: `name`, `tasks` (each a `notebook_task`, `sql_task` or `python_wheel_task`, on a
  job cluster from `job_clusters`, an `existing_cluster_id`, a serverless `environments` entry, or a
  SQL warehouse), one of `schedule`, `trigger` or `continuous`, `max_concurrent_runs` and `tags`. Any
  other field is refused by name, with what to do next. Plan shows the exact request create would send.
- **Jobs are created paused.** A job is never created to start runs on its own. A `schedule`,
  `trigger` or `continuous` block set to `UNPAUSED` is refused, and one with no `pause_status` is sent
  as `PAUSED` (Databricks' own default is unpaused). Unpause the job in Databricks when it's ready.
- **Each create and each start needs its own confirm.** You confirm in the app for that action and
  that workspace, within the last two minutes, and a confirm is used once. A profile's execution
  policy can't stand in for it. Creating a job doesn't run it, and every run bills DBUs.
- **Prod isn't recognized yet.** Databricks workspaces have no Test or Prod mapping in this
  Preview, so a create or a run in a production workspace isn't refused or asked to type its name.
  It gets the same confirm as any other workspace. Use Jobs with test workspaces only until it does.
- **Never sent twice.** If Databricks doesn't answer, or answers with a server error, the job may
  have been created or the run may have started, so the request isn't sent again. Check the Jobs
  list, or the job's runs in Monitor, before you try again. Every start carries an idempotency
  token: starting again with the same token can't start a second run.
- **On screen.** Validate lists each problem, or shows the request Create sends with the schedule set
  to paused. Create and Run now each open a confirm that names the job and the workspace. After a
  create with no answer, the view says to check first and offers **Check for** the job's name, which
  lists the jobs of that name in the workspace (a read). **Use this job** carries on with the one
  found. After a run with no answer, **Start again with the same token** sends the same idempotency
  token, so it can't start a second run. A started run is followed in Monitor > Databricks.

## Databricks pipeline updates (Preview)

There is no screen for this yet: the engine can start an update of a Lakeflow declarative pipeline,
and a screen comes once its design is approved. Until then nothing in the app calls it. Tested against
fakes of the Pipelines API, not a live workspace. Checking a pipeline's files, deploying it and
watching its updates have their own places: [Databricks Asset Bundles in Source control](#databricks-asset-bundles-in-source-control-preview)
and [Databricks jobs and Lakeflow in Monitor](#databricks-jobs-and-lakeflow-in-monitor-preview).

- **What an update can do.** Refresh the whole pipeline, refresh some tables (`refresh_selection`),
  reset all tables (`full_refresh`) or some (`full_refresh_selection`) first, only validate the
  source code (`validate_only`, which materializes nothing), and run in development mode. Any other
  option is refused by name. `full_refresh` isn't combined with a selection, and a validation isn't
  combined with a reset.
- **A reset asks for the name.** Resetting clears the tables' state, so type the pipeline's name
  exactly as Databricks shows it.
- **One confirm, one start.** You confirm in the app for that action and that workspace, within the
  last two minutes, and a confirm is used once. The pipeline is read first: if an update is already
  active, nothing is sent. An update may start compute, which bills DBUs.
- **Never sent twice.** If Databricks doesn't answer, or answers with a server error, the update may
  have started, so the request isn't sent again. Check the pipeline's updates in Monitor first.

## Databricks workspace sync (Preview)

**Workspaces > Databricks** keeps a folder of notebooks on this PC in step with a folder in a
Databricks workspace. **Pair a folder** names the two folders and the Databricks connection to use.

- **Compare reads only.** It lists each notebook (`.py`, `.ipynb`, `.sql`) directly in the folder,
  with its state on this PC and in Databricks and what pushing would do. Reading the workspace starts
  nothing.
- **Never over someone else's change.** Each file remembers when Databricks last changed it at the
  last sync. If it has changed there since, it's a conflict: it can't be pushed until you sort it
  out. A file that isn't in Databricks is written so that one appearing meanwhile isn't replaced.
- **Deletes ask twice.** A notebook deleted on this PC stays in Databricks unless you tick it, and
  pushing a delete asks again. If the notebook changed in Databricks since the last sync, it is a
  conflict and isn't deleted. Folders are never deleted.
- **Notebooks go across as Databricks source** (`# COMMAND ----------`). What a `.ipynb` loses on the
  way (outputs, the parameter cell, Fabric-only calls such as `notebookutils`) is listed before you push.
- **Pull** brings a `.py` or `.sql` file changed in Databricks to this PC, when it hasn't changed here.
- **Git folders are read only here**: a path under `/Repos`, a Git folder or a folder inside one changes through Git, so it can't be paired or pushed to.
- Pushes and pulls are written as you, and each one is recorded in the audit log.

Comparing a conflict side by side and picking a side come later.

## Databricks Asset Bundles in Source control (Preview)

**Source control > Bundles** works with a Databricks Asset Bundle (`databricks.yml`) in the open
repository, or in a folder of it you pick. It runs your own Databricks CLI as one of its profiles, so
the CLI signs in and KratosForge never handles a token. Install the Databricks CLI and sign in with
`databricks auth login` first.

- **Validate and Plan change nothing in Databricks.** Validate lists problems and warnings in the
  files. Plan lists what a deploy to the target would create, update, delete or rebuild.
- **Commands on this PC are shown first.** A bundle can make the CLI run commands on your PC:
  `experimental.scripts` hooks, artifact builds (a wheel builds even with no `build` line) and Python
  resource code. Before the CLI runs, `databricks.yml` and every file it includes are read and any
  such command is listed. Nothing runs until you allow exactly those commands, and a changed list asks
  again. An include that matches no file or points out of the folder is refused.
- **Deploy deploys the plan you saw.** It plans again first. If the plan changed (the files or the
  workspace changed meanwhile), it shows the new plan instead of deploying.
- **Deletes and production ask for the target's name.** A plan that deletes or rebuilds a job or
  pipeline, or a target that is production (by its `mode` or its name), needs the target's name
  typed. A rebuilt job or pipeline loses its run history.
- **Deploying runs nothing.** No job or pipeline starts; their next scheduled run bills as usual.
- Deploys are recorded in the audit log.

### Check a bundle on this PC (Preview)

This is a command, with no screen in the app yet.

`fabric-desktop databricks-bundle validate <folder>` checks `databricks.yml` and the files its
`include:` globs name without the Databricks CLI, a sign-in, a workspace or the network. Each finding
names the field by its path, with the file and line:

```text
> fabric-desktop databricks-bundle validate C:\repos\sales-etl
C:\repos\sales-etl\resources\nightly.yml:14:1: error: resources.jobs.nightly.tasks[2].notebook_task.notebook_path: '../src/load.py' doesn't exist. There's no file at src/load.py (with or without a notebook extension), relative to resources/nightly.yml.
1 error, 0 warnings (checked on this PC; not databricks bundle validate)
```

It exits 1 when there are errors, and `--json` prints every finding (severity, path, message, file,
line, column). It checks:

- YAML anchors and aliases (`&name`, `*name`) are refused, as are a file over 5 MB and nesting deeper than
  200 levels, and such a file isn't read further.
- YAML that can't be read, with its line and column, and a key given twice in one mapping (both lines
  are named, because YAML would quietly keep the second).
- `bundle.name` is set.
- Unknown keys at the top level and under `bundle`, `targets.<name>`, `variables.<name>`, a job, a job
  task, a pipeline, an alert, an app, a catalog, a cluster, a dashboard, an experiment, a model, a model
  serving endpoint, a quality monitor, a registered model, a schema, a secret scope, a SQL warehouse and a
  volume, and unknown resource types. These are **warnings**, because Databricks adds fields, and a newer
  one isn't wrong. The other resource types' own fields (such as instance pools and the database and
  Postgres types) aren't checked yet.
- Field types: a job's `max_concurrent_runs` and `timeout_seconds` are integers, `tasks` is a list and
  `email_notifications` a mapping; a task's `depends_on` and `libraries` are lists, `timeout_seconds` and
  `max_retries` integers and `email_notifications` a mapping; a pipeline's `libraries`, `clusters` and
  `notifications` are lists and `configuration` a mapping. A `${...}` value isn't type-checked.
- Each job task has a `task_key`, no two tasks in a job share one, each task has exactly one task type
  (a target's task that overrides a task with the same `task_key` may leave the type out), and every
  `depends_on` names a task in the job.
- `${var.<name>}` names a variable declared under `variables`, a target only sets declared variables,
  a variable's `type` is `complex` or left out, and a complex variable's default isn't a single value.
- `${resources.<type>.<name>...}` names a resource the bundle defines (at the top level or in a target).
- `${bundle.<field>}` and `${workspace.<field>}` name a documented field, such as `bundle.name`,
  `bundle.target`, `workspace.file_path` or `workspace.current_user.userName`. `${bundle.environment}` is a
  warning, because the documentation says to use `${bundle.target}`.
- A target's `mode` is `development` or `production`, `default` is true or false, and at most one
  target is the default.
- Every `include` glob matches a file and stays inside the bundle folder. Globs are relative to
  `databricks.yml`.
- `sync.include` and `sync.exclude` are lists of strings, and a relative `artifacts.<name>.path` is a
  folder inside the bundle folder, relative to the YAML file that names it.
- A relative `notebook_path`, `python_file`, `sql_task` file path or pipeline `notebook` or `file`
  library path names a file inside the bundle folder, relative to the YAML file that names it (a notebook may
  leave out its extension). Workspace paths (`/Workspace/...`), paths with a `${...}` substitution, and paths
  into a Git source (`source: GIT` or the job's `git_source`) aren't looked for.

The checks are written from Databricks' configuration reference
([bundle settings](https://docs.databricks.com/aws/en/dev-tools/bundles/settings),
[configuration reference](https://docs.databricks.com/aws/en/dev-tools/bundles/reference),
[task types](https://docs.databricks.com/aws/en/dev-tools/bundles/job-task-types),
[variables](https://docs.databricks.com/aws/en/dev-tools/bundles/variables),
[resources](https://docs.databricks.com/aws/en/dev-tools/bundles/resources)) and the REST API create
pages for jobs, pipelines, experiments, models and SQL warehouses. The CLI's own JSON schema isn't used,
because it's under the Databricks License, which allows use only with the Databricks Services. So
this isn't `databricks bundle validate`. It doesn't merge targets, resolve variables or know fields added after it was written, and its messages are its own.
Run **Validate** in Source control > Bundles, which runs the CLI, before you deploy.

## Databricks DBUs in Optimize > Cost (Preview)

**Optimize > Cost and savings** has a Databricks DBUs section: the DBUs billed in the last 24 hours,
7 days or 30 days, by job, Lakeflow pipeline, SQL warehouse and cluster, read from Databricks'
`system.billing.usage` table.

- **It asks first.** Billing is a system table, so reading it runs one query on a SQL warehouse you
  pick. If the warehouse is stopped it starts, and it bills DBUs while it runs. **Read Databricks
  billing** names the warehouse and says whether it's running and when it stops, and runs nothing
  until you confirm. The connection profile's execution policy applies, as for any remote cell: a
  profile set to `never` refuses, and one that allows Databricks SQL by policy runs without the confirm.
- **The query is fixed.** Only the number of days goes in. It needs `SELECT` on
  `system.billing.usage`; without it, the section says Databricks refused.
- **DBUs stay DBUs.** They are never added to Fabric capacity units or Snowflake credits, and never
  turned into money.
- **Kept on this PC.** The last read is kept per workspace, so the section shows it again without
  reading.

## Compare platforms for one workload (Preview)

Below the cost panel, **Compare platforms** shows what one workload costs per run on this PC, on
Fabric, on Databricks and on Snowflake, side by side.

- **You say what counts as the same workload.** A Databricks job counts when you link it to the
  workload. A Snowflake query counts when it carries a query tag that names the workload. Nothing is
  matched by name or guessed.
- **It asks first.** The Databricks per-run DBUs (from `system.billing.usage`, by
  `usage_metadata.job_run_id`) and the Snowflake credits (from `ACCOUNT_USAGE.QUERY_HISTORY`) each run
  one query on a warehouse, so each asks before it runs and follows the connection's execution
  policy. Refresh never reads them; it shows the last read kept on this PC.
- **Measured, estimated and unknown stay apart.** Databricks DBUs are billed, so they are measured.
  Snowflake credits are estimated from execution time and warehouse size, and the card lists the
  assumptions. A figure that wasn't recorded shows as not known, never as zero.
- **Money only under a pricing scenario.** One scenario version holds the Fabric CU hour rate, the
  per-DBU rates by SKU and the per-credit rate. Without one, the cards show native units only.
- **Known limits:** saved pricing scenarios can't be deleted yet, this PC keeps at most 50 (saving
  a new name past that is refused), and saving one with the same name replaces it.

## Databricks Connect (Preview)

PySpark cells can run their `spark` work on a Databricks cluster through Databricks Connect, while
the rest of the cell's Python runs on this PC.

- **Its own environment.** Databricks Connect brings its own PySpark, so it never loads inside
  KratosForge. You install it once per Databricks Runtime line (for example 16.4); KratosForge
  downloads it with pip into a folder of its own and runs each session as a separate process there.
  Opening a session never installs anything.
- **Pinned packages only.** Each supported runtime line (16.4 and 17.3 in this version) has a lock
  file in the app naming every package, its exact version and its hash. pip installs only those
  files, as prebuilt wheels, and refuses any whose hash differs, so a changed or look-alike package
  never installs. Other runtime lines say they aren't supported in this version. Your organization
  can point the download at its own package mirror (`dbconnect_index_url`) or turn installs off
  (`allow_dbconnect_install`) in the [policy file](azure-setup.md).
- **Checked first.** Before anything starts, KratosForge reads the cluster's runtime and checks it
  against the installed client and this PC's Python. KratosForge's Python is 3.12, so clusters on
  Databricks Runtime 16 and later work. 13.3 to 15.4 need Python 3.10 or 3.11, and the check says so.
- **It bills DBUs.** Connecting to a terminated cluster starts it, and a running cluster bills
  Databricks units until it auto-terminates. A session opens only after your confirmation for that
  cluster, or your profile's policy. Closing the session ends the process on this PC, not the cluster.
- **Sign-in** goes to the process as the Databricks SDK's own settings: your CLI profile's name, or
  the workspace address with the CLI's sign-in, or a service principal whose secret is read from its
  reference. Databricks variables already set on this PC are left out. A sign-in through the CLI
  needs the Databricks CLI on PATH; without it the session doesn't start. A service principal's
  secret is removed from the process once the session has signed in, but cells still run with that
  principal's rights in the workspace, so give it only the access the notebook needs.
- **Secrets stay masked.** A value a cell reads with `dbutils.secrets.get` or `getBytes` (through
  `WorkspaceClient().dbutils` or `databricks.sdk.runtime`), or with the SDK's
  `WorkspaceClient().secrets.get_secret` (its base64 `value` and the decoded secret both), shows as
  [REDACTED] in that cell's output and later ones, as in a Databricks notebook. It is masked in the
  engine's log, receipt exports and support bundles too. Values longer than 64 KB, and those after the
  first 1,000, are masked in the cells' output but not in the engine's log and exports. A value read
  another way, such as a direct call to the Databricks REST API, isn't masked.
- **Limits:** Spark Connect has no RDDs or SparkContext. Results show the first rows only, because
  counting them all would run another Spark job. Cancel stops the session's Spark jobs, not plain
  Python. Serverless compute isn't offered yet.

## Fabric Spark (Preview)

Cells can run in an interactive Spark session in your Fabric workspace, on a lakehouse you pick,
through Fabric's Livy API with your own Fabric sign-in. PySpark, Python, Spark SQL and Scala cells
run in the same session, as in a Fabric notebook. A cell is sent again only when Fabric turns it
away as busy (HTTP 429) before accepting it, so it can't run twice; checking on a cell, cancelling it
and closing the session are tried up to four times through throttling, gateway errors and a dropped
connection, within 30 seconds of waiting. **Cancel** cancels the running statement in Fabric, and closing the session ends it.

- **It uses Fabric capacity** for as long as the session is open, including while it sits idle,
  until you close it or Fabric ends it. A session opens only after your confirmation for that
  lakehouse, or your profile's policy, and never when your organization has turned off Fabric runs
  from KratosForge.
- **Limits:** output arrives when the cell finishes; notebookutils and %magics are Fabric notebook
  features a Livy session doesn't fully have; capacity use is in the Fabric Capacity Metrics app, not
  per cell. A cell still running after two hours is cancelled. If the connection stays down mid-cell,
  the cell is cancelled in Fabric. If that cancel, the two-hour limit's cancel, or a **Cancel**
  pressed while the cell is being sent can't get through, the error says the cell may still be
  running, so stop it from the Monitor hub or close the session.

## Switching engines

A notebook has one engine at a time. Switching to another engine starts a new session: cells and
outputs stay, but variables and tables in the old session are not carried over. KratosForge asks
first, with two choices: close the old session, or keep it in the background so switching back
finds it (local engines only; a remote session is never left running).

If a cell can't run on the chosen engine, KratosForge says why and stops. **It never moves the cell
to another engine on its own**, and above all never to a remote one.

## Comparing two engines' answers (engine only, no screen yet)

`engines/compare.py` runs one query on two open sessions, for example DuckDB and SQLite on this PC,
and compares the two results with the same rules, levels and limits as Prove (`verify.py`): key
columns, numeric tolerances, and only counts and a checksum above 5,000,000 rows. Each side can have
its own SQL, so a query and its translation can be checked against each other.

- Only engines with **Whole result** take part. Any other engine is refused before anything runs,
  with the reason.
- The whole result is never cut short. More rows than asked for (1,000,000 by default), or more than
  256 MB, makes that side an error, and nothing is compared.
- If the first engine fails, the second doesn't run.
- A remote engine's result would be copied onto this PC. That never happens on its own: the caller
  asks you first, and approving the session itself doesn't count. Fabric Spark is the only remote
  engine that returns whole results so far, for SQL cells: Spark sends the rows as JSON with its
  schema, and this PC types them back. Timestamps read as the session's time zone shows them.
  Nested types and binary come back as text, and the cell says which columns.
- Both results stay in memory and are gone when the comparison is returned. Nothing is written.

## Remote compute needs your say-so

A remote engine can start compute that is billed. It opens only when:

- you confirm it for that engine and that workspace, cluster or warehouse (the confirmation lasts
  an hour), or
- the connection profile's execution policy allows that engine without asking.

A profile can also forbid remote compute altogether.

## Engine picker (Preview)

With Preview features shown (Settings), **Engine** replaces **Runs on** in the notebook ribbon,
beside **Run all**, which stays the main button. Nothing else in the ribbon moves. With Preview
hidden, Runs on works as before.

- **Badge.** Beside the engine, *This PC* or *Remote* says where cells run; a remote engine also
  says how it bills ("bills DBUs" for Databricks, "uses Fabric capacity" for Fabric).
- **Connection.** For a Databricks engine, **Connection** picks the saved profile connection or
  Databricks CLI profile to use. Only the host and warehouse or cluster id reach the screen; tokens
  stay with the sidecar. The connection's default catalog and schema show beside it, as a label.
- **Engine menu.** Python (this PC) first, then **Same as** the environment, then the other engines
  on this PC (DuckDB, SQLite, Polars), then **Remote**: **Fabric job** (the whole notebook run in
  Fabric, as Run in Fabric did before), Fabric Spark, Databricks SQL warehouse and Databricks
  Connect, each marked Preview. Engines that are
  planned but not built are listed under **More** as information only; they can't be chosen.
  Hover ⓘ for what each engine runs and how it differs from the platform.
- **Remote confirm.** Choosing a remote engine opens a confirm that names the engine, the
  warehouse, cluster or lakehouse, the connection, how it bills, and what the 60-minute grant
  allows. It runs a risk check first: the policy, whether the warehouse or cluster is running and
  its auto-stop, cells that write data, and cells the engine can't run. The check is advice only
  and never blocks; when it can't read something it says "Couldn't run" and why. A profile whose
  policy already allows the engine skips the confirm. Nothing remote starts without one or the
  other, and KratosForge never falls back to remote compute on its own.
- **Switching.** Leaving an engine with a session lists what is lost (its variables) and kept
  (cells and outputs). **Switch and close session** is red; **Keep both** keeps a local session in
  the background. Going back to Python from another engine also closes that engine's session.
- **Cells.** The status line under a cell names the engine that ran it. A cell the engine can't
  run is flagged before anything runs, with the reason and **Run this cell on Python**, which runs
  that one cell in the Python kernel on this PC; the notebook stays on its engine.

The choice lasts while the app is open; it isn't saved in the notebook file yet. Engine sessions
close when the app quits or the notebook switches back to Python, not when its tab closes. Remote
engines have run against fakes only, not a live Fabric tenant or Databricks workspace.

## Usage figures

Every run records what it used, labeled as one of: **measured** on this PC, **billed** by the
platform (with where the bill came from), or **estimated** (with its assumptions). Fabric capacity
unit seconds, Databricks DBUs and Snowflake credits are different units, priced differently:
KratosForge never adds them together or converts one into the other. Comparing money needs your pricing, in Optimize.

## Connection profiles

A profile needs only a name and a kind: **This PC only**, **Microsoft Fabric**, **Azure
Databricks**, **Snowflake**, or **Two or more platforms** (hybrid). Everything else has a sensible
default:

| Part | Default | What it's for |
| --- | --- | --- |
| Connections | The app's own Fabric sign-in | One per platform: Fabric workspace; Databricks workspace address, catalog and schema; Snowflake account, user, role, warehouse, database and schema |
| Default engine | DuckDB on this PC | What a new notebook runs on |
| Environments | Dev, Test, Staging, Prod, all empty | Which workspace, catalog or schema each environment uses, per connection |
| Deploy targets | none | Where each environment deploys, per connection (a Fabric workspace, a Databricks bundle target) |
| Execution policy | Ask before remote compute | Ask, allow listed engines, or never; an optional daily remote-minutes budget |
| Data access | Ask before copying between platforms | Data never moves between Fabric and Databricks on its own |
| Validation | Not checked | The last check of the profile |

The app's current behaviour is the built-in profile **This PC and Fabric**.

### Sign-in: references, never secrets

A profile never holds a password, token or key. It holds a *reference* to one:

| Platform | Ways to sign in |
| --- | --- |
| Fabric | The app's own sign-in (default); a service principal, managed identity or workload identity for automation |
| Databricks | A profile from the Databricks CLI's config file; browser sign-in (OAuth); a service principal (OAuth machine-to-machine) |
| Snowflake | A key pair (the private key file's path, and its passphrase as a reference) and a programmatic access token (as a reference) sign in now (Preview). Browser sign-in through Snowflake's built-in local application and a connection from the Snowflake CLI are kept in the profile but don't sign in yet. |

A service principal's secret is named as `env:NAME` (an environment variable) or `credman:TARGET`
(Windows Credential Manager). KratosForge refuses to save or import a profile with anything that
looks like a token, key or password in it, and it never repeats the value in its error.

In a hybrid profile, each platform keeps its own sign-in, workspaces and deploy targets, and no two
platforms can share a secret.

A Snowflake connection names the account by its identifier (`myorg-myaccount`, or a legacy locator
such as `xy12345.east-us-2.azure`), never by a URL; the address is always
`https://<account>.snowflakecomputing.com`. On Windows a private key file must be a full path on a
drive (`C:\keys\snowflake.p8`): a network share path is refused, so reading the key never reaches
another computer.

### Checking a Snowflake connection (Preview)

A Snowflake connection signed in with a key pair or a programmatic access token can be checked
through Snowflake's SQL API (`snowflake_check`). There's no button for it in the app yet, so for now it is an engine call. A connection imported from the Snowflake CLI is saved as a CLI connection, which the check can't sign in with yet, so set a key pair or a token in the profile instead. The check signs in, then checks each field the
connection sets, and says for each one what's wrong and what to do:

| Field | Checked by | Fails when |
| --- | --- | --- |
| Sign-in | A statement of context functions | The key isn't the one registered on the user (`RSA_PUBLIC_KEY`), the token was refused or revoked, or a network policy blocks this PC |
| Role | `CURRENT_AVAILABLE_ROLES()` | The role isn't granted to you |
| Database | `SHOW DATABASES`, as that role | It doesn't exist, or the role can't see it |
| Schema | `SHOW SCHEMAS` in that database | The same, or its database failed |
| Warehouse | `SHOW WAREHOUSES` | The same. When it's found, its state and size are shown |

The check never names a warehouse, because Snowflake's cloud services answer these statements. So
no warehouse resumes and no warehouse credits are used. A passed check shows the connection works for
metadata as that role, not that queries on the warehouse will. A key-pair token is made on this PC,
lasts under an hour and is never stored. A token Snowflake refuses ends the check. The next check reads the token from its reference again. Running
queries on Snowflake comes in a later release. This has been tested against a fake of the SQL API,
not a live Snowflake account.

### One answer from every connection check (Preview)

The Fabric, Databricks and Snowflake checks each keep their own steps: Fabric's sign-in and
workspace rows from Home's **Ready to work** list, Databricks workspace discovery, and the Snowflake
check above. Each one also answers in the same shape, so every platform says the same four things:

- **Who you are.** The account the check signed in as.
- **Which role or workspace.** The Snowflake role the check ran as, the Databricks workspace, or the
  Fabric workspaces you can see.
- **What you may do.** What the check found you can use, such as the warehouses and catalogs you can
  see.
- **Each problem and its fix.** In the platform's own words, with its code when it gave one (an Entra
  `AADSTS` code, an HTTP status, a Snowflake error code), and the next step to take.

Everything else stays as the platform has it: the Snowflake account, role and warehouse, the
Databricks workspace address, the Fabric tenant. An expired or refused sign-in on any platform names
that platform's reason and what to do, and a result never holds a token or a secret. The engine part
is `fabric_desktop/connection_check.py`. It's tested against fakes of each platform, not against a
live account.

**Settings > Connections** lists every connection you can check: **Your sign-in** (Fabric), then each
Databricks and Snowflake connection in your profiles. **Check** on a row reads who you are and what you
may do. It starts no job, resumes no warehouse and uses no compute. **Last check** shows **Ready**, the
number of problems, or **Couldn't check** when the sign-in was refused, and when it ran. The result
underneath shows **Signed in as**, **Scope** and **You may**, then each problem in the platform's own
words with its fix, such as asking for `USAGE` in Snowflake or `CAN USE` in Databricks. **Check again**
runs it once more. Results stay until KratosForge closes. **Add connection...** goes to
[Add a connection](#connection-profiles-in-settings-preview).

Profiles that use only Fabric and Databricks are still saved in the format older versions of
KratosForge read, so a profile shared with someone who hasn't updated still opens for them. A
profile with Snowflake, or any other mix of platforms, needs this version or later.

### Databricks CLI profiles

If you already use the Databricks CLI, KratosForge reads the profile names and workspace addresses
in `~/.databrickscfg` (or `DATABRICKS_CONFIG_FILE`) so you can pick one. It never reads out tokens or
client secrets. A profile that keeps a personal access token in that file gets a warning, because
`databricks auth login` keeps tokens out of plain text. Only Azure Databricks is supported for now.

### Snowflake CLI connections

If you already use the Snowflake CLI, KratosForge reads its connection names, accounts, users,
roles, warehouses, databases and schemas so you can pick one. It looks where the CLI does:
`SNOWFLAKE_HOME` if it's set (if that folder doesn't exist it finds nothing, as the CLI does), else
`~/.snowflake`, else `%USERPROFILE%\AppData\Local\snowflake`, and `connections.toml` there wins
over the connections in `config.toml`. It never reads out passwords, tokens, private keys or
passphrases. A connection that keeps one in the file gets a warning, and a file it can't read says
only that, never which line was wrong. A connection that signs in with browser single sign-on is
listed but can't be used yet.

### Sharing a profile

Export writes a profile without anything tied to your PC: secret references, the Databricks CLI
profile name, the Snowflake CLI connection name, the private key file's path and the last check are
removed. Whoever imports it adds their own sign-in; the
imported profile says what's missing.

### Switching profiles

Switching closes every open engine session (they may hold data read with the old sign-in). Cells
and outputs stay. A notebook with unsaved changes must be saved or discarded first.

## Adding an engine

Every engine with an adapter must pass the shared contract checks in
`sidecar/tests/engine_conformance.py`, run by `tests/test_engine_conformance.py`. The checks read the
engine's own descriptor and hold the adapter to it: claimed capabilities work, unsupported ones
raise `Unsupported` with a reason, a cell in a language or dialect the engine marks unsupported never
comes back as run, a failing cell is an error output that never repeats a secret, a closed session
refuses cells, two sessions share nothing, a whole result comes back only from an engine that
claims it and only when asked, and a remote engine contacts nothing before it has an
authorization. Remote engines run against the same fakes as their own tests, so the checks never
reach a workspace.

A new adapter adds a harness there: how to open a session (against a fake for a remote engine), a
cell that runs, a cell that fails, and cells it refuses. The run fails until every engine with an
adapter has one.

## Not yet

- Settings > Connections adds CLI-based connections only: service principals and the other sign-in
  methods are set in the profile file for now, and the profile in use isn't switched from Settings yet.
- Snowflake: Snowflake SQL and Snowpark Connect are listed so the plan is visible, but neither runs a cell yet.
  Snowflake SQL and Snowpark Connect will run on your Snowflake warehouse and use credits, so they
  will ask first, as every remote engine does. Snowpark on this PC runs cells simulated by Snowflake's
  local testing framework (Preview, above).
- Databricks SQL warehouses sign in through the Databricks CLI or a service principal and run SQL
  through the Statement Execution API, tested against fakes only. Workspace discovery and Databricks
  Connect stay Preview until tested against a live workspace.
- Databricks Connect will run in its own Python environment: it ships its own PySpark, which would
  otherwise change what `spark` means in every local notebook. Its version is checked before
  anything starts (Databricks Runtime 16.4 or later, or serverless, for this app's Python 3.12).
