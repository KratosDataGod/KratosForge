# Mutation testing, batch 607

A re-score of `verify.py`, comparing two outputs of the same table (this PC's and Fabric's, or two tables or queries on the SQL page): the rules, keyed and whole-row matching, tolerances per column, the largest difference per column, the examples listed, and an export of every differing row. It was last scored in batch 90 at **80.0%** before and **99.3%** after (`--kinds all`, 150 of 246 mutants, 148 point and 2 boundary). Since batch 90's `main` (8838a247c, 2026-11-17), three commits changed it: #2944 (a product data check), #3304 (Compare data between two tables or queries on the SQL page, editor parity S34), which added stopping on a repeated key, examples of one kind, the columns that are the same and the export, and #3431 (a tolerance on a whole-number column applies, compared exactly, and whole-row pages count what they list). The module grew from 246 to 322 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 322 mutants, so 150 were sampled (146 point, 4 boundary). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 90's: test_prove, test_engine_compare_mutation, test_prove_service_edges, test_wizard, test_wizard_mutation, test_learn_service and test_verify_mutation, plus test_sql_compare and test_sql_compare_mutation, which #3304 added for the options Compare data asks of `verify.compare` and are on `main` today. None of them reads `docs/`, `examples/` or `app/`; the `app` folder test_prove names is inside its temporary folder.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `verify.py` | the 7 files of batch 90, test_sql_compare, test_sql_compare_mutation (+ test_verify_mutation_b) | 150 of 322 (146 + 4) | 138 / 12 | **92.0%** | 136/146 → 141/146 | 2/4 → 2/4 | 143 / 7 | **95.3%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **verify.py**:
  - A column that is text on one side and whole numbers on the other is compared as text: `abc` against 1 is a changed row, not a failed cast. (A test that a changed decimal-number column shows its largest difference, 1 and 0.5 for 1 against 2, was added first and didn't kill this mutant; it stays as a check.)
  - A relative tolerance below 1e-15 on a whole-number column is cut to 15 decimal places, so 1e-16 is no tolerance at all: 10^17 and 10^17 + 5 differ. A tolerance of 1e-15 itself is kept, and they match.
  - An export is handed batches of at most 65,536 rows (70,000 differing rows, so more than one batch), on DuckDB 1.5.6 and 2.0.
  - A key column spelled `ID` on one side and `id` on the other is still only the key: it isn't compared as a value column too.
  - Whole rows count the distinct rows each side has more of, one count per side (2 and 1, not the same number twice).
  - → `test_verify_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `verify.py` | 154 | `_INT_SPAN = 2 ** 66` to `3 ** 66` or `2 ** 67` | Equivalent: two 64-bit whole numbers differ by less than 2^65. An abs tolerance from 2^66 up holds for every pair either way, as `true` or as `d <= floor(abs)`, and both literals fit in a HUGEINT. |
| `verify.py` | 165 | `abs >= _INT_SPAN` to `>` | Equivalent: at exactly 2^66, `d <= 2^66` holds for every pair, the same as `true`. |
| `verify.py` | 167 | `rel >= 2` to `>= 3`, and to `> 2` | Equivalent: \|x - y\| is never more than 2 × greatest(\|x\|, \|y\|), so a rel of 2 or more holds for every pair, whether written as `true` or as the exact fraction test. |
| `verify.py` | 271 | `_keyed`'s default `full=False` to `True` | Equivalent: its only caller, `compare`, always passes `full`. |
| `verify.py` | 274 | `zip(kq, text, strict=True)` to `strict=False` | Equivalent: both lists are built from the same key list, so they are always the same length. |

Batch 90's equivalent mutant (`row[-2] > row[-1]` to `>=`, line 417 now) wasn't in this sample.
