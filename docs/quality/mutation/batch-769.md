# Mutation testing, batch 769

One module, scored for the first time in the debugger lane: organising a notebook's cells, with collapsible Markdown sections, cell titles and tags, Duplicate cell and dragging a cell by its grip (`app/ui/nbcells.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 152 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

`tests/ui.test.cjs` is in the set because it runs `markdownHeadings`, `headingLevel`, `collapsedCells` and `visibleCells` on their own. It reads `docs/` and `zensical.toml`, so the run copy held those next to `app/` and `sidecar/`.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbcells.js` | ui.test.cjs, nbcells-coverage, notebook-cells, notebook-folded (+ nbcells-mut769) | 60 of 152 | 44 / 16 | **73.3%** | 57 / 3 | **95.0%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A heading underlined with a single `=` is level 1, so folding it hides everything up to the next level 1 heading ("3 cells hidden").
- A section's chevron says whether the section is open (`aria-expanded`), at 14 px.
- A folded heading that hides nothing (the next heading is the same level) shows no "cells hidden" bar.
- Expand all and Collapse all sections keep the cells' other settings, such as a title.
- Rename title starts from the cell's current title.
- A duplicated empty Markdown cell shows as text, not as an open editor.
- Picking a heading in the outline that already shows doesn't mark the notebook unsaved.
- Dragging a cell over another marks only the half under the pointer (above or below), and exactly on the middle line counts as the upper half; moving on to another cell clears the mark on the one before.
- A table dragged from the Explorer over a cell marks no drop line, and dropping it on a cell still adds a cell with its load code.
- → `app/tests/browser/nbcells-mut769.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbcells.js` | 21 | `close[1][0]` to `close[1][1]` | `close[1]` matched `` `{3,} `` or `~{3,}`, so it is at least three of one character and its first and second characters are the same. |
| `app/ui/nbcells.js` | 121 | `return null;` to `return;` | `sectionHiddenBar()`'s only caller passes it to `h()` as a child (notebook.js), and `h()` skips `null` and `undefined` alike. |
| `app/ui/nbcells.js` | 239 | `delta < 0` to `delta <= 0` | Differs only for `delta` 0, and every caller passes -1 or 1 (`moveCell`, `moveSelected` in notebook.js and nbselect.js). |
