# Mutation testing, batch 601

A re-score of `notebook_versions.py`, the version history of notebooks on this PC: a version on each save (coalesced within 5 minutes), named checkpoints, how long versions are kept, the small index beside them and how it is rebuilt, and which version files are read back at all. It was first scored in batch 4 at **74.6%** before and **96.2%** after (point mutants only, 130 of 130), and last in batch 160 at **80.0%** before and **100%** after (boundary only, 5 of 5). Since batch 160's `main` (4ddd3662, 2026-11-18), two commits changed it: #3240 (Windows hardening, here a long-path message for a kept copy) and #3380 (app state files: a damaged entry is skipped or refused by name), which added the checks `_ok_time` (a time from 1970 to before 3000) and `_ok_cells` on each version file and index entry read. The module grew from 135 to 146 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 146 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 160's: test_notebook_versions, test_notebook_versions_service_edges, test_notebook_versions_mutation and test_notebook_versions_boundary, plus test_notebook_versions_large, which is on `main` today. None of them reads `docs/`, `examples/` or `app/`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `notebook_versions.py` | the 4 files of batch 160, test_notebook_versions_large (+ test_notebook_versions_mutation_b) | 146 of 146 (139 + 7) | 135 / 11 | **92.5%** | 130/139 → 134/139 | 5/7 → 7/7 | 141 / 5 | **96.6%** | 5 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **notebook_versions.py**: six survivors were in the checks on a version file that #3380 added. No test wrote a version with an odd time or no cells list.
  - A version kept at the first instant of 1970 (time 0) reads back, from the file and in the list.
  - A notebook with no `cells` list (only metadata) reads back, also when the index is rebuilt from the files.
  - A version whose time is a flag (`true`), text, negative, or the first instant of the year 3000 isn't read: opening it says "That version isn't kept any more."
  - A version whose cells hold text, not cells, isn't read either.
  - → `test_notebook_versions_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `notebook_versions.py` | 100 | `_all`'s `return []` dropped | Equivalent, as batch 4 said: its only caller checks the folder first. Without the `return`, a glob of a missing folder finds nothing too. |
| `notebook_versions.py` | 105 | `r.get("t", 0)` to `1` in `_all`'s sort | Equivalent, as batch 4 said: every record read has `t`, and `_read` now checks it is a time. |
| `notebook_versions.py` | 125 | the index's `indent=0` to `1` | Equivalent, as batch 4 said: layout only. |
| `notebook_versions.py` | 185, 199 | `unlink(missing_ok=True)` to `False` for a replaced or pruned version | Equivalent, as batch 4 said: the replaced or pruned version is listed, and the list names exactly the files in the folder, so its file exists. |
