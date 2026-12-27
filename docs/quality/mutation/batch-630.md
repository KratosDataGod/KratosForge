# Mutation testing, batch 630

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Create, validate and start Databricks jobs through the Jobs API 2.2 (`engines/databricks_job_authoring.py`, DBX-003).

The run was at `main` 542d5a41b (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 429 of 429 mutants ran (413 point + 16 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

Since then, `main` 98695d645 (2026-12-05) changed the module a little: the refusal hints are now read through a class attribute, `_hints`, so a subclass can add its own paths. The score above is for 542d5a41b. The test files pass on the new version too.

The set is test_databricks_job_authoring, about 2 s a session. It is the only test file that imports the module; parity.py only names it, and no other module imports it yet. Its writes go to a fake of the Jobs API, so nothing reaches a workspace. It doesn't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. No mutant's run timed out.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. Before it, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_job_authoring.py` | test_databricks_job_authoring (+ test_databricks_job_authoring_mutation) | 429 of 429 (413 + 16) | 336 / 93 | **78.3%** | 329/413 → 407/413 | 7/16 → 15/16 | 422 / 7 | **98.4%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/databricks_job_authoring.py**:
  - Every limit at its edge: 1 to 100 tasks, at most 10 environments, a 4,096-character name, 25 tags, a 4,000,000-byte spec (and its "4 MB" message), each text field's length (1,000 by default; 200, 100, 20 and 2,000 where set), and each number's range (timeout seconds, workers, the trigger's interval and seconds, concurrent runs). A quartz cron takes 6 or 7 fields.
  - An unknown field is named by its first 100 characters.
  - Shapes: a text list must be a list, an id that isn't text is refused rather than crashing, `job_clusters` and `environments` that aren't lists are refused, cluster and environment keys must be text and their own, and nested query, file, file-arrival and autoscale blocks are checked inside. Named parameters alone are fine.
  - Labels: a task without a usable key is named by its place, and libraries, job clusters and environments are numbered from 1.
  - `depends_on` loops of two and three tasks are found, and a diamond isn't one, in either order.
  - A spec error counts its problems only when there are several.
  - Writes: `for_tokens` builds one for the tokens' workspace; a post waits 60 s; a confirm is good for 120 s and says "2 minutes" after; 400, 404 and any other refusal each get their own next step; an answer that isn't an object, or has no job or run id, is a 200 that may have happened; a started run says ok.
  - → `test_databricks_job_authoring_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines/databricks_job_authoring.py` | 308 | `loops`'s `return False` → `return None` | Equivalent: both callers test the result for truth only. |
| `engines/databricks_job_authoring.py` | 307 | a finished task's state 2 → 3 | Equivalent: the state is only compared with 1 and with `None`, and 2 and 3 are neither. |
| `engines/databricks_job_authoring.py` | 305 | `state.get(nxt) is None and loops(nxt)` → `is not None` | Equivalent: the outer loop starts a walk from every task, so the last task of a loop to be started reaches itself again through the finished tasks, and a walk meets a task still on its path only through a real loop. It finds the same loops, only more slowly. |
| `engines/databricks_job_authoring.py` | 190 | `k in task` → `k not in task` for a SQL task's query or file | Equivalent: of two keys, exactly one is present exactly when exactly one is absent. |
| `engines/databricks_job_authoring.py` | 403 | the same swap for a trigger's periodic or file_arrival | Equivalent, for the same reason. |
| `engines/databricks_job_authoring.py` | 288 | `zip(..., strict=True)` → `strict=False` | Equivalent: the keys are made from the same list of tasks, one for one. |
| `engines/databricks_job_authoring.py` | 577 | `now >= authorization.expires_at` → `>` | Equivalent: a confirm lasts 60 minutes, so at its expiry it is already far more than 120 seconds old and refused by the next test. |
