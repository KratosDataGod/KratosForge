"""KratosForge commercial foundation (WR-900..903, docs/product/commercial/README.md).

Three pure parts, with no disk writes, no network and no UI:

    catalog       product families, editions, plans and the commercial feature registry (catalog.json),
                  loaded and validated; the feature-to-edition matrix and edition comparison come from it
    licence       a licence's state at a moment: active, trial, grace, expired, revoked or none
    entitlements  the one place that answers "may this person use this capability?", keeping apart
                  entitlement (licensed), availability (built), and platform compatibility

The app runs in Community Preview mode: every capability that exists stays usable, whatever the
licence says, and the answer only reports what an edition would include. Commercial Mode is refused
until the product owner approves it (catalog.json commercial_mode_approval).
"""
