# Spark on this PC

In a notebook on this PC, `spark` is DuckDB's PySpark-compatible API wired to the attached lakehouse ([notebooks](notebooks.md#fabric-notebook-code-on-this-pc)). There is no Spark cluster: everything runs on this PC, and when the notebook runs in Fabric the same code runs on Fabric's real Spark. This page lists what of PySpark 3.5's API works here, so you know before you run.

## Settings: `spark.conf`

`spark.conf.set`, `get`, `unset`, `getAll` and `isModifiable` work, and so does `SparkSession.builder.config(...)`. Every key you set is kept and returned, so a notebook that sets Fabric settings still runs here:

- **Applied on this PC:** `spark.sql.session.timeZone` (UTC unless you set it), `spark.sql.sources.partitionOverwriteMode` and `spark.app.name`.
- **Kept, take effect in Fabric:** everything else, such as `spark.sql.shuffle.partitions`, `spark.sql.parquet.vorder.default`, `spark.microsoft.delta.optimizeWrite.enabled`, `spark.sql.ansi.enabled` and executor or driver settings. Known keys return Fabric's defaults until you set them.

`spark.conf.explain()` prints each setting and whether it applies here. `spark.conf.get` of a key that isn't set and has no default stops with a message, as in Spark; pass a default to avoid it.

## Memory and spilling

When the session starts, its DuckDB connection gets a memory limit from the memory this PC has free. It's half of the smaller of 80% of the PC's memory and three quarters of what is free. A query bigger than that spills to a folder in this PC's temp folder (`kratosforge-local\spark-<process>-<n>`, or `KratosForge\Temp` in your profile when the temp folder is in OneDrive), never to the notebook's folder. DuckDB removes the folder when the session closes; one a killed notebook left is removed when the next session starts. `toPandas()`, `collect()` and pandas UDFs hold their whole result in memory and don't spill.

## `spark.sparkContext`

