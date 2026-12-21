# Mutation testing, batch 716

This batch scores one module for the first time: `excellence/plans.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module turns one scored finding of an excellence assessment into a remediation plan (FEA-401). A plan is a proposal only: the control and its rule version, the affected resources, the blast radius and dependencies from a graph the caller hands in (or "not known" without one), the role the change needs, the proposed change, how to undo and check it, and risk notes. It never runs anything (`excellence/plans.py`).

Its tests are in test_excellence_plans, which came with the module in c961ac2cdc (#3627, the only commit that touched it). No other test file imports it, and nothing else in the engine calls it yet.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has 235 mutants, so a sample of 150 was run. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. The test file doesn't read `docs/`, `examples/` or `app/`, so nothing was deselected.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The "after" figure is from a run of the 41 survivors with the new file added (`--only`). One kill was checked by hand: with `MAX_LISTED` set to 51, the new cap test fails.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/plans.py` | test_excellence_plans (+ test_excellence_plans_mutation_b) | 150 of 235 (147 + 3) | 109 / 41 | **72.7%** | 108/147 → 146/147 | 1/3 → 3/3 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The caps by their numbers: a name from a graph is cut to 256 characters, what was discovered and the expected benefit to 1,000, the blast radius lists 50 resources and counts them all, and a finding's detail names 20 objects. The old tests compared with the constants, so a moved constant moved the test too.
- A list that isn't cut isn't marked truncated.
- A finding's detail names plain strings, rows (`cell x, line 3`) and lists, in key order; a blank string and a value that is only a number are left out.
- A complete graph with nothing skipped is reported complete, with no reason. Edges or nodes of the wrong kind count as one skipped part each, and so do a malformed node and an id listed twice differently. The reason says "1 malformed part ... was skipped" or "2 malformed parts ... were skipped".
- A radius that isn't known has nothing in it: no list, no count, nothing shown, not truncated, no cycle, not complete, no source.
- When one node id is listed twice differently, the one kept is the first by its JSON with sorted keys and ASCII escapes, whatever order the keys were written in.
- Resources at one depth are listed by name, then id.
- A pass of the same control on another resource doesn't hide this resource's fail.
- A specific plan's permissions are known. A rule that isn't in the catalog takes the finding's own solution text as its summary.
- Templates keep their numbers, flags and nulls, and their keys are cleaned like text (`"a\x00b"` becomes `"a b"`, `7` becomes `"7"`).
- A template whose deepest value is 32 levels down is kept, and one 33 levels down is dropped; dicts count toward the depth as lists do. A template of 100,000 values in all is kept and one of 100,001 is dropped. `_too_deep` answers `False`, not just something falsy.
- These tests are in `test_excellence_plans_mutation_b.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/plans.py` | 320 | `nodes[i].get("name") or i` to `and` in the walk's sort of next nodes | Equivalent: the walk is breadth first, so each node gets its shortest depth whatever order its neighbours are queued in, and the list is sorted again by depth, name and id at the end. |
