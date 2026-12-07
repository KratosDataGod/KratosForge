# Mutation testing, batch 715

This batch scores one module for the first time: `livetest.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The live test against a real Fabric workspace marked for tests: sign-in, the workspace, a lakehouse made and read, OneLake files, Delta writes, reads, appends, a merge and time travel, a missing item and a bad token. Opt-in checks add two concurrent Delta writers, a OneLake lease, a notebook published and run, a pipeline definition, the pipeline mailbox and the semantic model best-practice check. It deletes only what its own ledger lists, and writes result.json and summary.md without a token (`livetest.py`).

Its recent changes on `main` are #3218 (review follow-ups, the live test's `model.bpa`), #2913 (`model.bpa` runs the best-practice check once), the Delta deletion-vector default and #2944 (the product data evening check). No earlier page scored it. The tests that cover it are test_livetest, test_livetest_edges, test_livetest_cov3, test_livetest_mutation, test_redactor_characterization, test_contract_onelake and test_cli_tenant_commands. They use fakes for Fabric and OneLake and Delta tables on local disk, so no check reached a tenant.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 465 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. One test reads `docs/` (test_redactor_characterization's `test_the_audit_page_shows_this_table`), which the tool's copy of `sidecar/` doesn't have, so it was left out with `--deselect`. The kills don't end in a streak of near-identical times. The slowest kill (line 614, 304 seconds) failed real tests: with `in` swapped for `not in`, a job still running is treated as ended. The "after" figure is a run of the 11 survivors again (`--only`) with the new file added.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `livetest.py` | test_livetest, test_livetest_edges, test_livetest_cov3, test_livetest_mutation, test_redactor_characterization, test_contract_onelake, test_cli_tenant_commands (+ test_livetest_mutation_b) | 150 of 465 (149 + 1) | 139 / 11 | **92.7%** | 139/149 → 147/149 | 0/1 → 1/1 | 148 / 2 | **98.7%** | 1 timing only, 1 Windows only |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A bad token that OneLake refuses with 403 passes the check, and the detail says "Refused with 403." Only 401 was tested.
- A notebook run polled at exactly its deadline is polled once more, not cancelled (the boundary mutant).
- A notebook run, and a model check, that never finish say exactly "hadn't finished after 30 minutes; cancelled it." The tests only looked for "cancelled it", so the minutes could be anything.
- A model check that ends Completed but saved no findings fails with "ended Completed and saved no findings". With `or` swapped for `and`, it went on and failed with a TypeError instead.
- A made-up pipeline run that the mailbox marks as not verified, but for another reason than "couldn't find", fails the mailbox check.
- A lakehouse that answers 404 with an error code other than ItemNotFound or EntityNotFound is "Already gone."
- The two concurrent Delta writers start together: neither logs that it started without the other. With the barrier set for three, each writer waited its 60 seconds and then went on alone, and the check still passed.
- These tests are in `test_livetest_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `livetest.py` | 504 | a concurrent writer's thread is waited for 301 seconds, not 300 | Timing only: it changes only how long a writer still committing is waited for, and a test of it would take five minutes. |
| `livetest.py` | 729 | the mailbox's temporary folder is made with `ignore_cleanup_errors=False` | Windows only: only Windows can hold the queue files open when the folder is removed. Elsewhere the removal never fails, so both values behave the same. |
