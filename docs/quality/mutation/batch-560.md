# Mutation testing, batch 560

A re-score of `risk.py`, the check before a run: the capacity's state, the definition and its deployed version, whether the notebook runs where it's going (and whether this PC could run it instead), runs still going and recent failures, CU use, the memory guard and schedules, and the summary with its acknowledgement id. Its point mutants were last scored in batch 26 at **99.3%** (150 of 257, 1 equivalent), and its boundary mutants in batch 39 at **100%** (10 of 10). Since batch 39's `main` (1dab3b76, 2026-11-15), three commits changed it: 266bade15 (product data check), 68d9e899a (ESI comparison rules, savings and security notes, #3212) and b63404899 (governance error copy, WR-414). It now has 267 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 267 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batches 26 and 39's: test_risk, test_risk_service_edges, test_compute_check_ast, test_model_bpa, test_risk_mutation and test_boundary_mutation_3, plus test_risk_service_mutation, which is on `main` today, and test_governance_error_copy, which came with b63404899. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests call the checks directly with small hand-made facts. They pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 5 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `risk.py` | test_risk, test_risk_service_edges, test_compute_check_ast, test_model_bpa, test_risk_mutation, test_boundary_mutation_3, test_risk_service_mutation, test_governance_error_copy (+ test_risk_mutation_b) | 150 of 267 (144 + 6) | 145 / 5 | **96.7%** | 139/144 → 143/144 | 6/6 → 6/6 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **risk.py**:
  - A blocked capacity says its status text when only that is given, the status text when both texts are given, and its title when neither is.
  - When the notebook needs Fabric, or it isn't known whether this PC could run it, at most five cells are listed.
  - Runs are read newest first whatever order they come in: an older failure under a newer success isn't "The last run failed", and the run still going that is named is the latest one.
  - → `test_risk_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `risk.py` | 352 | `sort_keys=True` to `False` in `_id` | Equivalent, as batch 26 said (line 351 then): the key is a list of strings and tuples, with no dictionary to sort. |
