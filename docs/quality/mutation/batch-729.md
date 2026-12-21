# Mutation testing, batch 729

This batch scores one module for the first time: `companion/allowlist.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module is the list of items the person marked "Allow from phone" on this PC (MC-005). A phone can start only what is on the list, and only while it is unchanged since it was marked. Each entry keeps a hash of what the schedule runs: its target, and a notebook's cells, lakehouse, workspace and compute, or every file in a pipeline's folder (up to 500 files and 50 MiB). Its one commit is a930bda279 (#3491, the Mobile companion PoC). Its tests are test_companion_channel, test_companion_feed and test_companion_page, and, through `capabilities.py`, test_companion_registry and test_companion_service.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so all 58 were run. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. The kills don't end in a streak of near-identical times. Nothing in the tests reaches a real phone or relay. The "after" figure is a run of the 20 survivors again (`--only`) with the new file added. One of them, mutant 49, survived that run; a test was added for it and it was run again alone with `--only`: killed.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/allowlist.py` | test_companion_channel, test_companion_feed, test_companion_page, test_companion_registry, test_companion_service (+ test_companion_allowlist_mutation_b) | 58 of 58 (56 + 2) | 38 / 20 | **65.5%** | 38/56 → 56/56 | 0/2 → 2/2 | 58 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A pipeline folder of exactly 500 files is hashed, and 501 is too many. One of exactly 50 MiB is hashed, and one byte more is too large to check.
- A pipeline folder that is gone is "missing", not a hash of nothing. An allowed pipeline whose folder is gone shows as missing, and starting it is refused as missing. One grown past the limits shows as changed.
- An allowed notebook that was deleted, or whose file is no longer JSON, shows as changed, and starting it is refused as changed.
- The hash ignores key order and keeps text as UTF-8, not ASCII escapes, so an entry allowed earlier keeps its state.
- `allow` answers the entry it kept, as it is in the file.
- A list file whose items aren't a mapping reads as an empty list, and allowing an item then still works.
- `allow` makes the data folder when it isn't there yet (mutant 49, `mkdir(parents=False)`).
- These tests are in `test_companion_allowlist_mutation_b.py`.

### Mutants left, and why

None.
