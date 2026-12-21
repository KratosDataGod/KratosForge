# Mutation testing, batch 759

A re-score of `git/ops.py` on today's `main`. It runs Git's clone, fetch, pull and push in the background, with progress, cancel and how a run ends. Batch 272 scored it at **93.3%** (kinds all) and batch 530 at **93.9%** (kinds all, all 147 mutants), with 7 equivalent and 2 Windows-only mutants left. Since batch 530's `main` (be5ef815c, 2026-11-28), two commits changed it. #3443 (Windows hardening rounds 7 and 8) refuses a clone folder name that ends with a dot or is a Windows device name (CON, nul.git). #3551 (WR-627) reads the progress pattern once where a run of letters starts, so crafted output can't slow it. Neither is an open bug fix. The module now has 153 mutants, and its lines from the old line 216 on moved down by 11.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 153 mutants, so 150 were sampled. The test set was batch 530's (test_git, test_git_ops_edges, test_git_ops_mutation, test_subprocess_timeouts and test_git_ops_mutation_b) and test_git_ops_mutation3, which is on `main` since #3508. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out. As in test_git_ops_edges.py, a small Python program stands in for git, so no network is needed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `git/ops.py` | test_git, test_git_ops_edges, test_git_ops_mutation, test_subprocess_timeouts, test_git_ops_mutation_b, test_git_ops_mutation3 | 150 of 153 (150 + 0) | 143 / 7 | **95.3%** | 143/150 → 143/150 | none | 143 / 7 | **95.3%** | 7 equivalent |

No bugs were found. No new tests were needed: the 7 survivors are the 7 that batches 272 and 530 found equivalent, at their new lines. The two `taskkill` mutants (now line 308) that batch 530 left as Windows only are now killed: test_git_ops_mutation3 sets the module's Windows flag and stands in for `subprocess.run`, and checks that taskkill runs with its output captured and a 15-second limit. So batch 530's "Windows only" no longer holds for them. That test checks exactly those two arguments, so both kills are real.

### What the survivors were, and the tests that now kill them

- **git/ops.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `git/ops.py` | 227 | the stdout reader's `daemon=True` to `False` | Equivalent, as batches 272 and 530 said (their line 216): the reader is joined before the run ends. |
| `git/ops.py` | 232 (×3) | `read1` not used, or 4096 to 4097 | Equivalent, as batches 272 and 530 said (their line 221): only how much of stderr is read at a time changes; every line is still read. |
| `git/ops.py` | 246 | the stderr tail kept at 41 lines, not 40 | Equivalent, as batches 272 and 530 said (their line 235): the details are cut to the last 40 lines afterwards. |
| `git/ops.py` | 250 | the reader's join timeout 5 to 6 seconds | Equivalent, as batches 272 and 530 said (their line 239): git has ended, so its output is already closed. |
| `git/ops.py` | 265 | `ok = True` to `False` on success | Equivalent, as batches 272 and 530 said (their line 254): `ok` isn't read again on that path. |
