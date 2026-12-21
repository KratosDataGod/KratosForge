# Mutation testing, batch 622

A re-score of `orchestration/runner.py`, the local pipeline runner: the checks before a run, running each list of activities, retries and policy timeouts, mocks, child pipelines, cancels and the run record. It was scored in batch 12 at **82.7%** before and **94.7%** after (150 of 411), in batch 153 at **91.3%** before and **94.7%** after (150 of 419), and last in batch 179, uncapped, at **89.3%** before and **95.0%** after (`--kinds all`, 419 of 419 mutants, 411 point and 8 boundary). Since batch 179's `main` (bdf2c1775, 2026-11-19), one commit changed it: #3240 (Windows hardening: time limits ignore sleep), which moved its waits to a clock that doesn't jump when the PC sleeps. The module now has 418 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 418 mutants, so 150 were sampled (147 point, 3 boundary). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged. No mutant's run reached 600 seconds. Some loops that no longer end were stopped by a test's own limit and counted as killed; the slowest kill in the second part of the run took 313 seconds. The first run was stopped by the session's time limit after 122 of the 150 mutants; the other 28 were run with `--only`, with the same tests, and the two parts are added up below. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 179's 14 files (test_orchestration_runner_mutation, test_pipeline_runner_edges, test_pipeline_service_edges, test_pipeline_fabric_parity, test_cli_tenant_commands, test_pipeline_gotchas, test_pipeline_definitions, test_pipeline_data_edges, test_pipeline_notebooks_edges, test_pipeline_script_edges, test_pipeline_adapters_edges, test_orchestration_definition_edges, test_orchestration_runs_edges, test_pipeline_runs), with test_orchestration_runner_uncapped (batch 179) and test_orchestration_runner_rescore (batch 153). None of them reads `docs/`, `examples/` or `app/`.

Every survivor is a mutant that an earlier batch explained as equivalent, so no new tests were needed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `orchestration/runner.py` | the 14 files of batch 179, test_orchestration_runner_uncapped, test_orchestration_runner_rescore | 150 of 418 (147 + 3) | 145 / 5 | **96.7%** | 142/147 → 142/147 | 3/3 → 3/3 | 145 / 5 | **96.7%** | 5 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

None needed a test: all five are equivalent, as earlier batches said (below).

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `orchestration/runner.py` | 408, 768 | a thread's `daemon=True` to `False` (each step, a detached child) | Equivalent, as batch 179 said: each of these threads is cancelled or joined before the run ends. The flag only matters when the process exits. |
| `orchestration/runner.py` | 450 | `getattr(adapter, "container", False)` default to `True` | Equivalent, as batch 179 said: every adapter that can run is a `LocalAdapter`, which sets `container`. |
| `orchestration/runner.py` | 250 | `getattr(entry.adapter, "can_execute", False)` default to `True` | Equivalent, as batches 153 and 179 said (line 249 then): the registry refuses a local entry whose adapter doesn't set `can_execute`, and every other entry is refused by its classification first. |
| `orchestration/runner.py` | 710 | a child run's depth `depth + 1` to `depth - 1` | Equivalent, as batch 179 said: the nesting limit is enforced when the top-level run is checked, with its own probes at the right depth. At run time the depth is only compared with 0, which a child's depth never is either way. |