`version` and `spark.version` say 3.5.0, the PySpark API this follows. `applicationId`, `defaultParallelism` (this PC's processors), `startTime`, `sparkUser()`, `getConf()`, `setLogLevel`, `setJobDescription`, `setJobGroup` and local properties work; `uiWebUrl` is None because there's no Spark UI. RDDs (`parallelize`, `textFile`, `broadcast`, `accumulator`) run in Fabric.

## Python UDFs

`F.udf` (as a call, `@udf`, `@udf("int")` or `@udf(returnType=IntegerType())`), `F.pandas_udf`
(a Series for each argument, returning a Series as long; also the `Iterator[pd.Series]` form),
`spark.udf.register(name, f, returnType)` and `F.call_udf(name, ...)` run on this PC, in the
notebook's own process. A registered UDF can be called by its name in `spark.sql` and `%%sql`. As in
Spark, the declared return type (default `string`) is the column's type, a null goes in as `None`, a
struct goes in as a `Row`, a returned value that doesn't fit the type comes out null, and an exception
in the function fails the query. The result column is named as in Spark, such as `clean(email)`.
A `pandas_udf`'s numbers convert as Spark's Arrow path does: a null beside numbers keeps the other rows, and a
fraction returned for a whole-number type is cut, and text returned for a number type stops the query.
`asNondeterministic()` makes it run for every row. A grouped-aggregate `pandas_udf` (Series to one
value), Java UDFs and UDTFs run in Fabric. Registered UDFs are forgotten when the session restarts.
A name SQL already has as a function (`lower`, `nvl`, `date_add`...) is refused by `spark.udf.register`,
since SQL here would call that function, not the UDF: register it under another name. Spark 2's
`PandasUDFType.SCALAR` and `SCALAR_ITER` are taken as the second argument of `pandas_udf`; `GROUPED_MAP`
points to `applyInPandas`.

## Python over batches and groups

`mapInPandas(func, schema)` and `mapInArrow(func, schema)` hand `func` the DataFrame's rows as pandas
DataFrames or pyarrow RecordBatches, `spark.sql.execution.arrow.maxRecordsPerBatch` rows at a time
(10,000 unless set), and make a DataFrame of what it yields with the schema given (a `StructType` or a
DDL string); columns are matched by name when all are there, else by position.
`groupBy(...).applyInPandas(func, schema)` calls `func(pdf)` or `func(key, pdf)` once per group; here it
groups by column names, so add an expression as a column with `withColumn` first.
`foreach(f)` calls `f` with each `Row`, and `foreachPartition(f)` calls it once with every row, since one
PC is one partition. They run in the notebook's process, and the output is held in memory before it
becomes a DataFrame, so a function that turns a large table into a larger one needs the memory for it.

## Functions from `pyspark.sql.functions`

Each of these `F.` functions runs the Spark SQL function of the same name, as a `spark.sql` cell on this PC does
(WR-1051), so each gives Spark's values, types and column names, checked against Apache Spark 3.5.3 and 4.0.1:
`create_map`, `named_struct`, `map_keys`, `map_values`, `map_entries`, `map_from_arrays`, `map_from_entries`,
`map_contains_key`, `str_to_map`, `array_except`, `typeof`, `make_date`, `make_timestamp_ntz`,
`date_from_unix_date`, `dateadd`, `to_unix_timestamp`, `current_timezone`, `try_add`, `try_subtract`,
`try_multiply`, `try_divide`, `try_sum`, `try_avg`, `try_element_at`, `try_to_number`, `to_number`, `to_char`,
`to_varchar`, `position`, `replace`, `overlay`, `regexp_instr`, `elt`, `url_encode`, `url_decode`, `sha`, `decode`,
`soundex`, `rlike`, `parse_url`, `json_array_length`, `json_object_keys`, `pmod`, `hypot`, `acosh`, `asinh`, `atanh`,
`cosh`, `sinh`, `tanh`, `sec`, `csc`, `expm1`, `rint`, `toDegrees`, `toRadians`, `negate`, `bitwise_not`,
`bitwiseNOT`, `bit_count`, `bit_get`, `getbit`, `bit_length`, `width_bucket`, `approx_percentile` and the
`regr_` aggregates. A column argument takes a Column or a column name, as in PySpark; give a value with
`F.lit(...)`. `xpath` and its typed forms, `reflect` and `java_method` stop with the reason their SQL function
gives on this PC. A window or aggregate argument that a function reads more than once (`hypot(c, c)`,
`width_bucket`) is written out at each place, so nesting such calls a few levels deep stops by name. Add the
inner column first with `withColumn`, then pass its name.

`from_json`, `schema_of_json`, `from_csv` and `schema_of_csv` run the same way (WR-1052). A schema can be a
`DataType` such as `StructType`, DDL text such as `'a INT, b STRING'`, or a Column (`from_csv` takes no
`DataType`, as in PySpark, so write its schema as DDL text). Options are a dict, as in
PySpark: `from_json` takes the options its SQL function takes, and `from_csv` reads `sep` (or `delimiter`, one
character) and mode `PERMISSIVE`. It stops on any other `from_csv` option by name, in SQL too. `schema_of_csv`
stops, since this PC doesn't infer a CSV schema the way Spark does, so write the schema out for `from_csv`.

The higher-order functions take a Python lambda, as in PySpark (WR-1053): `transform` (with the element's
0-based position as an optional second argument), `filter`, `exists`, `forall`, `aggregate` and `reduce` (with
an optional finish function), `zip_with`, `transform_keys`, `transform_values`, `map_filter`, `map_zip_with`, and
`array_sort` with a comparator. The lambda is built from Column methods and `F` functions, and it can use other
columns of the row. A struct field read in the lambda (`lambda r: r.price`) gives Spark's values, but its column
name shows the field as `[price]`, where Spark writes `.price`. Give the column a name with `.alias(...)` if
that matters.

More functions run the same way (WR-1054): `timestamp_seconds`, `timestamp_millis`, `timestamp_micros`,
`make_timestamp`, `make_timestamp_ltz`, `make_dt_interval`, `nth_value`, `first_value`, `last_value`,
`convert_timezone`, `to_binary`, `try_to_binary`, `mask`, `try_mod`, `nullifzero`, `dayname`, `monthname`,
`try_url_decode`, `try_parse_url`, `timestamp_add`, `timestamp_diff`, `string_agg`, `listagg` and the
`current_` functions. `nth_value(..., ignoreNulls=True)` stops and points to the SQL form,
`F.expr("nth_value(col, n) IGNORE NULLS")`. Spark SQL gets the same fixes. `listagg` and `string_agg` with
no delimiter join with nothing, as Spark 4.0 does. `to_binary` of one argument reads hex. `convert_timezone` of
two arguments converts from the session time zone. `dayname` and `monthname` give Spark's short names, such as
`Tue` and `Jan`.

## DataFrame methods

`freqItems` (and `df.stat.freqItems`) lists, for each column, the values in at least `support` of the
rows (1% by default); it is exact here, where Spark's may list extra values. `inputFiles` names the files
a read scans (a Delta table's data files, a folder's files). `to(schema)` picks and casts columns by name
to a schema. `withMetadata` keeps a column's metadata on the DataFrame, shown in `df.schema`.
`writeTo(table)` with `create`, `replace`, `createOrReplace` and `append` writes through the same table
writer as `saveAsTable`; `overwrite(condition)` and `overwritePartitions` run in Fabric.

Calls that only change how Spark spreads or keeps work across a cluster (`repartition`, `coalesce`, `persist`, `cache`, `checkpoint`, `hint`) are accepted and do nothing, since everything runs in one process here. `spark.catalog` answers about temp views and the attached lakehouse: `tableExists`, `listColumns` (which marks a lakehouse table's partition columns, from its Delta log), `currentDatabase` (the lakehouse's name; refused for a lakehouse with schemas or no lakehouse) and `setCurrentDatabase`. `listTables` lists the attached lakehouse's tables (by schema for a lakehouse with schemas), this session's temp views and, for `global_temp`, its global temp views; `listDatabases` lists the lakehouse's schemas (or the lakehouse itself without schemas); `listCatalogs` gives `spark_catalog`; and `listFunctions` lists Spark's built-in functions and this session's Python UDFs. Each takes Spark's `pattern` (`*` and `|`), and none lists DuckDB's own objects. `spark.sql` takes parameters as PySpark 3.5 does: `args` binds `:name` markers (a dict) or `?` markers (a list) as typed values that can't change the query, and keyword arguments fill `{name}` fields, with a DataFrame read through a temporary view, a plain column by its name and text as a quoted string. In SQL, `current_catalog()` is `spark_catalog` and `current_timezone()` is the session's `spark.sql.session.timeZone`, as in Fabric. `current_database()` and `current_schema()` are refused by name, since a SQL cell here would name DuckDB's own database; use `spark.catalog.currentDatabase()`. The tables below are generated from the code (`spark_api.coverage_markdown()`), and a test fails if they fall out of step.

`spark.createDataFrame` takes a list of column names, a `StructType` or a DDL string such as
`"id int NOT NULL, name string, tags array<int>, address struct<city:string, zip:string>"`. A `NOT NULL` field
refuses a row with a null there, as Spark does (also inside structs, and for array elements or map values a `StructType` declares
non-nullable, with PySpark's
`[FIELD_NOT_NULLABLE_WITH_NAME]` error; `verifySchema=False` skips the check); a column `COMMENT` is accepted and left out, since it belongs to a
table's catalog. `df.schema` shows every field as nullable on this PC. A `NaN` in the data stays `NaN`, as in Spark (inside an array or struct it
becomes NULL with the DuckDB this app ships), and `F.isnan` of a NULL is false. `F.lit(float("nan"))` and `double('NaN')` are `NaN`, and
`NaN` equals itself and sorts above every number, as in Spark. `spark.read.csv` splits on a comma unless `sep` or `delimiter` says
otherwise, and a file read without a header names its columns `_c0`, `_c1` and so on, as Spark does. `extract` and `date_part`
read a text column as a timestamp, giving NULL where the text isn't one.

