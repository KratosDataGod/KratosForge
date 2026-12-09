# Mutation testing, batch 663

A re-score of `magics.py`, which finds line magics and `!` lines in notebook cells (skipping those inside strings, brackets and joined lines), splits a magic's arguments as Windows does, splits Spark SQL into statements, and reads a cell's language from its first line. Batch 33 first scored it (98.0% after), batch 164 its boundary mutants, and batch 227 last scored it at **97.5%** (kinds all, uncapped), with 6 equivalent mutants. Since that run's `main` (8d93c5070, 2026-11-23), two commits changed it: #3328 (a 2,000-cell notebook opens and saves within a budget; `_lines` skips the scan for code without `%` or `!`) and #3435 (WR-139: magics at their edges, among them `_closes`, which decides whether a `\"` ends a quoted argument). The module grew from 240 to 307 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 307 mutants, so a sample of 150 was run. The test set was batch 227's ten files and test_notebook_magics_uncapped, plus test_notebook_magics_fuzz and test_notebook_magics_wr139, which are on `main` today. They first passed once on the unmutated copy. `test_databricks_notebook_helpers.py` reads `docs/`, so it was left out, as in batches 33 and 227. The "after" run reran the 3 survivors that needed tests with `--only`, with the new test file added.

Six mutants failed only after 220 to 311 seconds: each stops a scanning loop from moving on (`i += 1` to `i += 0` at lines 74, 94 and 251, `j += ... else 1` to `else 0` at line 87, `i + 3` to `i - 3` at line 83, and the `--` comment test negated at line 236). They are the kind batch 227 found hang. Two of them grew to about 13 GB and were stopped by the machine's out-of-memory killer. Five were checked by hand: each hangs the module's own `find` or `returns_rows` on a short input such as `x = "a(b"` and `%time y`, where the original answers at once. The sixth (line 83) is batch 227's line 79 mutant, which it found still in `_scan`'s loop after 300 seconds. So the six count as killed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `magics.py` | test_notebook_magics, test_notebook_magics_mutation, test_notebook_magics_windows, test_opportunities_analyzers_mutation, test_notebook_magics_boundary, test_notebook_formats_edges, test_notebook_formats, test_databricks_magics, test_notebook_practices, test_code_format, test_notebook_magics_uncapped, test_notebook_magics_fuzz, test_notebook_magics_wr139 (+ test_magics_mutation_b) | 150 of 307 (147 + 3) | 138 / 12 | **92.0%** | 136/147 → 139/147 | 2/3 → 2/3 | 141 / 9 | **94.0%** | 9 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **magics.py** (`words`, through the `_closes` that #3435 added):
  - Only a backslash followed by a quote is the `\"` pair: `"\" """` is one word, `" `, as the rest after the pair leaves a quote open.
  - A pair before a space ends the word only when the rest of the line, read from just after the pair, closes every quote: `\"\" \"\"` is two words of two backslashes, and `\"\" "'\" '` is one word.
  - → `test_magics_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `magics.py` | 144 | `out = [False] * (n + 2)` to `[True] * ...` | Equivalent: `out[n]` is set to `True` and every place below it is set in the loop. The one other place, `out[n + 1]`, is never read: `out[j + 2]` is read only for a `\"` pair, which needs `j + 1` inside the line. |
| `magics.py` | 144 (three) | the lists' length `n + 2` to `n + 3` | Equivalent: the reads go no further than index `n`, so a longer list only adds a place that is never read. |
| `magics.py` | 214 (two) | the bracket depth's step, `token == '('` negated or `==` to `!=` | Equivalent, as batches 33 and 227 said (their line 189): only `depth == 0` is compared, and flipping every step's sign keeps that the same. |
| `magics.py` | 238 (two) | `i < 0` to `i < 1` and to `i <= 0` after looking for the end of a `--` comment | Equivalent, as batches 33, 164 and 227 said (their line 213): the search starts at the comment's own `-`, so it finds a later newline or none (-1), never 0. |
| `magics.py` | 243 | `end < 0` to `end < 1` after looking for `*/` | Equivalent, as batches 33, 164 and 227 said (their line 218): the search starts two characters in, so it finds 2 or more, or -1, never 0. |
