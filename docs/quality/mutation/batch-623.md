# Mutation testing, batch 623

A re-score of `sqlcompat/rules.py`, the SQL compatibility rules behind the SQL editor's and the notebook's compatibility check. It was first scored in batch 11 at **91.3%** (point mutants, 150 of 1,133), its boundary mutants in batch 39 at **87.3%** (71 of 71), and last in batch 171 at **95.8%** (kinds all, all 1,212 mutants, uncapped), with 50 equivalent and 1 not shown to differ. Since batch 171's `main` (bdf2c1775, 2026-11-19), one commit changed it: 34d020688f (DEFAULT isn't supported on Fabric Warehouse and the endpoint, WR-700, DDL-012, #3445, merged 2026-11-29), which adds the reader for DEFAULT in INSERT, UPDATE and MERGE. It now has 1,317 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Unlike batch 171 this run is capped: the module has 1,317 mutants, so a sample of 150 was run. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 171's: test_sqlcompat_rules_mutation, test_sql_compat, test_boundary_mutation_3, test_sqlcompat_analyzer_mutation, test_sqlcompat_practices_mutation, test_sqlcompat_profiles_mutation, test_sql_practices, test_snowflake_sql_variadic, test_learn_fixes, test_learn_fixes_edges, test_learn_guides, test_localdata_engine_mutation, test_tsql_contract and test_sqlcompat_rules_uncapped. `test_learn_guides.py::test_the_shipped_guides_are_the_docs` reads `docs/`, so it was left out with `--deselect`; test_practice_docs reads `docs/` too and was left out, as in batch 171. test_sqlcompat_default_rule came with #3445; it was run on the 15 survivors (in brackets in the table) and killed 3. New tests were written for 3 more, less 9 that are equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each new kill and each equivalent mutant below was also checked by hand, by applying the mutant to a copy. The "after" figure is from a run of the 15 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sqlcompat/rules.py` | the 14 files of batch 171 (+ test_sqlcompat_default_rule, test_sqlcompat_rules_mutation_b) | 150 of 1,317 (140 + 10) | 135 / 15 | **90.0%** | 126/140 → 132/140 | 9/10 → 9/10 | 141 / 9 | **94.0%** | 9 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **sqlcompat/rules.py** (all in the new DEFAULT reader):
  - DEFAULT in a VALUES row is found, in the first row and in a later one, and DEFAULT inside a call or in the select list of INSERT ... SELECT isn't a VALUES row. test_sqlcompat_default_rule kills these three; the new file checks them too, with three rows.
  - `= DEFAULT` after the SET list's FROM or WHERE isn't a SET item; `SET a = DEFAULT WHERE ...` is.
  - A statement that ends at DEFAULT (`INSERT INTO t DEFAULT`), or inside its VALUES row (`VALUES (1, DEFAULT`), is read without failing.
  - → `test_sqlcompat_rules_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sqlcompat/rules.py` | 1255 | `return False` to `return None` in `_update_statistics` | Equivalent, as batch 171 said: every caller only tests the result's truth. |
| `sqlcompat/rules.py` | 416 | the SYN-007 fallback token `toks[-1]` to `toks[-0]` | Equivalent, as batch 171 said of this fallback: a statement ends where its last token ends, so the last token is found either way. |
| `sqlcompat/rules.py` | 618 | `_args(s, i + 1)` to `_args(s, i)` for ISNULL | Equivalent, as batches 11 and 171 said: the name and the `(` are at the same depth, so the same `)` and commas are found. |
| `sqlcompat/rules.py` | 470 | `_after_top`'s scan stops before index 0 (`-1` to `-0`) | Equivalent: a `(` at index 0 gives `k > 0 and ...`, which is False, the same as the scan's own `return False`. |
| `sqlcompat/rules.py` | 902 | `_in_set`'s scan stops before index 0 | Equivalent: token 0 starts the statement. It would have to be SET at DEFAULT's depth to change the answer, and a statement that starts with SET isn't an UPDATE or MERGE. No statement tried by hand gave a different result. |
| `sqlcompat/rules.py` | 917 | `_in_values_row`'s scan for the row's `(` stops before index 0 | Equivalent: a `(` at index 0 and none found (-1) both end the `while p >= 1` loop, which returns False. |
| `sqlcompat/rules.py` | 927 | the later-row scan's fallback `-1` to `0` | Equivalent: 0 and -1 both end the `while p >= 1` loop. |
| `sqlcompat/rules.py` | 922 | `p >= 2` to `p > 2` before a later row | Equivalent: at 2 the statement would start with `)` and `,`, so no VALUES comes before it; both answers are False. |
| `sqlcompat/rules.py` | 783 | `toks[i - 1].depth == 0` to `toks[i - 0].depth == 0` in `_is_ctas` | Equivalent: the token right before a depth-0 INTO is at depth 0 too, since a `)` takes its outer depth (analyzer.py), so both checks read the same. Seven SELECT ... INTO statements on three targets gave the same findings by hand. |

Batch 171's one mutant not shown to differ (FN-001 `a <= h.start < b` to `<= b`, line 420 today) wasn't in this sample.
