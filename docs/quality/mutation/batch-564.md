# Mutation testing, batch 564

A re-score of `editor_service.py`, the app's side of pairing a VS Code window: which folders a window may pair from (a full path on a drive, never a whole drive, a network folder or a path with control or text-direction characters), whether a file is inside the paired folder, and the writes a window asks for and the person allows. It was last scored in batch 91 at **99.2%** (kinds all, 130 of 130, with 1 equivalent). Since batch 91's `main` (705d4bce8, 2026-11-18), three commits changed it: f9d39cdf9 (#3012, Windows hardening: network paths and read-only saves), b33c850ea (#3268, WR-413: seeded fuzz tests for links and pairing, with the folder checks tightened) and b63404899 (#3319, WR-414: each governance error names the setting). The module grew from 130 to 154 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 154 mutants, so a sample of 150 was run (149 point, 1 boundary). The test set was batch 91's (test_editor_service_edges, test_editor_channel, test_editor_channel_edges and test_editor_service_mutation), plus the three files on `main` today that came with the commits above: test_governance_error_copy, test_trust_surface_fuzz and test_network_paths. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. They run each path check with both of Python's path flavours (`posixpath` and `ntpath`), so they give the same answer on every OS. The "after" run gave the 3 non-equivalent survivors with the new file first; each one fails on it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `editor_service.py` | batch 91's set, test_governance_error_copy, test_trust_surface_fuzz, test_network_paths (+ test_editor_service_mutation_b) | 150 of 154 (149 + 1) | 146 / 4 | **97.3%** | 146/149 → 148/149 | 0/1 → 1/1 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **editor_service.py**:
  - A folder that is only slashes and backslashes (`/`, `/\`, `/\\`) is a whole drive, with either path flavour. The root check is "its own parent, or nothing after the drive". Batch 91 left the swap of that `or` as equivalent (then line 77), but it isn't: outside Windows, `/\` isn't its own parent, yet nothing but slashes follows the drive. With the swap it got the "not on a drive letter" refusal instead.
  - A drive letter has to be an ASCII letter: `É:\nb` isn't on a drive, and `C:\nb` pairs.
  - `\\?\C:` (two characters once the long-path prefix is taken off) isn't on a drive. Outside Windows it isn't seen as a root first, so the drive-letter check answers it and must not read past its end.
  - → `test_editor_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `editor_service.py` | 98 | `len(path) > 2` to `len(path) > 3` in the drive-letter check | Equivalent on Windows: a drive path of three characters (`C:\`, `C:/`) is the drive's root, refused before this check. Only the stand-in for Windows paths on another OS, where `C:\` isn't a root, could tell them apart, and no such folder is on a drive there. |
