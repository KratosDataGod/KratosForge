# Mutation testing, batch 812

A first score of `deploy_regex.py`, the worker that runs one parameter.yml regex rule for the deployment preview (PB-041). `deploy_source` sends it the pattern, the ignore-case flag, the value and the files as JSON on stdin, in a separate process that is killed after its time limit, since Python's re can't be stopped once it starts. The worker replaces capture group 1 of each match with the value, literally, leaves a match whose group 1 didn't take part as it was, and writes the changed files back as JSON. The batch is targeted at this week's merged code: the module is new in 2b18d5b058 (#3838, WR-528), so every line is from that commit. It has no earlier pages. No other commit has changed it, and no open fix on `main` touches it.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` (`--cap 100000 --seed 7 --kinds all --only` with the targeted indexes, so the plan holds every mutant), on DuckDB 1.5.6 and Python 3.13. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 24 mutants (23 point, 1 boundary), all on the 44 lines from #3838, and all of them ran. The test set was test_deploy_source, the only file on `main` that drives the module (through `deploy_source._run_regex`, which starts the worker with `python -m fabric_desktop.deploy_regex`, so the mutated copy is the one run). It doesn't read `docs/`, `examples/` or `app/`, so nothing was left out. It first passed once on the unmutated copy. The "after" figure is from a run of the 8 survivors (`--only`) with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `deploy_regex.py` | test_deploy_source (+ test_deploy_regex_mutation_b) | 24 of 24, `--only` (23 + 1) | 16 / 8 | **66.7%** | 16/23 → 21/23 | 0/1 → 1/1 | 22 / 2 | **91.7%** | 2 equivalent |

No bugs were found in `deploy_regex.py`; one was found next to it in `deploy_source.py` (see the end of this page).

### What the survivors were, and the tests that now kill them

- **deploy_regex.py**:
  - Line 24, `m.start(1) < 0` to `< 1` and to `<= 0`. The tests never had group 1 start at the very start of a text. Now `(a)b` on `ab` gives `zb`.
  - Line 24, `m.start(1)` to `m.start(0)`, and line 25, the `return m.group(0)` dropped and `m.group(0)` to `m.group(1)`. The tests never had a match whose group 1 didn't take part. Now `k(v)?;` on `k;kv;` leaves `k;` as it was, replaces the `v`, and counts both matches.
  - Line 27, `m.end(1) - m.start(0)` to `+`. Every match in the tests started at 0. Now a test has matches that start later in the text, with text before and after group 1 inside them.
  - The new file also checks that files with no match are left out, that ignore-case is used, and that `main` reads the job on stdin and writes UTF-8 JSON on stdout.
  - → `test_deploy_regex_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `deploy_regex.py` | 21 | the flags `re.IGNORECASE if ignore_case else 0` to `else 1` | Equivalent on Python 3.13, where the run was: flag 1 is the old `re.TEMPLATE`, which no longer changes matching or warns. On Python 3.12, the Python the app ships, it raises a DeprecationWarning; the new test `test_ignore_case_and_no_flags` turns warnings into errors and so kills it there (checked by hand with the mutated function on 3.12). |
| `deploy_regex.py` | 40 | `json.dumps(..., ensure_ascii=False)` to `True` | Equivalent: `deploy_source` reads the answer with `json.loads`, which gives the same text for `\u` escapes as for UTF-8. The two differ only for a lone surrogate, which can't reach the worker: `deploy_source` encodes the job as UTF-8 first, and the files are read as UTF-8. |

While checking the line 40 mutant, a bug was found next to this module, in `deploy_source.py`: a parameter.yml value that spells a lone surrogate in YAML (`"\ud800"`) makes the preview stop with a raw `UnicodeEncodeError`, for a regex rule (the job can't be encoded for the worker) and for a literal one, instead of a finding on that rule. It isn't pinned with a test here; batches 808 and 810 cover `deploy_source.py`.
