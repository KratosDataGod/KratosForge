# Licensing audit, risks and decisions

## Licensing and IP audit (2026-12-11)

| Item | Finding | Action |
|---|---|---|
| Repository licence | Apache-2.0, copyright KratosBI LLC (LICENSE, NOTICE) | Selling builds and services is allowed. Anyone may also build the source without the entitlement checks, so revenue must come from signed licences, services, content and support, not secrecy of code |
| Contributions | Inbound under Apache-2.0 section 5, no CLA | Fine for selling. Any future move of some code to a non-open licence needs legal advice and possibly contributor agreements |
| Third-party packages | Permissive (MIT, BSD, Apache, ISC, some file-level MPL-2.0) per the supply-chain inventory | A new GPL or AGPL dependency is a blocker to raise. Commercial code adds no dependency |
| Microsoft ODBC driver and VC++ runtime | Shipped with the app; end-user terms draft for counsel (docs/end-user-terms.md); ODBC redistribution already on legal hold (PB-024) | Paid editions must not change that hold without counsel |
| Product and exam names | Uses Microsoft, Fabric, Power BI, Databricks and Snowflake names and certification codes | Counsel to review trademark use in edition names, marketing and paid training. Practice questions must stay original |
| End-user terms | Draft only | Paid editions need final terms, refund and privacy policy before any sale |

## Risk and dependency register

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | A gate blocks work people already do | Medium | High | Community Preview default; Commercial Mode refused in code without approval; always_available capabilities; tests |
| R2 | Existing free enterprise features become paid and upset early users | High | High | Product owner decision on grandfathering before Commercial Mode (D4) |
| R3 | Open-source build with checks removed | High | Medium | Value in signed licences, content, updates and support; don't fight forks |
| R4 | Signing key leaks | Low | High | Key never in the app or repo; held by the licence service or offline |
| R5 | Licence service outage blocks paying users | Medium | High | Cached entitlements, 30-day offline grace, never block running work |
| R6 | Selling experimental features | Medium | High | Readiness classes; sellable only with evidence for 15 criteria |
| R7 | Customer data reaches commercial services | Low | High | No network code in the package; licence calls carry no workload data |
| R8 | Savings claims overstated in value reports | Medium | High | Reuse the deterministic Savings Intelligence ledger; estimated, observed and realized kept apart |
| R9 | Two asset manifests | Medium | Medium | Marketplace fields go into the Forge Blocks manifest only |
| R10 | Registry drifts from the inventory | Medium | Medium | Tests fail on any unmapped or double-mapped FEAT- id and on status disagreement |

## Decisions for the product owner

| # | Decision | Recommendation |
|---|---|---|
| D1 | What Academy Plus sells, now that training is free | Decided 2026-12-11: completion certificates and coaching sessions |
| D2 | Approve the Phase 2 screens mockup (My KratosForge, comparison) | Approved 2026-12-11, built as Preview, with an always-available View as switcher |
| D3 | Payment and licence provider | Direction approved 2026-12-11: merchant of record plus signed licence files. Design and sandbox only; which provider, and any account or spend, still needs the product owner's go |
| D4 | Grandfathering: do current users keep Enterprise-mapped features free when Commercial Mode starts? | Direction approved 2026-12-11: yes, for a defined period. The length is decided before Commercial Mode |
| D5 | Founding Forger terms (renewal discount length) | Decide before any sale |
| D6 | Legal review of trademarks, end-user terms, refunds | Before Phase 3 |
| D7 | Commercial Mode activation | Not before D3 to D6 |
