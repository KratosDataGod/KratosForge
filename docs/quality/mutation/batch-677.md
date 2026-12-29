# Mutation testing, batch 677

This batch scores one module for the first time: `api_matrix.py`. It ran with `--kinds all`, but the module has no `<`, `<=`, `>` or `>=` to swap, so there are no boundary mutants.
- The module is the Fabric API capability matrix (FEA-106) of the excellence assessment. For each read, it records the scopes, role, paging, long-running flag and throttling bucket. It also records which evidence kinds each read feeds, which controls depend on it, and the markdown table that the doc page holds (`excellence/api_matrix.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). Every mutant ran, since the module has fewer than 150. Test files were given to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder, which was removed when the session ended, and no folder 40 or more levels deep was left. No `-k` filter was used. No mutant's run timed out.

`test_doc_matches_module` in `test_excellence_api_matrix.py` reads `docs/optimize/excellence-api-matrix.md`. The tool's copy of `sidecar/` has no `docs/`, so that test was deselected with `--deselect`. It is the only test that compared the whole markdown table, so most of the "before" survivors are in the table and the flags it shows. The new tests check the table from the module alone.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The new tests also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/api_matrix.py` | test_excellence_api_matrix, with test_doc_matches_module deselected (+ test_excellence_api_matrix_mut677) | 44 of 44 (44 + 0) | 24 / 20 | **54.5%** | 24/44 → 44/44 | none | 44 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Only Get item definition and Get Git status are long-running operations. Every other read is not. Each row of the table says Yes or No to match.
- No read is admin-only, and every read is checked on the matrix's date.
- An endpoint is frozen, so it can't be changed after the matrix is built.
- A row starts with the call linked to its reference page. The notes follow it after one space, and a row without notes has no trailing space. Then come the scopes, the role, the controls that depend on the read (sorted), and the date it was checked.
- An admin-only read is marked "(Fabric administrator)". An unchecked read says "not checked", and a read no control uses says "none".
- A `|` in a cell is escaped.
- The local Capacity Metrics source has a row of its own, and the evidence table follows the endpoint table after a blank line.
- These tests are in `test_excellence_api_matrix_mut677.py`.

### Mutants left, and why

None.
