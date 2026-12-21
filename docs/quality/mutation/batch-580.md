# Mutation testing, batch 580

A re-score of `localdata/projects.py`, the list of local data projects: each project's folder and `project.json` (name, storage, settings, folders, overrides, catalog), the `projects.json` index of projects kept elsewhere, and how a damaged index is rebuilt from the projects' own files. It was first scored in batch 3 at **68.8%** before and **100%** after (point, all 64 mutants), and last in batch 160 at **60.0%** before and **100%** after (boundary only, 5 of 5). Since batch 160's `main` (4ddd3662, 2026-11-18), eight commits changed it: #3012 and #3086 (Windows hardening: read-only saves, network paths, a power cut), #3026 (fuzzed project files, broken ones refused by name), #3191 (local files kept out of OneDrive), #3198 (coverage tests), #3235 and #3419 (damaged files named, and marked "failed" for the MCP server) and #3453 (names like NUL or COM1 allowed, a picked folder with a device-name part refused). The module grew from 64 to 111 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 111 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out (one kill took 303 seconds, inside the limit). Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 160's: test_local_data_projects_edges, test_corrupt_state_reads, test_file_replace, test_localdata_projects_mutation and test_localdata_projects_boundary, plus test_localdata_projects_cov4 and test_local_data_projects_fuzz, which are on `main` today. None of them reads `docs/`, `examples/` or `app/`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/projects.py` | the 5 files of batch 160, test_localdata_projects_cov4, test_local_data_projects_fuzz (+ test_localdata_projects_mutation_b) | 111 of 111 (106 + 5) | 101 / 10 | **91.0%** | 96/106 → 106/106 | 5/5 → 5/5 | 111 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **localdata/projects.py**:
  - A `project.json` that isn't a project is named with why: it holds a list, not one JSON object; one of its sources isn't an object; a key is missing (`'name' is missing`); a key has the wrong type. One nested too deeply says "it is nested too deeply". Each is a damaged-file error.
  - A project made inside OneDrive before projects were kept out of it spills to this PC's temp folder, under `kratosforge-local/<16 hex characters of its folder's hash>/tmp`.
  - A picked folder that OneDrive would upload is refused with the reason `known_folders` gives, and no folder is made.
  - An index entry that isn't a folder is left out and logged, cut to 200 characters.
  - A rebuilt index takes a folder named in the damaged list only when its `project.json` has that id, and a project found in the data folder isn't replaced by another `project.json` with the same id kept elsewhere.
  - → `test_localdata_projects_mutation_b.py`.

### Left

None.

**Main changed after this run (2026-12-03):** #3521 changed `localdata/projects.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. Since #3521 a project in OneDrive spills to `known_folders.spill_folder`, so the OneDrive test now treats only paths with OneDrive in them as in OneDrive; it still checks the folder is named by the project folder's key.
