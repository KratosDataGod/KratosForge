# Mutation testing, batch 702

A re-score of `editor_channel.py`, the loopback server a paired VS Code window uses to run notebook cells: pairing, the checks on every request (Host, Origin, the token, the caller's account), the routes, the limits on bodies and fields, and how a refused request's answer is sent. It was last scored in batch 277 at **98.0%** (150 of 248, `--kinds all`, 80.0% before, 3 equivalent). Batches 60 and 93 named its tests but scored other modules. Since batch 277's `main` (ea988e99, 2026-11-21), one commit changed it: 1fa202514 (#3413, WR-510: `RUN_STATUSES`, the cell statuses the extension accepts). The module still has 248 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged. Each pytest session got a fresh temporary folder. The module has 248 mutants, so a sample of 150 was run (146 point, 4 boundary). The test set was batch 277's (test_editor_channel, test_editor_channel_edges, test_editor_channel_mutation) and test_editor_channel_mutation3, which came with #3508. They first passed once on the unmutated copy. Since #3413, one test in test_editor_channel reads `vscode/src/channel.ts`, outside `sidecar/`, so it was left out with `--deselect`: `test_a_cell_is_only_ever_in_a_status_the_extension_reads_and_both_name_the_same_ones`.

One mutant's run timed out, as in batch 277: line 135, the server thread's `daemon=True` changed to `False`. It was run again alone with a 1,500-second limit and timed out again, so it counts as killed: the thread keeps the test process from ending.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `editor_channel.py` | test_editor_channel (one test deselected), test_editor_channel_edges, test_editor_channel_mutation, test_editor_channel_mutation3 | 150 of 248 (146 + 4) | 149 / 1 | **99.3%** | 146/146 → 146/146 | 3/4 → 3/4 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found, and no new tests were needed.

### What the survivors were, and the tests that now kill them

None: the one survivor is the equivalent mutant batch 277 found.

Batch 277 left two other mutants as equivalent that are now killed: line 322 (`getattr(self, "_body_read", True)` default to `False`) and line 290 (`int(port or 0)` to `int(port or 1)`). Batch 277's reasons still hold for the running channel. test_editor_channel_mutation3 now calls `_discard_body` on a stand-in with no `_body_read`, and the user check with no port, so the defaults are pinned directly.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `editor_channel.py` | 327 | `0 < left` to `0 <= left` | Equivalent, as batch 277 said (its line 323): with nothing left to read, the read loop doesn't run. |
