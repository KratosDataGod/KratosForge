# KratosForge commercial foundation

Status: Phase 1 (WR-900 to WR-903) and Phase 2 screens (WR-905 to WR-907, Preview), Community Preview.
Nothing is gated, priced or sold.

This folder is the home of KratosForge's commercialization work: product families, editions, the
commercial feature registry, entitlements, licensing, readiness and the plan for what comes next.

| File | What it holds |
|---|---|
| [README.md](README.md) | Strategy, architecture, modes, offline and privacy rules, operating guide |
| [backlog.md](backlog.md) | Implementation stories WR-904 onward, with dependencies and gates |
| [providers.md](providers.md) | Payment, subscription and licence provider evaluation |
| [risks.md](risks.md) | Licensing audit, risk and dependency register, decisions for the product owner |

## 1. Principles

- Learning is free. All Academy training, labs and practice exams belong to the Community edition.
- Revenue comes from value, never from taking away what people already use.
- One codebase. Editions are data, not forks.
- Local-first. Licensing never needs a constant connection and never sees customer data.
- A person's own work is always theirs: no licence state deletes, encrypts or locks it.
- Nothing commercial switches on without the product owner's explicit approval.

## 2. What exists today (evidence)

[`docs/product/FEATURE_INVENTORY.json`](../FEATURE_INVENTORY.json) is the evidence-based inventory
of 144 capabilities (FEAT- ids), each with source, tests and verification level. It stays the
evidence source. The commercial registry does not copy it: each commercial capability lists the
FEAT- ids that implement it, and a test fails when a FEAT- id is unmapped or mapped twice.

Built capabilities the inventory does not list yet (Academy packs, App Studio, Fabric Excellence
Assessment, Savings Intelligence, semantic model analysis, ranks and mastery) are in the registry
with their source paths as evidence. Adding FEAT- rows for them is a Product check follow-up
(WR-904).

What the audit found already supports commercialization:

| Existing piece | Commercial use |
|---|---|
| Feature inventory and product backlog (`docs/product/`) | Evidence for readiness and the registry |
| Preview tags (`app/ui/features.js` PREVIEW_FEATURES) and `show_preview` | Readiness labels in the app |
| App settings and IT policy file (`app_settings.py`) | Where an organization licence setting would live (policy wins) |
| Opt-in telemetry, off by default (`telemetry.py`) | Base for privacy-safe adoption analytics |
| Profile, ranks and mastery | Founding Forger recognition, as an attribute |
| Academy packs, exams and readiness | The free acquisition engine |
| Savings Intelligence, Optimization engine, FEA | Enterprise value reporting (deterministic, never invented savings) |
| Central platform (one KratosForge workspace per organization) | Customer-owned operational data |
| Organizations and guest sign-in (`organizations.py`) | Organization identity without new app registrations |

No licensing, entitlement, billing or edition code existed before this work.

## 3. Product families and editions

Families say what a capability does. Editions say what a customer is entitled to use. They are
modeled separately in [`catalog.json`](../../../sidecar/fabric_desktop/commercial/catalog.json).

Families: Platform (shared foundation, every edition), Academy, Professional, Enterprise,
Marketplace, Partner Program.

Editions (every price is a hypothesis, `price.status: "hypothesis"`):

| Edition | Proposed annual price | Audience |
|---|---:|---|
| Community | Free | Everyone |
| Academy Plus | $99 | Learners: completion certificates and coaching (training stays free) |
| Professional | $299 | Individual data professionals |
| Team | $2,499 for 10 users | Teams and consultancies |
| Enterprise | $15,000 to $100,000+ | Organizations |

Plans sit on top of editions: Founding Professional ($199 first year, 100 members), Founding
Enterprise ($10,000 first year, 5 organizations), a 14-day Professional trial, and educational,
nonprofit and partner licences. Founding Forger is a membership attribute, never a rank.

Print the full feature-to-edition matrix:

