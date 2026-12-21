# Mutation testing, batch 633

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The Snowpark API compatibility check of one Python cell against the pinned Snowpark Python 1.58.0 (`snowpark_api.py`, SF-007).

The run was at `main` 7b3a5e67ab (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 241 of 241 mutants ran (240 point + 1 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_snowpark_api and test_snowpark_api_cov9, about 1 s a session. They are the only test files that import the module; engines_service.py imports it inside `snowpark_api_check`, and test_snowpark_api calls that too. test_rpc_surface only names the call. They don't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. No mutant's run timed out.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. Before it, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowpark_api.py` | test_snowpark_api, test_snowpark_api_cov9 (+ test_snowpark_api_mutation) | 241 of 241 (240 + 1) | 207 / 34 | **85.9%** | 206/240 → 236/240 | 1/1 → 1/1 | 237 / 4 | **98.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **snowpark_api.py**:
  - Two findings of one kind at one place are both kept when their names differ; one family at one place is flagged once, by the first name.
  - A Cortex function imported by its full path is flagged by its short name.
  - Arithmetic on a column is a column, and on anything else is nothing; a DataFrame's unknown attribute is a column, and a Row's is anything.
  - Cortex and stage members are flagged as class and member; a stage path in a function call is flagged by the module's short name.
  - Calling a column isn't a checked call; only an unplaced call of a known method name counts as not placed.
  - A function's messages name it as `functions.<name>`, and say "1 positional argument" and "0 positional arguments".
  - An attribute assigned to is read from its object; a `with ... as` binds its name, and a `with` without one binds nothing.
  - A cell that can't be checked (a cell magic, bad Python, too deep for the parser or for the checker) counts no calls.
  - → `test_snowpark_api_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `snowpark_api.py` | 83 | `getattr(node, "lineno", 0)` → default 1 | Equivalent: every node given to `_add` (an import, attribute, call or keyword) has a line, so the default is never used. |
| `snowpark_api.py` | 83 | `getattr(node, "col_offset", 0)` → default 1 | Equivalent, for the same reason. |
| `snowpark_api.py` | 247 | a constructor's name: `owner.rsplit(".", 1)` → `rsplit(".", 0)` | Equivalent: a constructor's owner is a class name, and no class name in `snowpark_api.json` has a dot. |
| `snowpark_api.py` | 247 | the same name's `[-1]` → `[-0]` | Equivalent, for the same reason. |
