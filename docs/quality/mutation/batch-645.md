# Mutation testing, batch 645

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The parity cases on a platform: each case's statement run on a Databricks or Snowflake SQL warehouse with its dataset written inline as a typed CTE, giving the same run records as a run on this PC (`parity_remote.py`, PAR-002).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 120 of 120 mutants ran (119 point + 1 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_parity_remote, about 3 s a session; it is the only test file that uses the module. Its engines talk to fakes of the platforms' documented APIs, and it refuses every socket itself. It doesn't read `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Three kills, picked at random (114, 82 and 12), were run again by hand without `-x`, and each failed real tests.

The first "before" run overlapped a moment when the machine ran short of memory and killed a process, so a kill in it could have been false. It was thrown away and the run was made again from the start; the second run gave the same result for every mutant.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `parity_remote.py` | test_parity_remote (+ test_parity_remote_mutation) | 120 of 120 (119 + 1) | 104 / 16 | **86.7%** | 104/119 → 117/119 | 0/1 → 0/1 | 117 / 3 | **97.5%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **parity_remote.py**:
  - A run asks the engine for at most 10,000 rows.
  - An unknown platform is refused by name, a type with no type on the platform is refused, and a value of another kind (a list) is refused.
  - A row of the wrong width is never cut to fit, on either platform.
  - SQL that can't be read is refused, and so is a statement whose `WITH` isn't at its start (a comment before it).
  - An engine's `ok` with no table is an error, and the last error output is the one reported.
  - Nanosecond timestamps become microseconds, and other columns stay as they are.
  - An unknown case or evidence level is refused before a session opens.
  - → `test_parity_remote_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `parity_remote.py` | 128 | Snowflake's `zip(..., strict=True)` → `strict=False` | Equivalent: each row of `values` was made at line 123 by a `strict=True` zip over the same columns, so it always has exactly one value per column. |
| `parity_remote.py` | 106 | `v > 0` → `v > 1` | Equivalent: the line is reached only for a float that isn't finite and isn't NaN, so `v` is `inf` or `-inf`, and both tests give the same answer for those. |
| `parity_remote.py` | 106 | `v > 0` → `v >= 0` (boundary) | Equivalent, for the same reason. |
