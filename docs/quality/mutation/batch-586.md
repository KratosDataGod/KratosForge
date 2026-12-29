# Mutation testing, batch 586

A re-score of `spark_strings.py`, Spark SQL's string functions on this PC: Java regular expressions translated to RE2 (or refused by name where the two differ), the empty-match checks, `regexp_extract`, `regexp_instr`, `locate`, `concat_ws`, `split_part`, and the casts that keep Spark's text and int types. It was last scored in batch 188 at **86.9%** before and **95.2%** after (kinds all, all 458 mutants, uncapped), with 21 equivalent mutants and 1 not killed, after batch 89. Since batch 188's `main` (ad1ac4cf8, 2026-11-18), three commits changed it: #3132 (`instr` and `locate` find a number, `concat_ws` of a map or struct refused by name), #3181 (regular expressions answer as Spark, Snowflake and T-SQL do, or stop by name: UTF-16 escapes, flags, named groups, possessive quantifiers, empty matches) and #3220 (nested concatenations with a NULL stay strings). The module grew from 458 to 687 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 687 mutants, so a sample of 150 was run. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 188's: test_spark_strings, test_spark_strings_mutation, test_spark_missing_functions, test_spark_function_names and test_spark_strings_uncapped, plus test_spark_strings_cov3, which is on `main` today. test_spark_strings's `test_what_still_differs_is_listed_in_the_compatibility_docs` reads `docs/` and was left out with `--deselect`. Much of #3181 is tested in other files, so 45 mutants survived this set. Five files on `main` that test the new code were then run on those 45 (in brackets in the table): test_spark_regex_dialect, test_snowflake_regex_refusals, test_regex_anchors, test_regex_flags_mutation_b and test_spark_instr_concat_ws. They killed 23. New tests were written for 16 of the other 22; the last 6 are equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each of the 16 kills was checked by hand: with the mutant in place, the new file fails.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_strings.py` | the 5 files of batch 188, test_spark_strings_cov3 (+ the 5 regex and instr files above, test_spark_strings_mutation_b) | 150 of 687 (141 + 9) | 105 / 45 | **70.0%** | 98/141 → 135/141 | 7/9 → 9/9 | 144 / 6 | **96.0%** | 6 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_strings.py**:
  - `regexp_instr` of a number column reads it as text, as Spark does (`regexp_instr(12345, '3')` is 3).
  - UTF-16 escapes: a `\u` pair right after a quantifier is one character; `􏰀` (the last high half) is U+10FC00; ``, just past the halves, is a character. Each half on its own (`\uD800`, `\uDBFF`, `\uDC00`, `\uDFFF`) is refused by name.
  - `regexp_replace` with a pattern that can match empty text after a match is refused: `\d*`, `^(?m)x*` (the m flag lets `^` match after a line break), `^a*|b*` (a `|` outside a group), `\bx*`.
  - A repeated anchor (`^*`, `$*`) runs, matching empty text at every position: RE2 can't read the pattern without its anchors, so the check leaves it alone.
  - `$` after a negated class is an anchor: `regexp_extract_all('ab', '[^a]*$', 0)` is refused on DuckDB 1.x.
  - Two concatenations with a NULL in one query are both text.
  - → `test_spark_strings_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_strings.py` | 434 | `_around`'s `return new` to `return None` | Equivalent, as batch 188 said (line 306 then): only `locate` reads it, and without it the inner call is cast instead, with the same `int`. |
| `spark_strings.py` | 217 | `c == "?" and quantified` to `or` | Equivalent in effect, as batch 188 said (line 196 then): escapes, classes, groups and repeats are handled before this line, and any other character is written as it is on both paths. It differs only for a quantifier right after another one (`a**+`), which Java and RE2 both refuse, so both stop. |
| `spark_strings.py` | 302 | `start = 0` to `1` in `_empty_matches` | Equivalent: `start` is only read inside a class, and each `[` sets it first. |
| `spark_strings.py` | 653 | `isinstance(child, exp.Null)` negated | Equivalent: every child in `nulls` is a NULL or a cast of one, so the mutant casts the casts again and leaves a bare NULL. The concatenation is NULL either way, and its outermost one is cast to text. |
| `spark_strings.py` | 651 | `isinstance(c, (Cast, TryCast)) and ...` to `or` | Equivalent: any cast argument then counts as a NULL one, so a concatenation already of text is cast to text once more. As batch 188 found for lines 457 and 459, the values and types are the same. |
| `spark_strings.py` | 185 | `flags.group(0) != ":"` to `group(1)` | Equivalent: `group(1)` (the flags turned on) is letters only, so `(?:` now takes the flags branch, which writes `(?:` as the other path does, and neither counts a group. Checked by hand on `(?:a)+` and `(?:a)?(b)`. |

Batch 188's other equivalent mutants and its one "not killed" mutant weren't in this sample.
