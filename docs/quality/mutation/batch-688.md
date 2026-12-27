# Mutation testing, batch 688

This batch scores one module for the first time: `model_bpa_share.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately. This module has no boundary mutants.
- The module turns a model's last best practices check into rows for the shared Optimize lakehouse: one run, the model as its item, and a finding and a recommendation for each Error or Warning, with every free-text field and the evidence redacted (`model_bpa_share.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own. The module doesn't use DuckDB.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `model_bpa_share.py` | test_model_bpa_share (+ test_model_bpa_share_mut688) | 43 of 43 (43 + 0) | 36 / 7 | **83.7%** | 36/43 → 43/43 | none | 43 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The run's scope is compact JSON with its keys sorted.
- A scope value that isn't plain JSON is written as its text, with secrets removed from that text.
- The run id is "bpa-" and 16 hex characters of the hash of the model and the request id.
- A rule name with no letters a slug can keep becomes "bpa.r-" and 12 hex characters of its hash.
- The message for a model with no finished check names the model, or says "The model" when it has no name.
- A finding with no category says nothing about a category in its detail, and one with a category says "Category: ...".
- A finding with no description is recommended by its rule's name.
- These tests are in `test_model_bpa_share_mut688.py`.

### Mutants left, and why

None.
