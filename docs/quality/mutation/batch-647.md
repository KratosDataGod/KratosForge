# Mutation testing, batch 647

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Your recent Snowflake queries: the signed-in user's own query history read through the SQL API on an approved warehouse, bounded, with each query's text and error cut and Snowflake's credential parameters removed (`engines/snowflake_history.py`, SF-005).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 158 of 158 mutants ran (148 point + 10 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_snowflake_history, test_snowflake_screens_rpc and test_fail_closed_actions, about 6 s a session. Their Snowflake is a fake of the documented SQL API. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used. Three kills, picked at random (34, 130 and 9), were run again by hand without `-x`, and each failed real tests.

Three mutants' runs timed out in the "before" run, each one a loop that never ends:
- line 126, `_past_gap` with its condition negated, gives back the position it was given, so `_closed` never gets past a comment;
- line 136, `text.startswith(("/*", "--"), at)` negated, sends every other character to `_past_gap`, which doesn't move;
- line 140, `at += 1` → `at += 0`, never moves.

Each was run again on its own with a 1,200 s limit, and there the suite's own 300 s limit for one test failed the test that hung (about 304 s each), so all three count as killed. In the "after" run they timed out again (the old tests that hang run first), and were run again the same way with the new tests, and each hung the same way and was killed by the 300 s limit.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/snowflake_history.py` | test_snowflake_history, test_snowflake_screens_rpc, test_fail_closed_actions (+ test_snowflake_history_mutation) | 158 of 158 (148 + 10) | 123 / 35 | **77.8%** | 119/148 → 146/148 | 4/10 → 7/10 | 153 / 5 | **96.8%** | 5 equivalent |

The "before" and "after" kills include the three timeouts, checked as above.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/snowflake_history.py**:
  - The limits have their documented values: a day and 100 queries by default, at most 167 hours and 1,000 queries, 500 characters of text by default and at most 2,000, 4,000 read and the last 256 dropped at Snowflake's cut, a 60 s statement followed for 90 s, and errors cut at 300 characters.
  - Each bound itself is allowed (1 hour, 1 query, 1 character; 167, 1,000 and 2,000), and one past each is refused, 0 characters included, before anything is sent.
  - A text exactly as long as asked isn't marked cut. The answer names the account.
  - Each short field is cut at its own length (query id 64, status 40, type 60, error code 12, warehouse size 40), and a time that can't be read is shown as text, cut at 40.
  - A TIMESTAMP_TZ's offset after the space is ignored.
  - Spaces and comments are passed over, a bracket closes at its own close with brackets inside, and a bracket in a literal doesn't count.
  - Where a value ends: a literal written after a literal is part of it, but not after a bare word, a bracket or a call; with nothing there, it ends where it starts.
  - A bare credential value goes even where generic redaction misses it (`SET pw = bareVal9`). A credential name with nothing after it is left as it is. A call inside a call is removed whole.
  - → `test_snowflake_history_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines/snowflake_history.py` | 67 | `value is None or value == ""` → `and` | Equivalent: `None` and `""` then fall through to the fallback, where `Decimal` can't read them and `_text(value, 40)` gives `""` for both, the same answer. |
| `engines/snowflake_history.py` | 101 | `sorted(..., reverse=True)` → `reverse=False` | Equivalent: the order of the names only changes which alternative is tried first. The name must start and end at a word's edges (the lookbehind and the lookahead), so every order matches the same span, and only the match's end is used. |
| `engines/snowflake_history.py` | 149 | `quoted.end() > at` → `>=` (boundary) | Equivalent: every branch of `_LIT` starts with a quote character, so a match is never empty and its end is always past `at`. |
| `engines/snowflake_history.py` | 134 | `quoted.end() > at` → `>=` (boundary) | Equivalent, for the same reason. |
| `engines/snowflake_history.py` | 174 | `quoted.end() > after` → `>=` (boundary) | Equivalent, for the same reason. |
