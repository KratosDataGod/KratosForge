# Mutation testing, batch 722

This batch scores one module for the first time: `fabricapps/preflight.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module is the Fabric App preflight (WR-772): the problems Microsoft documents as deploy failures, found before deploy from the manifest and, when a project folder is given, the app's TypeScript sources, its package.json and the size of its built site. It reads only and runs nothing (`fabricapps/preflight.py`).

Its recent PR is 542d5a41bd (#3673, open, check and dry-run a Fabric App project), the only commit that touched it. The tests that exercise it are test_fabricapps_preflight, test_fabricapps_readers_fuzz and test_fabricapps_service.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. Two tests in test_fabricapps_service read `app/ui/`, which the tool's copy of `sidecar/` doesn't have, so they were left out with `--deselect`: `test_only_a_click_in_the_app_installs_or_signs_in` and `test_sign_in_wording_never_promises_safety`. That can only lower the "before" score.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The "after" figure is from a run of the 20 survivors with the new file added (`--only`). The 100 MiB site is made of sparse files, so the test writes almost nothing to disk. The test of a linked folder inside the site is skipped on Windows, where links need extra rights, as test_fabricapps_preflight's own link test is.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fabricapps/preflight.py` | test_fabricapps_readers_fuzz, test_fabricapps_preflight, test_fabricapps_service (2 deselected) (+ test_fabricapps_preflight_mutation_b) | 112 of 112 (108 + 4) | 92 / 20 | **82.1%** | 92/108 → 106/108 | 0/4 → 4/4 | 110 / 2 | **98.2%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Errors come before warnings, and warnings before notes, even when they were found the other way round.
- A text field with no max on a file's first line is named as line 1.
- Only the first 5,000 source files are read: what the 5,000th says is found, and what the 5,001st says isn't.
- A source file or a package.json of exactly 1,000,000 bytes is read, and one byte more is skipped (a package.json that is too large is skipped, not read).
- A built site of exactly 100 MiB passes, and one byte more is flagged. The old test set the limit to 5 bytes, so it couldn't see the limit's own number.
- A linked folder inside the built site isn't counted.
- These tests are in `test_fabricapps_preflight_mutation_b.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `fabricapps/preflight.py` | 185 | the order of a note moves from 2 to 3 | Equivalent: the order is used only to sort, and 3 still sorts notes after warnings (1). |
| `fabricapps/preflight.py` | 132 | `match.group(1)` to `match.group(0)` when looking for `max:` | Equivalent: group 0 is group 1 with `@text(` and `)` around it, and neither holds `max:`. |
