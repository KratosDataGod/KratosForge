# Mutation testing, batch 724

This batch scores one module for the first time: `companion/channel.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- One paired phone's calls once its Noise session is up (MC-005): one JSON request per message, each run through the integration registry as the phone's client, so permissions, the phone switch, policy and the audit trail apply. A command also needs the phone's request id, which makes it run once however often it is sent, and a signature by the phone's operational key over this session, the request id, the call, its target and the preset (`companion/channel.py`).

Its only change on `main` is #3491 (the mobile companion proof of concept, behind a developer flag). No earlier page scored it. The tests that cover it are test_companion_channel, test_companion_registry, test_companion_service, test_companion_golden and test_companion_relay_link. The phones in these tests are key pairs in Python; no phone relay is reached.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 85 mutants, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was deselected. The "after" figure is a run of the 18 survivors again (`--only`) with the new file added.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/channel.py` | test_companion_channel, test_companion_registry, test_companion_service, test_companion_golden, test_companion_relay_link (+ test_companion_channel_mutation_b) | 85 of 85 (82 + 3) | 67 / 18 | **78.8%** | 66/82 → 76/82 | 1/3 → 3/3 | 79 / 6 | **92.9%** | 6 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A request of exactly 16 KiB is read, and one byte more is refused with "That request is too large." The test that was there built its request from `MAX_REQUEST`, so its size moved with the mutant; the new test uses the number itself.
- A signed command with no target (no `id` or `item_id`) is signed over an empty target and gets an answer (`invalid_input` from the capability, and no cancel). Without the `return ""`, the target was None and the call failed with an AttributeError.
- An `n` that is text, `true` or a fraction comes back as null; a whole number comes back as it was.
- A signature check that fails in an unexpected way (here a key whose check raises RuntimeError) is a refusal, `False`, never a pass.
- An answer is remembered for exactly 600 seconds and forgotten half a second later (the time limit and its boundary).
- A failure that may have run (an error code not in `NOT_RUN`) is remembered, so the same request id doesn't run it again.
- At most 512 answers are remembered: all 512 are kept, and the 513th pushes out the oldest, not the newest (the count, its boundary, and `popitem(last=False)`).
- These tests are in `test_companion_channel_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `companion/channel.py` | 150 | `return` dropped before `self._refuse(...)` for a preset that isn't text | Equivalent: `_refuse` always raises, so nothing after it runs either way. |
| `companion/channel.py` | 158 | `self._operational is None or not isinstance(sig, str)` to `and` | Equivalent: with only one of the two true, the signature check goes on, fails (no key, or a signature that isn't text), and the broad `except` turns that into `False`, the same answer. |
| `companion/channel.py` | 159, 164 | `return False` to a bare `return` in `_signed` | Equivalent: its only caller tests `not self._signed(...)`, and None and False are both false. |
| `companion/channel.py` | 91 | a second sender of the same command waits `CALL_TIMEOUT - 5` or `+ 6` seconds, not `+ 5` | Equivalent: the wait is in a loop that looks again when it ends, so it only changes how often a waiting sender wakes up while the first one still runs. |
