# Mutation testing, batch 726

This batch scores one module for the first time: `companion/capabilities.py`. It ran with `--kinds all`, so the score would include boundary mutants along with the earlier kinds; this module has no `<` or `>` comparisons, so it has none.
- The module is what a paired phone can call (MC-005): PC status, the run feed, one run, changes since a version, cancel, the items allowed from the phone, and starting one of them. They live in a registry of their own (`companion_registry`), never in the one AI tools use. A failed SQL run's message is cut to its first clause, and a Fabric job can't be cancelled from the phone. Its one commit is a930bda279 (#3491, the Mobile companion PoC). Its tests are test_companion_channel, test_companion_registry and test_companion_service.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so all 60 were run. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. The kills don't end in a streak of near-identical times. Nothing in the tests reaches a real phone or relay: the phone is a key made in the test, and the new tests use a stand-in run feed. The "after" figure is a run of the 17 survivors again (`--only`) with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/capabilities.py` | test_companion_channel, test_companion_registry, test_companion_service (+ test_companion_capabilities_mutation_b) | 60 of 60 (60 + 0) | 43 / 17 | **71.7%** | 43/60 → 60/60 | none | 60 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- What each call asks the run feed for by default: PC status asks for up to 200 active runs, the run list for 50 runs of any state, and the changes call for changes since version 0 of no epoch.
- Only a failed SQL run has its message cut. A SQL run with no message keeps an empty one, and a notebook run's message is kept whole.
- Cancelling a run that is gone is refused as not found.
- Starting an allowed item answers the item it started and its name.
- Each capability's input limits are pinned: a run list of 1 to 200 runs, changes since version 0 or later with an epoch of up to 64 characters, a run ID of up to 200 characters, and an item ID of up to 64. Every output is an open object, since the rows carry any field. Cancel and start each have 30 seconds.
- These tests are in `test_companion_capabilities_mutation_b.py`.

### Mutants left, and why

None.
