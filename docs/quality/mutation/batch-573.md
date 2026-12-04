# Mutation testing, batch 573

A re-score of `excellence/evidence.py`, the evidence records of the excellence assessment: canonical text and its hash, subjects, records and their ids, the problems of a stored record, the payload shapes a catalog gives each kind, and the bundle that keeps bad records out. It was last scored in batch 118 at **100%** (kinds all, 53 of 53, with no boundary mutant). Since batch 118's `main` (5865db954, 2026-11-18), one commit changed it: 7e383d5af (#3227, excellence engine hardening: malformed evidence never passes, odd inputs never crash), which added the text limits, the one text of a mapping with mixed keys, `ok_id`, `problems` and the payload shapes. The module grew from 53 to 166 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 166 mutants, so a sample of 150 was run (146 point, 4 boundary). The test set was batch 118's (test_excellence, test_excellence_catalog and test_excellence_evidence_mutation), plus the six files on `main` today that build or read evidence: test_excellence_hardening (from #3227), test_excellence_coverage_types, test_excellence_portfolio, test_excellence_templates, test_excellence_trends and test_excellence_warehouse. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

Most of the code #3227 added is reached by these tests only through the controls, which don't look at the exact text, the exact limits or `False` against `None`, so 24 mutants survived. The new tests call the functions directly with small hand-made values. They pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run gave the 23 non-equivalent survivors with the new file first; each one fails on it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/evidence.py` | batch 118's set and the six excellence files that build or read evidence (+ test_excellence_evidence_mutation_b) | 150 of 166 (146 + 4) | 126 / 24 | **84.0%** | 126/146 → 145/146 | 0/4 → 4/4 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **excellence/evidence.py**:
  - Text keeps exactly its limit (256 characters, or 2,000 for a longer text) and cuts one more with an ellipsis.
  - A key that isn't text is written as JSON writes it (`null`, `true`, `1`, `1.5`), or else as text (`(1, 2)`).
  - Mixed keys are sorted by that text, then by their type's name (an int before a str on a tie), and non-ASCII text is kept as it is, in keys and values.
  - A resource id is text or a number of 1 to 256 characters: never empty, 257 characters, a flag, a float or `None`.
  - A subject id of exactly 256 characters is kept, and one of 257 refused.
  - A stored record's unknown schema or confidence is named by its first 64 characters, and so is the kind of a payload of the wrong shape. A stored subject needs a known type and a text id.
  - Payload shapes: a number is a finite int or float, never a flag; a map has text keys and values of its shape; a payload that doesn't fit gives `False`, never `None`, also when a shape check recurses too deep.
  - → `test_excellence_evidence_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/evidence.py` | 81 | `sort_keys=True` to `False` for a leaf of a mapping with mixed keys | Equivalent: every dict is written by the mixed writer itself, key by key, so a leaf is never a dict and has no keys to sort. |
