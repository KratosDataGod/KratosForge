# Mutation testing, batch 698

A re-score of `workloads/deliver.py`, how a notice route sends: a Teams webhook, a Power Automate flow, or email through the company mail server, with the checks on each address and the mail server's settings. It was first scored in batch 135 at **80.2%** before and **99.2%** after (all 131 mutants, `--kinds all`, 1 equivalent left), and last in batch 252 at **98.5%** before and **99.3%** after (all 136 mutants, `--kinds all`, 1 equivalent left). No commit has changed it since batch 252's `main` (ddc89182d, 2026-11-20), and no open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 136 mutants, fewer than the cap, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batch 252's: test_deliver, test_deliver_mutation, test_incidents, test_notice_failure_kinds, test_notice_retries, test_regex_anchors, test_platform_notify, test_platform_notify_mutation and test_deliver_uncapped. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `workloads/deliver.py` | test_deliver, test_deliver_mutation, test_incidents, test_notice_failure_kinds, test_notice_retries, test_regex_anchors, test_platform_notify, test_platform_notify_mutation, test_deliver_uncapped | 136 of 136 (130 + 6) | 135 / 1 | **99.3%** | no change needed | no change needed | 135 / 1 | **99.3%** | 1 equivalent |

No bugs were found. No new tests were needed: the one mutant left is the one batches 135 and 252 explained.

### What the survivors were, and the tests that now kill them

None: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `workloads/deliver.py` | 202 | the last `raise` (any other `SMTPException`) removed | Equivalent, as batch 252 said: `SMTPException` is a subclass of `OSError`, so the `except (OSError, SMTPServerDisconnected)` clause above takes every one of them with the same message, and this clause is never reached. |
