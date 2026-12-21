# Mutation testing, batch 615

A re-score of `readiness.py`, Home's Ready to work checklist: the engine, sign-in, Fabric, capacity and policy rows, the clock, the data folder's free space and network drive, the folders in OneDrive, and the write test. It was last scored in batch 61 at **55.3%** before and **97.9%** after (92 of 94, kinds all), with 2 equivalent mutants. Since that run's `main` (5d5028f98, 2026-11-16), three commits changed it: #2944 (product data evening check), #3012 (Windows hardening: network paths among others, with test_network_paths) and #3191 (local files stay out of OneDrive: the new OneDrive row, with test_onedrive_folders). The module grew from 94 to 106 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 106 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 61's: test_readiness, test_offline_start, test_service_edges and test_readiness_mutation. `test_clock_skew.py` reads `app/`, so it was left out, as in batch 61. The others pass in a copy of `sidecar/` on its own. There is no other `test_readiness*` mutation, re-score or uncapped file on `main` (`test_academy_readiness_mutation_b.py` is for `academy/readiness.py`). Ten mutants survived. test_onedrive_folders and test_network_paths, on `main` since #3191 and #3012, were then run on those 10 (in brackets in the table) and killed 3. New tests were written for the other 7, less 2 that batch 61 already called equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `readiness.py` | the 4 files of batch 61 (+ test_onedrive_folders, test_network_paths, test_readiness_mutation_b) | 106 of 106 (101 + 5) | 96 / 10 | **90.6%** | 92/101 → 100/101 | 4/5 → 4/5 | 104 / 2 | **98.1%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **readiness.py**:
  - The OneDrive row (#3191) names one folder alone, two joined by "and", and three with commas and a last "and", each as its name and path. A folder with no path is never named. The row warns, links to `troubleshooting.md#files-in-onedrive` and names the folder on this PC to move to. test_onedrive_folders kills the dropped row and the empty path; only the new tests check how two or more folders are listed.
  - → `test_readiness_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `readiness.py` | 140 | `seconds > 0` to `>= 0` | Equivalent, as batch 61 said (its line 121): the row is only worded for a clock more than 5 minutes off, so `seconds` is never 0 there. |
| `readiness.py` | 140 | `seconds > 0` to `seconds > 1` | Equivalent for the same reason, as batch 61 said: no `seconds` between 0 and 1 reaches that line. |
