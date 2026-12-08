# Mutation testing, batch 740

A re-score of `academy/appcontainer.py`, the Academy learner process in a Windows AppContainer: a profile of its own for each run, the Python runtime granted read and execute once to a capability SID, the workspace copied in and back with links and sealed files refused, and the process started in a Job with its own token. It was last scored in batch 453 at **61.3%** (kinds all, 150 of 326), its first score. Batch 453 left 51 survivors as Windows-only, because they call the Windows API through ctypes, and 7 as equivalent. `main` hasn't changed the module since batch 453's `main` (a73ebb71, 2026-11-24).

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 326 mutants, so a sample of 150 was run (148 point, 2 boundary), the same sample as batch 453's. The test set was batch 453's: test_academy_appcontainer, test_academy_sandbox and test_academy_appcontainer_mutation_b, filtered with `-k "appcontainer or sealed or grants"`, as there. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The run was on Linux, where test_academy_appcontainer is skipped whole.

This time the Windows-only parts were tested too, on any OS. The new file stands in for Windows below the module: `ctypes.WinDLL` gives recording fake DLLs (so `_api()` itself runs and builds its real ctypes structures), and `msvcrt` and `winreg` are stand-ins in `sys.modules`. The fakes answer as the Windows API does, writing out parameters through `byref`, and the tests check the arguments the engine passes. Nothing loads a real DLL, changes an ACL or starts a process. The "after" run reran the 58 survivors with `--only` with the new file added; one more test was then added for the one Windows survivor it left (the handle list's `dwFlags`), and that mutant was run again alone (`--only`). The table counts both.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `academy/appcontainer.py` | test_academy_appcontainer, test_academy_sandbox (`-k`), test_academy_appcontainer_mutation_b (+ test_academy_appcontainer_mutation_c) | 150 of 326 (148 + 2) | 92 / 58 | **61.3%** | 90/148 → 141/148 | 2/2 → 2/2 | 143 / 7 | **95.3%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

All 51 that batch 453 left as Windows-only are killed now.

- **academy/appcontainer.py**:
  - `_api` loads kernel32, advapi32, userenv and kernelbase keeping the last error, and ole32 without it, and returns the API object.
  - `_sid_string` names a SID and frees Windows' text, and refuses a SID Windows won't name.
  - `capability_sid` is the first SID that DeriveCapabilitySidsFromName gives for `KratosForgeAcademyRuntime`, with its text; a failed derive, or one with no SID, is refused.
  - A profile is named `KratosForge.Academy.` and 24 hex characters, made with no capabilities, and its folder is made, also when its parent isn't there and when it is there already. A failed HRESULT is refused with its hex value. A profile Windows gives no folder is deleted and refused. Closing deletes the profile and frees the SID once.
  - A lowbox process: the pipes' read ends stay with the engine, the handle list is the two write ends and the job (or only the pipes), the security capabilities carry the profile's SID and the capability enabled (0x4), and the process starts suspended, with no window, an extended startup info, a Unicode environment block sorted by name and the work folder. The attribute list takes `dwFlags` 0. The pipe write ends and the thread handle are closed, and stdout and stderr read the pipes. Each failure on the way is refused by name, and the attribute list and pipe ends are still closed.
  - `wait` waits for ever, or the timeout in milliseconds (none below 0), raises TimeoutExpired past it, and answers the exit code. `kill` terminates with code 1, and `close` closes the handle once.
  - `query_handle` duplicates the job for query only (0x4), inheritable, and refuses a failure.
  - `sweep` deletes this app's profiles whose folder is older than ten minutes or gone, or that Windows has no folder for, leaves another app's and one in use, counts only those Windows deleted, runs once per start, and does nothing without the mappings key.
  - → `test_academy_appcontainer_mutation_c.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `academy/appcontainer.py` | 405 | `_SCAN_CHUNK` 1024 × 1024 to 1025 × 1024 | Equivalent, as batch 453 said: the chunk size only changes how a file is read in pieces. The tail kept between pieces still finds a mark across their edge. |
| `academy/appcontainer.py` | 410 | `keep = max(len(m)) - 1` to `+ 1`, and to `- 0` | Equivalent, as batch 453 said: a longer tail than the least that finds a mark across a chunk's edge only rereads a few bytes. |
| `academy/appcontainer.py` | 505 | `copyfile(..., follow_symlinks=False)` to `True` | Equivalent, as batch 453 said: `copy_tree` takes each source through `ws.files_under` and `ws.inside`, which refuse links, so the source is never a link. |
| `academy/appcontainer.py` | 513 | the incoming folder's random part `hex[:8]` to `hex[:9]` | Equivalent, as batch 453 said: only the temporary name's length changes. |
| `academy/appcontainer.py` | 531, 533 | `rmtree(..., ignore_errors=True)` to `False` for the incoming and old folders | Equivalent here, as batch 453 said: the folders were just made by the engine and hold plain files, so removing them doesn't fail. |
