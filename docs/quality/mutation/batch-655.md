# Mutation testing, batch 655

A re-score of `notebook_formats.py`, notebook import and export in the Fabric, Databricks and Jupyter formats: the export formats, percent-format scripts, the notes on what a Databricks conversion drops, and the limits on a .dbc archive. It was last scored in batch 173 at **98.5%** (uncapped, `--kinds all`, 468 of 468: 459 point and 9 boundary, 92.7% before its new tests, 7 left as equivalent). Batch 9 first sampled it (85.3% before, 96.7% after) and batch 159 scored its boundary mutants (33.3% before, 100% after). Since batch 173's `main` (ad1ac4cf8, 2026-11-18), eight commits changed it: 52b7bf9b33 (Databricks notebook magics answer as Databricks documents or are refused by name, WR-311, #3047), 9877fe65b0 (fuzz the notebook and other readers, #3176), ae63977be2 (reader fuzz round 3, #3232), b1b02c44b9 (Unity Catalog volumes, #3323), be0fe3bd98 (debugger breakpoints stay on their code across Fabric .py round trips, #3384), fb6e1a338a (Windows hardening rounds 7 and 8, #3443), dab798ed14 (notebook magics at their edges, WR-139, #3435) and 3b0034e904 (text patterns that slowed on crafted input now read it once, WR-627, #3551). It now has 511 mutants. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder (`-p tests._fresh_tmp_m263`). The module has 511 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 173's, with batch 159's two files that weren't in it: test_notebook_formats_mutation, test_notebook_formats, test_notebook_formats_edges, test_notebook_formats_roundtrip, test_notebook_formats_service_mutation, test_notebook_formats_service_edges, test_deep_nesting, test_debugger_saved, test_notebook_report, test_chart_libraries, test_notebook_formats_uncapped, test_notebook_formats_boundary and test_ipynb_round_trip. Batch 173 also gave one test of test_snowflake_sql (`test_exports_keep_the_translation_as_escaped_text`); it was left out of the run by mistake. It was run afterwards on each of the 8 survivors and killed none, so the figures don't change. None of the files reads `docs/`, `examples/` or `app/`, so nothing was left out.

Two kills took about 306 seconds each: the two `while` tests in `_trim` negated (line 80 and 82). Each makes `_trim(["x"])` loop for ever (checked by hand: still looping after 60 seconds), and the test suite's own 300-second limit per test failed the test, as batch 173 found when they timed out. They count as killed. Mutants 17, 170 and 261, applied to a copy of `sidecar/` and run without `-x`, failed real tests (24, 13 and 7).

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 8 survivors (`--only`) with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `notebook_formats.py` | the 13 files above (+ test_notebook_formats_mutation_b) | 150 of 511 (146 + 4) | 142 / 8 | **94.7%** | 139/146 → 145/146 | 3/4 → 4/4 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **notebook_formats.py**: all but one are on lines the commits since batch 173 added.
  - Breakpoints written to Fabric source move up past the blank lines before the code, which don't read back. In a cell written as `# MAGIC` lines they stay where they are, because those blank lines do read back.
  - In a Fabric SQL source, a METADATA block without a language leaves its cell in the notebook's language (`%%sql`). One with a language takes only its own cell out, not an earlier one.
  - Databricks' `%sh -e` comes in as `%sh -e` with the cell's lines, not as `%%sh`.
  - A markdown line of exactly 80 characters that would read back as a cell marker is quoted whole in the refusal, and a longer one is cut to 77 and `...`.
  - → `test_notebook_formats_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `notebook_formats.py` | 614 | `m.group(1)` → `m.group(0)` for a percent-format heading | Equivalent, as batch 173 said (its line 571) and batch 9 before it: the heading is only searched for `[markdown]` and `parameters`, which `# %%` doesn't change. |
