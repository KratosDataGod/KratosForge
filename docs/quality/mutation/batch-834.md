# Mutation testing, batch 834

A targeted re-score of `jsonfile.py`, `notebook.py`, `notebook_resources.py` and `notebook_versions.py`, aimed at the code merged this week. `jsonfile.py` holds the shared file helpers: atomic JSON writes, `replace` and `unlink` that wait out a virus scanner or the indexer holding a file on Windows, and reads that say which file and program. Batch 657 last scored it in full (kinds all): **81.9%** before and **98.1%** after. Batch 820 last scored the three notebook modules (targeted, kinds all): `notebook.py` **91.7%** → **100%**, `notebook_resources.py` **100%** → **100%**, `notebook_versions.py` **92.5%** → **96.6%**.

Since then #3906 (WR-696, commit e8815f02f6) added `jsonfile.rename`: it renames a file or folder, tries again while Windows refuses it (PermissionError) for about 1.5 s, as `replace` does, and then raises the plain error that names the file and the program. The notebook rename (`notebook._rename_with_resources`), the resource folder rename (`notebook_resources.rename_folder`) and the versions rename (`notebook_versions.rename`) now call it in place of `Path.rename`. This batch takes every mutant on the lines that commit last changed: 11 in `jsonfile.py` (all point). The four changed lines in the notebook modules only swap one call for another, which `mutate.py` has no mutant for, so they have no mutants and get no row.

The run was at `main` 4d1251cf07 (2026-12-13), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. The usual cap of 150 wasn't reached, so the cap was raised to 100000 and the 11 mutants were picked with `--only`; no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was batch 657's (its thirteen files) plus test_jsonfile_mutation_b, which batch 657 added. test_file_replace, in that set, holds #3906's own tests of `rename`. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the one survivor with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `jsonfile.py` | test_json_files, test_file_replace, test_state_writes, test_meta_atomic_save, test_jsonfile_mutation, test_jsonfile_set_aside_same_tick, test_jsonfile_boundary, test_file_locks, test_startup_after_power_loss, test_settings_files_fuzz, test_jsonfile_uncapped, test_jsonfile_cov3, test_jsonfile_cov4, test_jsonfile_mutation_b (+ test_jsonfile_mutation_c) | 11 of 134, targeted (11 + 0) | 10 / 1 | **90.9%** | 10/11 → 11/11 | none | 11 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **jsonfile.py**:
  - A rename Windows still refuses after its six tries raises the plain error that names the file, with the first error as its cause. With the `raise held from exc` line removed, the loop ran out and `rename` returned as if the file had moved. The existing test used an error with no plain words, so it only reached the bare `raise`.
  - A failure that isn't a refusal but has plain words (such as OneDrive out of reach) is raised at once, in those words, with no wait.
  - → `test_jsonfile_mutation_c.py`.

### Left

None. Every targeted mutant is killed.