`sample`, `dropna` and `unpivot` check their arguments as Spark does: a fraction outside 0 to 1, a `how`
other than `any` or `all`, and an empty list of value columns are errors rather than quietly clamped or widened.
`na.fill`, `na.drop`, `na.replace` and `describe` name a column that isn't there with Spark's
`[UNRESOLVED_COLUMN]` error instead of skipping it, and `replace` refuses lists of different lengths.
`agg` takes Spark's `{column: function}` form after `groupBy` and `pivot` too, and names the result as Spark does
(`avg(x)` for `"mean"`, `count(1)` for `{"*": "count"}`).
`drop` and `withColumnRenamed` match names ignoring case and skip a column that isn't there, as Spark does, and
`dropDuplicates` names a missing column with `[UNRESOLVED_COLUMN]`. Dropping every column is an error here: Spark keeps a frame with no columns,
which DuckDB can't hold. `drop` also takes `F.col("ID")` for `id`. `summary` takes statistics, not columns, and
adds the quartiles (`25%`, `50%`, `75%`) as Spark does; describe a few columns with `describe`.
`substring` counts position 0 as 1 and `concat` is NULL when any input is NULL, as in Spark, in
`F.substring`, `F.concat`, `selectExpr` and `spark.sql` alike. `initcap` lower-cases the rest of each word, as Spark does
(`hELLO` becomes `Hello`). `unix_timestamp` takes a date or timestamp as well as text, reads it in the session
time zone, and is NULL for text that doesn't match the format, as in Spark. Its format reads fractions of a second (`SSS`)
and quoted text such as `'T'` and `'Z'`; a pattern letter this PC can't read is an error rather than a NULL.
A pattern without a year reads its date from 1970-01-01, as Spark does. Quoted text that repeats a pattern letter (`'yyyy'`)
isn't read back as written, so such a pattern gives NULL; keep quoted text to words such as `'T'`, `'Z'` or `'at'`.
`groupBy()` with no columns aggregates the whole frame, and `first` and `last` with `ignorenulls=True` (or
`first(x, true)` in SQL, in a window too) skip NULLs, as in Spark. `slice(arr, start, length)` takes a length and counts a
negative start from the end, and `add_months` returns a date, as in Spark. `slice` refuses index 0 and a negative
length with Spark's error, and `add_months` reads text as a date (text that isn't a date gives NULL).
`element_at` refuses an array's index 0, and `months_between` counts the time of day in whole seconds and rounds to 8 digits
(unless `roundOff` is false), as in Spark. An empty `struct<>` isn't supported here,
since DuckDB can't store a struct with no fields; give it at least one. `NOT NULL` on a field inside a struct
is accepted in SQL but not checked, since DuckDB has no such constraint. In SQL, a selected `add_months`,
`months_between`, `substring` or `slice` without an alias gets a short name close to Spark's, such as
`add_months(d, 1)`; Spark's names differ for literals (it drops their quotes) and add defaults such as
`months_between`'s `roundOff`.

