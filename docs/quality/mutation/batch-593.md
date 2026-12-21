# Mutation testing, batch 593

A re-score of `optimize/shared.py`, the active optimization lakehouse as this installation reads and writes it: the checks before a write (write access, and a schema version this app knows), the batched writes, and the reads of recommendations, their states and the observations behind them. Batch 87 scored it at **76.6%** (kinds all), then **97.8%** with 3 equivalent mutants. Since batch 87's `main` (26bde74c1, 2026-11-17), four commits changed it: 266bade15 (#2944, product data evening check), 11dd7a000 (#2962, fdopt_ schema version 2, so an older lakehouse is written with its own version's columns), ea26eab78 (#2977, sync states for results waiting on this PC) and 821601cf7 (#3410, a recommendation state a newer version wrote is refused, not a KeyError). It grew from 137 to 141 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 141 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 87's: test_optimize_shared, test_optimize_shared_edges, test_optimize_share_analysis, test_optimize_outbox, test_opportunities_share, test_optimize_service, test_optimize_service_edges, test_optimize_service_mutation, test_optimize_local_runs and test_optimize_shared_mutation. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" figure re-ran the 4 survivors with `--only` and test_optimize_shared_mutation_b added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `optimize/shared.py` | the 10 files of batch 87 (+ test_optimize_shared_mutation_b) | 141 of 141 (138 + 3) | 137 / 4 | **97.2%** | 134/138 → 136/138 | 3/3 → 3/3 | 139 / 2 | **98.6%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **optimize/shared.py**:
  - The schema version a write uses is the lakehouse's own: 1 for a lakehouse an app that knew only version 1 set up, this app's latest for one at it (`version or None`, not `and`).
  - A lakehouse that names no version at all is written with this app's columns (`self.version` is None). Batch 87 found `max(applied, default=0)` to `default=1` equivalent, as the check only refused a version above the latest. Since #2962 the version found is also the one written with, so `default=1` would write such a lakehouse with version 1's columns, and it is no longer equivalent.
  - → `test_optimize_shared_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `optimize/shared.py` | 337 | `maintain_order=True` to `False` when grouping a recommendation's first event | Equivalent, as batch 87 said (line 330 then): the groups are joined by recommendation id and the result is then sorted by change time and the unique id, so the group order never shows. |
| `optimize/shared.py` | 339 | `maintain_order=True` to `False` when grouping a recommendation's latest event | Equivalent, as batch 87 said (line 332 then): the same final sort fixes the order. |
