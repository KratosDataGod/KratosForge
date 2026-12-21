# Mutation testing, batch 672

A re-score of `code_format.py`, which formats notebook cells: Python through ruff as a one-cell notebook, `%%sql` cells through the SQL page's formatter in Spark SQL, `%%tsql` cells in the T-SQL of the item their `-type` names, and other languages left alone. It was last scored in batch 112 at **96.7%** (kinds all), with 2 equivalent mutants. Since that run's `main` (5865db954, 2026-11-18), two commits changed it: #2578 (the Format button on code cells, and `%%tsql` formatting) and #3551 (text patterns that slowed on crafted input now read it once). The module grew from 61 to 67 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 67 mutants, so all of them ran. The test set was batch 112's, test_code_format and test_code_format_mutation, plus test_regex_read_once, which is on `main` today and tests this module's patterns. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `code_format.py` | test_code_format, test_code_format_mutation, test_regex_read_once | 67 of 67 (67 + 0) | 64 / 3 | **95.5%** | 64/67 → 64/67 | none | 64 / 3 | **95.5%** | 3 equivalent |

No bugs were found. No new tests were needed: two survivors are the ones batch 112 found equivalent, and the third is equivalent too.

### What the survivors were, and the tests that now kill them

None needed new tests.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `code_format.py` | 52 | `text=True` to `False` for ruff's run | Equivalent, as batch 112 said (its line 44): the run also gives `encoding="utf-8"`, which opens the pipes as text either way. |
| `code_format.py` | 104 | `tsql_dialect(m.group(1))` to `m.group(0)` | Equivalent: the whole match only adds the leading spaces and the line's newline to the `%%tsql` line. `-type\s+(\w+)` can't take a name from either, because nothing comes after the newline in the match. |
| `code_format.py` | 113 | `max_workers=4` to `5` | Equivalent, as batch 112 said (its line 97): `pool.map` gives the results in the cells' order whatever the number of workers. |
