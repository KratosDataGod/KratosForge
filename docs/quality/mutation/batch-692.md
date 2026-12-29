# Mutation testing, batch 692

A re-score of `progress_service.py`, the profile service: what the app calls for the profile, whose profile it is, the hooks that record a verified accomplishment, the report and its files, goals, the profile picture, and now the Skill trees tab (`profile_mastery`). It was last scored in batch 278, its first, at **78.9%** before and **100%** after (all 142 mutants, `--kinds all`, none left; 54.9% with its first, smaller set). Since batch 278's `main` (ea988e99, 2026-11-21), six commits changed it: 141363cad (#2955, Skill trees, the developer classes as talent trees), a0489aa2c (#3191, local files stay out of OneDrive), 789765b5d (#3229, class achievements earned from a rule), 7fd9a1329 (#3277, class achievement cards above the trees), 1c5fb3314 (#3612, a signed-in learner keeps their profile offline) and a4e6b99b1 (#3646, your own checked notebook work reaches Journeyman). It grew from 142 to 162 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 162 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batch 278's: test_profile, test_learn_fix_checked, test_progress_service_edges, test_ranks, test_profile_goals_impact, test_learn_service_mutation, test_prove_service_cov3, one test of test_side_by_side (`test_a_matching_side_by_side_run_earns_proof_forged_and_a_differing_one_nothing`, as in batch 278) and test_progress_service_mutation. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

All 17 survivors are in code added since batch 278: 15 in `profile_mastery` and 2 in `_profile_user`. That code is tested in test_mastery and test_academy_offline, which batch 278's set doesn't have; the new tests pin it in this module's own file. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 17 survivors with the set and the new file.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `progress_service.py` | test_profile, test_learn_fix_checked, test_progress_service_edges, test_ranks, test_profile_goals_impact, test_learn_service_mutation, test_prove_service_cov3, test_side_by_side (1 test), test_progress_service_mutation (+ test_progress_service_mutation_b) | 150 of 162 (144 + 6) | 133 / 17 | **88.7%** | 128/144 → 144/144 | 5/6 → 6/6 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **progress_service.py**:
  - Whose profile: the saved sign-in is the profile's account even before the sign-in client is built, and it wins over the client's account; with no saved sign-in, the client's account is used.
  - The Skill trees tab opens on the Lakehouse Warden when no class leads, and a class asked for is the one shown. The method returns its answer.
  - An unknown class is refused with a `ValueError` naming it.
  - Classes are listed by title, not by id ("SQL Runemaster" sorts before "Semantic Archmage").
  - Each talent is an answer with its title and level name. A talent with nothing banked has no banked level name. Below its ceiling a talent says the step to its next level; at its ceiling (a skill this PC can't teach stops at 0) it says why it stops there.
  - An earned class achievement gives the day it was earned and an unearned one none (with a small catalog of the test suite's own). With nothing earned, the days aren't worked out at all.
  - → `test_progress_service_mutation_b.py`.

### Left

None. Batch 278 left no mutant, so no earlier reason is reused or withdrawn.
