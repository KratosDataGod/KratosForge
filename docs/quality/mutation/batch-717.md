# Mutation testing, batch 717

This batch scores one module for the first time: `appstudio/signin.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module is App Studio's AI provider tiles (WR-776). A key tile opens the provider's key page in a KratosForge window, and while it is open the engine watches the Windows clipboard for that provider's key shape only, checks a copied key with the provider, saves it to Credential Manager and clears the clipboard if nothing newer was copied. The Microsoft tile lists the Azure OpenAI and AI Foundry deployments the account can see through Azure Resource Manager, and the local tile asks Ollama on this PC. Its one commit is 7b3a5e67ab (#3675, provider tiles with in-app sign-in). Its tests are in `test_appstudio_ai.py`.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has 156 mutants, so a sample of 150 was run. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. One test reads `app/ui/`, which the tool's copy of `sidecar/` doesn't have, so it was left out with `--deselect`: `test_the_page_calls_each_method_after_a_click_and_never_sees_a_key`. The kills don't end in a streak of near-identical times. Nothing in the tests reaches a provider, Azure, Ollama or a real clipboard: sessions and the clipboard are stand-ins. The "after" figure is a run of the 48 survivors again (`--only`) with the new file added.

Most survivors were in code the old tests couldn't reach off Windows: `Clipboard.sequence` and `Clipboard.text` call Windows' clipboard functions through `ctypes.windll`. The new tests stand in for those functions (and for `ctypes.wstring_at`) with the platform set to `win32`, so they run on every OS and test what the module does with each answer. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `appstudio/signin.py` | test_appstudio_ai (1 deselected) (+ test_appstudio_signin_mutation_b) | 150 of 156 (144 + 6) | 102 / 48 | **68.0%** | 101/144 → 144/144 | 1/6 → 6/6 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The Windows clipboard (with its Windows calls stood in for):
  - The sequence number is Windows' own.
  - Only Unicode text (format 13) is read, and the clipboard is closed after.
  - With no Unicode text on it, the clipboard is never opened. One that won't open reads as empty and isn't closed.
  - No data, more than 1,026 bytes ((512 + 1) × 2), or a lock that fails each read as empty, and the clipboard is still closed.
  - Exactly 1,026 bytes is read, and the text is cut to 513 characters.
  - Clearing empties it and closes it, and does neither when it won't open.
- Key shapes: a key padded with spaces to 512 characters is looked at, and to 513 it isn't.
- Which tiles watch the clipboard: Claude, ChatGPT and Gemini do; Copilot, Mistral and the local tile don't. A ChatGPT key is found without a click.
- Watches: a watch ID is 16 hex digits. Watching lasts exactly ten minutes (600 seconds still watches, 601 has expired). A saved key stays saved after ten minutes. A window closed while its key is being checked answers "expired".
- The models offered are the tile's suggestions the key can use, in the tile's order, then the rest in the order seen.
- Ollama: it is asked with a 1-second connect and 2-second read time. An answer that isn't 200 gives no models even with a list. An answer of exactly 1,000,000 bytes is read, and one byte more isn't. At most 50 models are listed.
- Azure Resource Manager: a list stops at 50 entries by default, and follows at most 20 pages. A 401 asks for Reader, another status names it, and a reply that isn't JSON says so. An unreachable Azure names only the error's kind. At most 20 subscriptions are asked. Once 50 deployments are found no more accounts are asked.
- These tests are in `test_appstudio_signin_mutation_b.py`.

### Mutants left, and why

None.
