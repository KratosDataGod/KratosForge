# Mutation testing, batch 686

This batch scores one module for the first time: `spark_aes.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module runs Spark's `aes_encrypt`, `aes_decrypt` and `try_aes_decrypt` the way Spark 3.5 and Databricks SQL do, with Spark's error classes for a key, mode, padding, IV or AAD it doesn't take (`spark_aes.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own. The new tests call the module directly and don't use DuckDB.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_aes.py` | test_spark_aes (+ test_spark_aes_mut686) | 105 of 105 (103 + 2) | 96 / 9 | **91.4%** | 95/103 → 98/103 | 1/2 → 2/2 | 100 / 5 | **95.2%** | 5 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- An error repeats a short mode and padding as given (in upper case).
- A mode of exactly 20 characters is shown whole, and one of 21 is cut to 20 and "…".
- `aes_decrypt` in ECB or CBC with AAD stops with `UNSUPPORTED_FEATURE.AES_MODE_AAD` before it tries the bytes, even when the bytes decrypt with the key. `try_aes_decrypt` gives NULL for it.
- These tests are in `test_spark_aes_mut686.py`.

### Mutants left, and why

The five mutants left are all in `decrypt`'s early checks on the length of the bytes. Each check raises the module's one `AES_CRYPTO_ERROR` error early. Without it, the `cryptography` package raises `ValueError` or `InvalidTag` for the same bytes, and the `except` turns that into the same error object. So the caller sees the same error class and message either way.

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_aes.py` | 92 | `_IV_LENGTH["GCM"] + _TAG` to `-` | Equivalent: GCM bytes shorter than 28 then go to `AESGCM.decrypt`, which raises `InvalidTag` (or `ValueError` for a nonce under 8 bytes), and that becomes the same error. |
| `spark_aes.py` | 93 | `raise failed` removed (short GCM bytes) | Equivalent, for the same reason. |
| `spark_aes.py` | 97 | `or` to `and` in the ECB/CBC body check | Equivalent: an empty body fails PKCS7 unpadding, a body that isn't a whole number of blocks fails `finalize`, and a CBC IV under 16 bytes fails `modes.CBC`. Each is a `ValueError` that becomes the same error. |
| `spark_aes.py` | 98 | `raise failed` removed (ECB/CBC body) | Equivalent, for the same reason. |
| `spark_aes.py` | 105 | `raise` of an `AesError` removed | Equivalent: the only `AesError` raised inside the `try` is `failed` itself, and the line after it raises `failed` too. |
