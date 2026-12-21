# Mutation testing, batch 718

This batch scores one module for the first time: `fabricapps/rayfin_project.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- Reading an existing Rayfin project into an App Studio app manifest (WR-771), without changing the folder. It reads `rayfin/rayfin.yml` and `rayfin-template.yml` as data only (no anchors, aliases, merge keys or repeated keys, at most 256 KB and 32 levels deep, only inside the folder). What a manifest can't hold, such as a secret, an unknown connector or a setting with an odd value, becomes a finding that names the file and setting, never the value (`fabricapps/rayfin_project.py`).

Its recent changes on `main` are #3654 (WR-771, the reader itself) and #3673 (App Studio opens, checks and dry-runs a Fabric App project). No earlier page scored it. The tests that cover it are test_fabricapps_import, test_fabricapps_readers_fuzz, test_fabricapps_preflight and test_fabricapps_service.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 172 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. Two tests in test_fabricapps_service read `app/ui` (`test_only_a_click_in_the_app_installs_or_signs_in` and `test_sign_in_wording_never_promises_safety`), which the tool's copy of `sidecar/` doesn't have, so they were left out with `--deselect`. The "after" figure is a run of the 33 survivors again (`--only`) with the new file added.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fabricapps/rayfin_project.py` | test_fabricapps_import, test_fabricapps_readers_fuzz, test_fabricapps_preflight, test_fabricapps_service (+ test_fabricapps_rayfin_project_mutation_b) | 150 of 172 (146 + 4) | 117 / 33 | **78.0%** | 117/146 → 143/146 | 0/4 → 4/4 | 147 / 3 | **98.0%** | 1 equivalent, 2 not reached |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A file of exactly 256,000 bytes is read, and one byte more is refused with "rayfin.yml is larger than 256 KB, so it wasn't read." The tests used a file far past the limit and didn't check the number in the message.
- Nesting of exactly 32 levels is read, and 33 is refused with "nested more than 32 levels deep." Forty empty lists side by side are not deep: only the start and end of a list or mapping change the depth.
- Each refusal's exact words: a repeated key, a key that isn't text and a merge key name their line (counted from 1) after "rayfin.yml: ", an anchor is refused without the label twice, and invalid YAML names the line near the problem, or no line when the reader gives none (a control character). The tests only matched a few words, so the line numbers and the label could change.
- A refusal in the template names the template once.
- A setting that isn't true or false is read as False, with its finding's exact text. The test used a setting where None and False look the same.
- A connectors section that isn't a list gives no sources and a finding. Without its `return`, the manifest got None and the check that follows refused the whole project.
- A folder name of 105 letters gives an id of 63 and a name of 100 characters, the longest allowed. A folder name with a letter outside a to z (`café`) gives the default id `fabric-app`.
- An unknown service is named in at most 40 characters.
- Exactly 20 redirect addresses (the most a manifest holds) give no finding.
- A template name that isn't text, or isn't an id, is left out.
- The built site's folder is kept up to 259 characters, and a path or folder of 260 is refused.
- These tests are in `test_fabricapps_rayfin_project_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `fabricapps/rayfin_project.py` | 37 | `construct_mapping(..., deep=False)` to `deep=True` | Equivalent: `deep` only says whether nested values are built at once or later in the same `yaml.load`; the data it returns is the same. |
| `fabricapps/rayfin_project.py` | 291 | the `raise` dropped, or `+` swapped, when the built manifest fails its own check | Not reached: every value is checked before it goes into the manifest, so the check never finds a problem. The code says so; it guards against a bug in this module. |
