# Mutation testing, batch 684

This batch scores one module for the first time: `organizations_service.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds. This module has no boundary mutants.
- The module is Settings > Account > Switch organization and the Guest tag: which organization sign-in goes to, whether IT fixed it, whether the account is a guest there, and the organizations used recently on this PC (`organizations_service.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out. Nothing signs in: the tests use a stand-in sign-in.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `organizations_service.py` | test_organizations (+ test_organizations_service_mut684) | 54 of 54 (54 + 0) | 39 / 15 | **72.2%** | 39/54 → 54/54 | none | 54 / 0 | **100.0%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The Guest tag is an empty text unless the account is a guest. That holds with no sign-in, with a sign-in that isn't a guest, and with one that can't say whether it is a guest.
- A recent organization is found by its tenant id even when its domain differs, and by its domain however it is typed. A domain this PC doesn't know is shown as typed.
- Offline, the account comes from the saved sign-in. Its home tenant is the part after the dot of the saved account id, its domain is the part after the `@`, and it isn't a guest. With an odd or no saved sign-in there is no home tenant or domain.
- The account's own organization isn't offered in the recent list.
- The log says whether the switch signed in to another organization or the account's own.
- These tests are in `test_organizations_service_mut684.py`.

### Mutants left, and why

None.
