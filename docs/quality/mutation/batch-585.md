# Mutation testing, batch 585

A re-score of `integrations/registry.py`, the capability registry for external tools (the MCP server and the local API): each capability's schema checks, the call itself with its limits, approvals and cancel, and the audit line every call writes, with the execution it is about. Batch 25 first scored it at **70.0%** (point mutants, 150 of 235, 100% after). Batch 167 scored its boundary mutants last, at **100%** (3 of 3). The MCP server hardening page (`mcp-server-hardening.md`) scored it again at **85.3%** (150 of 256, 100% after). Since batch 167's `main` (4ddd3662, 2026-11-18), five commits changed it: 5a7a9d960 (multi-client isolation, framing fuzz, #3057), 4632d9080 (the red main test, the audit execution id, every tool's limits, #3071), e4d92dca3 (the AI docs' examples as tests, #3087), e740fae3b (hostile arguments, output leaks, an audit line for every call, #3175) and 887f36297 (audit lines match what the client saw, idle HTTP sessions close, #3419). No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 258 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 167's (test_integrations_registry, _registry_edges, _registry_mutation) with the hardening page's (_registry_mutation2, _mcp, _permissions, _http, _audit). None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The longest streak of kills had no run of near-equal times at the end, and the one survivor was checked by hand.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `integrations/registry.py` | test_integrations_registry, _registry_edges, _registry_mutation, _registry_mutation2, _mcp, _permissions, _http, _audit | 150 of 258 (148 + 2) | 149 / 1 | **99.3%** | 148/148 → 148/148 | 1/2 → 1/2 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found. No new tests were needed.

### What the survivors were, and the tests that now kill them

- **integrations/registry.py**: the one survivor is equivalent (below), so no new tests were needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `integrations/registry.py` | 168 | `{"kind", "state", "title"} <= set(result)` to `<` in `_is_execution_record` | Equivalent, as the MCP server hardening page said: the record must also have an `"id"`, so the three keys are always a proper subset. |

**Main changed after this run (2026-12-03):** #3574, #3491 changed `integrations/registry.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
