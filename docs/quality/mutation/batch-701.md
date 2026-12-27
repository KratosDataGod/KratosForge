# Mutation testing, batch 701

A re-score of `databricks_bytes.py`, Databricks SQL's byte-level functions that DuckDB has no match for: `url_decode`, `make_valid_utf8`, `hmac`, `bit_reverse`, and now `zstd_compress`, `zstd_decompress` and `try_zstd_decompress`, each refusing bad input with Databricks' error class. It was last scored in batch 38, its first, at **100%** (all 50 mutants, `--kinds all`, no boundary points, no new tests needed). Since batch 38's `main` (811af46d0, 2026-11-15), three commits changed it: 266bade15 (#2944, the product-data evening check), 25b96ffbd (#3247, `__kf_url_decode` registered by Spark SQL's functions instead) and e19d5e2db (#3556, zstd and the 64 MiB limit on one decompressed value). It grew from 50 to 81 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 81 mutants, fewer than the cap, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batch 38's (test_databricks_ip_bytes_edges, test_fips and test_databricks_coverage) and test_databricks_zstd_vectors, which came with the zstd functions. As in batch 38, three tests in test_databricks_coverage read `docs/` and were left out with `--deselect`: `test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date` and `test_the_docs_link_the_list`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 4 survivors with the set and the new file.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_bytes.py` | test_databricks_ip_bytes_edges, test_fips, test_databricks_coverage (3 tests deselected), test_databricks_zstd_vectors (+ test_databricks_bytes_mutation_b) | 81 of 81 (80 + 1) | 77 / 4 | **95.1%** | 76/80 → 79/80 | 1/1 → 1/1 | 80 / 1 | **98.8%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **databricks_bytes.py**:
  - A value that decompresses to one byte more than 64 MiB stops, with the size written out in the test (64 × 1024 × 1024 + 1 bytes of zeros). The existing tests read the limit from the module, so a larger limit (`64 << 20` to `65 << 20` or `64 << 21`) passed them.
  - The functions are registered as pure (`side_effects=False`), so DuckDB works out a call on constants once and not once a row: `__kf_hmac` on constants over 2,000 rows is called fewer than 10 times. With side effects it is called 2,000 times, on both DuckDB versions.
  - → `test_databricks_bytes_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `databricks_bytes.py` | 111 | `compress(data, asbytes=True)` to `asbytes=False` | Equivalent: the result is then a pyarrow `Buffer`, and `bytes()` of it is the same bytes, so the hex is the same. |

Batch 38 left no mutant, so no earlier reason is reused or withdrawn.
