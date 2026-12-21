# Mutation testing, batch 661

A re-score of `spark_stream.py`, Structured Streaming on this PC: `readStream` sources, the checkpoint, the Delta and file batches, and the table, `foreachBatch`, console, memory and folder sinks. It was last scored in batch 218 at **98.1%** (uncapped, `--kinds all`, 268 of 268: 265 point and 3 boundary, 96.6% before its new tests, 5 left as equivalent). Batch 20 first sampled it (85.3% before, 98.0% after) and batch 167 scored its boundary mutants (33.3% before, 66.7% after). Since batch 218's `main` (ddc89182d, 2026-11-20), three commits changed it: 98e199547d (Delta file paths compared and opened by every spelling, readStream among them, #3230), 50122636c3 (Spark DDL schemas, readStream.schema strings, #3393) and b4f02fde1e (Spark DataFrame API list: every method checked, which added `withWatermark` and `dropDuplicatesWithinWatermark` here, #3451). It now has 277 mutants. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder (`-p tests._fresh_tmp_m263`). The module has 277 mutants, so a sample of 150 was run; batch 218 ran every mutant. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 218's: test_file_replace, test_regex_anchors, test_spark_df_extras_edges, test_spark_stream, test_spark_stream_boundary, test_spark_stream_cov3, test_spark_stream_edges, test_spark_stream_mutation, test_startup_imports, test_state_writes and test_spark_stream_uncapped. As in batch 218, the two slow files test_academy_pyspark_streaming and test_csv_cells were left out to keep each mutant's run short. None of the files given reads `docs/`, `examples/` or `app/`, so nothing was deselected. The kills don't come in a late streak of near-identical times. Mutants 86, 196 and 156, applied to a copy of `sidecar/` and run without `-x`, failed real tests (7, 5 and 6).

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 5 survivors (`--only`) with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_stream.py` | the 11 files of batch 218 (+ test_spark_stream_mutation_b) | 150 of 277 (147 + 3) | 145 / 5 | **96.7%** | 143/147 → 146/147 | 2/3 → 2/3 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_stream.py**: the three new survivors are on the watermark lines #3451 added. test_spark_api_coverage checks one of them, but it isn't in this module's set.
  - `withWatermark` on a stream is refused by name ("withWatermark runs in Fabric").
  - `dropDuplicatesWithinWatermark` is refused by name, with its own name.
  - On a batch frame, `withWatermark` takes the event time column's name and the delay as text; either one given as something else is a TypeError. Given both as text, the frame comes back as it was.
  - → `test_spark_stream_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_stream.py` | 112 | `range(last + 1, ...)` to `range(last + 0, ...)` | Equivalent, as batch 218 said (its line 109): version `last` has the same files as the table already loaded at `last`, so it adds no files and removes none. |
| `spark_stream.py` | 152 | `len(tables) > 1` to `>= 1` (boundary) | Equivalent, as batches 167 and 218 said (their line 149): `pa.concat_tables` of one table gives that table. |
