# Mutation testing, batch 709

A re-score of `intellisense.py`, the help while typing in a notebook cell: the name under the cursor, the call being typed, hover cards, and the first syntax error in a cell. It was last scored in batch 246 at **95.3%** before and **96.7%** after (150 of 187 mutants, `--kinds all`), with five equivalent mutants left. Batch 60 scored it first, at **74.7%** before and **94.7%** after. Since batch 246's `main` (ddc89182, 2026-11-20), one commit changed it: 564ce50f80 (#3463, notebook cells underline undefined names and best-practice findings), which made `python_text` public so that `nblint.py` can check the same Python text. It now has 190 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged. Each pytest session got a fresh temporary folder. The module has 190 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 246's: test_intellisense, test_intellisense_edges, test_intellisense_mutation and test_intellisense_rescore. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

Four mutants (lines 31, 34, 97 and 109) turn a `+= 1` or `-= 1` in a scanning loop into `+= 0` or `-= 0`, so the loop never ends. The test suite's own watchdog stopped each at 300 seconds and the run counted them as killed. Each was run again on its own with the watchdog at 1000 seconds and the tool's limit at 600 seconds: each still had not ended when the tool stopped it at 600 seconds. They count as killed, as in batches 60 and 246.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `intellisense.py` | test_intellisense, test_intellisense_edges, test_intellisense_mutation, test_intellisense_rescore (+ test_intellisense_mutation_b) | 150 of 190 (139 + 11) | 141 / 9 (4 never-ending loops counted as killed) | **94.0%** | 131/139 → 135/139 | 10/11 → 10/11 | 145 / 5 (4 never-ending loops counted as killed) | **96.7%** | 5 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **intellisense.py**:
  - A hover card shows a value unless it is asked to hide it (`hidden` defaults to `False`). This mutant is new in the sample.
  - `python_text` swaps a `%magic` or `!command` line for `pass` padded with spaces to the line's own length, so columns after it keep their place; a magic shorter than `pass` gets no padding. Batches 60 and 246 called the three padding mutants on this line (`- 4` to `+ 4` or `- 5`, and `max(0, ...)` to `max(1, ...)`) equivalent, because only the syntax check read the text then. That no longer holds: since #3463 `python_text` is public and `nblint.py` reads it to place its findings, so the padding is now part of what it returns.
  - → `test_intellisense_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `intellisense.py` | 87 | `nl < 0` to `nl < 1` | Equivalent, as batches 60 and 246 said: the search for the end of a comment starts at the `#`, so it can't find a line break at index 0. |
| `intellisense.py` | 116 | `m.group(1)` to `m.group(0)` for the call's name | Equivalent: the whole match is the name plus trailing spaces, and the same `re.sub` removes every space anyway. |
| `intellisense.py` | 203 | `(err.offset or 1) - 1` to `(err.offset or 0) - 1` | Equivalent: with no offset, `-1` is clamped to 0 by `max(..., 0)`, the same column as before. |
| `intellisense.py` | 207 | `max(..., 0)` to `max(..., 1)` for the end column | Equivalent, as batch 246 said: the end column can be 0 only when Python ends the error at offset 1, and that happens only on the error's own line, where the start column takes over. |
| `intellisense.py` | 208 | `end_line > err_line` to `>=` with no end offset | Equivalent, as batches 60 and 246 said: with no end offset, the end column is already one past the start. |
