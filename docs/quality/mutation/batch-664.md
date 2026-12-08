# Mutation testing, batch 664

A re-score of `opportunities/analyzers.py`, the optimization engine's analyzers: identical and near-identical notebooks, the same data copied twice, whole-table rewrites on a schedule, and the other rules that turn a workspace's items and runs into findings. It was last scored in batch 201 at **98.0%** (`--kinds all`, 150 of 191: 144 point and 6 boundary, 96.7% before its new tests, 3 left as equivalent). Batch 25 first sampled it (67.3% before, 97.3% after) and batch 164 scored its boundary mutants (100%). Since batch 201's `main` (bdf2c177, 2026-11-19), three commits changed it, each on near-identical notebooks (OE-NEAR-NB): 7b6616b0f7 (near-identical notebooks, #3514), 7df5b1afb3 (a template copy missing some cells joins its near-identical group, #3524) and f4bc43fcaf (near-identical template copies match a fixed template, #3530). It now has 341 mutants, against 191 then. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder (`-p tests._fresh_tmp_m263`). The module has 341 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 201's, with the two files batch 25 ran its survivors against: test_opportunities, test_opportunities_analyzers_mutation, test_optimizer_properties, test_optimizer_properties_mutation, test_opportunities_share and test_optimize_share_analysis. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. None of them tests near-identical notebooks either, so 55 of the 56 survivors are on those lines. As batch 241 did for new paths, the "after" run adds the existing file that tests them, test_opportunities_near; it kills 42 of the 56. New tests were written for 12 of the other 14; 2 are equivalent. Mutants 309, 207 and 199, applied to a copy of `sidecar/` and run without `-x`, failed real tests (1, 2 and 23).

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 56 survivors (`--only`) with every file above, test_opportunities_near and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `opportunities/analyzers.py` | test_opportunities, test_opportunities_analyzers_mutation, test_optimizer_properties, test_optimizer_properties_mutation, test_opportunities_share, test_optimize_share_analysis (+ test_opportunities_near, test_opportunities_analyzers_mutation_b) | 150 of 341 (145 + 5) | 94 / 56 | **62.7%** | 92/145 → 143/145 | 2/5 → 5/5 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **opportunities/analyzers.py**: test_opportunities_near kills 42, on how pairs and template groups are found and worded. New tests:
  - A near-identical pair, and a template group, says whether the notebooks share a default lakehouse (`same_lakehouse`) or not (`lakehouses`).
  - A pair with exactly 80% of its cells the same (8 of 10) is a near copy.
  - Two copies of a template are already a group.
  - A pair inside one template group isn't reported again on its own.
  - Past `NEAR_MAX` groups, the last group listed counts the rest ("1 more group of near-identical notebooks wasn't listed, ..."), and only that one.
  - Cell numbers read "cell 4", "cells 3 and 7", "cells 3, 7 and 9"; ten are all named, and past ten the rest are counted ("and 1 more").
  - → `test_opportunities_analyzers_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `opportunities/analyzers.py` | 270 | a cell key's `[:16]` to `[:17]` | Equivalent: the keys are only compared with each other and counted, never shown or stored, and 17 hex digits tell cells apart as 16 do. |
| `opportunities/analyzers.py` | 573 | `scheduled=True` → `False` | Equivalent, as batch 201 said (its line 375) and batch 25 before it: only NB007 is switched on, and it isn't one of the scheduled-only rules. |
