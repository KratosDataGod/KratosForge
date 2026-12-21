# Mutation testing, batch 656

A re-score of `meta/project.py`, a metadata project itself: its layers file, entities and their summaries, exceptions, custom code, the save gate, the run order, what is downstream of an entity, and the newer source renames, load watermarks, Delta feature choices and the Prod name check. Batch 14 scored a sample of it at **56.7%** before new tests and **98.7%** after. Batch 159 re-scored its 12 boundary mutants (**83.3%** → **100%**), and batch 183 ran it uncapped at **86.4%** before and **98.9%** after (kinds all, 464 mutants). It was last scored in batch 211, which re-checked only `sql_expr` and `check_expr` with `--only` (11 of 480 mutants, **81.8%** → **100%**). Since batch 211's run (2026-11-21), five commits changed it: 1a2554d1c (an expression too long to parse no longer crashes the engine), cf28ecef4 (lineage and metadata hardening, which carried batch 211's own tests), 09588638d (damaged or changing data gives clean errors), fb6e1a338 (Windows hardening rounds 7 and 8) and 4a8784fa5 (source renames that save and run). It grew from 480 to 605 mutants. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 605 mutants (590 point, 15 boundary), so 150 were sampled: 143 point and 7 boundary. The test set was batch 14's and batch 183's files together, with the later mutation files: test_meta_project_edges, test_meta_project_folder, test_meta_atomic_save, test_meta_compare_edges, test_meta_compare_totals, test_meta_compare_mutation, test_meta_engine_edges, test_meta_source_systems_edges, test_project_version_walk, test_schema_evolution, test_versioned_contracts, test_lineage, test_meta_lineage_mutation, test_shared_keys, test_breaking_changes, test_model_date_table, test_sealed_settings, test_platform_service_paths, test_meta_service_edges, test_meta_service_keys_edges, test_meta_keys_edges, test_lineage_expr_fuzz, test_meta_project_mutation, test_meta_project_boundary and test_meta_project_uncapped. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`; `test_meta_atomic_save.py` reads the module's own source only to check that it never calls `.write_text(`, as batch 14 said, so it stays in and nothing was left out. The "after" run re-checked only the survivors with `--only`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/project.py` | test_meta_project_edges, test_meta_project_folder, test_meta_atomic_save, test_meta_compare_edges, test_meta_compare_totals, test_meta_compare_mutation, test_meta_engine_edges, test_meta_source_systems_edges, test_project_version_walk, test_schema_evolution, test_versioned_contracts, test_lineage, test_meta_lineage_mutation, test_shared_keys, test_breaking_changes, test_model_date_table, test_sealed_settings, test_platform_service_paths, test_meta_service_edges, test_meta_service_keys_edges, test_meta_keys_edges, test_lineage_expr_fuzz, test_meta_project_mutation, test_meta_project_boundary, test_meta_project_uncapped (+ test_meta_project_mutation_b) | 150 of 605 (143 + 7) | 129 / 21 | **86.0%** | 123/143 → 142/143 | 6/7 → 7/7 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Most survivors are in code added since batch 183: `with_delta_choice`, `rename_problems`, the watermark check, `delta_summary`, `delta_policies` and `prod_typed`.

- **meta/project.py**:
  - `with_delta_choice` puts `delta_features` right after `name`; without a name, after the last top-level key; with no top-level key, first. It adds no last newline the file didn't have, and an empty file gets one. A reader choice is written as a one-line list, and a reader list over several lines is refused with nothing changed.
  - `rename_problems` gives an empty list (not `None`) when there is no rename, and when the source is a list or an entity the project doesn't have. A rename onto a name the source keeps says to rename that column too; two renames onto one name say to rename one of them. A column counts as doubled only when two columns hold its name.
  - A load watermark the source doesn't give is a problem, and one that isn't a contract column is named when nothing renames it.
  - `delta_summary` lists the chosen readers, or the default readers when the choice is wrong.
  - `delta_policies` covers each entity on a known layer.
  - `prod_typed` asks only Prod for its name, and refuses a name that isn't exactly the Prod workspace's.
  - Closing brackets end the nesting they close, so 20 groups side by side are one bracket deep.
  - `code_reads` keeps only names: an empty string, a number and a list are dropped.
  - → `test_meta_project_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/project.py` | 917 | the default `overwrite_schema` of `False` to `True` | Equivalent, as batches 14 and 183 said (their lines 709 and 710): the default is only checked to be a boolean, and `True` is one too. |

**Main changed after this run (2026-12-05):** #3664 changed `meta/project.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
