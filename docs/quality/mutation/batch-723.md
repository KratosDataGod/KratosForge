# Mutation testing, batch 723

This batch scores one module for the first time: `academy/review.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module is the Academy's spaced review (ACP-04). It keeps a Leitner schedule with fixed intervals (1, 3, 7, 16 and 35 days by box). A right answer moves an item up only when the learner was sure. An item answered three times in 30 days stops counting toward Knowledge. It names weak objectives, keeps "recognised" (questions) apart from "did it" (exercises), and seeds the history from a finished exam. It is pure functions over a plain dict, with no files, network or clock. Its one commit is 229b791beb (#3617, the spaced review engine). Its tests are in `test_academy_review.py`.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so all 101 were run. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. The test file reads nothing in `docs/`, `examples/` or `app/`, so nothing was deselected. The kills don't end in a streak of near-identical times. The "after" figure is a run of the 15 survivors again (`--only`) with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `academy/review.py` | test_academy_review (+ test_academy_review_mutation_b) | 101 of 101 (93 + 8) | 86 / 15 | **85.1%** | 83/93 → 93/93 | 3/8 → 8/8 | 101 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The 30-day window: an answer exactly 30 days ago no longer counts against Knowledge, and a wrong answer exactly 30 days ago no longer makes an objective weak. A day less, both still count.
- Box 3 is the first solid box: a question answered sure up to box 3 is recognised, and an exercise passed up to box 3 is did it.
- Each kind has its own rule: a question at box 3 whose last answer was a guess is not recognised, while an exercise at box 3 whose last pass was a guess is still did it.
- An exercise right once (box 1) is not did it.
- The last answer is the one that counts: a first wrong answer doesn't stop a question that later reached box 3, sure, from being recognised.
- An answer before the item's last one is refused, and one on the same day as the last is taken.
- An item due today is counted as due in the summary.
- `due` with a limit of 0, or less, gives nothing.
- An exam row keeps whether it was right: a right row is recorded right, a wrong row wrong, and a row whose `correct` isn't `True` is wrong.
- These tests are in `test_academy_review_mutation_b.py`.

### Mutants left, and why

None.
