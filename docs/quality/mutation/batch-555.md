# Mutation testing, batch 555

A re-score of `leases.py`, the per-table write leases that keep two writers off one table: the file lock across processes, the lease files in a local folder or in OneLake with conditional writes, when a lease counts as expired (on the store's clock where it gives one), the renewer, and the check right before a commit. It was last scored in batch 4 at **98.0%** (point mutants only, 150 of 223, with 3 left), and its boundary mutants in batch 37 at **100%** (13 of 13). Since batch 4's `main` (f073d852c, 2026-11-12), three commits changed it: 266bade15 (#2944, the product data check), 1316c276a (#3110, the control plane's conditional store) and c88e0c642 (#3380, app state files: a damaged entry is skipped or refused by name). The module grew from 223 to 249 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 249 mutants, so a sample of 150 was run (143 point, 7 boundary). The test set was batch 4's (test_leases_edges, test_leases_local, test_table_leases, test_lease_before_commit, test_lease_clock_skew and test_leases_mutation), batch 37's test_boundary_mutation_2, and two files on `main` today that hold leases: test_state_files_fuzz (from #3380) and test_lease_across_sleep. test_boundary_mutation_2 was missed in the first run, so the 9 survivors of that run were run again with it; it killed 1 (in the table's "before"). As in batch 4, test_concurrent_writers was left out: it runs several processes at once. No test in the set reads `docs/`, `examples/` or `app/`.

Seven kills took 85 to 303 seconds. Each is a lock or renewer wait that, once mutated, never gives up or never renews, until a test's own limit fails it; none reached the timeout.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run gave the 7 non-equivalent survivors with the new file first; each one fails on it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `leases.py` | batch 4's set, test_boundary_mutation_2, test_state_files_fuzz, test_lease_across_sleep (+ test_leases_mutation_b) | 150 of 249 (143 + 7) | 142 / 8 | **94.7%** | 136/143 → 141/143 | 6/7 → 7/7 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **leases.py**:
  - The file lock makes the folders it needs, two levels deep.
  - A request's timeout is a ninth of the lease, and never more than a minute.
  - With no store clock, a body's expiry is trusted up to exactly a second past its length ahead of now (121 s of a 120 s lease). Past that it is damaged, and runs out a length after its file was written: written 60 s ago it is still live, 121 s ago it has expired.
  - The renewer tries every third of the length (30 s of 90 s).
  - → `test_leases_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `leases.py` | 181 | `tmp.unlink(missing_ok=True)` to `False` | Equivalent: the copy was just written, so it exists (as batch 4 said). |
| `leases.py` | 161 | `sha1(..., usedforsecurity=False)` to `True` | Equivalent: the flag only says what the hash is for; the etag is the same. |

Batch 4's other two left mutants (`range(10)` to `range(11)`, and the `_body` clock swap) weren't in this sample.
