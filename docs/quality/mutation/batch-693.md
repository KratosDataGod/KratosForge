# Mutation testing, batch 693

A re-score of `support_bundle.py`, the support bundle: the last lines of each log, read from the end of the file, what about.json says about versions, settings, the data folder and the policy file, the zip written under a new name each time, and, since #3312, escaped values written plainly before redaction so that an email address or a user name written as `\u00eb`, `\xc3\xab` or `%C3%AB` is taken out like any other. It was last scored in batch 268 at **97.1%** (102 of 102, `--kinds all`, 78.4% before, 3 equivalent). Since batch 268's `main` (ea988e99, 2026-11-21), four commits changed it: 859a4a30a (#3240, Windows hardening: long-path names and the LongPathsEnabled value's type), bcadc4976 (#3312, stricter redaction: escaped values written plainly), ffb8ee54a (#3371, the Snowpark package mirror shown only as set) and 40ff5234a (#3503, WR-426, a comment). The module grew from 102 to 148 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 148 mutants, so all were run (146 point, 2 boundary). The test set was batch 268's (test_support_bundle, test_support_bundle_edges, test_support_bundle_save, test_support_bundle_secret_scan, test_secret_leaks, test_support_bundle_mutation) and test_support_bundle_mutation3, which came with #3508. They first passed once on the unmutated copy. As in batch 268, `test_support_bundle_save.py::test_the_bundle_and_the_save_dialog_say_what_is_kept_in_the_same_words` reads `app/ui/settings.js`, so it was left out with `--deselect`.

The tests #3312 added for the escapes are in fuzz files (test_redaction_fuzz, test_more_readers_fuzz) that aren't in this set, so the new code was nearly untested here: 31 of the 33 survivors are in `_unescaped`, `_byte_char` and `_plain`. New tests were written for all of them but the 2 equivalent ones. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 33 survivors with `--only`, with the new file added, then a second run of the 3 still alive after a test was added for one of them.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `support_bundle.py` | the 7 files above, one test deselected (+ test_support_bundle_mutation_b) | 148 of 148 (146 + 2) | 115 / 33 | **77.7%** | 115/146 → 146/146 | 0/2 → 0/2 | 146 / 2 | **98.6%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **support_bundle.py**:
  - A JSON escape is written plainly only for a printable character past ASCII. An escaped backslash before it is kept, and one that is escaped itself starts no escape. ASCII, a character that isn't printable and half a surrogate pair stay as they were; a whole pair is one character.
  - A bytes repr's `\x` escapes are written plainly byte by byte: the UTF-8 of a letter or an emoji is written plainly, while an ASCII byte, a quote and a byte that isn't UTF-8 stay escaped.
  - A URL's `%` escapes: ASCII is written plainly, a backslash reads as `/`, and a quote, a line break and a byte that isn't UTF-8 stay escaped. A printable character past the surrogates' range (`%EF%BC%81`, a full-width `!`) and one past the first plane are written plainly.
  - Escapes are undone up to four levels deep, one level each round: `%2540` is `@`, and five levels leave `%40`.
  - about.json is written as text, not with every non-ASCII character escaped: a character that isn't printable (a zero-width space) would otherwise stay escaped in the bundle.
  - → `test_support_bundle_mutation_b.py`.

Batch 268 left three mutants as equivalent that are now killed: `textwrap.wrap(text, 100)` to `101` (line 48), about.json's `indent=2` to `3` (now line 196) and `path.unlink(missing_ok=True)` to `False` (now line 304). test_support_bundle_mutation3 (#3508) now pins each: the contents wrap at exactly 100 characters, about.json is indented by two, and a failed write whose file is already gone raises its own error.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `support_bundle.py` | 260 | `"\udc80" <= c` to `<`, and `c <= "\udcff"` to `<` (boundary) | Equivalent: a lone surrogate is never printable, so `c.isprintable()` has already sent `\udc80` and `\udcff` to be escaped, whichever way the range's ends are read. |
