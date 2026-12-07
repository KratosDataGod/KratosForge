# Mutation testing, batch 738

A re-score of `academy/notebookutils_lab.py`, the `notebookutils` (and `mssparkutils`) an Academy PySpark exercise gets: splitting a Fabric `.py` notebook into cells, `notebook.run`, `exit`, `runMultiple` and `validateDAG` on the exercise's own notebooks, `fs` under the exercise's `Files/`, `runtime.context`, and what needs Fabric saying so. It was last scored in batch 428 (lane A) at **43.4%** before and **98.6%** after (143 of 143, kinds all, uncapped, 2 equivalent), and by lane B at the same time in batch 420 with the same figures. Since batch 428's `main` (9c7201ae45, 2026-11-24), git shows no commit on it, and its text is the same. It still has 143 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has fewer than 150 mutants, so all 143 were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The kills don't end in a streak of near-identical times. Three kills (mutants 10, 70 and 130) were run again by hand in a fresh copy without `-x`: each failed real tests (2, 4 and 2).

The test set was batch 420's: test_academy_pyspark_streaming (whole, as batch 420 ran it; batch 428 had left out 11 of its tests for time), test_trees, test_state_writes and test_file_replace, with both earlier mutation files (test_academy_notebookutils_lab_mutation from batch 428 and test_academy_notebookutils_lab_mutation_b from batch 420). None of them reads `docs/`, `examples/` or `app/`, so nothing was deselected. One test in test_trees is skipped off Windows (junctions are a Windows feature). The set's tests start a learner process; nothing makes a network call.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `academy/notebookutils_lab.py` | test_academy_pyspark_streaming, test_trees, test_state_writes, test_file_replace, test_academy_notebookutils_lab_mutation, test_academy_notebookutils_lab_mutation_b | 143 of 143 (142 + 1) | 141 / 2 | **98.6%** | 140/142 → 140/142 | 1/1 → 1/1 | 141 / 2 | **98.6%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Only the two mutants that batches 420 and 428 called equivalent survived, so no new tests were needed. The earlier mutation files still kill every other mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `academy/notebookutils_lab.py` | 139 | `run`'s default `timeout_seconds=90` to `91` (mutant 60) | Equivalent, as batches 420 and 428 said: `run` never reads its timeout. The exercise's own time limit is the limit. |
| `academy/notebookutils_lab.py` | 177 | `runMultiple` passes `1` instead of `0` to `run` as the timeout (mutant 124) | Equivalent, for the same reason. |
