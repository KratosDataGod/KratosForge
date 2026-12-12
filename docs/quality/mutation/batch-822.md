# Mutation testing, batch 822

A targeted re-score of four modules, aimed at the code merged this week. The batch takes the mutants on the lines that four commits last changed:
- #3816 (WR-827): `kernel_proc.ProcessKernel._sync_lakehouse` sends the attached lakehouse again when the kernel's process has ended (Restart, Stop, a crash), since the fresh process has nothing attached.
- #3824 (WR-830): `cloud_service.py` keeps Fabric's own start time of a run and times a finished run from it, so a run refused at once doesn't read as ending before it started.
- #3813 (WR-666): `spark_local.py` refuses `ALTER TABLE ... SET` or `UNSET TBLPROPERTIES` by name, before anything in the call runs (`_tblproperties_refusal`, called from `LocalSparkSession._sql`).
- #3857 (WR-790): `warehouse_livecheck.local_answers` lets a statement of an autocommit case fail and still reads the query, as a live run showed the warehouse stops the batch at the error and keeps what ran before it; a setup statement's failure is still raised.

The modules' earlier pages:
- `kernel_proc.py`, the notebook kernel in its own process: batch 21 at **67.3%**, batch 163 at **45.5%** (boundary only), and batch 578 at **87.3%**, then **95.3%** (kinds all, 150 of 557).
- `cloud_service.py`, runs on Fabric and their status: batch 166 at **50.0%** (boundary), batch 225 at **76.2%**, then **99.2%** (uncapped), and batch 660 at **99.3%** (kinds all, 150 of 517), with 1 equivalent.
- `spark_local.py`, the local Spark session on DuckDB and Delta: batch 205 at **50.0%** (boundary), batch 237 at **81.3%**, then **97.3%**, and batch 651 at **84.7%**, then **98.0%** (kinds all, 150 of 1,491), with 3 equivalent.
- `warehouse_livecheck.py`, the check of the warehouse rules against a live Fabric warehouse: batch 402 at **89.3%**, then **98.7%** (kinds all, 150 of 182), with 2 equivalent.

Since those pages, `kernel_proc.py` changed in 2 commits, `cloud_service.py` in 8, `spark_local.py` in 4 and `warehouse_livecheck.py` in 2. None of them fixes a bug an earlier page left open.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only`, so no sample was drawn. Those lines hold 4 of `kernel_proc.py`'s 568 mutants (4 lines), 2 of `cloud_service.py`'s 569 (4 lines), 6 of `spark_local.py`'s 1,497 (19 lines) and 4 of `warehouse_livecheck.py`'s 186 (10 lines). The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test sets:
- `kernel_proc.py`: batch 578's 6 files (test_kernel_process, test_kernel_process_edges, test_kernel_proc_mutation, test_kernel_proc_boundary, test_integrations_executions, test_notebook_out_of_room) and test_kernel_proc_mutation_b. This week's test for WR-827 is in test_kernel_process.
- `cloud_service.py`: batch 660's 16 files and this week's test_fabric_run_refused_at_once (#3824). As in batches 225 and 660, test_dataops was left out for time.
- `spark_local.py`: batch 651's 26 files, with test_spark_local_mutation_b and this week's test_spark_tblproperties (#3813). As in batches 205, 237 and 651, `test_spark_read_options.py::test_the_docs_page_is_up_to_date` reads `docs/` and was left out with `--deselect`.
- `warehouse_livecheck.py`: batch 402's test_warehouse_livecheck and test_warehouse_livecheck_cov2, with test_warehouse_livecheck_mutation and test_warehouse_livecheck_mutation_b. This week's change to the SCR-01 case is tested in test_warehouse_livecheck.

Two kills were checked by hand, the mutant applied in a copy of `sidecar/`: the removed `raise` in `local_answers` fails test_warehouse_livecheck's dry run test on case CHG-01, and `or` to `and` in `_sync_lakehouse` fails test_kernel_process's first cell run. The kills' times showed no late streak of quick kills.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `kernel_proc.py` | batch 578's 6 files, test_kernel_proc_mutation_b | 4 of 568, targeted (4 + 0) | 4 / 0 | **100%** | 4/4 → 4/4 | none | 4 / 0 | **100%** | none |
| `cloud_service.py` | batch 660's 16 files, test_fabric_run_refused_at_once | 2 of 569, targeted (2 + 0) | 2 / 0 | **100%** | 2/2 → 2/2 | none | 2 / 0 | **100%** | none |
| `spark_local.py` | batch 651's 26 files (1 test deselected), test_spark_local_mutation_b, test_spark_tblproperties | 6 of 1,497, targeted (6 + 0) | 6 / 0 | **100%** | 6/6 → 6/6 | none | 6 / 0 | **100%** | none |
| `warehouse_livecheck.py` | test_warehouse_livecheck, test_warehouse_livecheck_cov2, test_warehouse_livecheck_mutation, test_warehouse_livecheck_mutation_b | 4 of 186, targeted (4 + 0) | 4 / 0 | **100%** | 4/4 → 4/4 | none | 4 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

There were no survivors, so no new tests were needed. This week's own tests (test_kernel_process, test_fabric_run_refused_at_once, test_spark_tblproperties and test_warehouse_livecheck) kill every mutant on the new lines.

### Left

None.
