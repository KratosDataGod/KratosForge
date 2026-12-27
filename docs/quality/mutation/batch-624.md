# Mutation testing, batch 624

A re-score of `git_service.py`, Source control's service: the defaults each call passes on, the list of repositories this PC opened, making and opening repositories, the platform repository's reads, deploy plan and refusals, and the note a deploy leaves. It was first scored in batch 19 at **50.7%** before and **99.3%** after (149 of a sample of 150 from 211, point mutants only), with 1 equivalent mutant. It was last scored in batch 170, a boundary-only re-score, at **0.0%** before and **100%** after (1 of 1), with nothing left. Since batch 170's `main` (4ddd3662, 2026-11-18), one commit changed it: #3191 (local files stay out of OneDrive). It added the refusal of a new repository in OneDrive, with its tests in `test_onedrive_folders.py`. The module grew from 211 to 215 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. This is the module's first run with all kinds of mutant together. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 215 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 19's whole set, which batch 170 used too: test_git_service_edges, test_git, test_fabric_git, test_corrupt_state_reads, test_capacity_repo, test_git_scopes, test_git_service_more_edges, test_platform_repo, test_vscode_setup, test_notebook_places, test_notebook_folders, test_git_service_mutation and test_git_service_platform_mutation. `test_vscode_setup.py::test_copilot_instructions_match_the_docs` reads `docs/`, so it was left out with `--deselect`, as in batch 19. The rest pass in a copy of `sidecar/` on its own. (`test_fabric_git_service_mutation.py` is for `fabric_git_service.py`, another module.) Seven mutants survived. test_onedrive_folders, on `main` since #3191, killed the dropped OneDrive refusal (checked by hand). New tests were written for 5 more, and the last one is batch 19's equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `git_service.py` | the 13 files of batch 19 (+ test_onedrive_folders, test_git_service_mutation_b) | 150 of 215 (149 + 1) | 143 / 7 | **95.3%** | 142/149 → 148/149 | 1/1 → 1/1 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **git_service.py**:
  - A new repository in OneDrive is refused (#3191). test_onedrive_folders kills this one.
  - The platform that holds the catalog is found by its function id when it has one, not by its path. Two platforms can share a path and still be different platforms.
  - A platform repository with no commit is refused as `invalid`, with "Commit the platform files first." No earlier test deployed from a repository with no commit.
  - The check for files Git ignores runs as a read-only Git call, which takes no optional lock.
  - A folder that doesn't exist yet can be made a repository of a kind: the marker check doesn't need the folder, and `git init` makes it.
  - Abort merge asks first unless `confirm` is given.
  - → `test_git_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `git_service.py` | 92 | `json.dumps(..., indent=2)` → `indent=3` for the list of repositories | Equivalent, as batch 19 said (its line 84): the file is only ever read back as JSON. |
