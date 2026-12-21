# Mutation testing, batch 754

A re-score of `backup.py` on today's `main`, with `--kinds all`. It backs up the app's folder (and an agent's queue and alert databases) to a zip with a manifest, and restores one after checking it. It was last scored in batch 514 at **74.7%** before and **93.3%** after (kinds all), with 10 equivalent mutants; before that in batch 151 at **90.7%** (kinds all) and in batch 4 at **90.0%** (point mutants only). Since batch 514's `main` (7b43ff88, 2026-11-26), three commits changed it: #3392 (this PC's `keys/` folder is never backed up, with its own reason), #3675 (the AI sign-in browser profile is skipped) and #3676 (App Studio's `app-tools/` is skipped). None is an open bug fix. The module grew from 310 to 326 mutants.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 326 mutants, so a sample of 150 was run. The test set was batch 514's (test_backup, test_backup_edges, test_backup_integrity, test_backup_restore_whole, test_backup_mutation, test_backup_rescore and test_backup_mutation_b) and test_backup_audit_trails, which batch 514 named as missing from its set. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 12 survivors with `--only`, with the new file added.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.0.0. One of them replaces the module's `_too_long` with one that raises a refused-access error once, to stand for an error while planning a restore.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `backup.py` | test_backup, test_backup_edges, test_backup_integrity, test_backup_restore_whole, test_backup_mutation, test_backup_rescore, test_backup_mutation_b, test_backup_audit_trails (+ test_backup_mutation_c) | 150 of 326 (146 + 4) | 138 / 12 | **92.0%** | 134/146 → 139/146 | 4/4 → 4/4 | 143 / 7 | **95.3%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **backup.py**:
  - Files in this PC's `keys/` folder are never backed up, but a top-level file named `keys` is (line 87, `len(rel.parts) > 1` to `> 0`).
  - A backup whose file has another file's staging name (`a.txt` and `a.txt.restoring`) is refused, and so is one whose file is where another's folder goes (`a` and `a/b.txt`), each on its own (line 354, `or` to `and`).
  - An error while planning a restore that the restore can't name (access refused) is raised as it is (line 471, the `raise` removed).
  - A summary whose audit entry count isn't known says "0 audit entries" (line 624, the default 0 to 1).
  - A restore that stopped part way and couldn't put a file back says so (line 603, `back = False` to `True`).
  - → `test_backup_mutation_c.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `backup.py` | 422 | `no_checkpoint is not None and hasattr(...)` to `or` | Equivalent, as batches 4, 151 and 514 said: Python 3.12 and later have both. |
| `backup.py` | 273 | JSON `indent` 2 to 3 for the manifest | Equivalent, as batches 4, 151 and 514 said of the JSON indents: only the layout of JSON that is read back as JSON changes. |
| `backup.py` | 384, 510 | the copy buffer `1 << 20` changed, to `1 << 21` or to 0 | Equivalent, as batches 4, 151 and 514 said: only the read size changes, and 0 means the default. |
| `backup.py` | 599 | `dest.unlink(missing_ok=True)` to `False` when putting a restore back | Equivalent, as batch 151 said: that branch runs only for a file already swapped into place, which exists. |
| `backup.py` | 563, 604 | `exc_info=True` to `False` | Equivalent, as batches 4, 151 and 514 said: only the log line changes. |
