# Mutation testing, batch 680

This batch scores one module for the first time: `nblint.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module gives the warnings the notebook editor underlines in a Python cell without running it (parity N09). There are two kinds. One is a name that no cell defines. The other is the notebook best-practice findings the Best practices panel lists, with the panel's own settings (`nblint.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%.

Two survivors of the "after" run were then killed by a fix to the new tests, made after that run. They were the mutants that move the cell size limit (line 30) and the notebook size limit (line 31) up by one. The first version of the tests built their text from those constants, so the text moved with the mutant. The tests now use the numbers themselves. Both mutants were run again on their own with `--only`. Changing a test this way can't revive a killed mutant, so that re-run gives the final count.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `nblint.py` | test_nblint (+ test_nblint_mut680) | 127 of 127 (117 + 10) | 99 / 28 | **78.0%** | 96/117 → 113/117 | 3/10 → 7/10 | 120 / 7 | **94.5%** | 4 equivalent, 3 not reached |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A cell index outside the notebook gets nothing, and so do cells that aren't a list of text. Each check is tested on its own, and the answer is an empty list, not None.
- The text being edited replaces the saved cell it is for. A name only the saved version bound is reported, and the cells before and after it are still read.
- A cell of exactly 64,000 characters is still checked, and one character more gets only the syntax check. The best-practice rules run for a notebook of exactly 1,000,000 characters, and not for one character more.
- At most 100 problems are given, the first ones by place.
- A name a `global` statement declares, a type parameter (`def g[T]`, `class Box[S]`) and a `type` alias all count as defined. A `type` alias's value is lazy, so its names aren't reported, while the same names in a plain assignment are.
- A bare `except:`, `except Exception` and `except BaseException` make the `try` body a probe. A handler for other errors doesn't.
- A line magic inside a Python cell (`%sql -o outframe`) defines the words on its own line. Under `%%pyspark` the lines are counted from the cell's top.
- A best-practice finding is underlined only in its own cell.
- A rule that knows only the line underlines that line's code, without its indent or trailing spaces.
- These tests are in `test_nblint_mut680.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `nblint.py` | 83 | the `_read` cache holds 2049 entries instead of 2048 | Equivalent: only the cache's size changes, never an answer. |
| `nblint.py` | 169 | the practice cache key is written without `sort_keys` | Equivalent: a key that differs only in order makes the findings be worked out again, and they are the same. |
| `nblint.py` | 101 | `offset + i < len(raw)` becomes `offset - i < len(raw)`, or `<` becomes `<=` | Equivalent: the parser's text has as many lines as the cell after its top `%%` line, so this check is always true either way. |
| `nblint.py` | 161 | `return len(text)` dropped when the parser gives no column | Not reached: a name the parser reads always has an end column. |
| `nblint.py` | 159 | `0 < line` becomes `0 <= line` | Not reached: the parser's lines start at 1. |
| `nblint.py` | 175 | `0 < f["line"]` becomes `0 <= f["line"]` | Not reached: a finding's line starts at 1. |