These `F` functions work as in Spark, with Spark's names, types and NULLs: `bool_and`, `every`, `bool_or`, `some`,
`count_if`, `bit_and`, `bit_or` and `bit_xor`; `log` (one argument is the natural logarithm), `ln`, `log2`, `log10`
and `log1p`, NULL at or below zero where DuckDB's would stop the cell; `pow` and `power` (a double), `factorial`
(NULL below 0 or above 20) and `bin`; `locate`, `substring_index`, `translate`, `char_length` and
`character_length`; and `split` with a `limit` (at most that many parts, the last holding the rest).
`rand(seed)` and `randn(seed)` give the same numbers each run for a seed, also in `filter`, but not the
numbers Spark gives, which depend on how Spark splits the data.

`format_string` and `printf` follow Java's formatter, as Spark does, in `F`, `selectExpr` and `spark.sql`:
a NULL argument prints as `null` (`false` for `%b`), `%x` and `%o` print a negative number as its two's
complement, `%f` rounds half up, and a double prints as Java writes it (`1.0E20`). `%d` of a double is an
error, as in Spark. `%g`, `%c`, `%h`, `%t` and the `#`, `(` and `<` flags stop the cell with a message instead
of printing something else. `conv` rewrites a number between bases as Spark's does. `selectExpr` and
`F.expr` read Spark SQL as `spark.sql` does and name a column as Spark does, such as `(id + 1)`.

