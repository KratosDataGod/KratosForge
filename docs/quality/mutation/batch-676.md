# Mutation testing, batch 676

This batch scores one module for the first time: `excellence/portfolio.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module scores one capacity from the pooled outcomes of the controls that bear on it, across the workspaces on it, and marks every workspace or capacity nobody assessed as a gap rather than leaving it out (`excellence/portfolio.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own. The module doesn't use DuckDB.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/portfolio.py` | test_excellence_portfolio (+ test_excellence_portfolio_mut676) | 131 of 131 (129 + 2) | 114 / 17 | **87.0%** | 114/129 → 128/129 | 0/2 → 2/2 | 130 / 1 | **99.2%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The limits are exactly 500 snapshots and 1,000 workspaces: 500 and 1,000 are taken, and one more of either is refused with a message that names the limit and the count.
- `relevant` answers `True` for an outcome on the capacity itself and `False` for another capacity's, as well as for items on workspaces on and off the list.
- A profile is checked for finite numbers inside lists and nested objects too, and a flag (`True`/`False`) in it is valid.
- A failure that rests only on inferred evidence (advisory) keeps the snapshot's advisory finding in the capacity's findings.
- When two snapshots of a workspace have the same time, the later fingerprint wins, even where the canonical text alone would pick the other one.
- A workspace's name is the one its snapshot lists for that workspace, not the first one listed.
- The evidence's oldest and newest times span every snapshot used, with or without fingerprints, including a capacity snapshot without one.
- Only outcomes on this capacity are taken from the capacity's snapshot, not another capacity's.
- A workspace nobody assessed gets gaps only for workspace and item controls in the scored dimensions.
- These tests are in `test_excellence_portfolio_mut676.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/portfolio.py` | 194 | `cap_snap.get("fingerprint") or cap_snap["assessed_at"]` to `and` | Equivalent: the `used` keys only remove duplicates before the oldest and newest times are taken. The capacity's snapshot is usually also a workspace's snapshot, with the same time. Another key could clash only if some snapshot's fingerprint were the text `None` or a timestamp. |
