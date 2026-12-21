# Mutation testing, batch 760

A re-score of `databricks_volumes.py` on today's `main`, with `--kinds all`. It gives Unity Catalog volumes on this PC (Preview): a volume is a folder of the app's data folder, named as `/Volumes/main/<schema>/<volume>/<path>`. It checks names and paths before anything touches the disk, keeps every path inside its volume's folder, writes the VOLUME statements as DuckDB SQL that calls it, and reads `read_files` and `csv.`/Volumes/...`` from a volume. It was scored once, in batch 476, at **79.3%** before and **94.0%** after (kinds all), with 9 equivalent mutants. The module hasn't changed on `main` since batch 476, and no open fix touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 708 mutants, so a sample of 150 was run. The test set was batch 476's (test_databricks_volumes, test_databricks_volumes_service and test_databricks_volumes_mutation_b) and two other files for the module on `main`: test_databricks_volumes_service_mutation_b (#3414, written for the service module) and test_databricks_volumes_cov8 (#3407). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_volumes.py` | test_databricks_volumes, test_databricks_volumes_service, test_databricks_volumes_mutation_b, test_databricks_volumes_service_mutation_b, test_databricks_volumes_cov8 | 150 of 708 (143 + 7) | 141 / 9 | **94.0%** | 137/143 → 137/143 | 4/7 → 4/7 | 141 / 9 | **94.0%** | 9 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

No new tests needed: each of the 9 survivors is one that batch 476 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `databricks_volumes.py` | 68 | the fallback when `os.path.isjunction` is missing gives `True` | Equivalent, as batch 476 said: the app needs Python 3.12 or later, where `os.path.isjunction` always exists, so the fallback never runs. |
| `databricks_volumes.py` | 454 | an unterminated backtick name: `t[-1] != "`"` to `t[0] != "`"` | Equivalent, as batch 476 said (it gave the line as 452): the lexer's pattern only gives a backtick token of two or more characters when it ends in a backtick; a lone one is caught by `len(t) < 2`. |
| `databricks_volumes.py` | 517 | `take` returns None instead of False | Equivalent, as batch 476 said: every caller only tests whether it is true. |
| `databricks_volumes.py` | 626 | the schema check also for a one-part name (`len(parts) >= 1`) | Equivalent, as batch 476 said: a one-part name uses the session's current schema, which always exists, so the check gives no rows and stops nothing. |
| `databricks_volumes.py` | 754 | `tokens[:3]` to `tokens[:4]` | Equivalent, as batch 476 said: only the first three words are read. |
| `databricks_volumes.py` | 762 | `words[1:3]` to `words[1:4]` for COMMENT ON VOLUME | Equivalent, as batch 476 said: `words` has three entries, so both slices are the same. |
| `databricks_volumes.py` | 985 | one file passed as a one-item list (`len(files_) >= 1`) | Equivalent, as batch 476 said: DuckDB reads a one-item list as it reads the path. |
| `databricks_volumes.py` | 996 | `chr(34)` to `chr(35)` when CSV columns are renamed `_c0`, `_c1` | Equivalent, as batch 476 said: without a header DuckDB names the columns column0, column1..., which hold no `"` or `#`. |
| `databricks_volumes.py` | 1002 | Parquet `union_by_name` for one file (`>= 1`) | Equivalent, as batch 476 said: with one file there is nothing to match by name. |
