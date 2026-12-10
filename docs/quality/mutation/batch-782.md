# Mutation testing, batch 782

One module, scored for the first time in the debugger lane: comment threads on notebook cells, with the Comments panel, badges, replies, edits and deletes (`app/ui/notebook-comments.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 119 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/notebook-comments.js` | `notebook-comments.test.cjs`, `notebook-comments-coverage.test.cjs`, `tests/ui.test.cjs` (+ `notebook-comments-mut782.test.cjs`) | 60 of 119 | 42 / 18 | **70.0%** | 56 / 4 | **93.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Threads on one cell are listed by when they were started, not by their latest reply; a thread on lines 1 to 2 says "lines 1-2" in the panel and in the Comment dialog.
- The panel stays shut until it is opened, even after the comments are read and the notebook is drawn again.
- A badge's hover text says "1 open comment thread" or "2 open comment threads", and its icon is 14 pixels.
- Opening Comments closes Validate, and opening Validate puts Validate in the place of Comments.
- A comment on a markdown cell is on the whole cell, even with text selected in it.
- Edit sends nothing when the text is unchanged or the box is cancelled; deleting a one-comment thread says "1 comment".
- The command bar offers both comment commands on a notebook, and neither on another page.
- → `app/tests/browser/notebook-comments-mut782.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/notebook-comments.js` | 31 | `??` to `\|\|` | `at.get(t.cell_id) ?? null`: a cell's number is 1 or more, or undefined for a deleted cell, so `\|\|` gives the same null or number. |
| `app/ui/notebook-comments.js` | 140 | `0` to `1` | `line ${lines[0]}` to `line ${lines[1]}`: that text is only used when `lines[0] === lines[1]`. |
| `app/ui/notebook-comments.js` | 185 | `return null;` to `return;` | `commentsPanel` is only a child of `h(...)` in `renderNotebook` (notebook.js), and `h` skips null and undefined alike. |
| `app/ui/notebook-comments.js` | 186 | `return null;` to `return;` | The same: `return null` and `return` both give a child that `h` skips. |
