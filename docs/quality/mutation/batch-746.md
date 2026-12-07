# Mutation testing, batch 746

A re-score of `secret_redaction.py`: secret values a notebook read, shown as `[REDACTED]` in its output and in the kernel's stderr, with the helpers for values kept elsewhere (`redact_values`, `mask_cut`, `mask_tail`) and the pipe that passes each value a kernel's own process remembers to the engine (`forward_to`, `wire`, `remember_wire`). Batch 327 scored it at **92.0%** (kinds all, 75 of 75) and batch 520 at **91.4%** (kinds all, 93 of 93), with 8 equivalent. Since batch 520's `main` (1d8e6b0bf, 2026-11-26), four commits changed it: #3486 (WR-424: logs and receipts mask remembered values in long lines and in encoded forms: JSON, percent-encoding, a repr of a repr, and values that overlap, with the hashed starts of `partial_tail`), #3503 (WR-426: a kernel's own process passes each value to the engine, within `WIRE_CHARS` and `WIRE_VALUES`), #3549 (WR-626: `redact_output` walks with a stack) and #3642 (watches and messages mask secrets as the Variables pane does, with `mask_tail`). The module grew from 93 to 246 mutants. No open fix on `main` touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 246 mutants, so a sample of 150 was run (142 point, 8 boundary). The test set was batch 520's (test_secret_leaks first, test_secret_redaction, test_kernel_host_coverage, test_secret_redaction_mutation, test_variables_secrets and test_secret_redaction_mutation_520) and the two files that came with the new code: test_receipt_masking (#3486) and test_secret_masking_paths (#3642). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 54 survivors with `--only`, with the new file added.

The "before" score is low because the pipe to the engine (#3503) is tested only through a real kernel process, in files about kernel_proc and the runtime worker that aren't in this module's set. The new tests call its pieces directly. They pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `secret_redaction.py` | test_secret_leaks, test_secret_redaction, test_kernel_host_coverage, test_secret_redaction_mutation, test_variables_secrets, test_secret_redaction_mutation_520, test_receipt_masking, test_secret_masking_paths (+ test_secret_redaction_mutation_b) | 150 of 246 (142 + 8) | 96 / 54 | **64.0%** | 96/142 → 127/142 | 0/8 → 3/8 | 130 / 20 | **86.7%** | 19 equivalent, 1 left with the bug below |

One defect was found in how some very long secrets reach the engine. It was reported to the owner with a repro, and it is neither fixed nor pinned here.

### What the survivors were, and the tests that now kill them

- **secret_redaction.py**:
  - A new value is forwarded once, a known one or one too short to redact isn't, and a forward that fails still leaves the value masked here.
  - `wire` writes text as `{"text": ...}`, bytes and a bytearray as base64, and anything else as None.
  - `remember_wire` takes text and bytes back, and drops without a word a message that isn't a dict, bytes that aren't a string or aren't base64, and text that isn't a string. It takes a value of exactly `WIRE_CHARS` characters or bytes (whose base64 is longer than `WIRE_CHARS`) and not one more, at most `WIRE_VALUES` values, a value too short to redact isn't counted, and `forget_all` counts from 0 again.
  - The longest bytes value and the longest ASCII or Latin text fit one line the engine reads.
  - A value is replaced in JSON that keeps non-ASCII, with a `\u` escape in either hex case, as `ascii()` writes it with both quotes, and inside quotes with the quotes kept.
  - `redact_values`, `mask_cut` and `mask_tail` pass over values that aren't text or bytes. Batch 520 called line 44's `return set()` to None equivalent (now line 85), because `remember` read it only with `not forms`; that no longer holds, as the helpers loop over it, and it is killed now.
  - With nothing remembered, `partial_tail` is 0 and `safe_cut` keeps the cut; in a fresh process `longest()` is 0. A part write holds back every start of a value up to the longest but one, and a tail whose hash matches a start by chance isn't held. `safe_cut` stops at a value that starts after the cut and cuts before one the cut falls inside.
  - `mask_tail` masks a start of exactly four characters, also a whole line of four, but not three, and not a whole value.
  - → `test_secret_redaction_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `secret_redaction.py` | 46 (3), 47 | `_MOD` to `(1 << 61) + 1`, `- 0` or `1 << 62`; `_BASE` 1000003 to 1000004 | Equivalent: they only change the hash of a start, and `partial_tail` checks the text of each start a hash finds. |
| `secret_redaction.py` | 196 | `_key`'s `n * _MOD + h` to `n // _MOD + h` | Equivalent for the same reason: the length drops out of the key, and the text is still checked. |
| `secret_redaction.py` | 59 | `repr(value)[1:-1]` to `[1:-0]` | Equivalent: that form is also made by escaping the value itself once more (`repr(f)[1:-1]` of each base form). |
| `secret_redaction.py` | 107 | `len(_powers) < longest` to `<=` (boundary) | Equivalent: it keeps one power more than is read. |
| `secret_redaction.py` | 139 | `WIRE_LINE = 8 * WIRE_CHARS` to `9 *` | Left with the bug above: the engine then reads a few more lines, and the only lines it gains whose value it takes are those of the bug. A test that kills it would pin the bug. |
| `secret_redaction.py` | 154 | `4 * (WIRE_CHARS // 3 + 1)` to `5 *` | Equivalent: a longer base64 text is let through to be decoded, and the decoded value is checked against `WIRE_CHARS` all the same. |
| `secret_redaction.py` | 179 | `_longest - 1` to `_longest - 0` | Equivalent: a tail as long as a whole value isn't held, since it must be shorter than the form it starts. |
| `secret_redaction.py` | 206 | `i = start + 1` to `start - 1` in `_spans` | Equivalent: a value starting one character before a match would have been found first, or extended the span before it. |
| `secret_redaction.py` | 240 | `start >= cut` to `start > cut` (boundary) | Equivalent: a value starting at the cut then returns its start, which is the cut. |
| `secret_redaction.py` | 273 (2) | `at < 0` to `at < 1` or `at <= 0` | Equivalent, as batch 520 said (its line 106). |
| `secret_redaction.py` | 284 | `_forms_of` sorted shortest first | Equivalent: `_given_tail` keeps the longest start of any form, whatever order the forms come in. |
| `secret_redaction.py` | 294 | `best = 0` to `1` in `_given_tail` | Equivalent: every form and every text it reads are at least four characters, so the loop runs the same, and 1 is below `MIN_CHARS`, so nothing is masked either way. |
| `secret_redaction.py` | 297, 302 | `end > best` to `>=`, `k <= best` to `<` (boundary) | Equivalent: at equality the start found is no longer than the best one already kept. |
| `secret_redaction.py` | 404 | `cut and active()` to `or` in `RedactedStream.write` | Equivalent: `safe_cut` keeps a cut of 0, and with nothing remembered it returns the cut as given. |
| `secret_redaction.py` | 420 | `if not self.closed: self.flush()` to `if self.closed:` | Equivalent, as batches 327 and 520 said: `io.TextIOBase.close` flushes a stream that isn't closed. |
