# Mutation testing, batch 685

This batch scores one module for the first time: `model_ossie_deployments.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module is the deployment record of Import from Ossie (OSSIE-015b). Each confirmed import gets a `started` line and a `finished` line in `model_deployments.jsonl`. The record holds counts and names but never a role filter, a member or an expression, and the reader folds the lines back into one record per import (`model_ossie_deployments.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). Every mutant ran, since the module has fewer than 150. Test files were given to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder, which was removed when the session ended, and no folder 40 or more levels deep was left. No `-k` filter was used. No mutant's run timed out.

`test_delete_my_data_stores.py` also imports the module, but three of its tests read `docs/enterprise-privacy.md`, which isn't in the tool's copy of `sidecar/`. For this module, its other tests only check the record's file name, so the whole file was left out of the run, and only `test_ossie_deployments.py` was given.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The new tests also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `model_ossie_deployments.py` | test_ossie_deployments (+ test_ossie_deployments_mut685) | 62 of 62 (60 + 2) | 48 / 14 | **77.4%** | 48/60 → 58/60 | 0/2 → 2/2 | 60 / 2 | **96.8%** | 1 equivalent, 1 not reached |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Each line goes to the run log with a 2 MiB trim size and the newest 2,000 rows kept.
- A message of 200 characters is kept whole. A message of 201 is cut to 200 and followed by its length.
- An expression of exactly six characters is withheld from a message.
- An expression kept as a list of lines is withheld as one text, even when each line is too short to withhold on its own.
- A model's names and numbers beside its expressions are read past, not taken apart, and the message keeps them.
- The fidelity counts are 0 for a class the report leaves out, and only security warnings count as security warnings.
- A file whose Ossie profile can't be named is recorded with the profile "unknown".
- The reader never shows fewer than zero records (a limit of 0 or below shows none) and shows 50 by default.
- These tests are in `test_ossie_deployments_mut685.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `model_ossie_deployments.py` | 50 | `return out` dropped in `_texts` | Equivalent: `_texts` adds to the set it is given, and no caller uses what it returns. |
| `model_ossie_deployments.py` | 44 | `key.endswith("xpression") and all(...)` to `or` | Not reached: the two differ only for a list that mixes text and other values under an expression key. TMSL and Ossie write an expression as a string or a list of strings only. A list of strings under any other key holds no expression either way. |
