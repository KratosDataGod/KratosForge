# Local files to bronze: schema and provenance

**Give the schema.** When Spark guesses a CSV's types, a store code `007` becomes the number `7` and an
amount becomes a floating-point number. Bronze should hold the source's values faithfully, so pass a
schema: a `StructType` with one `StructField(name, type)` per column, in the file's order. With a
schema, Spark doesn't use the header to name columns, so still say `header` is `true` or the header
line is read as a row.

**Provenance columns.** Bronze rows should say where they came from. Common ones:

- the source system and the run that loaded the row, often passed to the job as parameters;
- the file the row came from. On Databricks, the hidden `_metadata` column gives
  `_metadata.file_name`, `_metadata.file_path` and `_metadata.file_modification_time`, in a batch read
  and with Auto Loader. This PC's stream doesn't have `_metadata`, so this exercise uses the run
  context only.

Never type a run's values into the code. Read them from the run, so tomorrow's rows say tomorrow.

**Load each file once.** `spark.readStream` over a folder with `trigger(availableNow=True)` takes every
file it hasn't taken yet, writes it and stops. Its checkpoint folder remembers which files it took. Keep
that folder the same on every run; a new one starts from scratch and loads every file again. On
Databricks, Auto Loader (`format("cloudFiles")`) is the usual way to do this at scale.

On this PC, `spark` is DuckDB's PySpark-compatible API, not Apache Spark, and every stream runs as
availableNow. Your code is checked on the exercise files, again with a run context you haven't seen,
and by running it a second time.
