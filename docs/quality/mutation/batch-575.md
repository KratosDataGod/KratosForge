# Mutation testing, batch 575

A re-score of `pipeline_notebooks.py`, the notebook steps of a local pipeline run: which notebook an activity runs, each step in a fresh kernel with the proof runtime bound, how many run at once, cell deadlines, failures and the run's notes. It was last scored in batch 85 at **100%** (kinds all, 140 of 140 mutants, none left). Since batch 85's `main` (92c08926f, 2026-11-17), two commits changed it: 266bade15 (product data check) and 859a4a30a (Windows hardening: time limits ignore sleep, #3240). It still has 140 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 140 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 85's: test_pipeline_notebooks, test_pipeline_notebooks_edges, test_pipeline_script, test_fabric_step, test_notebook_cells, test_pipeline_data and test_pipeline_notebooks_mutation. No other test_pipeline_notebooks mutation, rescore or uncapped file is on `main`. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

Every mutant was killed, so no new tests were needed. The kill times show no late streak of quick kills, and two late kills were checked by hand in a copy of `sidecar/`: the deadline boundary at mutant 139 fails `test_a_cell_times_out_only_after_its_deadline`, and the negated condition at mutant 130 fails `test_notes_count_the_steps_that_ran_without_a_lakehouse`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pipeline_notebooks.py` | the 7 files of batch 85 | 140 of 140 (138 + 2) | 140 / 0 | **100%** | 138/138 → 138/138 | 2/2 → 2/2 | 140 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed.

### Left

None.
