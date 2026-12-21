# Mutation testing, batch 868

A targeted re-score of governance and safety controls merged this week, where a surviving mutant matters. This batch takes the mutants on the lines that two commits last changed:

- 05b2f998e (#4071, WR-454) in `meta/lineage_push.py`: an agent sends no run lineage while Group Policy may set this PC's lineage hosts but that list can't be read just now. Without the list, agent.toml's own list would apply alone, wider than the one IT may have fixed. This is `_hosts_unknown` and its check in `_send`.
- 48e73ade2 (#4051, WR-1090) in the new module `engines/databricks_read_only.py` and in `engines/databricks_sql.py`: a Databricks SQL session opened with `read_only` (the SQL page's "Runs on" picker) sends only statements that read. Each statement of a cell, and the one a Plan explains, is parsed with sqlglot and judged by its parsed root: queries, VALUES, SHOW, DESCRIBE and EXPLAIN pass, and everything else is refused by name before anything is sent. A query holding a write, SELECT ... INTO, a row lock, `http_request`, the Java-method calls and `secret` are refused too, and SQL sqlglot can't read is refused rather than guessed read-only. In `databricks_sql.py` this is the session's `read_only` flag, `_check_reads` and its calls in `execute` and `plan`, and the adapter passing the option on.

The modules' earlier pages: `meta/lineage_push.py` was last scored in batch 856 at **93.1%**, then **99.3%** (144 of 144, whole module), with 1 equivalent. `engines/databricks_sql.py` was last scored in batch 598 at **98.0%**, then **100%** (150 of 404). `engines/databricks_read_only.py` is new and no earlier page scores it.

The run was at `main` 80b411099 (2026-12-21), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 4 of `lineage_push.py`'s 148 mutants (13 lines), all 39 of `databricks_read_only.py`'s, and 3 of `databricks_sql.py`'s 414 (14 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No test was deselected.

The test sets: for `lineage_push.py`, #4071's file (test_lineage_agent_hosts_unknown) and batch 856's set (test_lineage_send_audit, test_lineage_agent_policy_hosts, test_lineage_push_it_hosts, test_lineage_push, test_lineage_push_hardening, test_meta_lineage_push_mutation_b). For `databricks_read_only.py`, #4051's file (test_databricks_read_only) and test_databricks_sql, whose stand-in workspace it uses. For `databricks_sql.py`, those two with test_databricks_sql_mutation and test_engines_databricks_sql_mutation_b. Mutant 0 (line 36, the logger check negated) was run again by hand on a mutated copy, and it fails `test_importing_the_check_alone_keeps_sqlglot_warnings_off_stderr`. The "after" run reran the 5 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it. The new file is `test_engines_databricks_read_only_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/lineage_push.py` | test_lineage_agent_hosts_unknown, test_lineage_send_audit, test_lineage_agent_policy_hosts, test_lineage_push_it_hosts, test_lineage_push, test_lineage_push_hardening, test_meta_lineage_push_mutation_b | 4 of 148, targeted (4 + 0) | 4 / 0 | **100%** | 4/4 → 4/4 | none | 4 / 0 | **100%** | none |
| `engines/databricks_read_only.py` | test_databricks_read_only, test_databricks_sql (+ test_engines_databricks_read_only_mutation_b) | 39 of 39, whole module (39 + 0) | 34 / 5 | **87.2%** | 34/39 → 38/39 | none | 38 / 1 | **97.4%** | 1 equivalent |
| `engines/databricks_sql.py` | test_databricks_read_only, test_databricks_sql, test_databricks_sql_mutation, test_engines_databricks_sql_mutation_b | 3 of 414, targeted (3 + 0) | 3 / 0 | **100%** | 3/3 → 3/3 | none | 3 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- `engines/databricks_read_only.py`:
  - Line 36, `if not _sqlglot_log.handlers` negated. sqlglot warns, quoting the statement, when it reads one as a bare command (SHOW, OPTIMIZE). The module gives sqlglot's logger a handler that drops it; without one, Python prints the warning to stderr, which the shell keeps in sidecar.log. In the test process other modules had already given the logger a handler, so the existing stderr test couldn't see the difference. The new test imports the check alone in a fresh interpreter and checks that the quoted text never reaches stderr.
  - Line 52, `_first_word`'s `if word` negated, and `group(1)` to `group(0)`. A refused statement is named by its first word as written. The existing tests only checked that the name appeared somewhere in the message, and sqlglot's class names (`TruncateTable`, `LoadData`) hold the word. The new tests check that TRUNCATE and LOAD DATA are named TRUNCATE and LOAD, and that a statement with spaces and a line break before it is named without them.
  - Line 77, the quoted unreadable statement cut at 60 characters, to 61. The new test checks the whole message for a statement longer than that.
  - → `test_engines_databricks_read_only_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines/databricks_read_only.py` | 79 | `raise Unsupported("The statement has no SQL to run.")` removed | Equivalent: `sqlglot.parse_one` raises ParseError rather than return None (in 30.23 and 30.27), so the check never sees None. Empty text, `;` and a lone comment are refused as unreadable instead. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
