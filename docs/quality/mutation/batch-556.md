# Mutation testing, batch 556

A re-score of `dbutils_local.py`, Databricks `dbutils` for notebooks on this PC: `fs`, widgets, secrets, task values and the notebook context. It was last scored in batch 83 at **97.5%** (kinds all, 118 of 118 mutants, 1 of them a boundary mutant), with 3 equivalent mutants. Since batch 83's `main` 70da27aad, four commits changed it: 266bade15 (product data check), 7c957d804 (dbutils answers as the Databricks reference documents; output and logs redact secret values), cc5b679a1 (a crashed kernel leaves no process behind) and b1b02c44b (Unity Catalog volumes on this PC, which added the `/Volumes` paths in `dbutils.fs`). It grew from 118 to 231 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 231 mutants, so a sample of 150 was run. The test set was batch 83's: test_dbutils, test_dbutils_parity, test_sql_cell_widgets, test_databricks_notebook_helpers_mutation and test_dbutils_local_mutation, plus test_dbutils_local_cov4, which is on `main` today. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. Most of the new volume code is tested in test_databricks_volumes, which isn't in that set; it was added to the "after" run.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `dbutils_local.py` | test_dbutils, test_dbutils_parity, test_sql_cell_widgets, test_databricks_notebook_helpers_mutation, test_dbutils_local_mutation, test_dbutils_local_cov4 (+ test_databricks_volumes, test_dbutils_local_mutation_b) | 150 of 231 (147 + 3) | 131 / 19 | **87.3%** | 129/147 → 144/147 | 2/3 → 3/3 | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **dbutils_local.py**:
  - `rm` and `mv` refuse the volume itself by name, and `mv` refuses a folder in a volume that holds a link.
  - A file in a volume is given to notebookutils as the `file:` path of its file on this PC, also when it comes as a keyword (`dir=`).
  - A keyword path is checked like a path: `mkdirs(dir="/mnt/raw")` is refused.
  - A file and a folder in a volume list back as `dbfs:/Volumes/...` paths, the folder's ending in `/`.
  - A copy onto a file that exists goes to that file, not inside it; a copy onto a folder goes inside it.
  - `head` with 1 byte notes the cut; with 0 bytes it lists nothing and notes nothing.
  - `put` and `cp` don't overwrite or recurse by default.
  - A task value of 48 KiB as JSON is set, and one byte more is refused.
  - → `test_dbutils_local_mutation_b.py`.

### Left

| Module | Line | Mutant | Why |
| --- | --- | --- | --- |
| `dbutils_local.py` | 148 | `is_folder`'s `return False` → `None` for a path that isn't there | Equivalent: its only caller, `into`, tests it for truth. |
| `dbutils_local.py` | 182 | default `recurse=False` to `True` in `fs.mv` | Equivalent, as batch 83 said (line 76 then): `recurse` is not used, because folders move whole. |
| `dbutils_local.py` | 470 | default `precise=False` to `True` in `data.summarize` | Equivalent, as batch 83 said (line 292 then): `precise` is not used. |
