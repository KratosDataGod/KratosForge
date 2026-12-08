# Mutation testing, batch 763

A re-score of `b64.py` on today's `main`. It reads base64 from the app strictly, the same on every Python 3.12 patch release: the length must be a multiple of 4 and padding may only end the text. It was last scored in batch 534 at **94.1%** (kinds all), and before that in batch 76 and batch 246, each at **94.1%**, with one equivalent mutant. The module hasn't changed on `main` since batch 534, and no open fix touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 17 mutants, so all of them ran. The test set was batch 534's: test_b64 and test_b64_mutation. There are no newer mutation, rescore or uncapped files for it on `main`. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `b64.py` | test_b64, test_b64_mutation | 17 of 17 (16 + 1) | 16 / 1 | **94.1%** | 15/16 → 15/16 | 1/1 → 1/1 | 16 / 1 | **94.1%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

No new tests needed: the one survivor is the one batches 76, 246 and 534 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `b64.py` | 20 | `pad < len(text) - 2` to `- 3` | Equivalent, as batches 76, 246 and 534 said: the two differ only when `=` is the third character from the end, and then the next test (`text[pad:]` is `=` or `==`) refuses that text either way. |
