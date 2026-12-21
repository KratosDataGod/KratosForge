# Mutation testing, batch 725

This batch scores one module for the first time: `companion/ws.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module is the small part of WebSocket (RFC 6455) the mobile companion's listener needs (MC-003): it checks a phone's upgrade request and reads and writes frames. Everything a phone sends before the Noise handshake passes through it, so it is short, bounded and fuzzed (`companion/ws.py`).

Its recent PR is a930bda279 (#3491, the mobile companion PoC), the only commit that touched it. The tests that exercise it are test_companion_ws, test_companion_relay, test_companion_relay_link and test_companion_listener. None of them opens a real network connection outside the test machine or reaches a real phone relay.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has 182 mutants, so a sample of 150 was run. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The "after" figure is from a run of the 26 survivors with the new file added (`--only`). One kill was checked by hand: with `MAX_HEADER` set to `8 * 1025`, the new header test fails.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/ws.py` | test_companion_ws, test_companion_relay, test_companion_relay_link, test_companion_listener (+ test_companion_ws_mutation_b) | 150 of 182 (138 + 12) | 124 / 26 | **82.7%** | 120/138 → 136/138 | 4/12 → 12/12 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A header block of exactly 8,192 bytes is read, and one byte more is refused. The old test built its long header from the constant, so it moved with it.
- An upgrade without `Connection: Upgrade` is refused for that reason. The old case added a second `Connection` line, which was refused as a repeated header first.
- A key that decodes to 15 or 17 bytes is refused.
- The opcodes are RFC 6455's (0, 1, 2, 8, 9, 10), and a ping written as raw bytes reads as a ping. The old tests built frames with the constants, so a moved constant moved the frame too.
- A frame can't be changed once made.
- Two bytes are enough to size a short frame, and four a frame with a 16-bit length.
- FIN and the mask are each read on their own bit: a ping without FIN, and a one-byte frame without a mask, are refused.
- A control frame of 125 bytes passes, and a close frame of 126 is refused.
- A payload of exactly 1 MiB is the most a server frame takes, and a phone frame that says 1 MiB and one byte is refused before it is read.
- Server frames use the shortest length form at 125, 126, 65,535 and 65,536 bytes.
- A phone frame written without FIN has only its opcode in the first byte.
- These tests are in `test_companion_ws_mutation_b.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `companion/ws.py` | 126 | `data[:10]` to `data[:11]` before sizing a frame | Equivalent: `frame_size` reads at most the first 10 bytes, so one more changes nothing. |
| `companion/ws.py` | 161 | `0x80 \| 127` to `0x81 \| 127` for a phone frame's 64-bit length | Equivalent: 127 already has the lowest bit set, so both are `0xFF`. |
