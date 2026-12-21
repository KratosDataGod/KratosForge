# Mutation testing, batch 562

A re-score of `engines/databricks_workspace_sync.py`, syncing a folder with a Databricks workspace: which local files are listed, the size limit both ways, the Git folder check, the change times read, and the state kept after a push or a pull. It was last scored in batch 91 at **95.3%** (kinds all, 150 of 188 mutants, 3 of them boundary mutants), with 7 equivalent mutants. Since batch 91's `main` 705d4bce8, two commits changed it: 64c725a06 (junk replies from Databricks refused by name) and ae63977be (reader fuzz round 3). It grew from 188 to 201 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 201 mutants, so a sample of 150 was run. The test set was batch 91's: test_databricks_workspace_sync, test_databricks_workspace_sync_edges, test_databricks_sync_service and test_databricks_workspace_sync_mutation, plus test_databricks_workspace_sync_cov20, which is on `main` today. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. 16 mutants survived that set (134 / 16, **89.3%**). The two files added with the commits above, test_remote_replies_fuzz and test_reader_hardening_followups, were then run on those 16 and killed 4; the "before" figures count them. New tests were written for the other 12, less 6 that are equivalent.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_workspace_sync.py` | test_databricks_workspace_sync, test_databricks_workspace_sync_edges, test_databricks_sync_service, test_databricks_workspace_sync_mutation, test_databricks_workspace_sync_cov20, test_remote_replies_fuzz, test_reader_hardening_followups (+ test_databricks_workspace_sync_mutation_b) | 150 of 201 (147 + 3) | 138 / 12 | **92.0%** | 137/147 → 142/147 | 1/3 → 2/3 | 144 / 6 | **96.0%** | 6 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/databricks_workspace_sync.py**:
  - A get-status reply that isn't an object changes nothing and says so.
  - A change time sent as text of up to 20 digits is read as a number; 21 digits, `True` or text with a letter stops the compare.
  - A push keeps the state of the files it doesn't push.
  - A link to a file beside it in the folder isn't listed.
  - → `test_databricks_workspace_sync_mutation_b.py`.

### Left

| Module | Line | Mutant | Why |
| --- | --- | --- | --- |
| `engines/databricks_workspace_sync.py` | 61 | the `raise` removed for a `/Repos` path | Equivalent, as batch 91 said: the remote path pattern only accepts `/Users` and `/Shared` paths, so this line is never reached. |
| `engines/databricks_workspace_sync.py` | 131 | `follow_symlinks=False` to `True` in reading a file's size | Equivalent, as batch 91 said: links are already skipped by `is_file(follow_symlinks=False)` before the size is read. |
| `engines/databricks_workspace_sync.py` | 151 | `len(parts) > 1` to `> 0` | Equivalent, as batch 91 said: a valid remote path always has more than one part. |
| `engines/databricks_workspace_sync.py` | 151 | the default of 1 to 0 in the parts lookup | Equivalent, as batch 91 said: a valid remote path always starts with `Workspace`, `Users` or `Shared`, so the default is never used. |
| `engines/databricks_workspace_sync.py` | 151 | `len(parts) > 1` to `>=` | Equivalent, for the same reason as the line above. |
| `engines/databricks_workspace_sync.py` | 364 | `is_symlink() or parent != root` to `and` | Equivalent, as batch 91 said: the local listing never includes a link, and a plain name in the folder always has the folder as its parent. |
