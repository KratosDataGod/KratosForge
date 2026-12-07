# Mutation testing, batch 730

This batch scores one module for the first time: `appstudio_ai_service.py`. It ran with `--kinds all`; the module has no `<` or `>` comparison, so it has no boundary mutants.
- App Studio's AI connections (Preview, WR-776): the provider tiles, how each signs in and whether the organization's policy allows it, watching for the key the person copies in a tile's sign-in window, checking it with the provider and keeping it in Windows Credential Manager, listing the Azure OpenAI deployments the signed-in account can see, and saving the connection a tile made, with the key by reference only (`appstudio_ai_service.py`).

Its only change on `main` is #3675 (WR-776, connecting an AI from provider tiles with in-app sign-in), which is also the commit of this run. No earlier page scored it. The test that covers it is test_appstudio_ai. Providers, Credential Manager and Azure are stand-ins there; nothing reaches a provider.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 53 mutants, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. One test reads `app/ui` (`test_the_page_calls_each_method_after_a_click_and_never_sees_a_key`), which the tool's copy of `sidecar/` doesn't have, so it was left out with `--deselect`. The "after" figure is a run of the 15 survivors again (`--only`) with the new file added.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `appstudio_ai_service.py` | test_appstudio_ai (+ test_appstudio_ai_service_mutation_b) | 53 of 53 (53 + 0) | 38 / 15 | **71.7%** | 38/53 → 52/53 | none | 52 / 1 | **98.1%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Each tile lists only its own connections: a key tile only those of its provider that use its own key reference, the Microsoft tile every Azure OpenAI connection that uses the sign-in, and a tile with none an empty list. An Anthropic connection the person made with another key isn't listed under the Claude tile. The tests had only one connection, so the filter's `and`, `or`, `==` and `!=` could each change.
- A tile is allowed only when the policy allows its provider, and no tile is allowed when the policy turns model connections off.
- Connecting a tile doesn't take over another connection of the same provider with another name; it is kept with its own model.
- A tile's connection is saved as the default unless the call says not to.
- A key check gives the models the tile offers from what the provider listed, checked with the copied key at the tile's own key reference. Without its `return`, nothing was handed back.
- A watch is polled without reading the clipboard unless asked, its answer is handed back, and it is stopped by its id.
- An unknown tile can't be connected ("Choose one of the AI tiles."), and listing Azure deployments while signed out asks for the Microsoft sign-in, instead of failing later on a missing value.
- These tests are in `test_appstudio_ai_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `appstudio_ai_service.py` | 84 | the endpoint for the policy check `... or ""` to `... and ""` when a key watch starts | Equivalent: each key tile's provider has an endpoint, so the mutant only makes it empty, and the policy reads a connection's endpoint only for Azure OpenAI and OpenAI-compatible connections, which no key tile is. |
