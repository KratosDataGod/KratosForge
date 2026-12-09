# Mutation testing, batch 637

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- One answer to "test this connection" for Fabric, Databricks and Snowflake: who, as what, what it may do, and each problem with a next step (`connection_check.py`, PAR-003).

The run was at `main` 7b3a5e67ab (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 175 of 175 mutants ran (175 point + 0 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_connection_check and test_connection_check_rpc, about 2 s a session. They are the only test files that use the module. engines_service.py imports it inside `connection_check`, which test_connection_check_rpc calls, and test_rpc_surface only names the call. Their requests go to the platforms' existing fakes, so nothing reaches Fabric, Databricks or Snowflake. They don't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. No mutant's run timed out.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. Before it, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `connection_check.py` | test_connection_check, test_connection_check_rpc (+ test_connection_check_mutation) | 175 of 175 (175 + 0) | 157 / 18 | **89.7%** | 157/175 → 174/175 | none | 174 / 1 | **99.4%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **connection_check.py**:
  - A problem and a result are frozen, and a line keeps 600 characters.
  - Snowflake codes are an HTTP status, Snowflake's own code, or empty when the message has neither. A Snowflake check that isn't signed in has no default-role scope. Native fields that weren't given are empty, not "None".
  - Databricks says one warehouse, cluster and catalog in the singular. It names a metastore by its name, and by its id only when there's no name.
  - Fabric says "1 Fabric workspace". With no count in the reply, it has no scope and counts 0 workspaces, and a Fabric check that isn't signed in has no scope even with a count. A refusal with a status other than 401 or 403 is a Fabric problem to retry, with its status and code.
  - Capacities that weren't asked for are refused.
  - → `test_connection_check_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `connection_check.py` | 213 | `"signed_in": False` → `True` when the Databricks sign-in can't be built | Equivalent: the same answer carries `error`, and `from_databricks` is never signed in when there is an error. |
