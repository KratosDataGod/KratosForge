# Mutation testing, batch 727

This batch scores one module for the first time: `savings/identity.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- Who made an optimization (decision D3): the tenant id and Entra object id from the payload of the app's own sign-in token, kept as a pair of canonical lowercase GUIDs and nothing else. Every other claim is dropped, an email or UPN is refused on every write and import path with a message that never repeats the value, and the pair, never the object id alone, is the key (`savings/identity.py`).

Its only change on `main` is #3448 (ESI-402 and ESI-301, the optimization records with the person as a (tid, oid) label). No earlier page scored it. The tests that cover it are test_savings_identity and test_savings_records (the module's only caller, `savings/records.py`). No token is fetched; the tests make their own.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 77 mutants, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was deselected. The "after" figure is a run of the 18 survivors again (`--only`) with the new file added.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `savings/identity.py` | test_savings_identity, test_savings_records (+ test_savings_identity_mutation_b) | 77 of 77 (75 + 2) | 59 / 18 | **76.6%** | 59/75 → 74/75 | 0/2 → 2/2 | 76 / 1 | **98.7%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A token of exactly 64 KiB (65,536 characters) is read, and one character more gives None. The test that was there built its token from `MAX_TOKEN`, so its size moved with the mutant, and it never tried a token of exactly the limit.
- The payload is padded by its own length, not the header's: with a header that needs no padding, payloads that need two or three `=` still give the pair. The tests' tokens didn't tell the two lengths apart.
- Only the payload has to be unpadded base64url: a payload sent with its `=` padding gives None, and a header that isn't base64 at all is never read.
- A value eight levels down is read, and one nine levels down is refused as too deep, so an email eight levels down is still found. Each step through a mapping's key, a mapping's value or a list counts one level. No test reached the limit exactly.
- A pair with another key in place of `oid` is refused as "exactly tid and oid", not with a KeyError.
- These tests are in `test_savings_identity_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `savings/identity.py` | 108 | `return False` to a bare `return` at the end of `_looks_like_person` | Equivalent: every caller tests the answer for truth (`if`, `any`, `or`), and None and False are both false. |
