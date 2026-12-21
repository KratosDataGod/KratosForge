# Mutation testing, batch 649

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Compare data on the SQL page: the rows of A and B side by side, matched on keys with tolerances on number columns, a page of differing rows at a time, and every differing row exported to a new CSV file (`sql_compare.py`, editor parity S34).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 128 of 128 mutants ran (125 point + 3 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_sql_compare, test_sql_compare_cov9, test_sql_compare_fuzz and test_sql_compare_mutation, about 50 s a session. None of them reads `docs/`, `examples/` or `app/`. The new tests are in `test_sql_compare_mutation_a.py`, because `test_sql_compare_mutation.py` already exists. They pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Three kills, picked at random (22, 119 and 92), were run again by hand without `-x`, and each failed real tests.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql_compare.py` | test_sql_compare, test_sql_compare_cov9, test_sql_compare_fuzz, test_sql_compare_mutation (+ test_sql_compare_mutation_a) | 128 of 128 (125 + 3) | 114 / 14 | **89.1%** | 111/125 → 121/125 | 3/3 → 3/3 | 124 / 4 | **96.9%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **sql_compare.py**:
  - The limits have their documented values: a page of 50 examples, 8 keys and 50 tolerances.
  - This module refuses an offset that isn't a whole number 0 or more (−1, `True`, 1.0, "1", `None`) in its own words, and keeps a good one. verify.py refuses the same offsets with the same words, so through `compare` alone the two can't be told apart.
  - The compare says how long it took, to the hundredth of a second.
  - The keys are given back, and with no key they are an empty list.
  - A checksum-only compare starts at row 0.
  - The export makes its folder and any missing folder above it.
  - A protected cell's note doesn't offer Keep raw values, which this export doesn't have.
  - → `test_sql_compare_mutation_a.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql_compare.py` | 170 | `written = {"rows": 0, "protected": 0}` → `"protected": 1` | Equivalent: `write` sets `protected` from the header before it adds anything, and the export only returns when rows were written, which means `write` ran. Otherwise it raises before the count is read. |
| `sql_compare.py` | 189 | the export's `verify.compare(..., 0, ...)` → `1` | Equivalent: the offset only pages the examples. verify's export query has no OFFSET, and the export uses only the counts and the rows written. |
| `sql_compare.py` | 153 | `e.get("times", 1)` → `0` | Equivalent: only verify's whole-row examples carry `row`, and every one of them has `times`. |
| `sql_compare.py` | 214 | `zip(..., strict=True)` → `strict=False` | Equivalent: verify's export always starts with `status`, then a key column (keyed) or `times` and at least one column (whole rows). So the schema is never shorter than the names, and the lists are always the same length. |
