# Using Forge Blocks

A Forge Block is a reusable engineering step, such as "check required fields" or "generate a hash key",
that you configure and KratosForge turns into ordinary notebook code. The code is yours: read it, change
it, run it in KratosForge, in a plain Python process, in Microsoft Fabric, Databricks or Snowflake, wherever
its engine runs.
No KratosForge package is needed to run it.

Forge Blocks are in **Preview**. There's no notebook panel yet, because it needs an approved design. Today you
use them from the command line. Nothing here reaches Fabric or Databricks.

## The first blocks

| Block | What it does |
| --- | --- |
| `quality.required_fields` | Moves rows missing a required value to a rejected table with the reason; stops when too many fail |
| `quality.accepted_values` | Checks a column only holds values from your list |
| `quality.unique_key` | Checks a key is unique, and rejects every row of a repeated key |
| `quality.outliers` | Flags values more than a chosen number of standard deviations from the average |
| `cleansing.deduplicate` | Keeps the latest (or earliest) row per key, and stops on ties by default |
| `cleansing.standardize_text` | Trims, collapses spaces, changes case, blank to missing |
| `keys.hash_key` | A SHA-256 hash key from one or more columns, the same on every engine |
| `incremental.watermark_filter` | Only rows changed since the last watermark, and proposes the next one without saving it |
| `operations.row_count_reconcile` | Compares rows read with rows written plus rejected |
| `cleansing.map_values` | Recodes a text column from a list of codes, and keeps, blanks or stops on codes not in the list |
| `cleansing.fill_missing` | Fills missing values in number or text columns with one value, and counts what it filled |
| `cleansing.parse_numbers` | Reads numbers from text such as 1,234.50 or 1.234,50 with one strict rule, and lists what it couldn't read |
| `cleansing.parse_dates` | Reads dates in a named format such as day/month/year, and refuses dates that don't exist |
| `cleansing.null_if` | Turns placeholders such as N/A, NULL or a dash into real missing values in text columns |
| `transformation.rename_columns` | Renames columns in one step, and refuses a rename that clashes |
| `transformation.align_schema` | Puts columns in a target order, adds or refuses missing ones, drops or refuses extras |
| `transformation.aggregate` | Groups rows and adds counts, sums, averages, minimums and maximums. A sum of nothing is missing |
| `transformation.join` | Joins two tables on same-named keys, and stops before a repeated right key multiplies rows |
| `transformation.rank` | Ranks rows, within groups if you like. Ties share a rank, and missing values get none |
| `transformation.running_total` | A running total in date order, within groups if you like. Rows that tie share a total |
| `transformation.pivot` | Turns listed values of one column into columns, summarizing a measure in each |
| `transformation.unpivot` | Turns columns such as months into rows of name and value, keeping missing values |
| `transformation.previous_value` | The value from an earlier or later row, within groups if you like. Stops when the order has ties |
| `transformation.date_parts` | Year, quarter, month, day, ISO weekday, day of year and ISO week of a date |
| `transformation.concat_columns` | Joins text or whole-number columns into one with a separator, skipping missing parts |
| `transformation.select_columns` | Keeps the listed columns in order, or drops them, and stops when one is missing |
| `transformation.filter_rows` | Keeps rows where a column equals, differs from, is above or below a value, or is missing or present, and counts what it dropped |
| `transformation.union_frames` | Stacks two tables by column name, stops or fills when columns differ, and can label each row's source |
| `transformation.split_column` | Splits text at a separator into a set number of new columns. Extra parts stay in the last one |
| `transformation.explode_text` | Turns text such as red;blue;green into one row per value, with an optional position column |
| `transformation.moving_average` | The average over the last few rows in date order, within groups if you like |
| `transformation.percent_of_total` | Each row's share of its group's total, as a fraction or a percent. A zero total gives missing |
| `transformation.bucketize` | Puts numbers into labeled ranges from boundaries you list. Each range includes its lower boundary |
| `cleansing.cast_types` | Changes columns to text, whole numbers, decimals, yes/no, dates or timestamps with one strict rule, and stops or counts what doesn't convert |
| `transformation.coalesce_columns` | The first value that isn't missing across columns you list, with an optional default |
| `transformation.extract_json` | Reads named top-level keys from JSON text into new columns. Missing keys and invalid JSON give missing values |

Each block has Polars, DuckDB and PySpark versions.

## From the command line

```
fabric-desktop blocks list                               # every block and where it is verified
fabric-desktop blocks list --search duplicate
fabric-desktop blocks show quality.required_fields       # parameters, outputs, limits, compatibility
fabric-desktop blocks matrix                             # each block on This PC, Fabric, Databricks, Snowflake
fabric-desktop blocks generate quality.required_fields --engine polars \
    --config '{"source": "customers", "columns": ["customer_id", "email"], "max_failure_pct": 5}'
fabric-desktop blocks verify quality.required_fields     # run its tests on this PC
fabric-desktop blocks save keys.hash_key --engine duckdb --config '{"columns": ["customer_id"]}' \
    --name "Customer hash key" --folder path/to/repo/forge-library
fabric-desktop blocks library path/to/repo/forge-library
```

`--config` takes JSON, or `@file.json`. A configuration with any problem writes no code and lists every
problem. The first line of generated code is a comment naming the block, version, engine and settings,
so the block can be reopened later; delete it if you don't want that link.

## What "verified" means

Each block shows a status per place it can run:

- **verified**: its tests ran green there and the run is recorded (Polars and DuckDB on this PC are checked
  on every change; Apache Spark 4.1 was run on a PC with Spark installed).
- **partial**: a recorded run passed there with a stated difference, such as a time zone setting. Until a run is
  recorded, the place stays unverified, and its note says what difference to expect.
- **unverified**: expected to run, not yet run there. Fabric, Databricks and Snowflake are unverified until a
  live test run is recorded.
- **unsupported**: known not to work there.

## Where each block runs

KratosForge helps you build, test and run a step on your PC, and carry the same code to the platform your team
uses. `fabric-desktop blocks matrix` shows every block on four platforms, and `blocks matrix BLOCK` lists
each runtime with its note.

| Platform | Polars or DuckDB code | PySpark code |
| --- | --- | --- |
| This PC | Runs in KratosForge or any Python | Runs where Apache Spark is installed |
| Microsoft Fabric | Fabric Python notebook | Fabric Spark (Runtime 2.0) |
| Databricks | Python notebook, after `%pip install` of the engine | Classic or serverless compute |
| Snowflake | Snowflake Notebook on Container Runtime, after `pip install` of the engine (an admin attaches an external access integration so the notebook can reach the package index) | Snowpark Connect for Apache Spark (check its list of supported PySpark APIs) |

A platform's status is the best status of its runtimes, and each engine's status is listed beside it. A
runtime a block doesn't name is still shown, as unverified, so no platform is left blank. Nothing in the
matrix claims a cloud run that hasn't been recorded.

## Libraries

A library is a folder of asset files. Your personal library is on this PC and works offline. A project
library is a `forge-library` folder in a Git repository, shared by committing it. Saving never replaces
another asset, and saving an asset someone else changed since you opened it is refused. Each save keeps the
previous 20 versions. When a standard block gets a new version, your saved copy doesn't change. It shows
that an update is available, and whether you customized the code.

Assets imported from a file, and every asset in a project library, are shown as untrusted, because anyone
who can change the folder can change them. Read their code before you run it, as you would any code someone
sends you. A file that can't be read is listed as damaged, and the rest of the library still works.
