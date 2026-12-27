# Mutation testing, batch 747

A re-score of `learn/fixes.py` on today's `main`. It gives the one-click fixes that Learn offers for a finding: where in the query the finding's token starts, the text that replaces it, and whether a Compare run is offered for a read. Batch 57 left it at **92.0%**, batch 247 at **92.0%** (kinds all) and batch 528 at **92.0%** (kinds all), each with 12 equivalent mutants. The module hasn't changed on `main` since batch 528.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 261 mutants, so 150 were sampled. The test set was batch 528's: test_learn_fixes, test_learn_fixes_edges and test_learn_fixes_mutation. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `learn/fixes.py` | test_learn_fixes, test_learn_fixes_edges, test_learn_fixes_mutation | 150 of 261 (138 + 12) | 138 / 12 | **92.0%** | 130/138 → 130/138 | 8/12 → 8/12 | 138 / 12 | **92.0%** | 12 equivalent |

No bugs were found. The sample is the same as batch 528's, and its 12 survivors are the same 12, so no new tests were needed.

### What the survivors were, and the tests that now kill them

- **learn/fixes.py**: no new tests needed. Each survivor is one that batches 57, 247 and 528 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `learn/fixes.py` | 89 | `return -1` to `return None` | Equivalent, as batches 57, 247 and 528 said: no token starts at -1 or None, so the finding gets no fix either way. |
| `learn/fixes.py` | 88 | `col < 1` to `col < 0` | Equivalent, as those batches said: column 0 points at the line break before the line or before the query, where no token starts. |
| `learn/fixes.py` | 108 | `_close(s, i + 1)` to `_close(s, i)` | Equivalent, as those batches said: `YEAR` and its `(` have the same depth, so the same `)` is found. |
| `learn/fixes.py` | 189 (×2) | two moves in the bracketed-schema branch | Equivalent, as those batches said: SQ005 only fixes names in `dbo`, which needs no brackets, so the branch never runs. |
| `learn/fixes.py` | 203 (×2) | `len(toks) > 2` to `> 3` and to `>= 2` | Equivalent, as those batches said: `CREATE VIEW` or `CREATE VIEW v` has no `AS`, so Compare is not offered either way. |
| `learn/fixes.py` | 210 | `t.start >= start` to `>` | Equivalent, as those batches said: the token at `start` is `SELECT` or `WITH`, never a write. |
| `learn/fixes.py` | 213, 214 | the closing-semicolon check moved or negated | Equivalent, as those batches said: the statement splitter leaves the `;` out of a statement's tokens, so there is never one to trim. |
| `learn/fixes.py` | 215 (×2) | `start <= fix start` to `<`, and `fix start < fix end` to `<=` | Equivalent, as those batches said: a fix never starts on the `SELECT` or `WITH` the read starts at, and is never empty. |
