# Mutation testing, batch 744

A re-score of `keyed_fingerprint.py` on today's `main`. It makes keyed fingerprints: a short HMAC-SHA256 of the text under a random key that stays on this PC, with where the key is kept, how the key file is made so that two processes starting together end up with one key, and a key for this run alone when the folder can't hold one. It was last scored in batch 524 at **89.7%** (kinds all, all 29 mutants), with 3 equivalent mutants. The module hasn't changed on `main` since batch 524.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 29 mutants, so all of them ran. The test set was batch 524's: test_integrations_ossie_redaction, test_backup, test_delete_my_data_stores and test_keyed_fingerprint_mut524. Three tests of test_delete_my_data_stores read `docs/enterprise-privacy.md`, so they were deselected, as in batch 524: `test_every_store_in_the_inventory_is_removed_or_kept_for_a_stated_reason`, `test_this_file_names_no_store_the_inventory_doesnt_have` and `test_the_audit_trail_is_kept_as_the_privacy_page_says`. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `keyed_fingerprint.py` | test_integrations_ossie_redaction, test_backup, test_delete_my_data_stores (three tests deselected), test_keyed_fingerprint_mut524 | 29 of 29 (29 + 0) | 26 / 3 | **89.7%** | 26/29 → 26/29 | none | 26 / 3 | **89.7%** | 3 equivalent |

No bugs were found. The 3 survivors are the 3 that batch 524 found equivalent, so no new tests were needed.

### What the survivors were, and the tests that now kill them

- **keyed_fingerprint.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `keyed_fingerprint.py` | 47 | `token_hex(8)` to `token_hex(9)` for the temporary file's name | Equivalent, as batch 524 said: the name only has to be unique beside the key, and the file is removed either way. |
| `keyed_fingerprint.py` | 48 | `getattr(os, "O_BINARY", 0)` to a default of `1` | Equivalent, as batch 524 said: Windows has `O_BINARY`, and elsewhere `1` is `O_WRONLY`, which the flags already hold. |
| `keyed_fingerprint.py` | 67 | `lru_cache(maxsize=4)` to `maxsize=5` | Equivalent, as batch 524 said: the cache size changes only how often the key file is read again, not which key is used. |
