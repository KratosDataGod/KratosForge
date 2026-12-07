# Mutation testing, batch 636

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Change templates for a failed control: text proposals in TMDL, pipeline JSON, Python and Spark SQL, filled only from names that can be quoted safely, never run (`excellence/templates.py`, FEA-402).

The run was at `main` 7b3a5e67ab (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 112 of 112 mutants ran (109 point + 3 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_excellence_templates, test_excellence_findings_mutation, test_excellence, test_excellence_plans, test_savings_links, test_savings_links_mutation_b and test_savings_records, about 6 s a session. test_excellence_templates is the only test file that imports the module. excellence/findings.py imports it, and those six other files import findings, so they were run as well. They don't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. No mutant's run timed out.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. Before it, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/templates.py` | test_excellence_templates, test_excellence_findings_mutation, test_excellence, test_excellence_plans, test_savings_links, test_savings_links_mutation_b, test_savings_records (+ test_excellence_templates_mutation) | 112 of 112 (109 + 3) | 95 / 17 | **84.8%** | 94/109 → 107/109 | 1/3 → 3/3 | 110 / 2 | **98.2%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **excellence/templates.py**:
  - A name of 255 characters is safe, and one of 256 may have been cut short, so it is left out.
  - JSON names keep their own letters, and both pipeline patches are indented by two spaces, word for word.
  - A name that can't be written is counted as left out: an activity, a relationship one end of which can't be read (the rest are still proposed), and a column.
  - Visible keys count what was shown and what was left out. A finding that lists all it counted says nothing more, and one that lists fewer says how many of how many.
  - A template that fails on odd detail gives no proposals, not None.
  - → `test_excellence_templates_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/templates.py` | 95 | an odd count's `return 0` → `return 1` | Equivalent: the count is only compared with shown + left out, and a proposal is made only when at least one name is shown, so a count of 1 is never more than that, just as 0 isn't. |
| `excellence/templates.py` | 96 | `max(0, int(got))` → `max(1, int(got))` | Equivalent, for the same reason. |
