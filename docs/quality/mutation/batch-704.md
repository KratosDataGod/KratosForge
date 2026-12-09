# Mutation testing, batch 704

A re-score of `fabric_git.py`, linking a repository to Fabric workspaces: what Fabric says a workspace follows, the link file, the three commits side by side, and Get Status in the app's words. It was last scored in batch 273, its first, at **85.3%** before and **98.7%** after (150 of 188, `--kinds all`, 2 equivalent left). Since batch 273's `main` (ea988e99, 2026-11-21), one commit changed it: 64c725a06 (#3241, junk replies from Fabric refused by name), after which a change word that is a list or an object reads as no change, like any unknown word. It now has 186 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 186 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batch 273's: test_fabric_git, test_fabric_git_service_mutation and test_fabric_git_mutation. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 5 survivors with the set and the new file.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fabric_git.py` | test_fabric_git, test_fabric_git_service_mutation, test_fabric_git_mutation (+ test_fabric_git_mutation_b) | 150 of 186 (149 + 1) | 145 / 5 | **96.7%** | 144/149 → 147/149 | 1/1 → 1/1 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **fabric_git.py**:
  - With no link file, it doesn't exist and there is no problem. A link file that can't be read (broken TOML) still exists, and the problem says it can't be read. Batch 273's test covered a file that reads and one that is a link, not these two.
  - Get Status' fingerprint is 16 hex characters.
  - → `test_fabric_git_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `fabric_git.py` | 287 | `unchanged`'s place 5 to 6 | Equivalent, as batch 273 said: it is still the last state, and the counts are keyed by name. |
| `fabric_git.py` | 292 | the fingerprint's `sort_keys=True` to `False` | Equivalent, as batch 273 said: the only dict in it is built with its keys in a fixed order. |
