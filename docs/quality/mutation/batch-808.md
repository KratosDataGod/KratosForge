# Mutation testing, batch 808

A targeted score of `deploy_source.py`, aimed at the code merged this week. The module is the source side of the deployment preview (PB-041): it reads a repository folder in Fabric Git / fabric-cicd format (one `Name.Type/` folder per item, with a `.platform` file naming its type, name and logical id), reads `parameter.yml` for one environment (`find_replace`, `key_value_replace` with a JSONPath, `extend`, `_ALL_` and the `$workspace` and `$items` tokens), and applies the rules to copies of the item files. Regex rules run in a separate process (`deploy_regex`) with a time limit. It reads files only; it never writes, runs anything from the repository or calls Fabric. The module is new this week, so it has no earlier mutation page: this is its first score. It came in with #3838 (WR-528, commit 2b18d5b058), and #3843 (WR-529, the comparison with the workspace) changed 25 of its lines since. 386 of its 392 mutants sit on lines that #3838 last changed. This batch takes the first 193 of them (indexes 0 to 197); batch 810 takes the other 193.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the 193 mutants were picked with `--only`, so no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The first run was stopped by the session after 189 mutants; the last 4 (indexes 194 to 197) were run again on their own with `--only`, and the two runs are added up here. The test set was the module's own tests from #3838 and #3843: test_deploy_source and test_deploy_preview. Neither reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 45 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `deploy_source.py` | test_deploy_source, test_deploy_preview (+ test_deploy_source_mutation_b) | 193 of 392, targeted (193 + 0) | 148 / 45 | **76.7%** | 148/193 → 189/193 | none | 189 / 4 | **97.9%** | 4 equivalent |

No bugs were found in this half. Batch 810, on the other half of the module, found one: a parameter.yml value with a lone surrogate escape (`"\ud800"`) makes the preview fail with an internal error instead of a finding.

### What the survivors were, and the tests that now kill them

- **deploy_source.py**:
  - The limits, each to the unit: 1000 items are read and the 1001st gives `source.too-many`; 1000 files in an item are read and the 1001st gives `source.item-files`; a file of exactly 25 MB is read and one byte more is refused; 512 MB of item files in all is read and one byte more stops the read; a parameter.yml of exactly 1 MB is read and one byte more is refused; a find text of 500 characters is used and 501 refused; 500 rules are read and the 501st gives `param.too-many`. The size tests make `Path.stat` report the size, so no big file is written. A test also pins the limits' values, which are Fabric's own limits and the numbers the messages give.
  - `SourceItem.summary()` names the item, with its files sorted.
  - `source_root`'s three messages: a repository that is missing, a file, or named relatively (even when the folder exists) is "Pick the repository folder"; a NUL in the folder is "isn't valid"; `..` in the folder is "must be inside", even when the path comes back inside.
  - A `.platform` file that is JSON but not an object, or has no type or an empty or non-text type or displayName, gives `source.platform` saying why, instead of a crash.
  - An item folder at the root is named `(root)` in findings, and one below it by its own path.
  - A folder whose link check fails (OSError) counts as a link and is not read.
  - A parameter.yml that is a link is refused ("it's a link"); the test skips where the PC can't make links.
  - `item_type`, `item_name` and `file_path` must be text or a list of text (a number, a mapping or a list holding a number is refused), and `extend` must list names.
  - A replace value that is a boolean, list, mapping or null is refused; a number is used as text.
  - A `Rule` made without `is_regex` or `ignore_case` is a plain, case-sensitive find.
  - An `$items` token for an item in neither the target nor the source is left as written and reported.
  - `[*]` or `.*` on a text or number value matches nothing, instead of a crash.
  - `item_type`, `item_name` and `file_path` each leave the files outside them alone; `file_path` may name the file with its item folder (`./ws/nb.Notebook/a.py`), and an item at the root by its file name.
  - A regex rule whose scope leaves no file is unmatched, without starting the worker.
  - A worker that fails raises `RegexFailed` with the worker's last line.
  - → `test_deploy_source_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `deploy_source.py` | 107 | `_inside`'s `return False` on OSError to `return None` | Equivalent: both callers read it as `not _inside(...)`, and None is false. The test that makes `resolve` fail kills the swap to `True` (batch 810). |
| `deploy_source.py` | 519 | `_matches`' `return False` for another item type to `return None` | Equivalent: both callers read `_matches` only as true or false (`if _matches(...)`, `if not _matches(...)`). |
| `deploy_source.py` | 521 | `_matches`' `return False` for another item name to `return None` | Equivalent, as for line 519. |
| `deploy_source.py` | 526 | `_matches`' `return False` for a file outside `file_path` to `return None` | Equivalent, as for line 519. |
