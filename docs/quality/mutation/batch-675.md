# Mutation testing, batch 675

A re-score of `envprofile.py`, which works out which modules a notebook imports (by parsing its cells, never running them), whether each import is optional, and where each module stands on this PC and in Fabric. It was last scored in batch 64 at **98.1%** (kinds all), with 2 equivalent mutants. Since that run's `main` (bcc8076fa, 2026-11-16), three commits changed it: #2944 (the product data evening check), #3176 (fuzzed notebook readers; what crashed them is refused by name) and #3549 (deeply nested input read with a stack, not recursion). The module grew from 108 to 111 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 111 mutants, so all of them ran. The test set was batch 64's (test_envprofile_edges, test_notebook_magics, test_prove_service_edges, test_receipts_env and test_envprofile_mutation), plus test_notebook_magics_wr139 and test_notebook_reader_fuzz, which are on `main` today and call the module. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `envprofile.py` | test_envprofile_edges, test_notebook_magics, test_prove_service_edges, test_receipts_env, test_envprofile_mutation, test_notebook_magics_wr139, test_notebook_reader_fuzz | 111 of 111 (111 + 0) | 109 / 2 | **98.2%** | 109/111 → 109/111 | none | 109 / 2 | **98.2%** | 2 equivalent |

No bugs were found. No new tests were needed: both survivors are the ones batch 64 found equivalent.

### What the survivors were, and the tests that now kill them

None needed new tests.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `envprofile.py` | 82 | `line = 0` to `line = 1` | Equivalent, as batch 64 said (its line 77): the starting value is used only when the node imports nothing, and then there are no names to record it with. It holds with the stack walk too. |
| `envprofile.py` | 109 | `return False` dropped (returns `None`) | Equivalent, as batch 64 said: the result is only used as a condition, where `None` and `False` act the same. |
