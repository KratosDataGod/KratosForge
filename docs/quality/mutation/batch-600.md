# Mutation testing, batch 600

A re-score of `shortcut_service.py`, the OneLake shortcut command center: its rows and health, who reads a shortcut and whether the target lets them in, repointing, finding a moved target, undo, export, and shortcut requests with each environment's copy. Batch 15 first scored it at **69.3%** (point mutants, 150 of 366, 98.7% after, 2 equivalent). Batch 165 scored its boundary mutants last, at **66.7%** (6 of 6, 100% after). Since batch 165's `main` (4ddd3662, 2026-11-18), two commits changed it: a0489aa2c (local files stay out of OneDrive, #3191) and 26c78c04d (fuzz Delta logs, variable libraries, pipeline imports, App Studio and skins, #3450). It now has 390 mutants. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Each pytest session got a fresh temporary folder. The module has 390 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No mutant's run timed out.

The test set was batch 15's (test_shortcut_center, test_shortcut_fixes, test_shortcut_service_paths, test_state_writes, test_fail_closed, test_shortcut_request_envs, test_shortcut_request_retries, test_shortcut_watch, test_typed_errors and test_shortcut_service_mutation) and batch 165's test_shortcut_service_boundary. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 11 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `shortcut_service.py` | the 10 files of batch 15, test_shortcut_service_boundary (+ test_shortcut_service_mutation_b) | 150 of 390 (149 + 1) | 139 / 11 | **92.7%** | 138/149 → 147/149 | 1/1 → 1/1 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **shortcut_service.py**:
  - A request or change time without a zone is UTC, and one with a zone keeps it.
  - The roles read for a lakehouse are returned, read once per lakehouse, with the problem noted each time.
  - A target outside OneLake has no roles asked, even when it carries a workspace and item id.
  - A stored health detail, check time and first-seen time are shown on the row.
  - A target kind the app doesn't know is named as it is.
  - An export has a note only when it protected a cell.
  - Undo of a repoint with only an "after" is refused, and nothing is changed.
  - A 409 from Fabric without the AlreadyExists code is taken as "already there" when a request is approved.
  - An environment's copy is found by its folder and its name, not either one.
  - → `test_shortcut_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `shortcut_service.py` | 99 | `cached is not None and cached is not self._sc_recorded` to `or` | Equivalent, as batch 15 said (line 98 then): when `all_shortcuts` returns a finished read it always leaves the cache set, so the first test never decides the answer. |
| `shortcut_service.py` | 709 | `_sc_may_decide_twin`'s `return False` to `return None` | Equivalent: the answer goes to `via_request`, which is read only for truth. |
