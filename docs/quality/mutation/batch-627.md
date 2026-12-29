# Mutation testing, batch 627

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Snowflake stages, file formats, COPY INTO, PUT and GET checked on this PC (`snowflake_loading_validate.py`, SF-009).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 960 of 960 mutants ran (937 point + 23 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_snowflake_loading_validate, about 5 s a session. It is the only test file that imports the module; parity.py only names it. No file in the set reads `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used.

Five mutants timed out at the tool's 120 s limit in the "before" run. Each was run again on its own with the same test file and a 600 s limit (a small wrapper sets `mutate.TIMEOUT`; the tool is unchanged). Every one of them failed a test inside that limit, so they count as killed, not as hangs. The "after" run used the same wrapper with a 900 s limit, and none of its mutants timed out. A container restart cut the first try short, so it was run again from the start. That run left two mutants that two more tests then killed, in a last run of those two alone.

Before the "after" run, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `snowflake_loading_validate.py` | test_snowflake_loading_validate (+ test_snowflake_loading_validate_mutation) | 960 of 960 (937 + 23) | 877 / 83 | **91.4%** | 866/937 → 929/937 | 11/23 → 20/23 | 949 / 11 | **98.9%** | 11 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **snowflake_loading_validate.py**:
  - SQL of 1,000,001 characters isn't read and says "1,000,000"; SQL of exactly 1,000,000 is read.
  - Hiding secrets: a secret name as the first word, a bare word with no equals sign, a stray word after the value, two spaces before the hidden rest, a value before a last `NAME =`, a value that is itself a secret's name, the longer of two overlapping secrets removed first, quoted names past the 50-name cap, and the rest after a name with no single value removed from a property too.
  - A SAS token is cut from an address once, and the text keeps the address.
  - Errors that a mutant could drop: an unclosed or unbracketed `FILES`, a `FORMAT_NAME` with more after the name or an unclosed quote, a quoted stage reference that can't be read, a stage name of four parts, a copy group given twice, a second `PARTITION BY` (also with a comment between the two words), a whole number in quotes, an S3 `ENCRYPTION` with no `TYPE`.
  - `ALTER STAGE` isn't read as a `CREATE`, and `OR REPLACE` and `OR ALTER` are flags only when written.
  - The AWS key-pair and `AWS_TOKEN` rules are for S3 only, and all three temporary keys together pass; an S3 `MASTER_KEY` with no type is `AWS_CSE`; the credentials property hides secret keys only.
  - Known Azure hosts get no host warning; an unknown scheme gets no cloud rules; a stage whose CREATE stopped early isn't taken as external by a PUT.
  - `stage_key` is set for a named stage only, on a COPY and a PUT; `HEADER` is a property only when given; `PARTITION BY` keeps every token, and a column named `partition` is read.
  - No load or unload warning on a file format definition or on options that fit the COPY's direction; no `TRUNCATECOLUMNS` finding for `ENFORCE_LENGTH` alone; no `FILE_EXTENSION` warning for `SINGLE` without one.
  - A qualified stage name finds a stage created by its last part; a COPY before its stage takes the type of the file format the stage names, and gets no type when that format isn't in the set; a stage created twice gets one warning.
  - Edge values pass: a 20-character delimiter, `PARALLEL` 1 and 99, `SKIP_FILE_1`, 1,000 files.
  - A statement too nested to read keeps the S3-compatible caution as a warning.
  - → `test_snowflake_loading_validate_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `snowflake_loading_validate.py` | 926 | `_whole`'s `return n` → `return None` | Equivalent: no caller uses `_whole`'s return value; only its findings count. |
| `snowflake_loading_validate.py` | 832 | `_format_type`'s `return ""` → `return None` | Equivalent: both callers only test the result for truth, and `""` and `None` are both false. |
| `snowflake_loading_validate.py` | 183 | `_StageRef`'s `frozen=True` → `False` | Equivalent: no code assigns to a `_StageRef` field, hashes one or puts one in a set. |
| `snowflake_loading_validate.py` | 989 | a COPY's `info.external = True` → `False` | Equivalent: `external` is read only from a CREATE STAGE's info (the PUT and GET check); a COPY's info is never looked up as a stage. |
| `snowflake_loading_validate.py` | 1380 | `_format_of`'s bool-or-string choice negated | Equivalent: options taken from a resolved file format are read only by their text and by whether the key is there, never by their kind. |
| `snowflake_loading_validate.py` | 1380 | the same choice's `in` → `not in` | Equivalent, for the same reason. |
| `snowflake_loading_validate.py` | 1102 | `m.group(1)` → `m.group(0)` for the ON_ERROR mode | Equivalent: the pattern is matched with `fullmatch`, so when the first group matched, it is the whole text. |
| `snowflake_loading_validate.py` | 909 | `spec[1:]` → `spec[0:]` | Equivalent: `spec[0]` is the lowercase marker `"str"`, and the value it is compared with is upper case, so it never matches. |
| `snowflake_loading_validate.py` | 1371 | `where > n` → `where >= n` in `_format_ref` | Equivalent: `where` is a CREATE FILE FORMAT's place and `n` another statement's, so they are never equal. |
| `snowflake_loading_validate.py` | 1340 | `where > n` → `where >= n` for a stage | Equivalent: `where` is a CREATE STAGE's place and `n` a COPY's, PUT's or GET's, so they are never equal. |
| `snowflake_loading_validate.py` | 708 | `not pair <= keys` → `not pair < keys` | Equivalent: this test runs only when `AWS_TOKEN` is in `keys`, so `keys` is never equal to the pair, and the two comparisons agree. |
