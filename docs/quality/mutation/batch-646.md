# Mutation testing, batch 646

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The metric registry: every metric of several semantic definitions, one row each with a keyed fingerprint of its expression, and where same-named metrics disagree (`metric_registry.py`, OSSIE-008a).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 136 of 136 mutants ran (132 point + 4 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_metric_registry, about 2 s a session; it is the only test file that uses the module. Its Ossie documents come from `tests/fixtures/ossie_corpus`, and it doesn't read `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used. Three kills, picked at random (44, 20 and 54), were run again by hand without `-x`, and each failed real tests.

Two mutants' runs timed out in the "before" run, both at line 202 in the union-find's `find` (`while parent[i] != i` negated, and `!=` → `==`): `find` then loops forever on the first row it is given. Each was run again on its own with a 1,200 s limit, and there the suite's own 300 s limit for one test failed the test that hung (about 301 s each), so both count as killed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `metric_registry.py` | test_metric_registry (+ test_metric_registry_mutation) | 136 of 136 (132 + 4) | 120 / 16 | **88.2%** | 118/132 → 129/132 | 2/4 → 3/4 | 132 / 4 | **97.1%** | 4 equivalent |

The "before" kills include the two timeouts, checked as above.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **metric_registry.py**:
  - Free text is cut at exactly 80 characters.
  - A text-only key keeps spacing only between two words: around an operator, inside brackets and after an underscore it goes, and a run of spaces becomes one.
  - A text key names its dialect, so the same text in two dialects gives two keys.
  - An Ossie model that isn't an object has no metrics, and the first model of a list is the one read.
  - A measure with no expression says "no expression", and an Ossie metric with no readable expression keeps the reader's own reason.
  - The evidence is "text only" when either side has no L2 form.
  - A withheld `DIVIDE` alternate keeps the elements after it.
  - The governed count counts only governed rows.
  - → `test_metric_registry_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `metric_registry.py` | 60 | `i + 1 < len(tokens)` → `i - 1 < len(tokens)` | Equivalent: the test is only false for a whitespace token at the very end, and the text is stripped before it is split, so the last token is never whitespace. |
| `metric_registry.py` | 60 | `i + 1` → `i + 0` | Equivalent, for the same reason. |
| `metric_registry.py` | 60 | `<` → `<=` (boundary) | Equivalent, for the same reason. |
| `metric_registry.py` | 254 | `group[0]["basis"]` → `group[1]["basis"]` | Equivalent: the rows are grouped by key, and the basis is part of the key (`_key(basis, ...)`), so every row of a group has the same basis, and a duplicates group always has at least two rows. |
