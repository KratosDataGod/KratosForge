# Mutation testing, batch 820

A targeted re-score of three modules, aimed at the code merged this week. The batch takes the mutants on the lines that two commits last changed: #3840 (PB-085, WR-534: "Depends on..." picks the cells above that a cell depends on; the new `depends_on_meta`, and the lines of `_cell_metadata` and `_cell_meta` that save and read a cell's declared dependencies, in `notebook.py`) and #3814 (every typed file or folder name checks the one Windows device list; the new `filenames.is_windows_device`, and its callers in `notebook.py`'s `_check_part` and `notebook_resources.check_name`).

The modules' earlier pages:
- `notebook.py`, the notebook kernel and what is around it, and reading and writing `.ipynb` files: batch 7 at **100%** (point mutants outside the kernel), batch 156 at **87.8%** (boundary only), and batch 509 at **54.0%**, then **94.7%** (kinds all, 150 of 2,009), with 8 equivalent.
- `filenames.py`, file names built from names people chose: batch 502 at **83.3%**, then **100%** (kinds all, 6 of 6).
- `notebook_resources.py`, a notebook's resource files: batch 4 at **78.3%**, then **98.3%** (point), and batch 206 at **100%** (boundary only, 3 of 3).

Since those pages, `notebook.py` changed in 19 commits, `filenames.py` and `notebook_resources.py` in 2 each (#3443 and #3814). None of them fixes a bug an earlier page left open.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only`, so no sample was drawn. Those lines hold 12 of `notebook.py`'s 2,134 mutants (28 lines), 4 of `filenames.py`'s 12 (7 lines) and 1 of `notebook_resources.py`'s 117 (2 lines). The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the one survivor with `--only`, with the new file added.

The test sets:
- `notebook.py`: batch 509's 15 files (those of batches 7 and 156: test_notebook_files, test_notebook_files_edges, test_notebook_folders, test_notebook_shelf_edges, test_ipynb_round_trip, test_output_cap, test_outputs_hardening, test_notebook_display_edges, test_notebook_history, test_notebook_places, test_notebook_resources, test_notebook_inputs, test_notebook_run, test_notebook_mutation, test_notebook_boundary), with test_notebook_mutation_b, and the files that reach this week's lines: test_notebook_depends_on_meta (#3840), test_windows_device_names (#3814) and test_notebook_cov7 (it reads `depends_on`). The whole module has about 170 test files that use the kernel; only these were run, since the targeted lines are reached by them. The set took about 25 seconds (445 tests).
- `filenames.py`: batch 502's 4 files (test_notebook_formats_service_mutation, test_notebook_formats_service_edges, test_notebook_formats, test_checks_service_cov2), with test_filenames_mutation_b, test_filenames and test_windows_device_names.
- `notebook_resources.py`: batch 206's 6 files (test_notebook_resources, test_notebook_resources_edges, test_builtin_links, test_notebook_resources_mutation, test_notebook_resources_service_mutation, test_notebook_resources_calls), with test_windows_device_names.

The new test passes on DuckDB 1.5.6 and 2.0.0, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `notebook.py` | batch 509's 15 files, test_notebook_mutation_b, test_notebook_depends_on_meta, test_windows_device_names, test_notebook_cov7 (+ test_notebook_mutation_c) | 12 of 2,134, targeted (12 + 0) | 11 / 1 | **91.7%** | 11/12 → 12/12 | none | 12 / 0 | **100%** | none |
| `filenames.py` | batch 502's 4 files, test_filenames_mutation_b, test_filenames, test_windows_device_names | 4 of 12, targeted (4 + 0) | 4 / 0 | **100%** | 4/4 → 4/4 | none | 4 / 0 | **100%** | none |
| `notebook_resources.py` | batch 206's 6 files, test_windows_device_names | 1 of 117, targeted (1 + 0) | 1 / 0 | **100%** | 1/1 → 1/1 | none | 1 / 0 | **100%** | none |

No bugs were found. The kills' times showed no late streak of quick kills.

### What the survivors were, and the tests that now kill them

- **notebook.py**:
  - Line 2878, `MAX_DEPENDS_ON = 200` to `201`: the existing test reads the cap from `MAX_DEPENDS_ON` itself, so it moved with the mutant. A declaration of 250 ids, or of 201, now keeps exactly the first 200, read directly and through `_cell_metadata`.
  - → `test_notebook_mutation_c.py`.
- **filenames.py**, **notebook_resources.py**: no survivors, so no new tests were needed.

### Left

None.
