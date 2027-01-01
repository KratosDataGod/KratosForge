# Mutation testing, batch 806

A targeted re-score of lineage: `meta/lineage.py`, which works out where each column of a metadata project's entities comes from and walks lineage upstream and downstream, and `meta/openlineage.py`, which exports those links as OpenLineage run events. The batch is targeted at this week's merged code: only mutants on lines that 27c62e7a53 (#3790, WR-678, the save gate refuses a hook or derived column the contract leaves out) last changed were run. That commit made lineage list only the columns an entity writes (`_written`), gave `upstream` a note naming a hook or derived column the run drops (`_not_written`), made `downstream` draw no edge to a column the upstream doesn't write, and made the OpenLineage event read the upstream's table, not the column, for such an input. `meta/lineage.py` was last scored in batch 666 at **99.0%** (kinds all, 104 of 104), and `meta/openlineage.py` in batch 330 at **97.1%** (kinds all, 137 of 137). No other commit changed either module since those batches. No open fix on `main` touches them.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` (`--cap 100000 --seed 7 --kinds all --only` with the targeted indexes, so the plan holds every mutant), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. `meta/lineage.py` now has 115 mutants, 17 of them on the 23 lines from #3790; `meta/openlineage.py` has 181, 1 of them on its 3 lines from #3790. All 18 were run, none sampled out. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test sets were the earlier batches' (batch 666's for `meta/lineage.py`; batches 211 and 330's together for `meta/openlineage.py`, with test_openlineage_correctness, which is on `main` now), plus #3790's own tests of this code: test_upstream_contract_columns and test_contract_drops_columns. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. #3790's test_check_contract_columns runs the sample project and was not used. The "after" figure is from a run of the 2 survivors (`--only`) with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/lineage.py` (#3790 lines) | test_meta_lineage_mutation, test_lineage_edges, test_lineage_stale, test_lineage_expr_fuzz, test_lineage_scale, test_lineage, test_upstream_contract_columns, test_contract_drops_columns (+ test_meta_lineage_mutation_b) | 17 of 115, `--only` (17 + 0) | 15 / 2 | **88.2%** | 15/17 → 17/17 | none | 17 / 0 | **100%** | none |
| `meta/openlineage.py` (#3790 lines) | test_openlineage, test_openlineage_fuzz, test_openlineage_correctness, test_openlineage_mutation, test_meta_openlineage_mutation, test_lineage_edges, test_lineage_stale, test_lineage_expr_fuzz, test_lineage_scale, test_upstream_contract_columns, test_contract_drops_columns | 1 of 181, `--only` (1 + 0) | 1 / 0 | **100%** | 1/1 → 1/1 | none | 1 / 0 | **100%** | none, no new tests needed |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **meta/lineage.py**:
  - Line 168, `col not in e.columns` to `col in e.columns`, and line 169, the derived note's `return` dropped. The tests checked the note for a hook column the contract leaves out, but not for a [[derive]] column. Now a test derives `gross` in silver.orders, leaves it out of the contract, and checks that `upstream` says "silver.orders doesn't write gross. Its [[derive]] makes gross, but [contract.columns] doesn't list it, so the run drops it before the write". A second test keeps the short note for a column nothing makes.
  - → `test_meta_lineage_mutation_b.py`.

### Left

None. Batch 666's one equivalent mutant (`first_derived.get(c, -1) >= derive_at[col]`) and batch 330's four in `meta/openlineage.py` are on lines #3790 didn't change, so they weren't run here.
