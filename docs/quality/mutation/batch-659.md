# Mutation testing, batch 659

A re-score of `redact.py`, the redactor: secrets taken out of text, a webhook URL taken out of an error, fields named like secrets blanked in nested values, text made safe for a public issue, and an exception told in one log-safe line. It was last scored in batch 208, a boundary-only re-score at **0.0%** before new tests and **100%** after (2 of 2). Batch 1 first scored it at **100%** on point mutants (58 of 58). Since that run's `main` (bdf2c1775, 2026-11-19), four commits changed it: #3182 (a PEM block on a Cookie-style line), #3235 (no change to what it does), #3312 (emails and OneDrive owners in any script, `user_paths`) and #3549 (`walk` and the new `rebuild` copy a nested value with a stack, not recursion, and refuse one that contains itself). The module grew from 65 to 90 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 90 mutants, so all of them ran. The test set was batch 208's: test_redactor_characterization, test_secret_detectors_userinfo, test_git_secrets_shapes, test_secrets_at_rest and test_redact_boundary. They first passed once on the unmutated copy. As in batch 208, `test_redactor_characterization.py::test_the_audit_page_shows_this_table` reads `docs/` and was left out with `--deselect`, and `test_redact.py` of batch 1 reads `app/` when it is collected, so it wasn't given. That can only lower the "before" score.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `redact.py` | test_redactor_characterization, test_secret_detectors_userinfo, test_git_secrets_shapes, test_secrets_at_rest, test_redact_boundary (+ test_redact_mutation_b) | 90 of 90 (88 + 2) | 68 / 22 | **75.6%** | 66/88 → 88/88 | 2/2 → 2/2 | 90 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **redact.py**:
  - `describe` gives `TypeName: message`, or the type alone for an empty message. It keeps 1,000 characters of the message; a longer one is cut to 999 and an ellipsis.
  - `without_webhook` gives the text back for no URL, an empty one, or one that isn't text. It replaces the longest piece first, so a whole URL becomes one `[webhook]`, and the path with its query is one piece.
  - `walk` leaves other objects as they are unless asked to stringify; with it, an object becomes its text without secrets, and `None`, numbers and flags stay.
  - `rebuild`: a single value gets the leaf, a tuple becomes a list unless kept, `field` is asked only about a dict's values, a nested list goes in its own place, and a value that contains itself is a `ValueError`.
  - `for_support` turns an email into `[email]` and leaves other words.
  - → `test_redact_mutation_b.py`.

### Left

None.

**Main changed after this run (2026-12-05):** #3675 changed `redact.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
