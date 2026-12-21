# Mutation testing, batch 626

This batch scores one module for the first time: `meta/engine.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module runs one metadata entity: it plans and reads the source (with a memory check), applies the clean rules, steps and checks, writes the table (append, overwrite, merge, Type 1 or Type 2 dimension, soft deletes, batched loads), saves the watermark, and records the run, including runs that stopped mid-write or never wrote their run-log row (`meta/engine.py`).
- Its recent changes on `main` are #3521 (local DuckDB memory limit and spill folder), #3402 (lineage correctness, source renames), #3443 (Windows hardening rounds 7 and 8), #3221 (lineage and metadata hardening) and #3361 (time travel inside the kept history).

Lane A started this batch and could not finish it: two uncapped runs (all 1,301 mutants) were cut short by container restarts. Lane B took it over on 2026-12-07 and used lane A's test set, its notes on equivalent mutants and its draft kill tests, which became the start of the new test file.

The run was at `main` 0da5bc0d3 (2026-12-07), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The module has 1,301 mutants (1,286 point and 15 boundary), so a sample of 150 was run. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The sample was run in two `--only` halves of 75, one after the other, so each stayed under two hours. The runs used no `-n` (xdist): with it, mutants on the batched writer's threads became false timeouts in lane A's runs. Each pytest session got a fresh temporary folder. The test set was the 29 files that import or exercise the module: test_meta_engine_mutation, test_meta_engine_cov3, test_meta_engine_cov5, test_meta_engine_cov5b, test_meta_engine_edges, test_meta_engine_more_edges, test_meta_engine_retries, test_meta_reads_types, test_meta_filtered_reads, test_meta_late_rows_deletes, test_stopped_run_leftovers, test_write_log_retention, test_unlogged_runs, test_schema_evolution, test_landing_zones, test_landing_manifest, test_keys, test_source_rename_gate, test_large_tables, test_out_of_memory, test_model_date_table, test_agent_mutation_b, test_agent, test_platform, test_meta, test_batches, test_delta_per_table, test_preflight and test_fabric_compute_mutation. They passed once on the unmutated copy first. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran all 14 survivors with `--only`, with the new test file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/engine.py` | the 29 files above (+ test_meta_engine_mutation_b) | 150 of 1,301 (147 + 3) | 136 / 14 | **90.7%** | 135/147 → 143/147 | 1/3 → 2/3 | 145 / 5 | **96.7%** | 5 equivalent |

One bug is known and was not fixed or pinned. Lane A found it, and lane B confirmed it on this `main`. A `[[clean]]` rule with `dedupe_keep = "newest:<column>"` keeps a row whose `<column>` is empty over a row that has a date. The rows are sorted with empty values last, and "newest" keeps the last row of each key, so the empty one wins. "oldest" is right. It has been sent to the module's owner. The new tests check only "oldest" with an empty value, so they don't depend on the bug.

### What the survivors were, and the tests that now kill them

- An error's chain of causes is followed for 20 errors and no further, when looking for an out-of-memory error.
- A batched load whose write failed reads no further batch.
- Files left by a stopped run are recovered only from a commit whose run was not saved and that names files.
- A merge into a table without soft deletes counts every row, even where the table has an `is_deleted` column.
- An empty column takes the table's type unless `overwrite_schema` is `true` in the contract; `false` and no setting act the same.
- Too many deletes are named by the limit: a share as a percent (`25%`), a count as keys.
- A sync conflict note names the first three files and then "and N more".
- A batch too big for free memory names the memory it needs with the headroom (the estimate times 3) and the memory free.
- A run that committed but never wrote its run-log row is recorded once its commit is exactly 15 minutes old, and not 1 ms before.
- These tests are in `test_meta_engine_mutation_b.py`. Most of them come from lane A's draft, which also covers mutants outside this sample.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/engine.py` | 1413 | the lookup's cast to a date negated | Equivalent, as lane A found: for a Date column the cast changes nothing, and a Datetime column compared with the Date `valid_from` and `valid_to` (midnights) picks the same rows as its date. Lane A checked this in 30-minute steps across 5 time zones. |
| `meta/engine.py` | 1977 | `_by_key`'s `maintain_order=True` to `False` | Equivalent, as lane A found: polars keeps equal rows in order without it too (checked on 10,000 and 1,000,000 rows, with one and two key columns and with empty keys). No test can tell them apart without depending on polars internals. |
| `meta/engine.py` | 699 | a commit's missing `timestamp` read as 1 instead of 0 | Equivalent: it only sets the commit's age, and 1 ms after 1970 is as far past the 15-minute wait as 0. |
| `meta/engine.py` | 1083 | `free or 0` to `free or 1` in the batch-too-big message | Equivalent: the message is only made when free memory is known and too small, so `free` is 0 there at most, and 0 and 1 byte both print as `0.1 MB`. |
| `meta/engine.py` | 1110 | the batches' newest watermark `top > state["wm"]` to `>=` | Equivalent: when the two are equal, keeping either one saves the same value. |
