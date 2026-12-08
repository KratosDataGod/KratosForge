# Mutation testing, batch 612

A re-score of `notebook_formats_service.py`, which exports notebooks to Downloads, imports them from a picked file, writes the page to print and the read-only report. It was last scored in batch 75 at **80.6%** before and **99.2%** after (123 of 124, kinds all), with 1 equivalent mutant. Since that run's `main` (8b8919a18, 2026-11-17), three commits changed it: #2944 (product data evening check), #3191 (local files stay out of OneDrive: exports go to a folder on this PC when Downloads is in OneDrive) and #3240 (Windows hardening: long-path messages among others). The module still has 124 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 124 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 75's: test_notebook_formats_service_edges, test_notebook_report, test_notebook_formats, test_chart_libraries and test_notebook_formats_service_mutation. None of them reads `docs/`, `examples/` or `app/`, and they pass in a copy of `sidecar/` on its own. There is no other `test_notebook_formats_service*` mutation, re-score or uncapped file on `main`. Three kills were checked by hand: each fails a named test.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `notebook_formats_service.py` | the 5 files of batch 75 | 124 of 124 (121 + 3) | 123 / 1 | **99.2%** | 120/121 → 120/121 | 3/3 → 3/3 | 123 / 1 | **99.2%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **notebook_formats_service.py**: only batch 75's equivalent mutant survived, so no new tests were needed. The tests on `main` kill every mutant of the code #3191 and #3240 added.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `notebook_formats_service.py` | 83 | `strict=True` to `strict=False` in `notebook_formats_import_check` | Equivalent, as batch 75 said: the names are made one for each notebook of the same list, so both sides always have the same length. |
