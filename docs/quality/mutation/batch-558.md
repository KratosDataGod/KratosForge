# Mutation testing, batch 558

A re-score of `replay.py`, the failure replay bundles: a zip with the code of the cells up to the one that failed, the inputs as they were read (each table's Delta version, each file's hash), the error with secrets removed, and, when asked for, a sample of each table. It also reads a bundle back, with its name and size checks, and gives the replay verdicts. It was last scored in batch 94 at **97.3%** (kinds all, 150 of 203, with 4 equivalent). Since batch 94's `main` (7be2906d5, 2026-11-18), one commit changed it: bcadc4976 (#3312, backups, samples, CSV export and redaction: stricter checks), which reads a sample in batches and refuses one that unpacks past the size limit. The module grew from 203 to 254 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 254 mutants, so a sample of 150 was run (144 point, 6 boundary). The test set was batch 94's (test_replay, test_replay_edges, test_prove_service_mutation and test_replay_mutation), plus the three fuzz files #3312 added that read bundles: test_more_readers_fuzz, test_uncovered_readers_fuzz and test_redaction_fuzz. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run gave the one non-equivalent survivor with the new file first; it fails on it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `replay.py` | batch 94's set, test_more_readers_fuzz, test_uncovered_readers_fuzz, test_redaction_fuzz (+ test_replay_mutation_b) | 150 of 254 (144 + 6) | 147 / 3 | **98.0%** | 142/144 → 142/144 | 5/6 → 6/6 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **replay.py**:
  - A sample whose rows unpack to exactly the size limit, read in batches, is still read. One byte under, it is refused as more than a sample. The sample is a repeated string, so its footer counts far less than it unpacks to, and only the check while reading sees it.
  - → `test_replay_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `replay.py` | 94 | the hash read size from `1 << 20` to `1 << 21` | Equivalent: the chunk size doesn't change the hash (as batch 94 said, then line 93). |
| `replay.py` | 215 | `indent=1` to `indent=0` for bundle.json | Equivalent: only the layout of the text changes; it reads back as the same bundle (as batch 94 said, then line 214). |

Batch 94's other two equivalent mutants (`missing_ok=True` when an exclusive write fails, and the version of a bundle with none) weren't in this sample.
