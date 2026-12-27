# Mutation testing, batch 778

One module, scored for the first time in the debugger lane: Present, which shows a notebook's Markdown and saved outputs as full-screen slides (`app/ui/nbpresent.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 40 of 254 candidates (`--cap 40 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (5 here). A killed mutant here often took two to five minutes, so 60 would have passed three hours: the cap was lowered to 40. axe-core isn't installed where this ran, so the axe cases in `notebook-present.test.cjs` were skipped.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbpresent.js` | `nbpresent-coverage`, `nbpresent-guards`, `notebook-present`, `notebook-present-exit`, `notebook-present-md-edges` (+ `nbpresent-mut778`) | 40 of 254 | 31 / 9 | **77.5%** | 37 / 3 | **92.5%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The slide is named for a screen reader by its number and title, "Slide 1 of 3, Intro" (line 211).
- While presenting, only S opens the slide strip: another plain letter doesn't (line 264).
- While presenting, Ctrl+S and Alt+Left are stopped before the browser acts on them, and Ctrl+C keeps the browser's copy (lines 270 and 271).
- Shift+F5 without Ctrl doesn't present the notebook; Ctrl+Shift+F5 does (line 302).
- Going to another page while the outputs are read doesn't open Present over that page (line 139).
- → `app/tests/browser/nbpresent-mut778.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbpresent.js` | 31 | `0` to `1` in `mark[1][0] === fence[0]` (a closing fence's first character) | Both sides are fences, which the regex on line 29 only matches as three or more backticks or three or more tildes, so the character at index 1 is the character at index 0. |
| `app/ui/nbpresent.js` | 94 | `return null;` to `return;` in `nbPresentRanLine` | Its one caller tests it with `ran ? ... : null`. `undefined` and `null` act the same. |
| `app/ui/nbpresent.js` | 194 | `document.fullscreenElement === root` to `!==` when leaving | When Present is full screen, the mutant skips `exitFullscreen`, but the next line removes `root`, and removing the full-screen element ends full screen anyway. When it isn't, the mutant calls `exitFullscreen`, whose refusal is caught. Either way the window ends as it would. |
