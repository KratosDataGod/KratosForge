# Component specification (`kratosforge/forge-block@1`)

This is the developer contract for a Forge Block: what a block must contain, how its code is generated,
how it is tested and what it may claim. The engine lives in `sidecar/fabric_desktop/forge_blocks/`.

## Layout

```
forge_blocks/
  __init__.py          catalog, search, describe, configure, generate, compatibility, read_marker
  render.py            the closed template language
  verify.py            runs a block's tests on a local engine; records green runs
  library.py           saved assets (personal, project), import, export, versions
  verification.json    recorded local runs (written by `fabric-desktop blocks verify --record`)
  blocks/<id>/
    block.json         the definition
    polars.tmpl        one template per engine the block supports
    duckdb.tmpl
    pyspark.tmpl
```

The folder name is the block id. A block that breaks this spec fails to load, and the test suite loads
every block.

## `block.json`

| Field | Required | Meaning |
| --- | --- | --- |
| `schema` | yes | `kratosforge/forge-block@1` |
| `id` | yes | `category.name`, lower case, unique, never reused |
| `version` | yes | `x.y.z`. Change the patch for fixes that keep the output; minor for new optional parameters; major when the same configuration gives different output. A new version needs a new verification record. |
| `name`, `description` | yes | Plain language; the panel's title and one-line summary |
| `category` | yes | `ingestion`, `cleansing`, `transformation`, `quality`, `keys`, `incremental`, `modeling`, `operations` |
| `tags` | yes | Search words a developer would type |
| `purpose` | yes | The business problem it solves and what goes wrong without it |
| `learning_objectives` | yes | What a learner can do after using it |
| `inputs`, `outputs` | yes | `{name, kind: dataframe|dict|value, description}`. Output names are parameters (the variable the result goes to). |
| `parameters` | yes | See below |
| `implementations` | yes | `{engine: {dependencies, runtimes, partial?, unsupported?}}`; `partial` and `unsupported` map a runtime to the reason |
| `example` | yes | `{config}` that generates on every engine |
| `expected_results` | yes | What the example produces |
| `error_handling` | yes | When it stops and with what message |
| `limitations` | yes | Known limits, stated plainly |
| `performance`, `security` | yes | Considerations a reviewer should know |
| `owner`, `license` | yes | The owning agent and the license (Apache-2.0 for standard blocks) |
| `academy` | no | Lesson ids that teach it |
| `tests` | yes, 2+ | See Tests |

### Parameter types

| Type | Value | Checked |
| --- | --- | --- |
| `dataframe` | Name of an existing DataFrame variable | Python identifier, not a keyword |
| `variable` | Name for an output variable | Python identifier, not a keyword |
| `column` | One column name | Text up to 256 characters, no control characters; must exist when the source's columns are known |
| `columns` | A list of column names | As `column`, 1 to 64, no repeats |
| `text` | Free text | Up to 256 characters, no control characters |
| `texts` | A list of text values | Up to 500, each as `text` |
| `int`, `number` | A number | Type, finite, `min` and `max` |
| `bool` | yes or no | Type |
| `option` | One of `options` | Each option is a plain word |

Every parameter has a `label` and `help` (the panel shows them) and may have a `default`; a parameter with
no default is required unless it says `"required": false`.

## The template language

A template is the engine's code with values placed in it. It may only use:

| Form | Meaning |
| --- | --- |
| `{{ name\|filter }}` | A value through a filter. A value without a filter is refused when the block loads. |
| `{{ name\|filter:suffix }}` | The value with a fixed suffix appended before the filter (for example `key_column\|sql_ident:_text`). |
| `{% for x in name sep ", " %}...{% endfor %}` | Repeat for each element of a list value |
| `{% if name %}`, `{% if name == "word" %}`, `{% if name != "word" %}`, `{% else %}`, `{% endif %}` | Include text conditionally |
| `{% pystr %}...{% endpystr %}` | Write the rendered text (usually SQL) as one Python string literal: triple-quoted when that reads back exactly, `repr()` otherwise |

