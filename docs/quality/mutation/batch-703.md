# Mutation testing, batch 703

A re-score of `meta/testing.py`, which runs the metadata project's own tests: the gate that custom code passes before it is promoted. It was last scored in batch 274 at **66.7%** before and **97.4%** after (all 39 mutants, `--kinds all`), with one equivalent mutant left; no earlier batch scored it. Since batch 274's `main` (ea988e99, 2026-11-21), one commit changed it: 0d804c99c0 (#3541, a reference to one test that doesn't exist is reported as missing, even when its file runs; only a file that can't be imported is enough on its own). It grew from 39 to 40 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 40 mutants, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 274's: test_meta_testing_cov2, test_meta and test_meta_testing_mutation (#3541 added tests to the first and changed one in the last). None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/testing.py` | test_meta_testing_cov2, test_meta, test_meta_testing_mutation | 40 of 40 (40 + 0) | 39 / 1 | **97.5%** | 39/40 → no change needed | none | 39 / 1 | **97.5%** | 1 equivalent |

No bugs were found. No new tests were needed: the one survivor is the mutant batch 274 left as equivalent. The new line from #3541 (the files that couldn't be imported) was killed every way it was changed.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/testing.py` | 24 | `if TYPE_CHECKING:` negated | Equivalent, as batch 274 said: it only imports `Project` at run time too, for a type hint. |
