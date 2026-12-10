# Mutation testing, batch 710

A re-score of `localdata/discovery.py`, finding the tables in a local folder: which files are data and in which format, Delta and Hive-partitioned folders, files of one table split into parts, what is left out, and the limit on how many files are looked at. It was first scored in batch 4 at **79.6%** before and **95.8%** after (point mutants, 142 of 142, 6 equivalent left). Batch 37's boundary-only re-score left it at **88.9%** (8 of 9, 1 equivalent), and batch 244 scored it with `--kinds all` at **95.3%** (150 of 151, 7 equivalent left, no new tests needed). Since batch 244's `main` (ddc89182, 2026-11-20), one commit changed it: fb6e1a338 (#3443, Windows hardening rounds 7 and 8), after which a folder that can't be opened because its path is too long for Windows says so. It grew from 151 to 152 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 152 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batch 244's: test_local_data, test_local_data_discovery_edges, test_localdata_discovery_mutation, test_boundary_mutation_2, test_local_data_engine_more_edges, test_localdata_projects_mutation, test_file_reader_fuzz and test_local_data_projects_fuzz. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/discovery.py` | test_local_data, test_local_data_discovery_edges, test_localdata_discovery_mutation, test_boundary_mutation_2, test_local_data_engine_more_edges, test_localdata_projects_mutation, test_file_reader_fuzz, test_local_data_projects_fuzz | 150 of 152 (141 + 9) | 143 / 7 | **95.3%** | no change needed | no change needed | 143 / 7 | **95.3%** | 7 equivalent |

No bugs were found. No new tests were needed: the seven mutants left are the ones batch 244 explained, two lines lower now because of the new import. The new message for a path too long for Windows is killed by the set as it is.

### What the survivors were, and the tests that now kill them

None: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `localdata/discovery.py` | 41 | `"excel": 4` to `5` in `PRECEDENCE` | Equivalent, as batch 244 said: only the order of the values is used, and excel is still last. |
| `localdata/discovery.py` | 92, 93 | `size: int = 0` and `files: int = 0` to `1` in `Found` | Equivalent, as batch 244 said: both places that make a `Found` pass `size` and `files`. |
| `localdata/discovery.py` | 126 | suffixes tried shortest first (`reverse=False`) | Equivalent, as batch 244 said: no suffix in `FORMATS` ends with another one (checked again on the 16 suffixes today), so at most one can match a name. |
| `localdata/discovery.py` | 175 | `len(names) >= 1` to `>= 0` | Equivalent, as batch 244 said: `formats` holds one format only when at least one name was added with it. |
| `localdata/discovery.py` | 175 | `formats <= {...}` to `formats < {...}` | Equivalent, as batches 37 and 244 said: `formats` holds exactly one format there. |
| `localdata/discovery.py` | 269 | `(None, False)` to `(None, True)` for a folder that isn't a dataset | Equivalent, as batch 244 said: with no kind, `hive` is never read. |