Filters: `py` (Python literal through `repr`), `py_ident` (checked identifier), `sql_ident` (DuckDB
double-quoted identifier), `sql_str` (SQL string), `spark_ident` (backtick identifier), `spark_str` (Spark
SQL string), `num` (finite number), `option` (one of the parameter's options), `json` (one-line JSON).
For each `columns` parameter `X`, the boolean `X__many` says whether it holds more than one column.

Rules for authors:

- Put values in variables at the top of the code (`required = {{columns|py}}`) and use the variables; never
  put a `py` value inside a string or f-string.
- Put SQL for DuckDB inside `pystr`, so quoting inside SQL can't end the Python string.
- Bind runtime values (a previous watermark) as parameters (`params=[...]`), never as text.
- Import only the engine's package and the standard library. No `fabric_desktop`, `notebookutils`,
  `dbutils`, credentials or network.
- Print a metrics dict and stop with `ValueError` and a plain message when a check fails with severity error.

## Generated cells

`generate(block_id, config, engine)` returns a Markdown cell (what, why, engine, dependencies) and a code
cell. The code cell's first line is the provenance comment:

```
# kratosforge:block id=quality.required_fields version=1.0.0 engine=polars config={"columns":["email"],...}
```

`read_marker` reads it back so the panel can reopen the configuration; the configuration is always
re-checked with `configure` before it is used. The line is a comment: deleting it only loses the link back
to the block.

## Tests

Each test is `{name, config, inputs, scalars?, expect, skip_engines?}`:

- `inputs`: `{variable: {columns: {name: string|int|float|bool|date|timestamp}, rows: [...]}}`, built as the
  engine's own DataFrame.
- `scalars`: plain values such as a previous watermark.
- `expect.tables`: `{variable: {columns, rows, ordered?}}`; rows compare as a multiset unless ordered. A
  string `"@sha256:text"` stands for the SHA-256 of `text`.
- `expect.values`: `{variable: {key: value}}` for dicts such as metrics.
- `expect.raises`: text the error message must contain.

The same tests run on every engine, which is how cross-engine consistency is proven rather than assumed.
A test can include hostile names (quotes, backslashes, dots) and must.

## Release checklist for a block

1. `block.json` complete; at least two tests, including an edge case and a failure.
2. `fabric-desktop blocks verify <id>` green on Polars and DuckDB (and Apache Spark where installed).
3. `fabric-desktop blocks verify <id> --record sidecar/fabric_desktop/forge_blocks/verification.json`.
4. The test suite passes on DuckDB 1.5.6 and 2.0 (CI) and the hostile-name and portability tests cover it.
5. A Security read for any new filter, new parameter type or any block that touches files or connections.
6. UX reads the name, description, labels and help.
7. Never mark a cloud runtime verified by hand.

## Hash key canonicalization (keys.hash_key)

| Concern | Rule |
| --- | --- |
| Text of a part | The column cast to text. Allowed types: text, whole numbers, dates (`YYYY-MM-DD`). Floats, decimals and timestamps are refused because engines write them differently. |
| Trimming | Space, tab, CR and LF removed from both ends, on every engine. Other Unicode spaces are kept. |
| Missing | A null part, or a part blank after trimming, is missing. Default: the key is null (map to the unknown member later); option: stop the run. The word "null" is never hashed. |
| Composite | Parts joined with `||` in the configured order; each `|` inside a part written `\|`, so different keys can't give the same text. A single-column key is not escaped (matches the business key registry). |
| Encoding | UTF-8 bytes; no case folding or Unicode normalization (stated as a limitation). |
| Hash | SHA-256, lowercase hex, 64 characters. Collisions are not a practical concern; a hash key is not anonymization. |
| Consistency | Proven by the same expected hashes on Polars, DuckDB and Apache Spark, including non-ASCII text and escaped separators. |