`crosstab` (also `df.stat.crosstab`) counts each pair of values as Spark does: values written as Java writes them,
`null` for NULL, and the columns in sorted order. `colRegex` matches whole column names, ignoring case, with a
regex that reads Java's syntax. `toJSON` gives each row's JSON text, leaving out a row's or a struct's NULL fields
(a map keeps them), with `collect`, `first`, `take` and `count`; Spark returns an RDD, which this PC doesn't have.
`sampleBy` keeps each key's share of rows; a seed gives the same rows each time here, not the rows Spark picks.
A timestamp in `toJSON` is written as UTC (`...Z`), as Spark writes it in a UTC session.

`describe` and `summary` give each value as Spark writes it as text, with `stddev` to Spark's last digit (Spark's
running update over the rows in order), and the mean and stddev of a text column taken as numbers. With no column
named, `groupBy(...).max()`, `min()`, `sum()`, `avg()` and `mean()` take every number column, grouping ones too, and a
column that isn't a number is an error, as in Spark; the sum of whole numbers is a `bigint`. `printSchema` uses Spark's
type names (`long`, `integer`, `short`, `byte`) and shows a nested type one part per line, down to the level given.
`randomSplit` checks the weights as Spark does; its parts never overlap and together hold every row, and a seed gives
the same split each time, but not the rows Spark picks (Spark's depend on its partitions).

`spark.createDataFrame(rows)` with no types given infers the schema as PySpark does: a tuple, `Row` or namedtuple
inside a row is a struct (fields `_1`, `_2`, ... when it has no names), a dict inside a row is a map, a dict row's
keys come in sorted order, unnamed columns are `_1`, `_2`, ..., an int is a `bigint` and a `Decimal` a
`decimal(38,18)`. Every row's types are merged, and, as in Spark, types that can't merge (`1` and `2.5` in one
column) or a column with only NULLs is an error. Rows holding a `datetime` still take DuckDB's own inference
(columns `col0`, `col1`). A dict whose values don't share one type (`{"a": 1, "b": 2.5}`) is refused with
`CANNOT_INFER_TYPE_FOR_FIELD`; Spark refuses it too, with a field-type error. A struct's field is named `r.b` whether you write `r.getField("b")`, `r.b` or `r["b"]`,
and a map's key `m[k]`, as in Spark.

`url_decode` and `url_encode` in Spark SQL work as Spark's (Java's): `+` decodes to a space, a `%` that doesn't start
two hex digits is Spark's `CANNOT_DECODE_URL` error, and encoding keeps only `A-Z a-z 0-9 . - * _` (a space is `+`).
Decoding to bytes that aren't UTF-8 is refused by name, since Spark puts U+FFFD in their place. A quote or backslash in
a map key, a struct field name or an unpivoted column's name is read as written.

`withField` and `dropFields` edit a struct column as Spark's do: a field added, replaced or dropped, also in a nested
struct (`"e.f"`), a field matched whatever its case, a NULL struct left NULL, and the column named
`update_fields(a, ...)`. The fields a struct has are read from the frame, so an edited struct works as a whole column of
`select`, `withColumn` or `withColumns`, or as its field (`.c`); inside another function or a filter it's refused by
name: select it first and use it from there.

A column of `spark.sql`, `selectExpr` or `F.expr` without `AS` is named as Spark names it: a function as it was
called with the arguments Spark fills in (`char_length(s)`, `locate(b, s, 1)`, `split(s, [.], -1)`), text constants
without their quotes (`upper(a)`), each operator in parentheses (`(i + 1)`, `(NOT (i = 1))`), a column cast to a
type after the column (`cast(i AS string)` is `i`), and a window with its frame in full
(`row_number() OVER (ORDER BY i ASC NULLS FIRST ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)`), so
`df["upper(a)"]` finds the column it finds in Fabric. A few spellings keep this PC's own name: `+i`, a quoted text
written in two pieces (`'it''s'`), `assert_true`, and generators that make several columns (`posexplode`, `inline`,
`stack`, `json_tuple`). `split` with a limit, `replace` with two arguments and `btrim` work in Spark SQL as in
Spark; `base64` takes text or binary, and any other type is refused by name.

