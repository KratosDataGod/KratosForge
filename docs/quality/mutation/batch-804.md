# Mutation testing, batch 804

A targeted re-score of Lakehouse optimize and dedupe, aimed at the code merged this week. The batch takes the mutants on the lines that four commits last changed:
- #3799 (WR-677, 80fe4906c3): a one-file table's V-Order is read from its file's footer, since Fabric's OPTIMIZE commits nothing for one file (`_footer_v_ordered`, and `health` no longer advises V-Order for one file), and `maintenance_jobs.claimed` no longer cuts its list to the number of results.
- #3715 (Optimize follow-ups, c8a74c4058): a history error is named through `redact.describe` (`history_unreadable`), `_lock_key` reads `file://server/share/...` as a network folder, and a recommendation state a newer version wrote is shown short and on one line.
- #3800 (WR-668, dd9b39cd52) and #3812 (WR-681, 16ddf228dc): a `[[clean]]` rule's `dedupe_keep = "newest:<column>"` keeps a dated row over an empty one, a NaN counts as empty, and on a tie newest keeps the last row read and oldest the first (`apply_clean`). #3800 fixes the bug batch 626 wrote up (newest kept an empty value over a date), so the tests now check the fixed answer.

The modules' earlier pages:
- `maintenance.py`, table maintenance on this PC (health and V-Order, retention checks, VACUUM's preview, Compact, the Delta log kept for time travel, the compaction lock): batch 2 at **92.7%** (point mutants, 150 of 239), batch 37 at **100%** (boundary mutants, 8 of 8) and batch 539 at **62.7%**, then **96.0%** (kinds all, 150 of 522), with 6 equivalent.
- `maintenance_jobs.py`, the record of Fabric table maintenance jobs this PC started: no earlier page, so this is its first score.
- `optimize/shared.py`, the active optimization lakehouse as this installation reads and writes it: batch 87 at **76.6%**, then **97.8%**, and batch 593 at **97.2%**, then **98.6%** (kinds all, 141 of 141), with 2 equivalent.
- `meta/engine.py`, which runs one metadata entity from the read to the run record: batch 626 at **90.7%**, then **96.7%** (kinds all, 150 of 1,301), with 5 equivalent.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only`, so no sample was drawn. Those lines hold 19 of `maintenance.py`'s 589 mutants (23 lines), 2 of `maintenance_jobs.py`'s 40 (3 lines), 2 of `optimize/shared.py`'s 142 (3 lines) and 7 of `meta/engine.py`'s 1,304 (10 lines). The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. A few kills were run again by hand with a single test file, or on a mutated copy, to see a test really fail (`apply_clean`'s `unique(..., maintain_order=True)` to `False` is killed by test_meta_engine_mutation_b's dedupe order test).

The test sets:
- `maintenance.py`: batch 539's 9 files and this week's test_maintenance_one_file_vorder (#3799) and test_maintenance_overlap (#3715). The "after" run added test_fabric_job_keep_days, which came with #3715 and had been left out of the "before" set.
- `maintenance_jobs.py`: test_table_maintenance_running and test_cloud_service_uncapped, the files that import it.
- `optimize/shared.py`: batch 593's 11 files (batch 87's 10 and test_optimize_shared_mutation_b).
- `meta/engine.py`: batch 626's 30 files (its 29 and test_meta_engine_mutation_b), which hold #3800's and #3812's tests.

The "after" runs reran the one survivor of `maintenance.py` and of `optimize/shared.py` with `--only`. The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `maintenance.py` | batch 539's 9 files, test_maintenance_one_file_vorder, test_maintenance_overlap (+ test_fabric_job_keep_days) | 19 of 589, targeted (18 + 1) | 18 / 1 | **94.7%** | 17/18 → 18/18 | 1/1 → 1/1 | 19 / 0 | **100%** | none |
| `maintenance_jobs.py` | test_table_maintenance_running, test_cloud_service_uncapped | 2 of 40, targeted (2 + 0) | 2 / 0 | **100%** | 2/2 → 2/2 | none | 2 / 0 | **100%** | none |
| `optimize/shared.py` | batch 593's 11 files (+ test_optimize_shared_mutation_c) | 2 of 142, targeted (2 + 0) | 1 / 1 | **50.0%** | 1/2 → 2/2 | none | 2 / 0 | **100%** | none |
| `meta/engine.py` | batch 626's 30 files | 7 of 1,304, targeted (7 + 0) | 7 / 0 | **100%** | 7/7 → 7/7 | none | 7 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **maintenance.py**:
  - Line 297, `history_unreadable`'s message dropped (None): the message names the error through `redact.describe` and leaves out a signature in its URL. The test that checks it came with #3715 in test_fabric_job_keep_days, which wasn't in the "before" set. No new test was needed.
- **optimize/shared.py**:
  - Line 256, the state's limit 40 to 41: a state a newer version wrote is shown cut to 40 characters, 39 and an ellipsis, inside the refusal. The test with #3715 checked only that the message is on one line and under 160 characters.
  - → `test_optimize_shared_mutation_c.py`.
- **maintenance_jobs.py**, **meta/engine.py**: no survivors, so no new tests were needed.

### Left

None.
