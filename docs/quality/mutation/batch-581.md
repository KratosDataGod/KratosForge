# Mutation testing, batch 581

A re-score of `integrations/http_server.py`, the local API and MCP over HTTP: its guard (loopback, the same Windows account, Host, Origin, size, token and rate checks), the per-tool rate limiter and the audit lines for refused requests, the routes, the OpenAPI document, the uvicorn settings, and `serve`, which starts it and follows the app's process. Batch 26 scored it at **71.3%** (point mutants, sampled), then **96.0%** with 4 equivalent mutants and 2 not tested, and batch 165 scored its 6 boundary mutants at **66.7%**, then **100%**. Since batch 165's `main` (4ddd3662, 2026-11-18), seven commits changed it: 5a7a9d960 (#3057, multi-client isolation and framing fuzz), e740fae3b (#3175, hostile arguments, output leaks, an audit line for every call), b63404899 (#3319, error copy names the setting and what IT can do), f51bf8d59 (#3342, the caller's address from the socket only), 09588638d (#3235, the per-client maps stay bounded), 887f36297 (#3419, idle HTTP sessions close after 5 minutes) and 9a9b6aa21 (#3456, half-close after a 400 for a bad head). The module grew from 227 to 308 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 308 mutants, so a sample of 150 was run (146 point, 4 boundary). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The first run was stopped by the session's time limit after 82 of the 150; the other 68 were run with `--only`, from the same commit and with the same files, and the two runs are added together below.

The test set was batch 26's: test_integrations_http, test_integrations_http_guard, test_integrations_extensions, test_integrations_audit, test_integrations_peer, test_integrations_resources, test_integrations_conformance, test_cli_local_commands and test_integrations_http_mutation, plus test_integrations_http_boundary from batch 165 and test_integrations_http_mutation2, which is on `main` today. `test_integrations_conformance.py::test_capability_ids_in_docs_are_real` reads `docs/`, so it was deselected, as in batch 165. Most of the new code is tested in other files on `main` (the hardening, soak, fuzz and multi-client files), so 17 mutants survived this set. For the "after" figure the 17 ran again with test_integrations_http_hardening (in brackets in the table), which killed 1 (the 500 handler), and the new tests.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `integrations/http_server.py` | the 9 files of batch 26, test_integrations_http_boundary, test_integrations_http_mutation2 (+ test_integrations_http_hardening, test_integrations_http_server_mutation_b) | 150 of 308 (146 + 4) | 133 / 17 | **88.7%** | 130/146 → 142/146 | 3/4 → 4/4 | 146 / 4 | **97.3%** | 3 equivalent, 1 timing only |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **integrations/http_server.py**:
  - The rate limiter lets go of full buckets only once it holds more than 256 tools (`PRUNE_AT`): at 256 nothing goes, at 257 a prune keeps only the buckets not yet full. After a prune that kept many, the next waits until the map is past twice what was kept.
  - A prune keeps a bucket that hasn't filled up yet: half a token back after 0.8 seconds at 0.5 a second is still below the burst. The time since the last request is `now - last`, times the rate.
  - A prune of refused requests keeps each one still inside its window.
  - Only a parent id of 0 or below means "no parent to follow". Id 1 is asked about like any other.
  - When the organization turned the local API off, `serve` names the setting it turned off: `integrations` when it turned off all integrations, `integrations_http` when only the local API.
  - uvicorn never takes the caller's address from proxy headers (`proxy_headers=False`), so the app it loads isn't wrapped in `ProxyHeadersMiddleware`.
  - An unexpected failure in a route is the API's JSON 500, not Starlette's plain text: already tested in test_integrations_http_hardening.
  - → `test_integrations_http_server_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `integrations/http_server.py` | 78 | default status 500 → 501 | Equivalent, as batch 26 said (line 68 then): an `IntegrationError` can only have a known code, and every known code is in the table. |
| `integrations/http_server.py` | 165 | `("", 0)` → `("", 1)` for a request with no client | Equivalent, as batch 26 said (line 139 then): a request with no client is refused either way. |
| `integrations/http_server.py` | 410 | `abandon_on_cancel=True` → `False` | Timing only, as batch 26 said (line 313 then): it changes how soon a call whose client hung up stops waiting for its thread. |
| `integrations/http_server.py` | 613 | the parent watcher sleeps 0 s, not 1 s | Equivalent in behaviour, as batch 26 said (line 478 then): it only checks the parent more often. |
