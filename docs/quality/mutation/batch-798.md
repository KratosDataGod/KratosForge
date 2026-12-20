# Mutation testing, batch 798

A targeted batch: it mutates only the lines of `onelake.py`, `publish.py` and `lakehouse.py` that #3817 (3861e78a0a, WR-828) last changed on `main`. WR-828: a job's table in a lakehouse without schemas went in `Tables/dbo/<table>`, a folder Fabric doesn't list. Now `onelake.lakehouse_table_ref` gives `Tables/<table>` there (and refuses any schema but `dbo`), `publish.resolve_target` asks Fabric whether the lakehouse has schemas (a failed lookup writes nothing), and the notebook's `lakehouse.py` uses the same function.

The modules were last scored as a whole:
- `onelake.py`, OneLake addressing and the Files area: batch 4 at **72.0%** before and **99.3%** after (point), and batch 595 at **82.7%** before and **99.3%** after (kinds all, 150 of 249), with 1 equivalent mutant. #3817 is the only commit on it since batch 595's `main` (26c78c04d).
- `publish.py`, which publishes a job's table to OneLake: batch 2 at **97.5%**, batch 209 at **100%**, and batch 658 at **88.7%** before and **98.0%** after (kinds all, 150 of 162), with 3 equivalent mutants. Since batch 658's `main` (aa25ca38e) four commits changed it: 5043659851 (#3749), 1c042cd5f6, c4b71696b7 and #3817.
- `lakehouse.py`, the attached lakehouse as notebook code sees it: batch 2 at **100%**, batch 205 (boundary) at **100%** after, and batch 653 at **59.3%** before and **96.7%** after (kinds all, 150 of 537), with 5 equivalent mutants. Since batch 653's `main` (aa25ca38e) five commits changed it, the last #3817.

No open fix on `main` touches these lines.

The run was at `main` a4096fea8 (2026-12-11), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so the plan held every mutant, and `--only` gave the mutants on #3817's lines (found with `git blame` at HEAD): 8 of 257 in `onelake.py` (14 lines), 7 of 173 in `publish.py` (23 lines) and 1 of 535 in `lakehouse.py` (2 lines). That is fewer than 150, so nothing was sampled. DuckDB was 1.5.6. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, except test_notebook's `test_notebook_reads_local_files_and_writes_tables`, which reads `examples/` and was left out with `--deselect`, as in batch 653.

The test sets were the earlier batches' sets, with the files #3817 changed (test_publish_edges, test_job_v_order, test_append_callers):
- `onelake.py`: batch 595's after set (test_onelake_writes, test_contract_onelake, test_paging, test_profile_paths, test_onelake_mutation, test_onelake_mutation_b, test_remote_replies_fuzz, test_table_uris, test_lost_replies, test_publish_edges, test_notice_retries, test_paging_complete), test_job_v_order and test_append_callers.
- `publish.py`: batch 658's after set (test_publish_edges, test_onelake_writes, test_lease_before_commit, test_table_leases, test_write_token, test_ea_write_integrity, test_publish_mutation, test_notebook_publish, test_publish_cooldown, test_job_v_order, test_publish_mutation_b) and test_append_callers.
- `lakehouse.py`: batch 653's first set (test_lakehouse_write_edges, test_notebook, test_onelake_writes, test_write_types, test_append_callers, test_lakehouse_boundary), test_lakehouse_mutation_b, test_publish_edges, test_job_v_order and test_spark_catalog_names.

One kill was run again by hand: `onelake.py` mutant 6 fails 5 tests in test_publish_edges. The one survivor was run again with `--only` and the new file for the "after" figure. The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, and it fails on the mutant it was written for.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `onelake.py` | the 14 files above | 8 of 257, on #3817's lines (8 + 0) | 8 / 0 | **100%** | 8/8 → 8/8 | none | 8 / 0 | **100%** | none |
| `publish.py` | the 12 files above (+ test_publish_mutation_c) | 7 of 173, on #3817's lines (7 + 0) | 6 / 1 | **85.7%** | 6/7 → 7/7 | none | 7 / 0 | **100%** | none |
| `lakehouse.py` | the 10 files above, 1 test deselected | 1 of 535, on #3817's line (1 + 0) | 1 / 0 | **100%** | 1/1 → 1/1 | none | 1 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **publish.py**:
  - When Fabric can't say whether a lakehouse has schemas, the refusal names the lakehouse (`LH_Sales`), and says "the lakehouse" when the list gave it no name (line 104, `or` to `and`).
  - → `test_publish_mutation_c.py`.

### Left

None. No earlier reason is reused or withdrawn: the earlier batches' equivalent mutants are on other lines.
