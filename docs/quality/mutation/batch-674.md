# Mutation testing, batch 674

A re-score of `known_folders.py`, which says where Windows keeps the Downloads and Documents folders and, since it was last scored, where OneDrive is: OneDrive's folders from its environment variables and the registry, which OneDrive folder a path is in, and where the app puts its own folders, the spill files of a local run and exports so that they stay out of OneDrive. It was last scored in batch 71 at **87.5%** before new tests and **100%** after (kinds all), with nothing left. Since that run's `main` (570e1faf6, 2026-11-17), three commits changed it: #2944 (no change to what it does), #3191 (local files stay out of OneDrive: `onedrive_roots`, `onedrive_root`, `local_folder`, `export_folder`, `onedrive_refusal`) and #3521 (`spill_folder`). The module grew from 24 to 71 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 71 mutants, so all of them ran. The test set was batch 71's: test_windows_folders_and_app_control_edges, test_notebook_formats_service_edges, test_prove_service_mutation and test_known_folders_mutation. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

Almost all of the OneDrive code is tested in files that batch 71's set doesn't hold, so 36 mutants survived it. Two OneDrive test files on `main`, test_known_folders_cov33 and test_onedrive_folders, were then run by hand on those 36: they kill 32. They don't kill the `spill_folder` choice of folder (line 170), a relative OneDrive variable (`value or ...`, line 123) or a second export into an existing folder (`exist_ok`, line 182). On the mutant that never moves to the next registry account (`i += 1` to `i += 0`, line 105) their fake registry answers the same account for ever, and the run filled the box's memory until the kernel stopped it. The new tests kill all 36 alone; their fake registry fails when it is asked more than 20 times, so that mutant fails at once.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `known_folders.py` | test_windows_folders_and_app_control_edges, test_notebook_formats_service_edges, test_prove_service_mutation, test_known_folders_mutation (+ test_known_folders_mutation_b) | 71 of 71 (71 + 0) | 35 / 36 | **49.3%** | 35/71 → 71/71 | none | 71 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **known_folders.py**:
  - The registry is read only on Windows. Every account's folder is read, from the first account on; a relative, blank or non-text folder is skipped. No Accounts key, or no `winreg`, is an empty list (not `None`).
  - A OneDrive variable counts only when it is an absolute path. A root named twice is listed once, and the registry's roots join the variables'.
  - A root itself and a path inside it are in it; a sibling whose name starts the same (`Workbench` next to `Work`) is not. A profile folder named `OneDrive` or `OneDrive - <Org>` counts, in any case; `OneDriveStuff`, a `OneDrive` deeper down and the profile itself don't.
  - `local_folder` is `KratosForge` in the profile. `spill_folder` is under the temp folder unless the temp folder is in OneDrive, and then under `KratosForge\Temp`.
  - Exports go to Downloads unless it is in OneDrive; then to `KratosForge\Exports`, made with its parents, and again once it exists.
  - `onedrive_refusal` is `None` outside OneDrive, and inside it names the path, the OneDrive folder, what can't be kept there and `local_folder`.
  - → `test_known_folders_mutation_b.py`.

### Left

None.
