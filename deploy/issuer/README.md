# KratosForge licence issuer (sandbox)

The issuer turns Paddle Billing events into signed licence documents (`kratosforge-licence@1`). The
desktop app verifies those documents offline (`sidecar/fabric_desktop/commercial/licence_file.py`). The
issuer is not part of the app and nothing here is shipped in it.

Status: **Paddle sandbox only.** Nothing is deployed. The host is a product owner decision
(`docs/product/commercial/issuer-hosting.md`). Going live, live keys and published prices each need
the product owner's approval.

- `kf_issuer/paddle.py`: `Paddle-Signature` check (HMAC-SHA256 over `ts:raw body`, 5-second
  tolerance, any matching `h1` during rotation), event parsing, and what each event means:
  `transaction.completed` issues, `subscription.canceled` ends, and an approved refund or chargeback
  revokes.
- `kf_issuer/issuer.py`: idempotent on `event_id`, ignores stale events by `occurred_at`, and answers
  409 (so Paddle retries) when a cancel or refund arrives before its purchase. `document()` signs a
  fresh document per fetch, which is how the app revalidates.
- `kf_issuer/store.py`: the storage interface and an in-memory store.

The host supplies the secrets from its own secret store: the Ed25519 signing key, the Paddle
notification secret (`pdl_ntfset_...`) and a subject salt. They are never in this repository, a build,
an environment file or a log. Records hold a pseudonymous subject, never an email address or name.

Tests: `sidecar/tests/test_issuer_paddle.py` (fake sandbox payloads; the issuer's documents are checked
with the app's own verifier).
