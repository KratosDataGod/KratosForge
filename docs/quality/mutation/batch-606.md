# Mutation testing, batch 606

A re-score of `excellence/scoring.py`, which turns an Excellence assessment's control outcomes into scores, coverage, assured scores, ratings and a confidence level, traceable to the controls behind them. It was last scored in batch 92 at **90.4%** before and **100%** after (136 of 136, kinds all), with nothing left. Since that run's `main` (9ab1d2721, 2026-11-18), two commits changed it: #3227 (Excellence engine hardening: malformed evidence never passes, odd inputs never crash) and #3305 (a critical risk caps the rating below Exemplary). The module grew from 136 to 154 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 154 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 92's: test_excellence and test_excellence_scoring_mutation. Neither reads `docs/`, `examples/` or `app/`. There is no other `test_excellence_scoring*` mutation, re-score or uncapped file on `main`. The new code's tests are in other files (test_excellence_rating_cap from #3305, test_excellence_hardening from #3227), so 17 mutants survived this set. The other 45 `test_excellence*.py` files on `main` were then run on those 17 (in brackets in the table). Two of their tests read `docs/` and were left out with `--deselect`: `test_excellence_api_matrix.py::test_doc_matches_module` and `test_excellence_ui_names.py::test_every_evidence_kind_a_control_needs_has_a_name_on_screen`. They killed 16; test_excellence_rating_cap and test_excellence_hardening alone killed 14 of them. A new test was written for the 2 that only the wider set killed, and the last one is equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/scoring.py` | test_excellence, test_excellence_scoring_mutation (+ the other 45 test_excellence files, test_excellence_scoring_mutation_b) | 150 of 154 (134 + 16) | 133 / 17 | **88.7%** | 121/134 → 133/134 | 12/16 → 16/16 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **excellence/scoring.py**:
  - The critical risk cap (#3305): the cap is Well architected, a capped rating says `"capped": "critical_risk"`, only Exemplary is capped, and only a dimension with a failed critical control is capped. Batch 92's set has no failed critical control. test_excellence_rating_cap and test_excellence_hardening kill these, and the 99.9 rules for a score and for the overall assured score.
  - An assured score of exactly 100 shows as 100. Only a share under 100 that would round to 100 is held at 99.9. Only the wider excellence set killed this.
  - → `test_excellence_scoring_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/scoring.py` | 118 | `_block(..., critical=False)` default to `True` | Equivalent: `score()` is the only caller, and it always passes `critical` (`d in critical_dims`). |
