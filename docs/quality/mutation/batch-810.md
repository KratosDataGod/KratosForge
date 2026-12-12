# Mutation testing, batch 810

A targeted score of `deploy_source.py`, aimed at the code merged this week; the second half of batch 808. The module is the source side of the deployment preview (PB-041): it reads a repository folder in Fabric Git / fabric-cicd format, reads `parameter.yml` for one environment, and applies its `find_replace` and `key_value_replace` rules to copies of the item files, with regex rules in a separate process that has a time limit. It is new this week, so it has no earlier mutation page; batch 808 gave the first half its first score, **76.7%** before and **97.9%** after (kinds all, 193 targeted mutants). It came in with #3838 (WR-528, commit 2b18d5b058), and #3843 (WR-529) changed 25 of its lines since. 386 of its 392 mutants sit on lines that #3838 last changed. This batch takes the second 193 of them (indexes 198 to 391, which hold all 17 boundary mutants).

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the 193 mutants were picked with `--only`, so no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was batch 808's: test_deploy_source and test_deploy_preview. Neither reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 60 survivors with `--only`, with the new file added; one more test was then added for the one survivor it left (the outer file count's `>` at line 211), and that mutant was run again alone (`--only`). The table counts both.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `deploy_source.py` | test_deploy_source, test_deploy_preview (+ test_deploy_source_mutation_b) | 193 of 392, targeted (176 + 17) | 133 / 60 | **68.9%** | 130/176 → 171/176 | 3/17 → 17/17 | 188 / 5 | **97.4%** | 5 equivalent |

One bug was found. A parameter.yml value with a lone UTF-16 surrogate escape, such as `replace_value: {TEST: "\ud800"}`, makes `prepare` raise an uncaught `UnicodeEncodeError`. PyYAML turns the escape into a lone surrogate, which can't be written as UTF-8. A plain rule fails when it writes the new file text, and a regex rule fails earlier, when it sends the job to the worker. The preview service catches only `SourceError`, so the whole preview fails with an internal error. It should give a `param.rule` finding and skip the rule, as for any other value that can't be used. It was not pinned with a test and the engine was not changed.

### What the survivors were, and the tests that now kill them

- **deploy_source.py**:
  - Findings come errors first, then warnings, then info, whatever order they were made in.
  - A folder whose `resolve` fails (OSError) counts as outside the repository.
  - A `.platform` file over 1 MB is refused ("a link or too large"), and one of exactly 1 MB is read.
  - The environment name may be 100 characters, not 101.
  - Rule labels and the `where` of a rule's finding count from 1. A rule that isn't a mapping, or has no or an empty find text, says so (`find_value is missing`, `find_key is missing`) instead of a crash.
  - A `$ENV` token left as written is info; other tokens left as written are warnings.
  - When regex rules run out of time, the finding names the first ten skipped rules and adds "and more" only past ten; one skipped rule is singular ("1 regex rule wasn't applied").
  - A worker failure is the last line of its stderr, whole and cut to 300 characters.
  - An item's hidden subfolders (`.cache/`) aren't read; other subfolders are.
  - "parameter.yml has no values for TEST" lists the environments it has.
  - A pending item is named by type and name, in the finding and in the placeholder id.
  - JSONPath indexes from the end (`[-1]`, `[-3]` of three) and out of range (`[3]`, `[-4]`).
  - The YAML files a `key_value_replace` couldn't read are named, five at most.
  - `key_value_replace` writes UTF-8, not `\u` escapes.
  - The size, count and length limits to the unit (batch 808's tests kill the boundary mutants on them), and an item with exactly 1000 files at its top and one more in a subfolder gives `source.item-files`.
  - → `test_deploy_source_mutation_b.py`, the same file as batch 808.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `deploy_source.py` | 147 | `os.walk(root, followlinks=False)` to `True` | Equivalent: each step drops every folder that is a link (`_link`) from `dirnames` before the walk goes into it, and `source_root` refuses a root that is a link, so there is no link left to follow. |
| `deploy_source.py` | 186 | `os.walk(here, followlinks=False)` to `True` | Equivalent, as for line 147: `subdirs` drops links before the walk goes on. |
| `deploy_source.py` | 588 | the plain find's flags `0` to `1` | Equivalent: flag 1 is `re.TEMPLATE`, which changes nothing in matching (it was never used, and Python 3.13 no longer names it but still takes the value). |
| `deploy_source.py` | 663 | `_run_regex`'s `json.dumps(..., ensure_ascii=False)` to `True` | Equivalent for every text that can be written as UTF-8: the worker reads the same JSON either way. They differ only for a lone surrogate, where the code as it is raises the bug above; a test that told them apart would pin the bug. |
| `deploy_source.py` | 685 | the finding order's `info` 2 to 3 | Equivalent: only the order of the three numbers matters, and 0, 1, 3 keep it. |
