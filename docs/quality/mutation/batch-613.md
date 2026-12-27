# Mutation testing, batch 613

A re-score of `model_dictionary_service.py`, the data dictionary card on the Semantic model tab: it reads the metadata project and the catalog, exports the dictionary as a new CSV in Downloads, saves it to the project for Git, previews an import, and saves an import to the catalog only when it is confirmed. It was last scored in batch 69 at **95.5%** before and **100%** after (`--kinds all`, 22 of 22 mutants, no boundary mutants). Since batch 69's `main` (996b6ee54, 2026-11-16), three commits changed it: #2932 (CSV exports keep a spreadsheet from running a text cell as a formula, WR-228), #2944 (a product data check) and #3191 (local files kept out of OneDrive). #2932 added the note an export gives when it protected cells, and the module grew from 22 to 24 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 24 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 69's: test_model_dictionary, test_model_dictionary_mutation, test_model_dictionary_service_edges and test_model_dictionary_service_mutation. None of them reads `docs/`, `examples/` or `app/`; the `app` folder they name is inside each test's temporary folder.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `model_dictionary_service.py` | the 4 files of batch 69 (+ test_model_dictionary_service_mutation_b) | 24 of 24 (24 + 0) | 22 / 2 | **91.7%** | 22/24 → 24/24 | none | 24 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **model_dictionary_service.py**: both survivors were in the note #2932 added (line 62). No test exported a dictionary with a cell that needed protecting, so nothing saw the note.
  - An export with nothing to protect has no note.
  - An export that protected one cell (a description starting with `=`) gives exactly one note, and the note doesn't offer Keep raw values, which this export doesn't have.
  - → `test_model_dictionary_service_mutation_b.py`.

### Left

None.
