# Commercialization backlog (WR-900 to WR-919)

Lane: Commercialization and product growth. Gates: a screen needs a mockup the product owner approves
first; anything that gates features, reads a licence or handles a key gets a Security read; any paid
service, payment provider or price needs the product owner's explicit approval.

| Id | Story | Phase | Priority | Depends on | Owner | Gate | State |
|---|---|---|---|---|---|---|---|
| WR-900 | Commercial catalog and feature registry over the inventory | 1 | P0 | - | Commercialization | Security read | Built (PR #3880) |
| WR-901 | Licence states (none, active, trial, grace, expired, revoked) | 1 | P0 | - | Commercialization | Security read | Built (PR #3880) |
| WR-902 | Entitlement interface and operating modes | 1 | P0 | WR-900, WR-901 | Commercialization | Security read | Built (PR #3880) |
| WR-903 | Program docs (this folder) | 1 | P0 | - | Commercialization | - | Built (PR #3880) |
| WR-904 | FEAT- rows for Academy, App Studio, FEA, Savings, semantic analysis, ranks | 1 | P1 | WR-900 | Product check | - | Built (PR #3899) |
| WR-905 | Read-only engine calls: status, View as, compare, owner matrix (development only) | 2 | P0 | WR-902 | Commercialization | Security read (inbound surface) | Built (Editions PR) |
| WR-906 | My KratosForge in Settings > Editions, with the always-available View as switcher | 2 | P0 | WR-905 | Commercialization | Mockup tap (approved 2026-12-11), UX copy | Built (Editions PR) |
| WR-907 | Compare editions, generated from the catalog | 2 | P1 | WR-905 | Commercialization | Mockup tap (approved 2026-12-11), UX copy | Built (Editions PR) |
| WR-908 | Subtle premium marks: a small edition tag beside a capability, one explanation panel, no pop-ups | 2 | P2 | WR-905 | Commercialization | Mockup tap, UX copy | Planned |
| WR-909 | Founding Forger profile badge (attribute, never a rank) | 2 | P2 | WR-906 | Mastery | Mockup tap, Chris art | Planned |
| WR-910 | Product owner matrix: feature x edition (read-only in Development Mode now; editing as a catalog diff later) | 2 | P1 | WR-905 | Commercialization | Mockup tap | Partly built (Editions PR) |
| WR-911 | Simulated trial and upgrade flow (Development Mode, no payments) | 2 | P2 | WR-906 | Commercialization | Mockup tap | Planned |
| WR-912 | Readiness evidence in release management (15 criteria per capability) | 2 | P1 | WR-900 | Release management | - | Report built (`commercial readiness`); evidence recording is release management's |
| WR-913 | Signed licence documents and offline activation (established library, public key only in app) | 3 | P1 | WR-902 | Commercialization | Security read, product owner go (design and sandbox, 2026-12-11) | Built (verification; no trusted key shipped) |
| WR-914 | Provider-independent billing boundary with a sandbox adapter | 3 | P1 | WR-913 | Commercialization | Product owner go on provider (Paddle sandbox, 2026-12-27) | Built (boundary + sandbox issuer; Paddle adapter is issuer-side, next) |
| WR-915 | Organization licences and seat assignment (Entra object ids, no tenant-wide consent) | 3 | P2 | WR-913 | Commercialization | Security read | Planned |
| WR-916 | Commercial analytics on opt-in telemetry (feature adoption by capability id) | 3 | P2 | WR-905 | Commercialization | Security read, privacy doc | Planned |
| WR-917 | Enterprise value report: estimated vs observed vs realized savings, customer assumptions, export | 4 | P1 | Savings Intelligence | Enterprise Savings Intelligence | Mockup tap | Planned |
| WR-918 | Marketplace fields in the Forge Blocks asset manifest (licence, price class, entitlement, integrity) | 5 | P3 | Forge Blocks manifest | Forge Blocks | Coordinate, no second manifest | Planned |
| WR-919 | Commercial management dashboard (actual vs forecast vs scenario), outside the app | 5 | P3 | WR-914, WR-916 | Commercialization | Product owner go | Planned |
| WR-1240 | Licence issuer hosting note: free-tier hosts compared, recommendation ([issuer-hosting.md](issuer-hosting.md)) | 3 | P1 | WR-913 | Commercialization | Product owner go on host | Proposed |
| WR-1241 | Paddle issuer adapter behind the billing boundary (webhook check, idempotent, refund and cancel), sandbox only | 3 | P1 | WR-914, WR-1240 | Commercialization | Paddle sandbox (approved 2026-12-27), Security read | Planned |

## Acceptance criteria per Phase 1 item

- WR-900: every FEAT- id maps to exactly one capability; ids are `family.area.capability`; families
  and editions are separate; prices are hypotheses; the catalog validates; matrix and comparison come
  from it. Tests: `sidecar/tests/test_commercial.py`.
- WR-901: each state is reachable and tested; naive times read as UTC; an expired licence falls back to
  Community; the summary carries no keys or tenant ids.
- WR-902: Community Preview allows every built capability under any licence; Development simulates
  every edition and is reachable only through the environment variable; Commercial is refused without
  recorded approval and never gates always_available capabilities.
- WR-903: architecture, modes, offline handling, privacy, readiness and operating guide documented.

## Coordination

- Forge Blocks (WR-850 lane) owns the asset manifest. Marketplace fields are proposed to that lane,
  not built as a second manifest.
- Enterprise Savings Intelligence and the Optimization engine own savings numbers. Value reports read
  them and never compute savings of their own.
- Product check owns the inventory (WR-904).
