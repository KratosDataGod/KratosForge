# Mutation testing, batch 610

A re-score of `sql_templates_service.py`, your own SQL templates for the Warehouse page's gallery: reading and writing a template file (its `-- key: value` header and its SQL), the places a template is kept (this PC and each Git repository opened here), and saving, importing, exporting and deleting one. It was last scored in batch 79 at **80.0%** before and **100%** after (`--kinds all`, 140 of 140 mutants, 132 point and 8 boundary). Since batch 79's `main` (1b1e47552, 2026-11-17), three commits changed it: #2944 (a product data check), #3191 (local files kept out of OneDrive) and #3240 (Windows hardening, here long-path messages for the export folder and a new file). The module still has 140 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 140 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. One mutant, `i += 1` to `i += 0` in `parse` (line 62), loops for ever on a header line; it was killed after 304 seconds, inside the limit, when a test stopped waiting. As in batch 79, it counts as killed. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 79's: test_sql_templates, test_sql_templates_edges, test_sql_queries_edges, test_sql_queries_mutation, test_file_replace and test_sql_templates_mutation. None of them reads `docs/`, `examples/` or `app/`; the `app` folders they name are inside each test's temporary folder.

Every mutant was killed, so no new tests were needed. The last mutants of the run (the boundary ones) were killed at about 8 seconds each, the length of a whole run, since the tests that kill them come last. Three of them were run again on their own to check they weren't false kills, and each was killed again.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql_templates_service.py` | the 6 files of batch 79 | 140 of 140 (132 + 8) | 140 / 0 | **100%** | 132/132 → 132/132 | 8/8 → 8/8 | 140 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed.

### Left

None.