```
cd sidecar
python -m fabric_desktop.commercial matrix
python -m fabric_desktop.commercial check     # validate the catalog
```

The matrix started from the product owner's Product Edition Manager concept (2026-12-11), with
one change he asked for: training is part of the free edition.

Two changes from the persona audit (PF-23, 2026-12-27). First, a capability at Concept is in no edition:
it lists where it is meant to go under `planned_editions`, and Compare shows it apart as planned.
Second, Workspace assessment (FEA) moved from Enterprise to Team and up, so Team has a built reason
to buy. Academy Plus has nothing out of Experimental of its own yet: completion certificates are built as
Experimental (WR-1242, Academy > Portfolio) until their signing service is set up, and coaching is a
concept. It is a known gap until then.

## 4. The feature registry

Each capability in `catalog.json` has a stable id (`family.area.capability`, for example
`enterprise.capacity.f64_elimination`) and: name, description, family, category, platforms,
status (implemented, partial, planned), readiness class, editions (or planned_editions for a concept), always_available, inventory
FEAT- ids, source paths, dependencies, owning lane, value proposition, docs, optional trial days and
usage limits, and readiness evidence.

`catalog.validate` refuses, among other things: an unknown family or edition, a duplicate id, a
price that is not a hypothesis, a planned capability claiming Preview, an always_available
capability missing from any edition, a concept in an edition, and a sellable readiness class without evidence.

## 5. Entitlement architecture

```
           +--------------------+      +-------------------+
 app/UI -->| Entitlements.check |<-----| catalog.json       |  families, editions, features
           |  (one interface)   |      +-------------------+
           |                    |<-----| Licence (state)    |  none/active/trial/grace/expired/revoked
           +--------------------+      +-------------------+
                    |
                    v
   Decision: allowed, entitled, available, compatible, included_in, code, reason
```

Five concerns stay apart:

1. Authentication: who the person is (`auth.py`, unchanged).
2. Authorization: what Fabric, Databricks or Snowflake lets them reach. Always the platform's own
   permissions. A KratosForge licence never grants any.
3. Entitlement: whether the edition or a feature entitlement includes the capability.
4. Availability: whether the capability is built.
5. Compatibility: whether the chosen platform supports it.

