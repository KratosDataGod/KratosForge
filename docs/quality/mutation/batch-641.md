# Mutation testing, batch 641

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The Noise handshakes for the mobile companion's channel: XXpsk3 for pairing and KK for reconnecting, with the cipher states and the sessions they give (`companion/noise.py`, MC-002).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 181 of 181 mutants ran (171 point + 10 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_companion_golden, test_companion_noise, test_companion_page, test_companion_pairing, test_companion_relay_link and test_companion_service, about 5 s a session. test_companion_noise checks the module against a reference implementation's test vectors, from `sidecar/tests/fixtures/`. One test, the interop test with the `noiseprotocol` package, is skipped because that package isn't installed, as in CI. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Three kills, picked at random (15, 24 and 22), were run again by hand without `-x`, and each failed the reference-vector tests.

The container restarted during the first "after" run. That run was thrown away and the "after" run below was made again from the start.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/noise.py` | test_companion_golden, test_companion_noise, test_companion_page, test_companion_pairing, test_companion_relay_link, test_companion_service (+ test_companion_noise_mutation) | 181 of 181 (171 + 10) | 155 / 26 | **85.6%** | 153/171 → 164/171 | 2/10 → 10/10 | 174 / 7 | **96.1%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **companion/noise.py**:
  - The sizes have their specified values: 32-byte keys and hashes, a 16-byte tag, 65,535-byte messages.
  - A transport message may be exactly 65,535 bytes, and an empty one is just its 16-byte tag; one byte more or less is refused.
  - A handshake message may be exactly 65,535 bytes, written and read; one more is refused on both sides.
  - A key pair can't be changed, and a private key of the wrong size gets this module's own message.
  - A low-order point is refused as an unusable key.
  - A cipher state without a key passes text through both ways and doesn't count, and rekeying it does nothing.
  - The last nonce is never used to receive, even for a message sealed with it, nor to send; the one before it still works.
  - A handshake missing one key (ours or theirs) says so.
  - A first message of just a key fails its check rather than being too short, and one byte less is too short. A second pairing message cut inside its static key is too short, and one cut just after it fails its check.
  - → `test_companion_noise_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `companion/noise.py` | 147 | `hkdf(self.ck, ikm, 3)` → `4` | Equivalent: `hkdf` gives two outputs when asked for 2 and three for anything else. |
| `companion/noise.py` | 124 | rekey's `bytes(32)` → `bytes(33)` | Equivalent: ChaCha20 is a stream cipher, so the first 32 bytes of the encrypted zeros, which are all that is kept, are the same for 32 or 33 zeros. |
| `companion/noise.py` | 141 | `temp[:32]` → `temp[:33]` | Equivalent: `temp` is an HMAC-SHA256 output, 32 bytes, so both slices are all of it. |
| `companion/noise.py` | 149 | `temp_k[:32]` → `temp_k[:33]` | Equivalent, for the same reason. |
| `companion/noise.py` | 163 | `k1[:32]` → `k1[:33]` | Equivalent, for the same reason. |
| `companion/noise.py` | 163 | `k2[:32]` → `k2[:33]` | Equivalent, for the same reason. |
| `companion/noise.py` | 287 | `else 0` → `else 1` (a static key's size with no cipher key) | Equivalent: in both patterns here an `s` token is only read after the cipher has a key (XXpsk3 reads it after `ee`, with the PSK already mixed in; KK sends none), so the `else` branch is never taken. |
