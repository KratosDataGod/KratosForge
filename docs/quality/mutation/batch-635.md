# Mutation testing, batch 635

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The datasets and flows a Lakeflow pipeline's own .sql and .py files define, and the datasets they read, found on this PC without running anything (`engines/databricks_pipeline_sources.py`, WR-322).

The run was at `main` 7b3a5e67ab (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 218 of 218 mutants ran (211 point + 7 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_databricks_pipeline_sources, test_databricks_bundle_check and test_engines_databricks_bundle_check_mutation_b, about 4 s a session. test_databricks_pipeline_sources is the only test file that imports the module. databricks_bundle_check.py imports it, so its two test files were run as well. One of their tests was left out with `--deselect`: `test_databricks_bundle_check.py::test_docs_example_output_matches_a_real_run`, which reads `docs/engines.md`, outside `sidecar/`, and so fails in the tool's copy of `sidecar/`. No `-k` filter was used.

Three mutants timed out at 120 s, and each loops forever. Mutant 18 (line 126, the `--` comment test negated) and mutant 123 (line 145, `i += 1` → `i += 0`) add to a list on each pass, so they fill memory. Mutant 170 (line 139, a string's `j += 1` → `j += 0`) spins without growing. Each was run again on its own with a 900 s limit and a 3 GB memory cap, so it couldn't take memory from other processes. All three were killed:
- 18 in 32 s and 123 in 30 s: `test_a_good_pipeline_has_no_findings_and_lists_its_graph` failed with a MemoryError.
- 170 in 303 s: stopped by the suite's own 300 s limit on one test.

They are counted as killed in the "before" figures.

The "after" runs used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. The first left 6 mutants. One more test case then killed one of them in a second run of that mutant alone. Before each run, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real test. One failed an assertion. The other two crashed on code the module reads without error: an `@dp.append_flow` decorator with no call, and a plain `print(1)`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_pipeline_sources.py` | test_databricks_pipeline_sources, test_databricks_bundle_check, test_engines_databricks_bundle_check_mutation_b (+ test_databricks_pipeline_sources_mutation) | 218 of 218 (211 + 7) | 171 / 47 | **78.4%** | 168/211 → 208/211 | 3/7 → 5/7 | 213 / 5 | **97.7%** | 5 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/databricks_pipeline_sources.py**:
  - Comments and the insides of strings become spaces of the same length, and every newline is kept. This covers `--` with and without a newline, a block comment over two lines, `/*/` and `/**/`, an unclosed block comment, an escaped quote mid-string and just before the close, an unclosed string, a lone quote and an empty string. A block comment ends at the first close after its open.
  - A later statement's own flow and its reads carry that statement's line.
  - A Python file's datasets and flows are put in line order after those of the files before it.
  - Only a streaming table with a query has its own flow, in SQL and in Python. A named Python table and its flow take that name.
  - Other modules' decorators and calls, a plain call, and a read whose name isn't text are passed over without a crash. So is an `append_flow` decorator with no call. Only Spark's own `table` reads count.
  - Python that can't be parsed is a warning at its line, or at line 1 when the error has none.
  - A file over the size limit, and a file that can't be read, are warnings at line 1, the second with the system's own reason.
  - Every found thing is frozen, and `check` reports a flow into an undefined table unless told the sources are incomplete.
  - → `test_databricks_pipeline_sources_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines/databricks_pipeline_sources.py` | 156 | `start = 0` → `start = 1` | Equivalent: it moves every offset one character on. That changes a line only when the match starts on a newline, and a match starts on `CREATE`, `FROM`, `JOIN` or `STREAM`. |
| `engines/databricks_pipeline_sources.py` | 128 | `j < 0` → `j < 1` after finding a `--` comment's newline | Equivalent: `j` is -1 or at least `i`, and it can be 0 only if the text starts with a newline where the `--` is. |
| `engines/databricks_pipeline_sources.py` | 128 | the same `j < 0` → `j <= 0` | Equivalent, for the same reason. |
| `engines/databricks_pipeline_sources.py` | 133 | `j < 0` → `j < 1` after looking for a block comment's `*/` | Equivalent: the search starts two characters after `/*`, so `j` is -1 or at least 2. |
| `engines/databricks_pipeline_sources.py` | 133 | the same `j < 0` → `j <= 0` | Equivalent, for the same reason. |
