# Mutation testing, batch 683

This batch scores one module for the first time: `organizations.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds. This module has no boundary mutants.
- The module decides which organization (Microsoft Entra tenant) sign-in goes to, for a guest who works in the company that invited them. It checks a typed domain or tenant id against Microsoft's public metadata and keeps the organizations used recently on this PC (`organizations.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out. No request reaches Microsoft: every test gives the lookup a stand-in session.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `organizations.py` | test_organizations, test_offline_start (+ test_organizations_mut683) | 80 of 80 (80 + 0) | 68 / 12 | **85.0%** | 68/80 → 80/80 | none | 80 / 0 | **100.0%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Nothing typed (blank, spaces, a bare `https://` or `@`) asks for a domain or tenant id. A bad value is quoted in the message cut at 80 characters.
- An empty organization has an empty label, not None.
- Each request for Microsoft's metadata waits at most 15 seconds, and a busy Microsoft (503) is asked three times in all before the error.
- A 400 or a 404 means Microsoft has no organization there. Any other status that isn't 200 is an error that names the status, even when the body names a tenant. An answer with no issuer is a plain error.
- The sign-in setting's domain gives its tenant id once it has been looked up.
- The recent list shows five organizations at most, and saving keeps five. The organization signed in to last goes first. Signing in again by tenant id keeps the domain it was known by, when other organizations are in the list too.
- These tests are in `test_organizations_mut683.py`.

### Mutants left, and why

None.
