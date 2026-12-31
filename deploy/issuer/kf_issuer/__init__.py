"""KratosForge licence issuer (WR-1241): turns merchant events into signed licence documents.

This runs outside the desktop app, on a host the product owner approves (docs/product/commercial/
issuer-hosting.md). Nothing here is shipped in the app. The app only verifies the documents it signs
(sidecar/fabric_desktop/commercial/licence_file.py).

    paddle   Paddle Billing webhooks: signature check, event parsing, what each event means for a licence
    issuer   the issuer: idempotent on event id, order by occurred_at, sign documents on request
    store    the storage interface, with an in-memory store for tests
    routes   HTTP route handling (shape checks before any store read); function_app.py only wires it

Secrets (the Ed25519 signing key, the Paddle webhook secret, the subject salt) are passed in by the host
from its secret store. None is read from a file or environment variable here, and none is logged.
Sandbox only until the product owner approves going live.
"""
