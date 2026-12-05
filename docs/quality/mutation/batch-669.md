# Mutation testing, batch 669

A re-score of `orchestration/definition.py`, which reads a Fabric Data Factory pipeline definition (pipeline-content.json, an item definition with base64 parts, or a Fabric Git folder), gives a typed view over it that keeps every key it doesn't know, and exports it back in any of the three formats. Batch 22 scored a sample of its point mutants (78.7% before, **98.7%** after, 2 equivalent), and batch 166 its 4 boundary mutants (**100%** after). Since batch 166's `main` (4ddd3662, 2026-11-18), two commits changed it: #3450 (fuzzed pipeline imports; damaged input refused by name) and #3549 (deeply nested input read with a stack or refused by name, with the 500-level `MAX_NESTING`). The module grew from 253 to 294 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 294 mutants, so a sample of 150 was run. The test set was batch 22's named files (test_orchestration_definition_edges, test_pipeline_definitions, test_pipeline_fabric_parity, test_pipeline_gotchas, test_deep_nesting, test_pipeline_adapters_edges, test_orchestration_definition_mutation), batch 166's test_orchestration_definition_boundary, and the other pipeline files that import the module: test_pipeline_definition_fuzz, test_pipeline_adapters_mutation, test_pipeline_data_edges, test_pipeline_notebooks_edges, test_pipeline_script_edges and test_pipeline_service_mutation. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran all 10 survivors with `--only`, with the new test file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `orchestration/definition.py` | the 14 files above (+ test_orchestration_definition_mutation_b) | 150 of 294 (147 + 3) | 140 / 10 | **93.3%** | 137/147 → 141/147 | 3/3 → 3/3 | 144 / 6 | **96.0%** | 6 equivalent |

One bug was found and written up, not fixed or pinned (`bug-669.md`). An item definition with two `pipeline-content.json` parts is read as the **last** one, but exported unchanged in another format (pipeline-content.json or a Git folder) as the **first** one. So Import shows one pipeline and Export writes another. Fabric doesn't write two content parts, so this needs a hand-edited or damaged definition. It was found while checking the line 509 mutant below.

### What the survivors were, and the tests that now kill them

- **orchestration/definition.py**:
  - A definition nested exactly 500 levels deep is read, and one at 501 is refused with `too_deep`, naming the limit. The definition itself counts as level 1.
  - A pipeline without a properties object keeps its name, from the content or else the hint.
  - A changed Git folder exported as a Git folder keeps its other files (a README beside it) and its `.platform`.
  - → `test_orchestration_definition_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `orchestration/definition.py` | 177 | `_dump(ensure_ascii=False)` to `True` | Equivalent, as batch 22 said (its line 174): `_dump` is only compared with another `_dump`, so both sides change together. |
| `orchestration/definition.py` | 183, 480 | `source_format == "git_folder" and isinstance(imp.original, dict)` to `or` | Equivalent: only a Git folder's `original` is a dict (the others keep their text), so the two tests always agree. |
| `orchestration/definition.py` | 271 | `_nested_past`'s `return False` to `None` | Equivalent: its one caller uses it as a condition, where `None` and `False` act the same. |
| `orchestration/definition.py` | 385 | `_utf8`'s `return False` to `None` | Equivalent: it is only read as `not _utf8(...)`. |
| `orchestration/definition.py` | 509 | the part path's prefix (`$.definition` or `$`) negated in `_content_text` | Equivalent: the prefix only goes into the message of a part that can't be decoded, and every content part was decoded once already when the definition was read. (Checking this found the bug above.) |

**Main changed after this run (2026-12-05):** #3661 changed `orchestration/definition.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
