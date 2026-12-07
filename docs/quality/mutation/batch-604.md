# Mutation testing, batch 604

A re-score of `excellence/profiles.py`, the assessment profiles (FEA-103): how much each dimension counts, the weight of each severity, the coverage a rating needs, and the checks that refuse a profile that doesn't add up. It was last scored in batch 116 at **86.3%** before and **99.0%** after (`--kinds all`, 102 of 102 mutants, 96 point and 6 boundary). Since batch 116's `main` (5865db954, 2026-11-18), one commit changed it: #3227 (Excellence engine hardening: malformed evidence never passes, odd inputs never crash), which added the check that a weight is a finite number, not a flag, and cut an unknown profile's id in the message. The module grew from 102 to 108 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 108 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 116's: test_excellence, test_excellence_catalog, test_excellence_scoring_mutation and test_excellence_profiles_mutation. None of them reads `docs/`, `examples/` or `app/`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/profiles.py` | the 4 files of batch 116 (+ test_excellence_profiles_mutation_b) | 108 of 108 (102 + 6) | 104 / 4 | **96.3%** | 99/102 → 102/102 | 5/6 → 5/6 | 107 / 1 | **99.1%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **excellence/profiles.py**:
  - A weight that is NaN is refused as "weights are numbers of 0 or more". NaN also gets past the sum check (any comparison with NaN is false), so only the number check stops it. A flag, text or infinity isn't a number; 2.5 is.
  - A severity weight of -1 or NaN is refused: a weight must be a number and 0 or more, not only one of the two. Severity weights that leave a severity out are refused too, even when every weight given is fine.
  - An unknown profile's id is cut to 64 characters in the message (63 and an ellipsis).
  - → `test_excellence_profiles_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/profiles.py` | 64 | weights' `abs(sum - 100) > 1e-9` to `>=` | Equivalent. Batch 116 left it as not killed, with no test for a sum exactly 1e-9 from 100. No such sum exists: near 100, two floats differ by a whole number of steps of 2^-46, and 1e-9 is 70,368.74 of those steps, not a whole number. So the difference is never exactly 1e-9, and `>` and `>=` always agree. |
