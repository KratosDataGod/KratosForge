# Mutation testing, batch 755

A re-score of `sqlcompat/analyzer.py`, the compatibility report's statement splitting: it reads a script into statements at `;` and T-SQL's `GO`, each with its tokens, and places a parse error in the text. Batch 32 scored it at **94.9%** (point mutants), batch 164 its boundary mutants at **85.7%** (all left equivalent), batch 243 at **93.3%** (kinds all) and batch 532 at **93.3%** (kinds all, no new tests), each time with 9 equivalent mutants and 1 unreachable (#2674). Since batch 532's `main` (be5ef815c, 2026-11-28), one commit changed it: #3551 (WR-627), which rewrote `_GO_LINE`, the pattern for a `GO` line's comments, so a line that isn't GO is turned down in one pass. It added a comment of three lines, so the lines below it moved by 3; the mutant count is still 175.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 175 mutants, so a sample of 150 was run (143 point, 7 boundary). The test set was batch 532's 13 files: test_sql_compat, test_sqlcompat_analyzer_mutation, test_sqlcompat_analyzer_boundary, test_sqlcompat_rules_mutation, test_sqlcompat_rules_uncapped, test_tsql_contract, test_sql_practices, test_learn_fixes, test_learn_fixes_edges, test_learn_labs, test_platforms_mutation, test_boundary_mutation_3 and test_sqlcompat_analyzer_rescore. They first passed once on the unmutated copy. Nothing was deselected; the tests in the set that read `docs/` skip themselves when it isn't there.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sqlcompat/analyzer.py` | the 13 files of batch 532 | 150 of 175 (143 + 7) | 140 / 10 | **93.3%** | 134/143 → 134/143 | 6/7 → 6/7 | 140 / 10 | **93.3%** | 9 equivalent, 1 unreachable (#2674) |

No bugs were found. No new tests were needed: the ten survivors are the ten that batches 243 and 532 left. #3551's new pattern is a constant, which the tool doesn't mutate, and its tests are in test_sqlcompat_analyzer_mutation.

### What the survivors were, and the tests that now kill them

- **sqlcompat/analyzer.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sqlcompat/analyzer.py` | 188 | `return int(error["start"])` to `None` | Unreachable, as batches 32, 243 and 532 said (532's line 185): the supported sqlglot versions' errors have no `start` (#2674). |
| `sqlcompat/analyzer.py` | 90 | `go_line_end = -1` to `0` | Equivalent, as batches 243 and 532 said: no token starts before 0, so nothing is skipped either way. |
| `sqlcompat/analyzer.py` | 92 | `t.start < go_line_end` to `<=` | Equivalent, as batches 164, 243 and 532 said: no token starts at the newline or the end of the script. |
| `sqlcompat/analyzer.py` | 96 | `t.token_type == VAR` to `!=` | Equivalent, as batches 32, 243 and 532 said: sqlglot's T-SQL tokenizer makes every `go` a `COMMAND` token. |
| `sqlcompat/analyzer.py` | 99, 133 (2 each) | `find` from `t.end - 1` or `t.end` | Equivalent, as batches 32, 243 and 532 said: both places are inside the `GO` token, which has no newline. |
| `sqlcompat/analyzer.py` | 100 | `end == -1` to `end == 0` | Equivalent, as batches 243 and 532 said: the search starts after `GO`, so it never finds a newline at 0. |
| `sqlcompat/analyzer.py` | 132 | `rfind` from 1 instead of 0 | Equivalent, as batches 32, 243 and 532 said: it only misses a newline at 0, and the line is stripped before it is compared. |