Nothing outside `commercial/entitlements.py` compares edition names. Unknown feature ids are allowed
in preview (a missing registry row can never break existing work) and refused in Commercial Mode
(a typo can't open a paid capability).

## 6. Operating modes

| Mode | How it is reached | What it does |
|---|---|---|
| Community Preview | Default (`operating_mode` in catalog.json) | Every built capability stays usable. Decisions only report what an edition would include |
| Development | `FABRIC_DESKTOP_COMMERCIAL_DEV=1` environment variable only | Same as preview, plus simulation of any edition, licence state or date |
| Commercial | `operating_mode: "commercial"` with a recorded `commercial_mode_approval` | Paid capabilities need an entitlement. Refused in code without the approval |

Development overrides are not a production bypass: settings and policy can't turn them on, and
Commercial Mode ignores them. Even in Commercial Mode, always_available capabilities (the app, sign-in,
security, support, the person's own work and exports, opt-in telemetry) are never gated.

## 6a. View as (always available)

Settings > Editions has a View as switcher listing every edition and every plan (founding, trial,
educational, nonprofit, partner). It shows what that edition or plan includes and what it doesn't. It
works in every mode, Commercial Mode included, because people will always want to see what each licence
type gives them (product owner, 2026-12-11).

View as never grants or removes anything. It reads the catalog only (`entitlements.view_as`), returns
`grants_access: false`, and creates no licence or decision. It is separate from Development Mode, which
simulates real decisions for developers and is off in customer builds.

## 7. Licence states, offline use and outages

| State | Meaning | Effect |
|---|---|---|
| none | No licence | Community |
| active / trial | Within term | The licence's edition |
| grace | Past its end, or 30 days without an online check, and inside the grace period (30 days default) | Everything keeps working, with a renewal or reconnect note |
| expired | Past grace | Falls back to Community. Nothing is deleted or locked |
| revoked | Withdrawn by the issuer | Falls back to Community |

Licence documents (WR-913, built):

- A licence document is signed with Ed25519 through an established library (`cryptography`). No custom
  cryptography. The app holds public keys only; the private signing key never reaches the desktop. No
  trusted key ships until the issuer is approved, so today every document reads `untrusted_key` and the
  edition is Community (which, in Community Preview, blocks nothing).
- `last_validated` comes only from the signed `validated_at`, capped at now. A local clock more than 10
  minutes behind the signed time, or behind the latest signed time already accepted (the caller's
  high-water mark), is refused as a clock rollback. The 30-day offline window counts from the signed
  time, so winding the clock back can't extend a licence.
- Offline activation by file works the same way: `python -m fabric_desktop.commercial licence verify
  FILE` checks a document without a network. `licence sandbox [EDITION]` walks a simulated sale through
  the billing boundary with an in-memory key.
- A validation outage means grace, never a block. A licence check never interrupts a running notebook,
  pipeline or job: it is read at start-up and at capability entry only.

The billing boundary (WR-914, built) is described in [providers.md](providers.md): the app knows only
"licence document", never a payment provider.

## 8. Privacy and data separation

- The commercial package imports no network or file-writing code (a test checks).
- Licensing services, when they exist, receive only: licence key or file id, an install id, app
  version and edition. Never datasets, credentials, notebooks, SQL, names of tables or workspaces, or
  business logic.
- Commercial licensing data (who bought what) is kept apart from customer-owned operational data,
  which stays in the customer's own KratosForge workspace and lakehouse.
- Commercial analytics builds on the existing opt-in telemetry: off by default, counts by method name
  only, no parameters or data.
- Activation never needs tenant-wide administrator consent or a new app registration.

## 9. Commercial readiness

Classes: Concept, Experimental, Community Preview, Public Preview, Commercially Ready, Enterprise
Ready, Deprecated. Only the two Ready classes are sellable, and the catalog refuses them unless the
capability has evidence for all fifteen criteria (functional completeness, reliability, performance,
security, privacy, accessibility, documentation, installation, upgrade, licensing compatibility,
supportability, platform compatibility, automated tests, customer value, known limitations).

Today no capability is Commercially Ready. Initial classes come from the inventory: planned is
Concept; partial or Preview-tagged is Community Preview; built and not Preview-tagged is Public
Preview. Release management adds the readiness evidence (WR-912).

`python -m fabric_desktop.commercial readiness` reports, for every capability, which criteria have
recorded evidence (`readiness_evidence` in `catalog.json`, one note per criterion) and which are still
missing. Add a capability id for one capability's detail, or `--json` for the whole report. Beside each
missing criterion it shows a signal where the inventory or catalog suggests evidence may already exist
(tests and docs listed in the inventory, listed limitations, verification, platforms, the value
statement). A signal only points: it is never counted as evidence, never changes a class and never
gates anything. Only recorded evidence, added in a reviewed PR, can make a capability sellable.

## 10. Product owner operating guide

- Change packaging: edit `catalog.json` (editions on a feature, prices, trials), bump
  `catalog_version`, run `python -m fabric_desktop.commercial check` and the tests, open a PR. Git
  history is the audit trail and the rollback (revert the PR).
- Approve a price: change its `price.status` and add `"approved"` to `PRICE_STATUSES` in
  `catalog.py` in the same reviewed PR.
- Turn on Commercial Mode: only by the product owner's explicit decision, recorded in
  `commercial_mode_approval` with `approved_by`, `approved_at` (ISO date) and `decision_ref`. A missing,
  empty or placeholder value keeps Commercial Mode refused.
- The production product-management console and signing keys never ship in the desktop app.
