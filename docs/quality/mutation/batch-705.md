# Mutation testing, batch 705

A re-score of `delta_cdf.py`, Delta change data feed reads on this PC: the reader's options and their bounds, Spark's own errors for a bad range, refusing column mapping and time travel, and Spark's types for the change columns. It was last scored in batch 266 at **100%** (74 of 74, `--kinds all`, 97.3% before, none left). Since batch 266's `main` (ea988e99, 2026-11-21), one commit changed it: 7ec079da6 (#3164, WR-317 follow-ups: a version's digits are counted before `int()` reads them, a negative version is refused before that, and a long value is cut short in the message). The module grew from 74 to 89 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 89 mutants, so all were run (85 point, 4 boundary). The test set was batch 266's test_delta_change_feed and test_delta_cdf_mutation. They first passed once on the unmutated copy, and neither reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run reran the 5 survivors with `--only`, with the new file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `delta_cdf.py` | test_delta_change_feed, test_delta_cdf_mutation (+ test_delta_cdf_mutation_b) | 89 of 89 (85 + 4) | 84 / 5 | **94.4%** | 82/85 → 85/85 | 2/4 → 4/4 | 89 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

All five are in the code #3164 added.

- **delta_cdf.py**:
  - A version of 19 digits (the largest long) is read, and so is one with many leading zeros. One of 20 digits is past any table's versions.
  - A negative version that `int()` reads but that isn't all digits after the minus sign (`-1_0`) is still refused as negative.
  - A value is shown whole while its repr is up to 40 characters. At 41 it is cut to 37 and three dots.
  - → `test_delta_cdf_mutation_b.py`.

### Left

None. Batch 266 left none either.
