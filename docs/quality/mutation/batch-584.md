# Mutation testing, batch 584

A re-score of `prove_service.py`, proofs and replays: a proof runs a notebook on this PC and in Fabric and compares what each wrote, with receipts, rules and a list of saved proofs; a replay bundle saves what a run read so the notebook can be replayed in its own process and checked. Batch 16 scored it at **50.0%** (point mutants, sampled), then **97.3%**, batch 166 scored its 4 boundary mutants at **25.0%**, then **50.0%**, and batch 177 scored all 515 mutants (kinds all, uncapped) at **87.4%**, then **98.3%** with 7 equivalent mutants and 2 not killed. Since batch 177's `main` (82f8e2101, 2026-11-19), four commits changed it: a0489aa2c (#3191, local files stay out of OneDrive), bcadc4976 (#3312, stricter checks on backups, samples and redaction), b63404899 (#3319, error copy names the setting and what IT can do) and 09588638d (#3235, a saved proof line that is JSON but not a proof is skipped). It now has 522 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 522 mutants, so a sample of 150 was run; all 150 are point mutants (none of its 4 boundary mutants was drawn). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The module's tests take several minutes together, so the "before" figures come from four runs, as in batch 177:
- All 150 ran with the quicker files: batch 177's first 8 (test_prove_service_edges, test_local_retention_gaps, test_replay_edges, test_receipts_edges, test_notebook_cells, test_prove_service_mutation, test_state_writes, test_debugging), plus test_prove_service_uncapped and test_prove_service_boundary. 33 survived.
- The 33 ran again with group A added (test_prove and test_wizard, whole proofs against a fake Fabric). It killed 11.
- The 22 left ran with group B (test_replay, replays in the notebook's own process). It killed 16.
- The 6 left ran with group C (test_kernel_process). It killed 1: a proof measures the notebook's own process when notebooks run in their own process.

None of these files reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" figure re-ran the one survivor that isn't equivalent with `--only`, the quicker files and test_prove_service_mutation_b.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `prove_service.py` | the 10 quicker files above, then groups A, B and C (+ test_prove_service_mutation_b) | 150 of 522 (150 + 0) | 145 / 5 | **96.7%** | 145/150 → 146/150 | none in the sample | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **prove_service.py**:
  - A saved line of `proofs.jsonl` counts as a proof only when it is a JSON object with a text `id` (`and`, not `or`). An object with no id or a number for one, a list and a plain string are skipped, and the lines around them are kept.
  - → `test_prove_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `prove_service.py` | 665 | `zip(cells, saved["cell_ids"], strict=True)` → `False` | Equivalent, as batch 177 said (line 644 then): saving a notebook gives one cell id for each cell, so the two always have the same length. |
| `prove_service.py` | 827 | the first poll after a cell starts asks from version `-1` → `-0` | Equivalent, as batches 16 and 177 said (line 806 then): at version 0 nothing has been output yet, so both give no outputs; after it, both give them all. |
| `prove_service.py` | 828 | `snap.get("outputs") or []` → `and []` on that first poll | Equivalent in the record, as batches 16 and 177 said (line 807 then): it changes only what the panel shows for a running cell, and the cell's final outputs come from a poll of their own. |
| `prove_service.py` | 836 | the final `snap.get("outputs") or outputs` → `and outputs` | Equivalent, as batches 16 and 177 said (line 815 then): the outputs seen last while the cell ran are the final poll's outputs, and when there are none both are empty. |
