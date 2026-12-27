# Mutation testing, batch 625

A re-score of `git/scopes.py`, the kinds of repository (notebooks, data mesh projects, platform and capacity definitions): the marker file that says a repository's kind, a guess for a folder without one, the starting files of a new repository, and `locations.toml`, where a notebooks repository's notebooks find their data in each environment. It was first scored in batch 33 at **89.6%** before and **98.7%** after (77 of 77 mutants), and last in batch 169 at **100%** before and after (boundary only, 2 of 2). Since batch 169's `main` (4ddd3662, 2026-11-18), one commit changed it: #3379 (Git folder and Databricks bundle files: damaged files refused by name), which made a `locations.toml` or a marker nested too deeply say so instead of failing. The module grew from 77 to 82 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 82 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 33's: test_git_scopes, test_git_cli_and_scopes_edges, test_git_service_edges, test_git_service_more_edges, test_git_service_mutation, test_git_service_platform_mutation, test_notebook_places and test_git_scopes_mutation. None of them reads `docs/`, `examples/` or `app/`.

The last mutants of the run were killed at about 14 seconds each, about the length of a whole run, so three of them were run again on their own to check they weren't false kills. Each was killed again: the tests that kill them (a location's field at 256 characters, a control character) are in the last file of the set.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `git/scopes.py` | the 8 files of batch 33 (+ test_git_scopes_mutation_b) | 82 of 82 (80 + 2) | 79 / 3 | **96.3%** | 77/80 → 79/80 | 2/2 → 2/2 | 81 / 1 | **98.8%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **git/scopes.py**: a `locations.toml` nested too deeply to read (new in #3379). No test wrote one, so dropping the `return` (the read then fails on a name that was never set) and saying the file doesn't exist both survived. Now a test writes a file nested 10,000 deep and checks the whole answer: every environment empty, the file exists, and the problem says it is nested too deeply. → `test_git_scopes_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `git/scopes.py` | 156 | `parents=True` to `False` when writing a new repository's files | Equivalent, as batch 33 said: every starting file is at most one folder deep, and the repository's own folder already exists. |
