# Mutation testing, batch 689

This batch scores one module for the first time: `claims.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module reads the claims challenge from an API's 401 (Continuous Access Evaluation) and asks for a new token with it (`claims.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own. The module doesn't use DuckDB.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `claims.py` | test_continuous_access (+ test_claims_mut689) | 26 of 26 (25 + 1) | 23 / 3 | **88.5%** | 23/25 → 25/25 | 0/1 → 1/1 | 26 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Claims of exactly 4,096 characters (`MAX_CLAIMS`) are taken, and 4,097 are refused.
- A challenge sent without its base64 padding is padded to a multiple of four before it's decoded. The test uses 7 bytes, which are 10 base64 characters and need two "=".
- These tests are in `test_claims_mut689.py`.

### Mutants left, and why

None.
