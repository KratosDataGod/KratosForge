# Mutation testing, batch 595

A re-score of `onelake.py`, OneLake addressing and the Files area: checked table names and ids, the lakehouse and workspace roots, the table API's schema and table listings, and the DFS API's file listings, reads, downloads, uploads, folders and deletes, with OneLake's refusals in one line. It was first scored in batch 4 at **72.0%** before and **99.3%** after (point, a sample of 150 of 190), with 1 equivalent mutant, and last in batch 37 at **100%** (boundary only, all 11). Since batch 37's `main` (a9e1bd2e, 2026-11-15), four commits changed it: #2944 (a large commit carrying that day's work, where the file shows as new in the history), #2949 (`workspace_root`, for OpenLineage), #3241 (junk replies refused by name: `OneLakeBadReply` for listings that aren't OneLake's) and #3443 (Windows hardening: an upload whose connection drops says what happened to the file, and the steps on the new file are sent again). The module grew from 190 to 249 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 249 mutants, so a sample of 150 was run. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. A first "before" run was stopped partway by the session's time limit and isn't used; the run was then made again from the start.

The test set was batch 4's (and batch 37's): test_onelake_writes, test_contract_onelake, test_paging, test_profile_paths and test_onelake_mutation. None of them reads `docs/`, `examples/` or `app/`. test_onelake_log_retention, on `main` today, was left out: it takes over two minutes a run. The after run (in brackets in the table) added the new file and six files on `main` that test the new code: test_remote_replies_fuzz, test_table_uris, test_lost_replies, test_publish_edges, test_notice_retries and test_paging_complete.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. They use a fake HTTP session, so nothing leaves the PC.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `onelake.py` | the 5 files of batch 4 (+ test_onelake_mutation_b, test_remote_replies_fuzz, test_table_uris, test_lost_replies, test_publish_edges, test_notice_retries, test_paging_complete) | 150 of 249 (145 + 5) | 124 / 26 | **82.7%** | 120/145 → 144/145 | 4/5 → 5/5 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **onelake.py**:
  - A table name that is empty, has a character Fabric doesn't allow, has edge spaces, or is `.` or `..` is refused; one with an inner space or dot is kept.
  - A workspace or lakehouse id that is empty, `.`, `..`, or has a slash or a space is refused, each by its kind. `workspace_root` is the container part of the address, and checks the id too.
  - A 429 says OneLake is limiting requests.
  - A schema listing whose records aren't objects, or whose names aren't text or are empty, is a `OneLakeBadReply`.
  - A listed file without a length is size 0. A length of 19 digits is read; one of 20, `1e3` or `-1`, a name without the lakehouse part, or a name that isn't text is refused, as "list Files" also at the lakehouse root.
  - A shortcut probe may look at the lakehouse root.
  - A dropped upload says what happened to the file: at the rename, it may have its old content or its new one; before it, it wasn't changed.
  - A create whose connection keeps dropping is sent four times, with waits of 2, 4 and 8 seconds, and then the new file is deleted by its own name (not recursively, with a 300-second limit). A rename whose connection drops is sent once.
  - → `test_onelake_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `onelake.py` | 400 | `dest.unlink(missing_ok=True)` to `False` | Equivalent, as batch 4 said (line 311 then): the download had opened the file for writing, so it exists. |
