# Mutation testing, batch 629

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Optimization records: their lifecycle, version-aware updates, rollback, reversal and retirement (`savings/records.py`, ESI-301).

The run was at `main` 542d5a41b (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 329 of 329 mutants ran (319 point + 10 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_savings_records, about 2 s a session. It is the only test file that imports the module, and no other module imports it yet. It doesn't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. A first try at the "before" run was cut short by a time limit on the shell, not by the tool, so it was run again from the start; its first 285 results matched. No mutant's run timed out.

The "after" runs used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. The first left 14 mutants, which more tests then killed in a second run of those 14 alone. Before each, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `savings/records.py` | test_savings_records (+ test_savings_records_mutation) | 329 of 329 (319 + 10) | 276 / 53 | **83.9%** | 272/319 → 319/319 | 4/10 → 10/10 | 329 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **savings/records.py**:
  - Input nests up to 8 levels and no further, counted from the top (a list of ledger events included).
  - `create` refuses what isn't a `links` proposal: no record, an empty fingerprint, a version other than 1, a wrong record id, rollback or an optimized reference already set, a column a record doesn't hold, and a time that isn't one.
  - `history` refuses an empty or non-list history, a row that isn't a dict, rows of two optimizations, a first state other than proposed or open, and a later row with the wrong id.
  - A change must be a dict with known keys; a reason must be text, is needed only where the state needs one, takes a tab and up to 500 characters, and refuses other control characters.
  - Times: a value that isn't text or a datetime, text that isn't a time, and a datetime without its time zone are refused; a change at the head's own time sorts one microsecond after it.
  - Rollback information: its form, extra keys, method and targets are checked; a given `restore_ref` is used; the note is optional; it is stored with its keys sorted; reverting a stored row with no rollback is refused.
  - A refused move lists where the state can go, or says it is final.
  - Retries: the stored row comes back with what it was based on, nothing written, and the rollback plan for a revert; a different change from the same version is a conflict. A new row carries its version, state, previous state, device and id.
  - `reverse` refuses ledger events that aren't a list or have no `execution_id`, and re-attributions that aren't results or still credit it by their list or through a layer; another optimization's unsplit share doesn't stop this one's reversal; a layer at the same order, or before, isn't flagged as later. A layer order that isn't a whole number counts as 0.
  - `accrues` at the exact implementation and rollback times.
  - → `test_savings_records_mutation.py`.

### Left

None.
