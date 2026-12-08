# Mutation testing, batch 602

A re-score of `central/entra_service.py`, the Entra ID groups per domain: the plan, the scripts shown and saved, linking a group by object id, and the directory reads with Group.Read.All. It was last scored in batch 126 at **98.3%** (kinds all, 121 of 121), with 2 mutants not killed on Linux. Since that run's `main` (5865db954, 2026-11-18), one commit changed it: a0489aa2ce (local files stay out of OneDrive, #3191), which saves the scripts in the export folder. It still has 121 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 121 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 126's: test_entra_graph, test_entra_groups, the one test of test_estate that calls the module (`test_a_graph_error_is_one_short_line_without_a_token`) and test_entra_service_mutation. None of them reads `docs/`, `examples/` or `app/`. test_state_writes names the module only in a static list, so it was left out, as in batch 126.

Today's run kills every mutant but the two batch 126 left, so no new tests were needed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `central/entra_service.py` | test_entra_graph, test_entra_groups, one test of test_estate, test_entra_service_mutation | 121 of 121 (120 + 1) | 119 / 2 | **98.3%** | 118/120 → 118/120 | 1/1 → 1/1 | 119 / 2 | **98.3%** | 2 not killed on Linux |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **central/entra_service.py**: no new tests needed. The two survivors are batch 126's.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `central/entra_service.py` | 124 | `newline="\n" if ext == "sh" else None`: the test negated, and `==` to `!=` | Not killed on Linux, as batch 126 said: there `newline=None` also writes `\n`, so the file is the same. On Windows the files differ, and `test_csv_and_powershell_files_carry_a_byte_order_mark_and_shell_scripts_unix_line_ends` checks each file's line ends there. |
