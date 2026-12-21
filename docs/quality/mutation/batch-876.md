# Mutation testing, batch 876

A targeted re-score of local pipeline runs, Fabric pipeline runs and incident checks, aimed at the code merged this week. This batch takes the mutants on the lines that two commits last changed:

- 91c9451c8 (#4073, WR-1009): a local pipeline run that hits an unexpected error ends as failed, not "running" until a restart. `PipelineRun.end_on_error` in `orchestration/runner.py` ends it as failed with stop reason `error`, its end time, its seconds and a problem saying why; a step still running fails with it and one still queued is cancelled. `pipeline_service.py` calls it when `run` raises anything but RunRefused. In `schedule_service.py`, a PC schedule following a run stops waiting once no thread runs it (`_run_thread_alive`), and a run stopped by an error is explained by its last problem. In `fabric_pipeline_runs_service.py`, Fabric runs that haven't ended (NotStarted among them) all stay listed, and the cap drops the oldest ended runs.
- 43809da61 (#4064): incident checks read each table's own runs, so a busy project can't recover a broken table. `MetaMixin.meta_runs_by_entity` in `meta_service.py` reads, per table, the runs the signals use: its newest verdicts (as many as `workloads/evaluate.py`'s `runs_needed` says), its newest run, and its newest ok and needs_decision runs wherever they are. `evaluate.unseen` names the tables with no row read, and `IncidentLog.sync` in `workloads/incidents.py` takes their incidents as unchanged, not recovered. `incident_service.py` and `agent.py` use both.

The modules' earlier pages: `orchestration/runner.py` was last scored in batch 622 at **96.7%** (150 of 418), with 5 equivalent. `schedule_service.py` in batch 662 at **97.3%** (150 of 388), with 4 equivalent. `fabric_pipeline_runs_service.py` in batch 080 at **80.0%**, then **96.2%** (105 of 105), with 4 equivalent. `workloads/evaluate.py` in batch 260 at **100%** (116 of 116). `workloads/incidents.py` in batch 708 at **97.3%**, then **98.7%** (150 of 231), with 2 equivalent. `meta_service.py` in batch 856 at **100%** (1 of 658, targeted).

The run was at `main` 80b411099 (2026-12-21), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 10 of `runner.py`'s 428 mutants (18 lines), 17 of `schedule_service.py`'s 405 (14 lines), 9 of `fabric_pipeline_runs_service.py`'s 113 (7 lines), 6 of `workloads/evaluate.py`'s 122 (20 lines), 6 of `workloads/incidents.py`'s 233 (7 lines) and 13 of `meta_service.py`'s 671 (18 lines). The changed lines of `pipeline_service.py` (6), `incident_service.py` (5) and `agent.py` (4) hold no mutants: an import, a logger, an `except` clause with a log line and a call, and set-ups and calls with no operator or constant to change. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No test was deselected.

The test sets: for `runner.py`, #4073's test_pipeline_runs_stuck with test_orchestration_runner_mutation and test_orchestration_runner_rescore. For `schedule_service.py`, test_pipeline_runs_stuck with test_schedule_service_mutation, test_schedule_service_edges and test_schedule_service_boundary. For `fabric_pipeline_runs_service.py`, #4073's test_fabric_pipeline_runs_notstarted with test_fabric_pipeline_runs, test_fabric_pipeline_runs_mutation and test_fabric_pipeline_runs_service_edges. For the three #4064 modules, its test_incident_run_window with test_incidents, test_evaluate_mutation, test_incidents_mutation, test_workloads_incidents_mutation_b, test_incident_service_mutation and test_incident_service_paths. Mutant 471 (line 796 of `meta_service.py`, a row with no status counted as a verdict) was run again by hand on a mutated copy, and it fails `test_rows_with_no_status_neither_fill_the_window_nor_hide_the_good_load`. The "after" run reran the 9 survivors with `--only`, with the new files added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against each module as `ast.unparse` writes it. The new files are `test_orchestration_runner_mutation_b.py`, `test_schedule_service_mutation_b.py` and `test_meta_service_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `orchestration/runner.py` | test_pipeline_runs_stuck, test_orchestration_runner_mutation, test_orchestration_runner_rescore (+ test_orchestration_runner_mutation_b) | 10 of 428, targeted (10 + 0) | 7 / 3 | **70.0%** | 7/10 → 10/10 | none | 10 / 0 | **100%** | none |
| `schedule_service.py` | test_pipeline_runs_stuck, test_schedule_service_mutation, test_schedule_service_edges, test_schedule_service_boundary (+ test_schedule_service_mutation_b) | 17 of 405, targeted (17 + 0) | 15 / 2 | **88.2%** | 15/17 → 16/17 | none | 16 / 1 | **94.1%** | 1 equivalent |
| `fabric_pipeline_runs_service.py` | test_fabric_pipeline_runs_notstarted, test_fabric_pipeline_runs, test_fabric_pipeline_runs_mutation, test_fabric_pipeline_runs_service_edges | 9 of 113, targeted (9 + 0) | 9 / 0 | **100%** | 9/9 → 9/9 | none | 9 / 0 | **100%** | none |
| `workloads/evaluate.py` | test_incident_run_window, test_incidents, test_evaluate_mutation, test_incidents_mutation, test_workloads_incidents_mutation_b, test_incident_service_mutation, test_incident_service_paths | 6 of 122, targeted (6 + 0) | 5 / 1 | **83.3%** | 5/6 → 5/6 | none | 5 / 1 | **83.3%** | 1 equivalent |
| `workloads/incidents.py` | the 7 files above | 6 of 233, targeted (6 + 0) | 6 / 0 | **100%** | 6/6 → 6/6 | none | 6 / 0 | **100%** | none |
| `meta_service.py` | the 7 files above (+ test_meta_service_mutation_b) | 13 of 671, targeted (13 + 0) | 10 / 3 | **76.9%** | 10/13 → 13/13 | none | 13 / 0 | **100%** | none |

`schedule_service.py` and `workloads/evaluate.py` stay under 95% because their survivors are equivalent.

No bugs were found.

### What the survivors were, and the tests that now kill them

- `orchestration/runner.py`, line 361, `end_on_error`'s seconds: `if self._t0` negated, `-` to `+`, and the rounding to 3 places to 4. The existing test checked only that the seconds weren't negative. The new tests give the module its own clock: a run that stops on an error 2.34567 seconds after it started records 2.346, and a run that never started records 0.0.
  - → `test_orchestration_runner_mutation_b.py`.
- `schedule_service.py`, line 498, a run stopped by an error explained by `problems[-1]` to `problems[0]`. The existing test's run had one problem. The new test's run has an earlier problem before the error, and the schedule's message names the error.
  - → `test_schedule_service_mutation_b.py`.
- `meta_service.py`, `meta_runs_by_entity`:
  - Line 796, a verdict's `fill_null(False)` to `True`, and line 799, the same in `first`. A run-log row with no status isn't a verdict, a good load or a decision. With either mutant such rows took a place in the table's window of verdicts, or stood in for its newest good load, so the good load was dropped. The new test logs two rows with no status after three failures and a good load, and checks that the newest row, the newest two verdicts and the good load are read.
  - Line 789, the default `per_entity=20` to 21. Both callers pass `runs_needed`. The new test checks that with no window given, the reader keeps the default success window's runs (`runs_needed({})`, 20).
  - → `test_meta_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `schedule_service.py` | 484 | the second `pipeline_run_status(rid, values=False)` (read again once no thread runs the run) to `values=True` | Equivalent: `values` only adds outputs and variable values, and the record read here is used only for its state and pipeline name. |
| `workloads/evaluate.py` | 99 | `runs_needed`'s `.get("runs") or 0` to `or 1` | Equivalent: the list of windows always holds the default of 20 and the answer is its largest, so a missing window counted as 0 or as 1 gives the same answer. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
