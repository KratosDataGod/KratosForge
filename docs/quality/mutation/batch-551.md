# Mutation testing, batch 551

A re-score of `frames.py`, the result viewer behind a notebook table output: paging, search and sort over every row, the profile, the chart builder, downloads as CSV, Excel or Parquet, and its small Excel writer with the export notes. It was last scored in batch 13 at **99.3%** (point mutants, 150 of 424, 1 left with no deterministic test), and its boundary mutants in batch 39 at **100%** (17 of 17). Since batch 39's `main` (1dab3b76, 2026-11-15), four commits changed it: 266bade15 (product data check), c2a10e97b (CSV exports keep a text cell from running as a formula, WR-228), f56e2270a (wide tables and long values stay exact, WR-235) and 859a4a30a (Windows hardening). It now has 532 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 532 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batches 13 and 39's: test_frames, test_frames_more_edges, test_notebook_display_edges, test_outputs_hardening, test_query_profile, test_spark_summary_schema, test_wrangler, test_write_types and test_frames_mutation. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. Batch 39 put its boundary tests in test_boundary_mutation_3, which wasn't in the first run; it was run on the 28 survivors (in brackets in the table) and killed 3. New tests were written for the other 25, less 2 that are equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 25 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `frames.py` | the 9 files of batches 13 and 39 (+ test_boundary_mutation_3, test_frames_mutation_b) | 150 of 532 (146 + 4) | 122 / 28 | **81.3%** | 121/146 → 144/146 | 1/4 → 4/4 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **frames.py**:
  - A result one column past Excel's 16,384 is refused for Excel.
  - A scatter of 5,001 points is sampled (every second point), and one of 5,000 isn't.
  - Every float width (16, 32 and 64 bits) is labelled "double", not only the one Arrow already calls that.
  - Binary goes into a CSV, and into a streamed CSV batch, as `0x` and two upper-case hex digits a byte; NULL stays empty, and no bytes is `0x`. Other columns keep their type.
  - A CSV with nothing protected has no notes; one with a formula-like cell has one.
  - A page sorts ascending unless asked for descending.
  - A chart value keeps six decimals.
  - The export notes: four show as they are, and a fifth folds the last two into "And 2 more notes like these." A field's own note comes first, and a field without one adds nothing. Notes follow the result's column order, not the order found. One cut text says "1 text".
  - The Excel writer: a header longer than a cell is cut without a note, and a short text isn't noted as cut. A finite float and a whole number are numbers, while NaN and text are text. A time in UTC and one in another zone get their own notes. A time with milliseconds gets the millisecond style (4), and one without gets 2. 1900-01-01, as a time and as a date, is serial 1.
  - A histogram over text asks for a number column without offering a row count; a bar chart offers it.
  - A result of exactly a sheet's rows still goes to Excel (batch 13's boundary test, here too).
  - → `test_frames_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `frames.py` | 203 | `json.dumps(..., sort_keys=True)` to `False` in `_chart_key` | Equivalent: a dict category comes from one struct column, whose fields are in one order in every row and in both queries, so the key text is the same either way. |
| `frames.py` | 212 | `zip(*cols, strict=True)` to `strict=False` in `_rows` | Equivalent: the columns of one Arrow table always have the same length. |

Batch 13's mutant left with no deterministic test (`sname in values and _chart_key(k) in index` to `or`, line 457 then) wasn't in this sample.
