# Mutation testing, batch 640

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The run feed for the mobile companion: one list of what is running on this PC and what ran, read from each run type's own status call, and the changes since a version for the phone's long poll (`companion/feed.py`, MC-001).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 212 of 212 mutants ran (202 point + 10 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_companion_channel, test_companion_feed, test_companion_page and test_companion_service, about 7 s a session. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Four kills, picked at random (35, 153, 135 and 209), were run again by hand without `-x`, and each failed real tests.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/feed.py` | test_companion_channel, test_companion_feed, test_companion_page, test_companion_service (+ test_companion_feed_mutation) | 212 of 212 (202 + 10) | 171 / 41 | **80.7%** | 166/202 → 202/202 | 5/10 → 10/10 | 212 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **companion/feed.py**:
  - Names are cut at 120 characters and messages at 300, and a failing source's status at 80.
  - 500 removals are remembered, and the 501st forgotten means `reset`. A removal already seen isn't given again.
  - Each source asks the engine for its own number of runs (pipelines and Fabric jobs 50, proofs and side-by-side runs 20), and a list gives 50 runs unless asked, at least 1 and at most 200.
  - The epoch is 16 hex characters.
  - A time that isn't text or a number is none, and a time with its own offset keeps it.
  - Seconds are rounded to a tenth. Progress of nothing done yet is progress, and progress may reach its total.
  - SQL progress needs two statements or more and counts from none: a statement not given is 0, and a running one isn't counted yet.
  - Four notebooks are named as three "and 1 more".
  - A row can't cancel unless told to. A running or pending pipeline can be cancelled, a comparison running in Fabric says so, and a Fabric job needs both its workspace and its item to cancel.
  - Proofs, comparisons and Fabric jobs carry their message, and proofs and comparisons are named after their notebook.
  - A running row's other changes still count as a change (only its seconds are left out), and a row whose keys come in another order hasn't changed.
  - → `test_companion_feed_mutation.py`.

### Left

None.