Temp views work as in Spark: `createTempView` refuses a name a view already has (whatever its case) or one with a dot,
`spark.catalog.dropTempView` and `dropGlobalTempView` say whether they dropped one, and a global temp view
(`createGlobalTempView`) is read as `global_temp.name` in `spark.sql` and `spark.table`. Text functions take numbers,
booleans and dates as Spark's implicit cast writes them: `upper(14)` is `'14'` and a double reads as Java writes it
(`1.0E20`), in the DataFrame API and Spark SQL; a binary, array, map, struct or interval argument is refused by name.
`spark.createDataFrame(["a"], "string")`, or with a type such as `IntegerType()`, makes one column named `value`.

`drop` works as Spark's: a name drops every column called that (`drop("a.b.c")` drops the column named `a.b.c`), and a
column drops that column, so after `df.join(df2, df.id == df2.id)`, `drop(df2.id)` keeps df's `id`. `col("id")` that
two columns answer to is Spark's `AMBIGUOUS_REFERENCE` error. Once the joined frame is selected or changed, this PC no
longer knows which DataFrame a column came from: `drop(df2.id)` drops the one `id` there is, and with two it's refused
by name. A join with no condition (`df.join(df2)`) pairs every row with every row, and `how="cross"` is an inner join.
A join on names (`df.join(df2, "id")`) keeps the left side's column order, where Spark puts the keys first: select the
columns by name rather than by position.

`select("a.*")` and `select(col("a.*"))` give every column of the DataFrame aliased `a` (after
`df.alias("a").join(df2.alias("b"), ...)`), and `select("s.*")` every field of struct `s` (also a nested one,
`s.i.*`), as in Spark. A star that names neither is Spark's `CANNOT_RESOLVE_STAR_EXPAND` error, and one on a column
that isn't a struct is Spark's "Can only star expand struct data types" error. After a select, the result no longer knows its columns'
aliases, so `a.id` works within the select but not in a later `sort` or `filter`: use the column's name there.

