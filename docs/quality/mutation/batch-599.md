# Mutation testing, batch 599

A re-score of `side_by_side_service.py`, which runs a notebook on this PC and in Fabric side by side: it starts both runs, polls this PC's cells and the Fabric job, times and costs each side, splits this PC's time into processing and waiting on OneLake writes, and keeps the history of runs in `side_by_side.jsonl`. Batch 24 scored it at **74.0%** (point mutants, sampled), then **100%** after tests, and batch 165 scored its 6 boundary mutants at **100%**. Since batch 165's `main` (4ddd3662, 2026-11-18), one commit changed it: 09588638d (#3235, damaged or changing data gives clean errors), which skips a history line that is JSON but not a run, and gives up on a record that keeps changing while it is copied.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 225 mutants, so a sample of 150 was run (146 point, 4 boundary). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 165's: test_side_by_side, test_side_by_side_edges, test_side_by_side_service_mutation and test_table_uris, plus the files batch 24 named that also run it: test_notebook_cells, test_side_by_side_cores, test_side_by_side_more_edges, test_json_files and test_onelake_writes. `test_side_by_side.py::test_examples_in_the_repository_are_the_generated_notebooks` reads `examples/`, so it was left out with `--deselect`, as in batches 24 and 165. The "after" figure re-ran the 4 survivors with `--only` and test_side_by_side_service_mutation_b added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `side_by_side_service.py` | the 9 files above (+ test_side_by_side_service_mutation_b) | 150 of 225 (146 + 4) | 146 / 4 | **97.3%** | 142/146 → 146/146 | 4/4 → 4/4 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **side_by_side_service.py**:
  - A saved history line counts as a run only when it is a JSON object with a text `id` (`and`, not `or`). An object with no id or a number for one, a list and a plain string are skipped, and the lines around them are kept.
  - A notebook is published as a Python notebook only when it uses the local module and doesn't use Spark (`and`, not `or`). One that uses both, only Spark, neither, or has no cells is a Spark notebook.
  - The Fabric run's `elapsed` is the seconds since it started (`now - started`, not `+`), shown with a clock that doesn't start at 0.
  - This PC's processing and waiting seconds are each rounded to the hundredth.
  - → `test_side_by_side_service_mutation_b.py`.

### Left

None: every mutant in the sample is now killed.
