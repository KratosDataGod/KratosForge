# Mutation testing, batch 731

This batch scores one module for the first time: `companion/netprofile.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds; this module has none.
- The module decides which addresses the mobile companion's listener may use (MC-003): only private addresses on a network Windows calls Private or Domain, plus a VPN range on an adapter the person named. It asks Windows PowerShell, and on any other system, or when Windows can't be asked, it gives no address, so the listener stays off (`companion/netprofile.py`).

Its recent PR is a930bda279 (#3491, the mobile companion PoC), the only commit that touched it. The tests that exercise it are test_companion_netprofile, test_companion_relay_link, test_companion_page, test_companion_listener and test_companion_service. None of them runs PowerShell or opens a network connection outside the test machine.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. They put a stand-in in place of `subprocess.run`, so nothing is run. The "after" figure is from a run of the 18 survivors with the new file added (`--only`).

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/netprofile.py` | test_companion_netprofile, test_companion_relay_link, test_companion_page, test_companion_listener, test_companion_service (+ test_companion_netprofile_mutation_b) | 74 of 74 (74 + 0) | 56 / 18 | **75.7%** | 56/74 → 71/74 | none | 71 / 3 | **95.9%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- How Windows is asked was untested, because the tests never run PowerShell: Windows PowerShell by its full path, with no profile, not interactive, with the command; output captured as text with bad bytes replaced; a 15-second limit; no window; and no exception for a failed run. A run that ends with any code but 0 gives nothing.
- Only Windows is asked: on Windows the answer is read, and off Windows PowerShell isn't started at all. Before, a mutant that asked off Windows still passed, since the missing program raised an error that gives no addresses anyway.
- A private address on a network whose category isn't allowed is refused (`False`, not just something falsy).
- An unknown category counts as Public, and so wins over Private for an interface listed on two networks.
- Profile rows that aren't rows, or whose index isn't a whole number, are skipped; so are address rows that aren't rows or whose address isn't text.
- These tests are in `test_companion_netprofile_mutation_b.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `companion/netprofile.py` | 34 | the category number `0` for Public becomes `1` | Equivalent: the dict then has no 0 and no "Public", and both a missing number and the text "Public" fall back to "Public" anyway. |
| `companion/netprofile.py` | 69 | `addr.is_private and not addr.is_global` to `or` | Equivalent: for an IPv4 address the two disagree only in 100.64.0.0/10, which is handled on the line before. |
| `companion/netprofile.py` | 60 | `ip.split("%", 1)[0]` to `ip.split("%", 0)[0]` | Equivalent: `ipaddress` reads an IPv6 address with its `%7` zone (Python 3.9 and later), and the address kept is split again on line 101. |
