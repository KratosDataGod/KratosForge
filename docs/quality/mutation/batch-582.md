# Mutation testing, batch 582

A re-score of `tmdl.py`, the TMDL reader and writer: a `.SemanticModel` folder's files read as a TMSL `model.bim` and written back, with column references, cultures and their translations, expressions over several lines, Windows-safe file names, the size and nesting limits, and the report of anything left out. It was last scored in batch 182 at **92.7%** (uncapped, 504 of 504, kinds all, 98.2% after, 9 equivalent). Batch 11 scored a sample of its point mutants at 82.7%, and batch 37 its boundary mutants at 73.7%. Since batch 182's `main` (ad1ac4cf8, 2026-11-18), five commits changed it: a45b1a373 (randomized hostile round-trip tests and the bugs they found, #3064, which batch 182 already noted), 79a8a3421 (cultures round-trip, #3077), 353a1e8e5 (Ossie: keep what the file doesn't set, #3107), 584b1fa20 (wrong-typed parts and deep nesting refused, #3255) and 0575b4332 (Ossie hardening: wrong-typed parts, role lines withheld, #3350). It now has 671 mutants. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Each pytest session got a fresh temporary folder. The module has 671 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. Two mutants timed out at 120 seconds: both turn `file_name`'s loop for a name already taken into one that never ends. They were run again with a 600-second limit in the "after" run, where the test suite's own 300-second limit for one test (`tests/conftest.py`) failed each of them, so they count as killed.

The test set was batch 182's: test_tmdl, test_tmdl_edges, test_tmdl_write, test_model_ossie_service_edges, test_tmdl_mutation and test_boundary_mutation_2, with its own test_tmdl_uncapped. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 15 survivors and the 2 timeouts with every file above and the new one. Three more survived that run (lines 150, 346 and 781): one is equivalent, and two tests were added for the other two, which a run of those three then killed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed + timeout / survived | Before | Point before → after | Boundary before → after | After: killed + timeout / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `tmdl.py` | test_tmdl, test_tmdl_edges, test_tmdl_write, test_model_ossie_service_edges, test_tmdl_mutation, test_boundary_mutation_2, test_tmdl_uncapped (+ test_tmdl_mutation_b) | 150 of 671 (145 + 5) | 135 / 15 | **90.0%** | 131/145 → 141/145 | 4/5 → 5/5 | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **tmdl.py**:
  - The nesting limit is 64 levels: 64 is fine and 65 is too deep, counted one level a step, and `too_deep` answers `True` or `False`.
  - `from_bim` refuses a model nested too deeply, in words, and refuses a document that isn't a model (a list, or a model that is text or a list) as "isn't a semantic model".
  - `to_bim` refuses files that aren't path to text.
  - A column reference with an empty table or column (`.x`, ` .x`) is refused.
  - A culture with no translations is kept as it is, and one whose translations aren't an object is kept and reported.
  - A translated description over several lines is indented one level under its property.
  - `file_name` counts up past names already taken, case-folded.
  - A property that is `true` is written as its bare name, and a format string expression over several lines is indented one level under its property.
  - → `test_tmdl_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `tmdl.py` | 150 | the `raise` removed for a reference with no dot | Equivalent, as batch 182 said (line 122 then): the column is then empty, so the check after it raises the same `ValueError` with the same message. |
| `tmdl.py` | 223 | `min(..., default=0)` to `default=1` | Equivalent, as batch 182 said of lines 169 and 180: the default is used only when the body has no lines that aren't blank, and then there is nothing to pad. |
| `tmdl.py` | 284 | `m.group(1)` to `m.group(0)` | Equivalent, as batch 182 said of lines 244 and 246: `_WORD` is `^(\w+)$`, so the whole match is the group. |
| `tmdl.py` | 917 | the read-back name `str(bim.get("name") or "")` to `and` | Equivalent, as batch 182 said of line 640: it changes only the read-back model's name, and `differences` compares only `model` and the compatibility level. |

**Main changed after this run (2026-12-03):** #3549 changed `tmdl.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
