# Mutation testing, batch 621

A re-score of `mailbox.py`, the agent's side of the mailbox in `LH_Meta` for run requests from Fabric pipelines: claiming a request, checking the pipeline run, following the job, waiting for room, takeover, and the lock on a local control folder. It was last scored in batch 189 at **78.0%** before and **98.4%** after (425 of all 432, uncapped, kinds all), with 7 equivalent mutants. Since that run's `main` (ad1ac4cf8, 2026-11-18), one commit changed it: #3380 (app state files: a damaged entry is skipped or refused by name). It added the check that a stored time is a finite number of epoch seconds, and the refusal of a request nested too deeply to read. The module grew from 432 to 437 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Batch 189 ran every mutant; this run samples 150 of the 437, as the method says. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, so no late streak of false kills could happen; the slowest mutant took 27 seconds and none ended at the same second as a run of others. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 189's: test_mailbox, test_mailbox_edges, test_mailbox_more_edges, test_mailbox_mutation, test_lease_clock_skew, test_paging, test_contract_onelake, test_sqlite_connections_closed and test_mailbox_uncapped. Seven `test_mailbox.py` tests read `examples/pipeline/run_on_agent.ipynb`, so they were left out with `--deselect`, as in batches 14 and 189: `test_a_pipeline_request_runs_and_reports_back`, `test_the_same_request_runs_once_however_often_it_is_sent_or_read`, `test_a_cancel_file_stops_a_request_before_it_runs`, `test_a_cancel_that_arrives_between_polls_stops_the_worker_before_it_starts`, `test_cancelling_a_running_request_lets_the_run_finish`, `test_the_notebook_gives_up_cancels_and_fails_after_its_timeout` and `test_the_notebook_names_its_pipeline_run_when_given_one`. The rest pass in a copy of `sidecar/` on its own. Two kills were checked by hand: each fails a named test.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `mailbox.py` | the 9 files of batch 189 (+ test_mailbox_mutation_b) | 150 of 437 (140 + 10) | 146 / 4 | **97.3%** | 137/140 → 138/140 | 9/10 → 10/10 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **mailbox.py**:
  - A request nested too deeply for `json.loads` (#3380) is refused in words, with no request read. No earlier test sent one.
  - A stored time of exactly 10^12 epoch seconds, either sign, is not one the agent counts with; one just under is.
  - → `test_mailbox_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `mailbox.py` | 145 | `truncate(0)` → `truncate(1)` | Equivalent, as batch 189 said: the record is written from byte 0 and is longer than one byte, so the byte kept is overwritten. |
| `mailbox.py` | 218 | a Fabric time's fraction cut to 6 digits → 7 | Equivalent, as batch 189 said: Python's `fromisoformat` takes the seventh digit and drops it. |

Batch 189's other five equivalent mutants (the lock file's `seek(0)`, the holder read from byte 1 and as 4,096 bytes, and the two `e.get("at") or 0` defaults) weren't in this sample.
