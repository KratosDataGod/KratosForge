# Mutation testing, batch 720

This batch scores one module for the first time: `engines/databricks_pipeline_updates.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module starts an update of a Lakeflow declarative pipeline through the Pipelines API (DBX-004, Preview). `plan_update` checks the options on this PC and sends nothing. `PipelineUpdates.start` needs a fresh confirm for this workspace, reads the pipeline first, sends nothing while an update is active, asks for the pipeline's name typed back before a reset, and posts once. `recent_updates` reads the latest five updates. Its one commit is b945c4752f (#3634, the engine side of DBX-004). Its tests are in `test_databricks_pipeline_updates.py`, against a fake of the Pipelines API.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so all 125 were run. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. The test file reads nothing in `docs/`, `examples/` or `app/`, so nothing was deselected. The kills don't end in a streak of near-identical times. Nothing in the tests makes a network call or reaches a real workspace. The "after" figure is a run of the 19 survivors again (`--only`) with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_pipeline_updates.py` | test_databricks_pipeline_updates (+ test_engines_databricks_pipeline_updates_mutation_b) | 125 of 125 (122 + 3) | 106 / 19 | **84.8%** | 106/122 → 122/122 | 0/3 → 3/3 | 125 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- No options at all have no problems: `problems(None)` is an empty list, not None.
- The options error says "There are 2 problems in all." only when there is more than one, and with one problem it starts with that problem.
- A selection of exactly 100 tables is sent, and 101 is refused. A table name of 255 characters is sent, and 256 is refused.
- A name in a refusal (a table named twice, an option this version doesn't send, a table in both selections) is cut to 100 characters.
- `validate_only` is refused with `full_refresh` set to true, and not with `full_refresh` set to false.
- Options with a problem are refused before the pipeline is read: nothing is asked of Databricks.
- An active update's refusal names the pipeline by its name, not its ID.
- The typed-name refusal shows the name to type in brackets, and shows no empty brackets when the pipeline has no name.
- An answer with no update ID keeps its status, 200, and says the update may have started.
- `for_tokens` gives a `PipelineUpdates` for that host.
- `recent_updates` says which update was a validation and which a full refresh, and a creation time that isn't a whole number is no time.
- These tests are in `test_engines_databricks_pipeline_updates_mutation_b.py`.

### Mutants left, and why

None.
