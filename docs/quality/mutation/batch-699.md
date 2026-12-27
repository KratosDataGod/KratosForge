# Mutation testing, batch 699

A re-score of `meta/keys.py`, the metadata project's surrogate keys: key tables and source systems read from `keys/`, the save gate's checks on every entity's `[[keys]]`, merging new business keys with retries and the check on the keys a batch just added, putting each key on every row, lookups and key counts, the key service, and the Spark SQL that starts each template notebook. It was first scored in batch 20 at **99.3%** (point mutants, 150 of 241, 77.3% before, 1 equivalent), and its boundary mutants in batch 168 at **100%** (2 of 2, 50.0% before). Since batch 168's `main` (4ddd3662, 2026-11-18), two commits changed it: cf28ecef4 (#3221, lineage and metadata hardening) and 4d5a5ddf5 (#3664, fuzzed metadata readers: a key or source systems file that isn't UTF-8, is past tomllib's limits or has the wrong shape is refused by name, and `[source] entity` must be one name). The module grew from 243 to 252 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 252 mutants, so a sample of 150 was run (149 point, 1 boundary). The test set was batch 20's six files (test_keys, test_meta_keys_edges, test_shared_keys, test_meta_service_keys_edges, test_meta_atomic_save, test_meta_source_systems_edges), its test_meta_keys_mutation, and batch 168's test_meta_keys_boundary. As in batch 20, the slow files that also use the module (test_estate, test_meta_service_edges, test_platform_service_paths, test_platform) were left out. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run reran the 7 survivors with `--only`, with the new file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/keys.py` | the 8 files above (+ test_meta_keys_mutation_b) | 150 of 252 (149 + 1) | 143 / 7 | **95.3%** | 142/149 → 148/149 | 1/1 → 1/1 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Four of the six are in the code #3664 added; its tests are in test_project_and_scan_files_fuzz, which isn't in this set.

- **meta/keys.py**:
  - A source systems file that isn't UTF-8 is named, and nothing from it is loaded.
  - Source systems of the wrong shape (a number, a list of strings, a connection that isn't a table) are named in one message, and nothing is loaded.
  - A key table whose name isn't its file name is named in the message cut at 80 characters.
  - `source_entity` gives the one name `[source] entity` holds, and refuses a list.
  - A key assignment says how many keys are new and their range ("2 new (1 to 2)"), or "0 new" when none are.
  - → `test_meta_keys_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/keys.py` | 465 | `else 0` to `else 1` when no unknown member row comes back | Equivalent, as batch 20 said (its line 432): `read_where` gives `None` only for a table that isn't there, and `key_stats` has already answered for a missing table, so only a table deleted between the two reads could reach it. |
