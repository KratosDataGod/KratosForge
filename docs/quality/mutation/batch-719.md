# Mutation testing, batch 719

This batch scores one module for the first time: `fabricapps/manifest.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module is the App Studio app manifest (WR-771): one Fabric App's choices as plain JSON, with a fixed set of fields and never a secret. `validate` lists every problem, and `dumps` and `loads` refuse a manifest with any (`fabricapps/manifest.py`).

Its recent PRs are 57adbb09ee (#3654, read a Rayfin project into an app manifest) and 542d5a41bd (#3673, open, check and dry-run a Fabric App project). The tests that exercise it are test_fabricapps_readers_fuzz, test_fabricapps_import, test_fabricapps_preflight and test_fabricapps_service.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. Two tests in test_fabricapps_service read `app/ui/`, which the tool's copy of `sidecar/` doesn't have, so they were left out with `--deselect`: `test_only_a_click_in_the_app_installs_or_signs_in` and `test_sign_in_wording_never_promises_safety`. That can only lower the "before" score.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The "after" figure is from a run of the 18 survivors with the new file added (`--only`).

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fabricapps/manifest.py` | test_fabricapps_readers_fuzz, test_fabricapps_import, test_fabricapps_preflight, test_fabricapps_service (2 deselected) (+ test_fabricapps_manifest_mutation_b) | 120 of 120 (115 + 5) | 102 / 18 | **85.0%** | 99/115 → 115/115 | 3/5 → 5/5 | 120 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A new manifest in full: version 1, sign-in on with Fabric sign-in only, no external Entra exchange, no local email sign-in, a protected site that isn't embedded only.
- Version 1 is read, and version 0 is refused with a message that names both numbers.
- The saved text is JSON sorted by key, indented two spaces, with text as written (`Café`, not `Café`), and a line break at the end.
- A file of exactly 256,000 bytes is read, and one byte more is refused with "larger than 256 KB".
- Up to 20 redirect addresses are allowed, and 21 are refused.
- A choice that isn't optional refuses `None` (the audience, the site's access).
- Text that can't be saved as UTF-8 is named, and `_utf8` answers `False`, not just something falsy.
- Unknown and missing settings name "The manifest" at the top and the part (`identity`) below it, and at most 10 unknown names are listed.
- A description of exactly 2,000 characters is allowed, and 2,001 is refused.
- These tests are in `test_fabricapps_manifest_mutation_b.py`.

### Mutants left, and why

None.
