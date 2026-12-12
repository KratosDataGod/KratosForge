# Mutation testing, batch 818

A targeted score of `deploy_preview.py` and `deploy_preview_service.py`, aimed at the code merged this week. `deploy_preview.py` is the comparison side of the deployment preview (PB-041): it lines up the items that `deploy_source.prepare` gives (parameters applied) with the target workspace's items and their definitions, and says per item what a deploy would do (New, Changed with which files and a diff, Same, Only in the workspace, Not supported, or Not compared when reading definitions took too long). It also runs offline checks on the files that would be sent (JSON, `.ipynb`, secrets, tokens left in, a missing logical id), finds dependencies in the items' own metadata (a notebook's default lakehouse, a pipeline's notebooks, a report's semantic model), and orders the items so that what an item needs goes first. `deploy_preview_service.py` is the read-only `deploy_preview` engine call: it reads the repository's workspace link, the workspace's name, items and definitions, and never writes. Both modules are new this week and came in whole with #3843 (WR-529, commit 5d1971ce41), so they have no earlier mutation page: this is their first score. Batches 808 and 810 scored `deploy_source.py`, the source side.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. #3843 last changed all 294 lines of `deploy_preview.py` and all 40 of `deploy_preview_service.py`. `deploy_preview.py` has 159 mutants on them, so 150 were picked at random (seed 7) and run with `--only` and the cap raised to 100000; `deploy_preview_service.py` has 8, and all 8 were run. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was the modules' own tests from #3843: test_deploy_preview. It doesn't read `docs/`, `examples/` or `app/`, so nothing was left out. (test_rpc_surface and test_fail_closed_actions only name the call, and test_rpc_surface reads `app/`, so they weren't used.) The "after" run reran the survivors with `--only`, with the new files added; two more tests were then sharpened and those two mutants run again alone. The table counts both.

The new tests pass on DuckDB 1.5.6 and 2.0.0, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the modules as `ast.unparse` writes them.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `deploy_preview.py` | test_deploy_preview (+ test_deploy_preview_mutation_b) | 150 of 159, targeted (145 + 5) | 111 / 39 | **74.0%** | 109/145 → 142/145 | 2/5 → 5/5 | 147 / 3 | **98.0%** | 3 equivalent |
| `deploy_preview_service.py` | test_deploy_preview (+ test_deploy_preview_service_mutation_b) | 8 of 8, targeted (8 + 0) | 6 / 2 | **75.0%** | 6/8 → 8/8 | none | 8 / 0 | **100%** | none |

No bugs were found. One small quirk is described under Left (mutant 130).

### What the survivors were, and the tests that now kill them

- **deploy_preview.py**:
  - The per-file diff cap, to the line: a diff of exactly 400 lines is shown whole, and one of 401 shows 400 and "… 1 more lines".
  - The total cap: 50 files of exactly 400 diff lines (20000 in all) are shown, and the 51st says its diff wasn't shown; with one line left in the cap, the next file's diff is still shown.
  - A diff has two lines of context. A JSON diff is indented by two, has its keys sorted, and keeps accented letters as they are.
  - Only the first 8000 bytes are sniffed for a NUL: a file with its first NUL at byte 8000 is still text in the comparison (line endings alone are no change), in the diff, in the dependency read and in the token check.
  - Binary parts that differ are Changed; JSON parts compare by value (a change of value is Changed, a change of key order and layout is Same).
  - The definition deadline is inclusive: at exactly the deadline the item is still compared (the clock is a fake on the module's own `time`).
  - Dependencies: an empty default lakehouse is no dependency, even when its workspace is another one; only `notebook-content` files are read for a lakehouse; only pipelines' JSON files are read for activities, and only the activity lists (`activities`, `ifTrueActivities`, ...) give activities; a notebook id that isn't a GUID is no finding; an empty notebook id is skipped; a pipeline's notebook in another workspace is an error; an empty model path is skipped; a report's model in the workspace is found by its name without `.SemanticModel`; a model folder in a subfolder is found by its last part.
  - Order: a self-edge is ignored, and an item waits only for what it needs (the others go first, in name order).
  - Checks: only an item without a logical id gets the warning, which names its `.platform`; a secret finding names its line (`file:2`).
  - Errors come before warnings in the findings, and `errors` counts errors only.
  - → `test_deploy_preview_mutation_b.py`.
- **deploy_preview_service.py**:
  - A link file that can't be read is a GitError of kind `invalid`, before any Fabric call.
  - A folder the source refuses (`../x`, with a link in place) is a GitError of kind `invalid`, before any definition is read.
  - → `test_deploy_preview_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `deploy_preview.py` | 286 | `rank["info"]` 2 to 3 | Equivalent: info still sorts after warnings and errors, and the sort is stable. |
| `deploy_preview.py` | 259 | the JSON error text `str(exc)[:120]` to `[:121]` | Equivalent in practice: the errors `json.loads` and the UTF-8 decode raise are well under 120 characters, even with line and position numbers in the billions. |
| `deploy_preview.py` | 43 | `_norm`'s `ensure_ascii=False` to `True` | Equivalent for every JSON part but one with a lone surrogate escape (such as `"\ud800"`). There, `ensure_ascii=False` makes the encode fail (a ValueError), so the part falls back to a text comparison, and a change of layout alone shows as Changed; with `True` it compares by value. That is a small quirk, not a crash or a wrong deploy, so no test pins it. It is near the lone-surrogate problem batch 810 found in `deploy_source.py`, but a different place. |
