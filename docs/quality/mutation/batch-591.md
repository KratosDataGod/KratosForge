# Mutation testing, batch 591

A re-score of `integrations/services.py`, what an outside tool is given: the status and the sign-in, the metadata project with its lineage and runs, the local data projects and their tables, notebooks, executions and their logs, page limits, and which fields reach the tool. Batch 21 first scored it at **39.3%** (point mutants, 150 of 203, 100% after). Batch 168 scored its boundary mutants last, at **50.0%** (2 of 2, 100% after). Since batch 168's `main` (4ddd3662, 2026-11-18), two commits changed it: 09588638d (damaged or changing data gives clean errors, with mutation tests for the integrations core, #3235) and ac0217171 (role filters and members withheld from the AI tools' Ossie export and preview, #3392). It now has 236 mutants. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Each pytest session got a fresh temporary folder. The module has 236 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No mutant's run timed out.

The test set was batch 21's (test_integrations_services_edges, test_integrations_core, test_integrations_workspace_scope, test_integrations_registry, test_integrations_prompts, test_integrations_mcp and test_integrations_services_mutation) and batch 168's test_integrations_services_boundary. Four tests in `test_integrations_prompts.py` read pages in `docs/` and `deploy/`, so they were left out with `--deselect`, as in batch 21: `test_workflows_page_matches_the_prompts`, `test_connect_page_carries_every_setup_from_the_app`, `test_agent_instructions_name_every_prompt_and_only_real_tools` and `test_kratosforge_skill_names_only_real_tools_and_every_prompt_and_matches_its_page`. The local data project tools are new since batch 21 and are tested in test_integrations_damaged_data, which isn't in the set, so their survivors were killed with tests of their own.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 19 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `integrations/services.py` | the 7 files of batch 21, test_integrations_services_boundary (+ test_integrations_services_mutation_b) | 150 of 236 (148 + 2) | 131 / 19 | **87.3%** | 129/148 → 147/148 | 2/2 → 2/2 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **integrations/services.py**:
  - The local data projects list gives each project's summary.
  - A local data project that isn't there is "not_found", naming it.
  - A table's history is the engine's answer, for 50 versions unless asked otherwise.
  - A project's tables come 100 to a page from the start, with only the catalog's own fields (a missing field is left out, and `kind` is "file" when unset). An entry that isn't an object is named under `unreadable`, and with none there is no `unreadable` key.
  - Lineage is asked with the column, or None for none. With no metadata project open it is "not_found" and nothing is asked.
  - A project's runs come 50 to a page from the start, without their steps.
  - A metadata project whose files can't be read is still listed, with why, after the notebooks.
  - The status asks a sign-in made already in this process even with no cache file.
  - A notebook's cells are numbered from 1.
  - An execution is waited for a second less than the call has left.
  - Executions come 50 to a page.
  - → `test_integrations_services_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `integrations/services.py` | 533 | `hasattr(found, "logs") and not isinstance(found, dict)` to `or` in `get_execution_logs` | Equivalent: the manager gives back an `Execution` (which has `logs` and isn't a dict) or a stored record (a plain dict, with no `logs` attribute). Both forms take the same branch for each. |
