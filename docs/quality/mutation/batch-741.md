# Mutation testing, batch 741

A re-score of `spark_hash.py` on today's `main`. It gives Spark's `hash` (Murmur3) and `xxhash64` as DuckDB SQL, and `sha2` at the bit lengths DuckDB has no function for. Batch 30 scored it at **76.7%** (point mutants), batch 169 its two boundary mutants at **0.0%** (both equivalent), batch 232 at **72.7%** (kinds all) and batch 526 at **78.7%** (kinds all), with 32 equivalent mutants. Since batch 526's `main` (be5ef815c, 2026-11-28), two commits changed only `register`: #3556 also adds the AES functions (`spark_aes`) to each connection, and #3656 adds `spark_decimals`' functions for a decimal `+`, `-` or `*` past 38 digits. Neither is an open bug fix in the hashing itself, and no line above `register` moved.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module still has 249 mutants, so 150 were sampled. The test set was batch 526's: test_spark_hash, test_spark_hash_refused, test_spark_hash_mutation, test_spark_hash_rescore and test_spark_hashing_values. Two tests of test_spark_hashing_values read `docs/`, so they were deselected, as in batch 526: `test_spark_hashing_functions_answer_as_spark_3_5_or_are_refused_by_name` and `test_each_refusal_of_hashing_is_still_needed_and_listed`. The set first passed once on the unmutated copy.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_hash.py` | test_spark_hash, test_spark_hash_refused, test_spark_hash_mutation, test_spark_hash_rescore, test_spark_hashing_values (two tests deselected) | 150 of 249 (149 + 1) | 118 / 32 | **78.7%** | 118/149 → 118/149 | 0/1 → 0/1 | 118 / 32 | **78.7%** | 32 equivalent |

No bugs were found. The sample is the same as batch 526's, and its 32 survivors are the same 32, so no new tests were needed. The score stays low because most of the module is a table of hash steps in which a field the step never reads can change freely.

### What the survivors were, and the tests that now kill them

- **spark_hash.py**: no new tests needed. Each survivor is one that batches 30, 169, 232 and 526 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_hash.py` | 132 (2), 133, 138, 139, 168 (2), 169, 174 (3), 175, 180 (2), 183 (2), 187, 188, 196, 202, 205, 211, 307 (23 in all) | `s` 0 to 1 in a `set`, `add` or `mul` step | Equivalent, as batches 30, 232 and 526 said: those steps read only `c`, never `s`. |
| `spark_hash.py` | 55 | six registers to seven | Equivalent, as batches 30, 232 and 526 said: the seventh is never read. |
| `spark_hash.py` | 58 | `_op`'s default `s` 0 to 1 | Equivalent, as those batches said: `_ops` always passes all four fields. |
| `spark_hash.py` | 77 | three steps to four before steps are packed as text | Equivalent, as those batches said: both ways give the same steps. |
| `spark_hash.py` | 90 | `len(parts) == 1` to `== 0` | Equivalent, as batch 526 said: one part is then wrapped in `LIST_CONCAT`, and `LIST_CONCAT` of one list is that list. |
| `spark_hash.py` | 194 | the 64-bit mask `(1 << 64) - 1` changed | Equivalent, as batches 30, 232 and 526 said: the step adds modulo 2^64. |
| `spark_hash.py` | 238 (2) | a float's sign wrap at 2^31 or 2^32 changed | Equivalent, as those batches said: both hashes read a float's bits as 32 bits. |
| `spark_hash.py` | 304 | `count > 1` to `>=` | Equivalent, as batches 169, 232 and 526 said: `LIST_CONCAT` of one list is that list. |
| `spark_hash.py` | 337 | `zip(values, lengths, strict=True)` to `False` in `_sha2_chunk` | Equivalent, as batch 526 said: DuckDB gives both arguments of a chunk with the same number of rows. |
