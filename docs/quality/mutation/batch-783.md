# Mutation testing, batch 783

One module, scored for the first time in the debugger lane: notebook export to .ipynb, Fabric and Databricks source, a web page and PDF, and import of those formats (`app/ui/notebook-formats.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran all 59 candidates (`--cap 60 --seed 7`, which takes them all when there are 60 or fewer). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/notebook-formats.js` | `notebook-formats.test.cjs`, `notebook-formats-coverage.test.cjs`, `notebook-pdf.test.cjs`, `tests/ui.test.cjs` (+ `notebook-formats-mut783.test.cjs`) | 59 of 59 | 45 / 14 | **76.3%** | 55 / 4 | **93.2%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The export sends the notebook's lakehouse with its cells.
- Share > Export opens the formats under the Share button, which stays marked as open.
- The command bar offers the exports on a notebook, and not on another page.
- The import preview shows each notebook's folder in the file, and importing one notebook toasts "Imported Sales" and opens it.
- Import is held while the import runs and given back when it fails; a file of exactly 64 MB is read, not refused.
- → `app/tests/browser/notebook-formats-mut783.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/notebook-formats.js` | 92 | `true` to `false` | `{ once: true }` on the afterprint listener: `nbfPrintDone` is the same function each time, so it is never added twice, and calling it again with no print page left changes nothing. |
| `app/ui/notebook-formats.js` | 96 | `50` to `51` | The print starts 51 ms after the toast in place of 50; nothing can tell. |
| `app/ui/notebook-formats.js` | 103 | `<` to `<=` | `i <= bytes.length` adds one more pass at the end, over an empty slice, which adds "" to the text. |
| `app/ui/notebook-formats.js` | 179 | `return overlay;` to `return;` | `nbfImportDialog` returns the dialog, but no caller uses it (the palette's run and Settings' Import both ignore it). |
