# Mutation testing, batch 757

A re-score of `workloads/classify.py` on today's `main`, with `--kinds all`. It reads a run's error message and says what kind of failure it most likely is (access, throttled, network, a busy table, a missing source, code or schema, data quality, or code), and whether retrying alone helps. It was last scored in batch 533 at **93.8%** (kinds all), and before that in batches 134 and 249, each at **93.8%**, with 1 equivalent mutant. The module hasn't changed on `main` since batch 533, and no open fix touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 16 mutants, so all of them ran. The test set was batch 533's: test_incidents, test_retrying and test_workload_classify_mutation. There are no newer mutation, rescore or uncapped files for it on `main`. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `workloads/classify.py` | test_incidents, test_retrying, test_workload_classify_mutation | 16 of 16 (16 + 0) | 15 / 1 | **93.8%** | 15/16 → 15/16 | none | 15 / 1 | **93.8%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

No new tests needed: the one survivor is the one batches 134, 249 and 533 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `workloads/classify.py` | 16 | `429` to `430` in the statuses left out of the network rule | Equivalent, as batches 134, 249 and 533 said: 429 is matched by the throttled rule, which comes first, so the network rule never decides it. 430 isn't a transient status, so leaving it out changes nothing. |

Main changed `workloads/classify.py` after this run (#3716 wraps the message in `str()`). A rerun on main d42975924 gave the same result: 15 of 16 killed, and the same survivor (429 to 430).