`persist(StorageLevel.DISK_ONLY)`, `cache()` and `unpersist()` record the level and `df.storageLevel` reads it back,
printed as Spark prints it; `from pyspark.storagelevel import StorageLevel` has Spark's levels. One PC has no executors
to keep blocks on, so the level is only recorded: `cache()` runs the query once, as before, and `persist` keeps nothing.
`sameSemantics` says two DataFrames are the same when their plans are, apart from the names of the output columns, as
Spark's does; like Spark's it can say False for two that give the same rows (two `createDataFrame` calls with the same
data). `semanticHash()` is this PC's own number for that plan, not the one Spark gives. `df.observe(Observation(),
...)` works and `observation.get` gives each metric over every row of the observed DataFrame: it runs one aggregate
query the first time it's read, where Spark computes it during the first action. `observe` with a name and
`spark.streams` (listeners, the query manager) are refused by name: they run in Fabric.

### DataFrame: 98 of 102

| Method | On this PC |
| --- | --- |
| `agg` | Works |
| `alias` | Works |
| `approxQuantile` | Works |
| `cache` | Accepted, does nothing on one PC |
| `checkpoint` | Accepted, does nothing on one PC |
| `coalesce` | Accepted, does nothing on one PC |
| `colRegex` | Works |
| `collect` | Works |
| `columns` | Works |
| `corr` | Works |
| `count` | Works |
| `cov` | Works |
| `createGlobalTempView` | Works |
| `createOrReplaceGlobalTempView` | Works |
| `createOrReplaceTempView` | Works |
| `createTempView` | Works |
| `crossJoin` | Works |
| `crosstab` | Works |
| `cube` | Works |
| `describe` | Works |
| `distinct` | Works |
| `drop` | Works |
| `dropDuplicates` | Works |
| `dropDuplicatesWithinWatermark` | Runs in Fabric: streaming runs in Fabric |
| `dropna` | Works |
| `dtypes` | Works |
| `exceptAll` | Works |
| `explain` | Works |
| `fillna` | Works |
| `filter` | Works |
| `first` | Works |
| `foreach` | Works |
| `foreachPartition` | Works |
| `freqItems` | Works |
| `groupBy` | Works |
| `groupby` | Works |
| `head` | Works |
| `hint` | Accepted, does nothing on one PC |
| `inputFiles` | Works |
| `intersect` | Works |
| `intersectAll` | Works |
| `isEmpty` | Works |
| `isLocal` | Works |
| `isStreaming` | Works |
| `join` | Works |
| `limit` | Works |
| `localCheckpoint` | Accepted, does nothing on one PC |
| `mapInArrow` | Works |
| `mapInPandas` | Works |
| `melt` | Works |
| `na` | Works |
| `observe` | Works |
| `offset` | Works |
| `orderBy` | Works |
| `pandas_api` | Runs in Fabric: pandas-on-Spark runs in Fabric; use toPandas() |
| `persist` | Accepted, does nothing on one PC |
| `printSchema` | Works |
| `randomSplit` | Works |
| `rdd` | Runs in Fabric: RDDs run in Fabric |
| `registerTempTable` | Works |
| `repartition` | Accepted, does nothing on one PC |
| `repartitionByRange` | Accepted, does nothing on one PC |
| `replace` | Works |
| `rollup` | Works |
| `sameSemantics` | Works |
| `sample` | Works |
| `sampleBy` | Works |
| `schema` | Works |
| `select` | Works |
| `selectExpr` | Works |
| `semanticHash` | Works |
| `show` | Works |
| `sort` | Works |
| `sortWithinPartitions` | Works |
| `sparkSession` | Works |
| `stat` | Works |
| `storageLevel` | Works |
| `subtract` | Works |
| `summary` | Works |
| `tail` | Works |
| `take` | Works |
| `to` | Works |
| `toDF` | Works |
| `toJSON` | Works |
| `toLocalIterator` | Works |
| `toPandas` | Works |
| `transform` | Works |
| `union` | Works |
| `unionAll` | Works |
| `unionByName` | Works |
| `unpersist` | Accepted, does nothing on one PC |
| `unpivot` | Works |
| `where` | Works |
| `withColumn` | Works |
| `withColumnRenamed` | Works |
| `withColumns` | Works |
| `withColumnsRenamed` | Works |
| `withMetadata` | Works |
| `withWatermark` | Runs in Fabric: streaming runs in Fabric |
| `write` | Works |
| `writeStream` | Works |
| `writeTo` | Works |

### SparkSession: 15 of 17

| Method | On this PC |
| --- | --- |
| `builder` | Works |
| `catalog` | Works |
| `conf` | Works |
| `createDataFrame` | Works |
| `getActiveSession` | Works |
| `newSession` | Works |
| `range` | Works |
| `read` | Works |
| `readStream` | Works |
| `sparkContext` | Works |
| `sql` | Works |
| `stop` | Works |
| `streams` | Runs in Fabric: streaming runs in Fabric |
| `table` | Works |
| `udf` | Works |
| `udtf` | Runs in Fabric: Python UDTFs run in Fabric |
| `version` | Works |


## Not on this PC

**Runs on** knows what this PC's Spark refuses, from the same list the run uses, so a notebook that uses any of it shows as running in Fabric only before you run it ([where a notebook runs](notebooks.md#where-a-notebook-runs)).

RDDs, Java UDFs, UDTFs, pandas-on-Spark, continuous and Kafka or Event Hubs streams ([streaming on this PC](notebooks.md#fabric-notebook-code-on-this-pc) runs as availableNow), Scala and R run in Fabric. A notebook that uses them can still be edited here and run with **Runs on: Fabric** ([where a notebook runs](notebooks.md#where-a-notebook-runs)).
