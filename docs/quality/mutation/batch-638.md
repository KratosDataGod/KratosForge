# Mutation testing, batch 638

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Trends and regressions across assessment snapshots: each control's transition on each resource, score and coverage deltas, and whether two snapshots can be compared (`excellence/trends.py`, FEA-603).

The run was at `main` 7b3a5e67ab (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 201 of 201 mutants ran (194 point + 7 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_excellence_trends, test_excellence_portfolio and test_excellence_portfolio_mut676, about 2 s a session. test_excellence_trends is the only test file that imports the module. excellence/portfolio.py imports two of its functions, so portfolio's two test files were run as well. They don't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. No mutant's run timed out.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. Before it, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/trends.py` | test_excellence_trends, test_excellence_portfolio, test_excellence_portfolio_mut676 (+ test_excellence_trends_mutation) | 201 of 201 (194 + 7) | 174 / 27 | **86.6%** | 172/194 → 193/194 | 2/7 → 7/7 | 200 / 1 | **99.5%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **excellence/trends.py**:
  - At most 100 snapshots: 101 are refused, and 100 make a trend.
  - Refusals:
    - a time without a zone;
    - a score block that isn't an object;
    - a rule version that isn't text;
    - a repeated outcome, named by its control and resource.

    Dimension problems come in the order of the dimensions' names.
  - A new profile version alone makes two snapshots not comparable.
  - A delta of zero is never -0.0.
  - A dimension scored in only one snapshot has deltas, and one in neither has none.
  - The "score up, coverage down" note needs both: not for a score that stayed, not for coverage that stayed, and not when the earlier score is unknown.
  - A score that moved with no change in results or coverage isn't "coverage only".
  - A recurring fail isn't unverified, and a resource that's gone hasn't changed its rule.
  - The span runs from the first snapshot to the last, with two snapshots or three, and there's none with one.
  - → `test_excellence_trends_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/trends.py` | 250 | `(o["coverage"]["delta"] or 0) < 0` → `or 1` | Equivalent: the default stands only for an unknown delta, and 1 is no more below 0 than 0 is. |
