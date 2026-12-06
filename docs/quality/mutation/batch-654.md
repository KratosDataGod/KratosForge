# Mutation testing, batch 654

A re-score of `snowflake_sql_parity.py`, the list of Snowflake functions and statements checked on this PC: each case is a sample call with the value Snowflake's SQL reference documents, and `run()` says whether this PC gives the same value, another one, an error, or refuses it as Snowflake-only. Batch 18 first scored it (94.0% after), and batch 241 last scored it at **96.7%** (kinds all), with 5 equivalent mutants and no new tests. Since that run's `main` (ddc89182, 2026-11-20), nine commits changed it, most of them adding or changing cases: #3266 (functions marked Differs fixed, refused by name or kept with a reason), #3316 (upper-case result columns, TIMESTAMP_TZ writes, TYPEOF of zoned timestamps), #3331 (`$1`, `$2` and OBJECT_CONSTRUCT with a column named x), #3366 (mixed arrays, CURRENT_TIME(p) and three refusals), #3544 (WR-328), #3545 (WR-329), #3557 (WR-331: REDUCE, GET_IGNORE_CASE, MAP_INSERT, ARRAY_UNION_AGG, PARSE_URL), #3568 (WR-333: PARSE_IP and DECOMPRESS_*, with the Snowflake UDFs registered in `run()`) and #3575 (VARIANT values compared by value). The module grew from 646 to 744 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 744 mutants, so a sample of 150 was run. The test set was batch 241's: test_snowflake_sql_parity, test_snowflake_coverage_edges, test_snowflake_coverage and test_snowflake_sql_parity_mutation. There are no other `test_snowflake_sql_parity*` mutation, re-score or uncapped files on `main`. They first passed once on the unmutated copy. Four tests read `docs/`, so they were deselected, as in batch 241: `test_snowflake_sql_parity.py::test_the_docs_carry_the_table_and_say_no_account_was_used`, and `test_snowflake_coverage.py`'s `test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date` and `test_the_docs_link_the_list`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowflake_sql_parity.py` | test_snowflake_sql_parity, test_snowflake_coverage_edges, test_snowflake_coverage, test_snowflake_sql_parity_mutation | 150 of 744 (150 + 0) | 142 / 8 | **94.7%** | 142/150 → 142/150 | none | 142 / 8 | **94.7%** | 8 equivalent; no new tests needed |

No bugs were found. No new tests were needed: every survivor changes a case's sample data or expected value in a way no run can see.

### What the survivors were, and the tests that now kill them

None needed new tests.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `snowflake_sql_parity.py` | 1160, 1182, 1212 | the expected value of an "untranslated" case (INSERT FIRST `11` to `12`, CREATE TABLE LIKE `7` to `8`, TRUNCATE TABLE IF EXISTS `0` to `1`) | Equivalent, as batch 241 said (its lines 986, 989 and 1028): `run()` returns "untranslated" before it reads the expected value, and the docs table doesn't show it. |
| `snowflake_sql_parity.py` | 525 | HLL's sample `2` to `3` | Equivalent, as batches 18 and 241 said (their lines 405 and 487): there are still two distinct values. |
| `snowflake_sql_parity.py` | 511 (two) | COUNT_IF's sample `1, 2, 3` to `0, 2, 3` or `1, 2, 4` | Equivalent: two values are still greater than 1, so the answer stays 2. |
| `snowflake_sql_parity.py` | 512 | MEDIAN's sample `1, 2, 3, 4` to `1, 2, 3, 5` | Equivalent: the median of four values is the mean of the middle two, still 2.5. |
| `snowflake_sql_parity.py` | 557 | RATIO_TO_REPORT (null value)'s sample `300` to `301` | Equivalent: the query takes the NULL row first, whose ratio is NULL whatever the other value. |
