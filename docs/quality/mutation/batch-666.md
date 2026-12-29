# Mutation testing, batch 666

A re-score of `meta/lineage.py`, which works out where each column of a metadata project's entities comes from (source, derive, lookup, key, framework or custom code), labels each link declared, inferred, opaque or unknown, and walks lineage upstream and downstream. Batch 34 first scored it, and batch 211 last scored it at **99.0%** (kinds all, uncapped), with 1 equivalent mutant. Batch 211 ran on a branch (`lineage-mutation` 5beec75, `main` with the lineage hardening, 2026-11-21). Since then, two commits changed the module on `main`: #3156 (an expression too long to parse no longer crashes the engine; an unreadable one shows as unknown) and #3221 (the lineage and metadata hardening itself, merged with batch 211). The module has 104 mutants, as in batch 211.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 104 mutants, so all of them ran. The test set was batch 211's: test_meta_lineage_mutation, test_lineage_edges, test_lineage_stale, test_lineage_expr_fuzz, test_lineage_scale and test_lineage. There are no other `test_meta_lineage*` mutation, re-score or uncapped files on `main`. The tests first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/lineage.py` | test_meta_lineage_mutation, test_lineage_edges, test_lineage_stale, test_lineage_expr_fuzz, test_lineage_scale, test_lineage | 104 of 104 (103 + 1) | 103 / 1 | **99.0%** | 103/103 → 103/103 | 0/1 → 0/1 | 103 / 1 | **99.0%** | 1 equivalent |

No bugs were found. No new tests were needed: the one survivor is the one batch 211 found equivalent.

### What the survivors were, and the tests that now kill them

None needed new tests.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/lineage.py` | 112 | `first_derived.get(c, -1) >= derive_at[col]` to `>` | Equivalent, as batch 211 said (its line 110): the two are equal only when `c` is `col` itself, and then `ref(c, col)` gives `src_inputs(c)` too. |
