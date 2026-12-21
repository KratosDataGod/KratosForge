# Mutation testing, batch 628

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Snowflake tasks, streams and dynamic tables checked on this PC (`snowflake_objects_validate.py`, SF-008).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 794 of 794 mutants ran (770 point + 24 boundary). `main` 542d5a41b (2026-12-05) hasn't changed the module since. Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_snowflake_objects_validate and test_snowflake_loading_validate, about 8 s a session. The second is there because `snowflake_loading_validate.py` reuses this module's token cursor, name rules, statement splitter and `Result`, and that file tests them through it. No file in the set reads `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used.

Nine mutants timed out at the tool's 120 s limit in the "before" run. Each was run again on its own with the same test files and a 600 s limit (a small wrapper sets `mutate.TIMEOUT`; the tool is unchanged), and each failed a test after about 300 s, when the test suite's own per-test limit (in `tests/conftest.py`) stopped the looping test. So they count as killed, not as hangs.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. One mutant there, `word == "COPY" and cur.accept("COPY", "GRANTS")` → `or`, loops for ever on a stream with `COPY GRANTS` after its source. Its run failed after about 308 s, when the test suite's own per-test limit (300 s, in `tests/conftest.py`) stopped the looping test, so it counts as killed. No other mutant's run came near a limit.

Before the "after" run, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowflake_objects_validate.py` | test_snowflake_objects_validate, test_snowflake_loading_validate (+ test_snowflake_objects_validate_mutation) | 794 of 794 (770 + 24) | 695 / 99 | **87.5%** | 682/770 → 753/770 | 13/24 → 24/24 | 777 / 17 | **97.9%** | 17 equivalent |

## Bugs found

- **A task with more than 64 words before its AS has its Scripting block split.** `_split` keeps a `BEGIN ... END` block after a task's `AS` in one piece, but it looks for that `AS` only among a statement's first 64 words (tokens). A CREATE TASK with many properties, so that `AS` is the 65th token or later, has its block cut at the semicolons inside it: the task gets the block's first statement as its body, and the rest come back as separate "other" statements with errors. The mutant `depth == 0 and len(words) < 64` → `or` showed it. There is no issue id yet, so the test asserts today's behaviour, with a comment, and the lead has been told. It is not fixed here.

  **Fixed on main by #3687** (after this batch was scored): a long CREATE TASK header now keeps its scripting block in one statement. The pinning test became `test_a_task_with_more_than_64_words_before_its_as_keeps_its_scripting_block` and asserts one task. The score above is for main aa25ca38e.

### What the survivors were, and the tests that now kill them

- **snowflake_objects_validate.py**:
  - `ALTER TASK` isn't read as a CREATE; `OR ALTER` and `OR REPLACE` are flags only when written.
  - A clone has options only when something follows its source; a task has `WHEN` only when given; `COPY GRANTS` on a stream (before or after `ON`) and on a dynamic table, a dynamic table's `CLUSTER BY`, `COMMENT`, column list and a property in brackets, read by sqlglot, are kept as they are.
  - A dynamic table read from tokens: `REFRESH USING` ends it with no `AS`, and one with no `AS` needs one; `IMMUTABLE` without `WHERE` is an unknown property.
  - The statement splitter: a string reading `as` isn't the task's `AS`; `BEGIN` after `AS` is a block only in a CREATE TASK; a `CASE` inside a block keeps it whole; a block after another statement stays whole; `BEGIN` at the very end and `BEGIN TRANSACTION` are read; the 64-word edge (the bug above).
  - Names: a number isn't a name; every part is held to 255 characters, and 255 is allowed; a name's last part resolves like Snowflake.
  - Cron: field ranges and `L` only where allowed, names across a whole range, low and high values, a high-to-low range warns and an even one doesn't, `names` in a message only for fields that take them, `USING CRON` with no fields, and time zones checked against the known ones.
  - Numbers and intervals: a number in quotes isn't a whole number; `TASK_AUTO_RETRY_ATTEMPTS` 0 and 30 pass; `TARGET_COMPLETION_INTERVAL` takes its edges in seconds, minutes and hours; `TARGET_LAG` is counted in seconds for each unit.
  - Task graphs: a qualified predecessor finds a task by its last part; a cycle is named in the order found, a root that leads into a cycle isn't in it, eleven tasks are named as ten and one more, ten are all named, and a task after itself is named once; two finalizers are named by the first one's `FINALIZE`; a root-only option on a child names it a child; 100 predecessors, 100 children and a 1,000-task graph pass.
  - A result's findings come back as plain data, and a `Finding` is a fixed, hashable value; a bad `REFRESH_MODE` lists the modes with "or".
  - → `test_snowflake_objects_validate_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `snowflake_objects_validate.py` | 206 | `_Cursor.accept`'s `return False` → `return None` | Equivalent: every caller tests the result for truth only. |
| `snowflake_objects_validate.py` | 310 | `_tags`'s `return False` → `return None` | Equivalent: every caller tests the result for truth only. |
| `snowflake_objects_validate.py` | 435 | `_clone`'s `return False` → `return None` | Equivalent: every caller tests the result for truth only. |
| `snowflake_objects_validate.py` | 194 | `_Cursor.word`'s `return ""` → `return None` | Equivalent: every caller compares the result with a non-empty word, looks it up in a tuple or set, or tests it for truth, so `""` and `None` act the same. |
| `snowflake_objects_validate.py` | 142 | `_Name`'s `frozen=True` → `False` | Equivalent: no code assigns to a `_Name` field, hashes one or puts one in a set. |
| `snowflake_objects_validate.py` | 160 | `_Val`'s `frozen=True` → `False` | Equivalent: no code assigns to a `_Val` field, hashes one or puts one in a set. |
| `snowflake_objects_validate.py` | 632 | `lru_cache(maxsize=1)` → `maxsize=0` on `_zones` | Equivalent: without the cache the same time zones are read again each time; only the speed changes. |
| `snowflake_objects_validate.py` | 150, 157 | `zip(..., strict=True)` → `strict=False` in `_Name.key` and `str(_Name)` | Equivalent: a name's parts and their quoted flags are always built together, one for one. |
| `snowflake_objects_validate.py` | 614, 622 | `zip(..., strict=True)` → `strict=False` over the cron fields | Equivalent: both zips pair exactly five fields with the five field specs. |
| `snowflake_objects_validate.py` | 984 | `zip(..., strict=True)` → `strict=False` over a task's AFTER | Equivalent: `after_keys` and `AFTER` are built from the same list of names. |
| `snowflake_objects_validate.py` | 1050 | a finished task's state 2 → 3 | Equivalent: the state is only compared with 1 and with `None`, and 2 and 3 are neither. |
| `snowflake_objects_validate.py` | 667 | `values[0] is not None` → `values[1] is not None` | Equivalent: a field with a missing value has already returned with an error, so both values are never `None` here. |
| `snowflake_objects_validate.py` | 667 | `values[1] is not None` → `values[0] is not None` | Equivalent, for the same reason. |
| `snowflake_objects_validate.py` | 752 | stream sources tried longest first → shortest first | Equivalent: each source starts with a different word, so no source can match the start of another. |
| `snowflake_objects_validate.py` | 336 | `words[:5][0]` → `words[:6][0]` | Equivalent: both are the statement's first word. |
