# Mutation testing, batch 634

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The Unity Catalog browser, engine side: catalogs, schemas, tables, volumes, a table's columns and a volume's top-level files, read with GETs only (`engines/databricks_catalog.py`, DBX-002).

The run was at `main` 7b3a5e67ab (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 174 of 174 mutants ran (165 point + 9 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_databricks_catalog and test_databricks_catalog_rpc, about 2 s a session. They are the only test files that use the module; engines_service.py imports it inside its catalog calls, and test_databricks_catalog_rpc calls those. Their requests go to fakes of the Unity Catalog API, so nothing reaches a workspace. They don't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used.

During the "before" run the kernel stopped a process for lack of memory. So every mutant that run counted as killed was run again. All of them were killed again except one, mutant 74 (line 116, `i += 1` → `i += 0` in `split_name`), which timed out at 120 s. That mutant loops forever and adds a character to a list on each pass, so it fills memory. It was run again on its own with a 900 s limit and a 3 GB memory cap, so it couldn't take memory from other processes. There it was killed in 16 s: `test_no_non_get_request_is_ever_sent` failed with a MemoryError raised in `split_name`. It is counted as killed in the "before" figures. No other mutant timed out.

The "after" runs used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. The first left 3 mutants. More tests then killed two of them in a second run of those two alone. Before each run, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_catalog.py` | test_databricks_catalog, test_databricks_catalog_rpc (+ test_databricks_catalog_mutation) | 174 of 174 (165 + 9) | 145 / 29 | **83.3%** | 140/165 → 164/165 | 5/9 → 9/9 | 173 / 1 | **99.4%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/databricks_catalog.py**:
  - A name of exactly 255 characters is allowed. `split_name` refuses a name that isn't text, and a backtick that isn't closed. A checked full name can't be changed.
  - A cap of 1 is allowed. Under a large cap, each list asks for no more than its API allows (1,000 catalogs or schemas, 10,000 volumes).
  - Replies of the wrong shape each say so: a page whose items aren't a list names that list, as do a table's columns and a volume's files. A value of the wrong type is described in general words, without the exception's own text.
  - Each way a read fails says whether the person is signed in, and a failed sign-in isn't ok. A read that worked is signed in and not cut, with no note. A table's columns are never cut.
  - A table's and a volume's location keep 2,000 characters, and are cut after that.
  - A volume asks for 200 files and shows 200. Exactly 200 files, with no next page, are the whole top.
  - A file with no name is named by the last part of its path. An empty file's size is 0, not blank. A volume the reply doesn't name is named as it was asked for.
  - The first millisecond after the epoch is a time.
  - → `test_databricks_catalog_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines/databricks_catalog.py` | 69 | `range(0x20)` → `range(0x21)` in the characters a name can't hold | Equivalent: the extra character, 0x20, is the space, which is already in the set by name. |
