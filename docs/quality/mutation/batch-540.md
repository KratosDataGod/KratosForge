# Mutation testing, batch 540

A re-score of `model_ossie.py`, which turns semantic models to and from Apache Ossie: reading and writing the YAML (with libyaml where it gives the same result), Export, Import and the merge into an existing model, and the fidelity report that classes every object of a conversion. It was last scored in batch 99 at **99.3%** (kinds all), with 1 equivalent mutant. Since that run's `main` (ea8c2942c, 2026-11-18), eight commits changed it: #3107 (keep what the file doesn't set, the fidelity report, schema validation and version profiles), #3128 (semantic parity L1 and L2, Semantic View files), #3205 (only the converter's own warnings), #3176 (fuzzed readers), #3255 and #3350 (wrong-typed parts refused), #3351 (YAML on libyaml) and #3370 (Power BI-only roles preserved through extensions). The module grew from 207 to 1,059 mutants.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 1,059 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 99's: test_model_ossie, test_model_ossie_edges, test_model_ossie_service_edges, test_tmdl, test_tmdl_write, test_safe_parse_readers, test_deep_nesting and test_model_ossie_mutation, plus test_model_ossie_service_mutation_b, which is on `main` today. None of them reads `docs/`, `examples/` or `app/`. test_optional_packages starts Python processes and was left out, as in batch 99. Most of the new code (the fidelity report, the libyaml paths) is tested in other files, so 82 mutants survived this set. The 14 Ossie test files on `main` were then run on those 82 (in brackets in the table): test_ossie_compare, test_ossie_compare_mutation_b, test_ossie_corpus, test_ossie_fast_yaml, test_ossie_fidelity, test_ossie_fuzz, test_ossie_harden, test_ossie_large, test_ossie_profiles, test_ossie_role_fidelity, test_ossie_schema, test_ossie_snowflake, test_ossie_upgrade_diff and test_model_ossie_shapes. They killed 60. New tests were written for the other 22, less 2 that are equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Several kills were checked by hand: each fails the one test written for it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `model_ossie.py` | the 8 files of batch 99, test_model_ossie_service_mutation_b (+ the 14 Ossie test files above, test_model_ossie_mutation_b) | 150 of 1,059 (149 + 1) | 68 / 82 | **45.3%** | 68/149 → 147/149 | 0/1 → 1/1 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **model_ossie.py**:
  - Which documents libyaml may write: plain values with keys of 1 to 100 characters (a key of exactly 100 is fine). An empty key, a longer one, a key that isn't text, a carriage return, a tuple, bytes or any other object goes to the pure writer, and the answer is `True` or `False`, not just truthy.
  - A name in the fidelity report is cut after 1,024 characters, with its length.
  - Model to Ossie: a column changes only when its data type has no Ossie type, not when the field has a type or the column has none. A relationship with an empty name is named by its ends, and it matches the file's relationship written the other way round. Only a calculation group is flagged as one.
  - A report row about a table's hierarchies (`('hierarchies')`) is evidence for each hierarchy, not the table.
  - Ossie to model: only a composite primary key is a change. A field whose column has no data type says so. A composite relationship never converts, even when the model has one of its name, and a single-column one does.
  - The merge: over a new source column, only the old source's properties the file doesn't set are dropped. A carried `alternateOf` naming a table the model doesn't have is taken out and reported.
  - A conversion that runs out of stack is refused in words.
  - `model.bim` is sent as JSON indented by two, and `definition.pbism` too.
  - → `test_model_ossie_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `model_ossie.py` | 76 | `construct_mapping(..., deep=False)` default to `True` | Equivalent: with `deep` the nested values are built at once rather than later, and the same values come back. Aliases, which could make the order matter, are refused before this. |
| `model_ossie.py` | 318 | `text.find("﻿", 1)` to `find("﻿", 0)` | Equivalent: a byte order mark at the very start then goes to the pure reader instead of libyaml. Both read it the same way (checked by hand), so only the speed changes. |

Batch 99's one equivalent mutant (`sort_keys=False` to `True`, then line 223) wasn't in this sample.
