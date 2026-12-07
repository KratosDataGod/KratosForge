# Mutation testing, batch 742

A re-score of `audit_anchor.py` on today's `main`, with `--kinds all`. It records the end of an audit trail in the Windows Application event log and reads it back, so a trail rewritten in its own folder can be told apart. It was last scored in batch 527 at **84.7%** before and **87.3%** after (kinds all), with 19 equivalent mutants, and before that in batch 269 at **87.1%**. The module hasn't changed on `main` since batch 527, and no open fix touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 167 mutants, so a sample of 150 was run. The test set was batch 527's (test_audit_anchor, test_audit_anchor_mutation, test_audit_anchor_failures, test_audit_anchor_windows_paths and test_audit_anchor_mutation_b) and the two files for the module added on `main` since: test_audit_anchor_mutation3 (#3508) and test_audit_anchor_cov6 (#3198). Each fakes advapi32, so they run on any OS. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `audit_anchor.py` | test_audit_anchor, test_audit_anchor_mutation, test_audit_anchor_failures, test_audit_anchor_windows_paths, test_audit_anchor_mutation_b, test_audit_anchor_mutation3, test_audit_anchor_cov6 | 150 of 167 (138 + 12) | 135 / 15 | **90.0%** | 125/138 → 125/138 | 10/12 → 10/12 | 135 / 15 | **90.0%** | 15 equivalent |

No bugs were found. The score is up from batch 527's 87.3% because test_audit_anchor_mutation3 (#3508) now kills four mutants that batch 527 called equivalent: the line 147 record offset 0 to 1, and three of its four changes to the odd-byte trim at line 181. That file checks the offset given to the stand-in ReadEventLogW and reads names that end on an odd byte to the last whole character, so batch 527's reason no longer holds for those four.

### What the survivors were, and the tests that now kill them

No new tests needed: each of the 15 survivors is one that batch 527 (and, for most, batch 269) found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `audit_anchor.py` | 213, 214 (×5) | the codes 1717, 1722, 1753, 1058 and 1062 each moved up by one | Equivalent, as batch 527 said: they map to "unavailable", which is also what any code not in the table gives. |
| `audit_anchor.py` | 71 | the prefix cut `len(PREFIX) + 1` to `+ 0` | Equivalent, as batches 269 and 527 said: the extra field before the first `;` has no `=`, so it only adds an unused key. |
| `audit_anchor.py` | 142 | the read flags `0x0001 \| 0x0008` to `0x0001 \| 0x0009` | Equivalent, as batches 269 and 527 said: both are 9. |
| `audit_anchor.py` | 146 (×2) | the `read` and `needed` counts start at 1, not 0 | Equivalent, as batches 269 and 527 said: ReadEventLogW sets the counts on every call. |
| `audit_anchor.py` | 173 | a record's length read from 5 bytes, not 4 | Equivalent here, as batches 269 and 527 said: the longer length only makes the record run to the buffer's end, and its first string still ends at its own NUL. |
| `audit_anchor.py` | 175 (×2) | `len(record) < 56` to `< 57` or `<= 56` | Equivalent, as batches 269 and 527 said: a 56-byte record has no room for strings, so the next check gives `None` anyway. |
| `audit_anchor.py` | 179 (×2) | `56 < at` to `57 < at` or `56 <= at` | Equivalent, as batches 269 and 527 said: with `at` of 56 or 57 there is no source name, so the name check gives `None`. |
| `audit_anchor.py` | 181 | the odd-byte trim of the names changed (an operator swapped) | Equivalent, as batches 269 and 527 said: only the source name, the first one, is compared, and this version keeps it whole. |
