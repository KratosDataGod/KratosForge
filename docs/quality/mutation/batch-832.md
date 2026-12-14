# Mutation testing, batch 832

A targeted re-score of `deploy_source.py` and `deploy_preview.py`, aimed at the code merged this week. `deploy_source.py` is the source side of the deployment preview (PB-041): it reads a repository folder in Fabric Git / fabric-cicd format, reads `parameter.yml` for one environment, and applies its rules to copies of the item files. `deploy_preview.py` lines those items up with the target workspace's items and says per item what a deploy would do. Batches 808 and 810 last scored `deploy_source.py` (targeted at #3838, kinds all): **76.7%** before and **97.9%** after, then **68.9%** and **97.4%**. Batch 818 last scored `deploy_preview.py` (targeted at #3843, kinds all): **74.0%** before and **98.0%** after.

Since then two commits changed the modules on `main`. #3886 (commit b2f4017d10) names a file or folder that can't be read and marks its item "not compared" (`SourceItem.complete`, `_under`, the `onerror` callbacks of both walks, and a new state in `deploy_preview.compare`). #3907 (WR-694, commit c6db2a00dc) gives a `param.rule` finding, not an error, for odd `parameter.yml` values: a NUL in an `extend` name, a name too long for the file system, a regex repeat count too large, and a lone surrogate escape (`\uD800`). That last one was the bug batch 810 found, so it is fixed now. #3916 (WR-942) added tests to test_deploy_source. This batch takes every mutant on the lines those two commits last changed: 42 in `deploy_source.py` (39 point, 3 boundary) and 1 in `deploy_preview.py`.

The run was at `main` 4d1251cf07 (2026-12-13), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. The usual cap of 150 wasn't reached, so the cap was raised to 100000 and the targeted mutants were picked with `--only`; no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was the earlier pages' (test_deploy_source, test_deploy_preview, test_deploy_source_mutation_b, test_deploy_preview_mutation_b) plus test_deploy_parameters_fuzz, which #3907 added. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 6 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `deploy_source.py` | test_deploy_source, test_deploy_source_mutation_b, test_deploy_preview, test_deploy_preview_mutation_b, test_deploy_parameters_fuzz (+ test_deploy_source_mutation_c) | 42 of 418, targeted (39 + 3) | 36 / 6 | **85.7%** | 33/39 → 34/39 | 3/3 → 3/3 | 37 / 5 | **88.1%** | 5 equivalent |
| `deploy_preview.py` | the same | 1 of 160, targeted (1 + 0) | 1 / 0 | **100%** | 1/1 → 1/1 | none | 1 / 0 | **100%** | none |

No bugs were found. The lone surrogate bug that batch 810 described is fixed by #3907, and its fuzz test covers it.

### What the survivors were, and the tests that now kill them

- **deploy_source.py**:
  - A folder that can't be listed is named with the system's own short words for why (the error's `strerror`, such as "Permission denied"), or the whole error when it has none. Before, no test read the words, so `strerror or exc` could become `strerror and exc`.
  - → `test_deploy_source_mutation_c.py`.
- **deploy_preview.py**: nothing survived (the new "not compared" state is already tested).

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `deploy_source.py` | 108 | `_inside`'s `return False` on OSError or ValueError to `return None` | Equivalent, as batch 808 said (its line 107): both callers read it as `not _inside(...)`, and None is false. |
| `deploy_source.py` | 123 | `_under`'s `return ""` on TypeError or ValueError to `return None` | Equivalent: both callers read it as `_under(...) or "(root)"` and `_under(...) or "."`, and None gives the same fallback. |
| `deploy_source.py` | 292 | `_utf8`'s `return False` to `return None` | Equivalent: its only caller reads it through `all(...)`, and None is false. |
| `deploy_source.py` | 170 | `os.walk(root, onerror=unlisted, followlinks=False)` to `True` | Equivalent, as batch 810 said (its line 147): each step drops every folder that is a link from `dirnames` before the walk goes into it, and `source_root` refuses a root that is a link. |
| `deploy_source.py` | 214 | `os.walk(here, onerror=missed, followlinks=False)` to `True` | Equivalent, as batch 810 said (its line 186): `subdirs` drops links before the walk goes on. |
