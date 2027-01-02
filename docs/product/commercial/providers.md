# Payment, subscription and licence providers (evaluation)

Evaluation only. Nothing is signed up, bought or connected. Choosing a provider and opening any
account needs the product owner's approval. Fees change: re-check each provider's own pricing page
before deciding. Figures below were read on 2026-12-11.

## What KratosForge needs

Annual subscriptions for individuals and teams, enterprise invoices and negotiated contracts,
promotional and founding prices, trials, sales tax and VAT handled worldwide, refunds, customer
self-service, and a licence the desktop app can check offline. A small, self-funded team, so the
provider should carry tax and compliance work.

## Options

| | Paddle | Stripe Managed Payments | Lemon Squeezy | Stripe (Billing + Tax, not MoR) |
|---|---|---|---|---|
| Merchant of record (they file sales tax/VAT) | Yes | Yes | Yes | No: KratosBI registers and files |
| Published fee | 5% + $0.50 per transaction | Processing fee + 3.5% managed fee, + 0.7% Billing on subscriptions | 5% + $0.50 | About 2.9% + $0.30, + Tax and Billing fees |
| Enterprise invoices / contracts | Yes (invoicing) | Through Stripe Billing | Limited | Yes |
| Licence keys | Not built in (use a licence service) | Not built in | Built-in licence keys | Not built in |
| Lock-in | Medium | Medium | Medium; owned by Stripe since 2024, users being moved toward Managed Payments | Low to medium |

Licence service options, separate from payments: Keygen (offline licence files; a free Dev tier up to
100 active users; a free self-hosted Community Edition) or KratosForge's own signed licence files with
an established Ed25519 library. Either way the app verifies a signature with a public key; the
signing key stays off the desktop.

## Recommendation (for the product owner's decision)

1. A merchant of record, so KratosBI does not register for VAT and sales tax in many countries:
   Paddle or Stripe Managed Payments. Lemon Squeezy is not recommended for a new start because its
   users are being moved to Stripe Managed Payments.
2. Signed licence files issued after purchase, verified offline by the app (WR-913). Start with the
   free tier of a licence service or self-issued files; decide when volume is known.
3. Keep the billing boundary provider-independent (WR-914): the app only knows "licence document",
   never a provider's API.
4. Enterprise contracts of $15,000 and up can be invoiced directly at first; a provider is most useful
   for the $99 to $2,499 self-service editions.

## Decision and what is built (2026-12-27)

The product owner chose Paddle as merchant of record, starting with Paddle's free sandbox: no live
account, no charges and no published prices. Going live needs a new decision.

Built (WR-913, WR-914), provider-neutral:

- `commercial/licence_file.py` verifies a signed licence document offline: Ed25519 through the
  `cryptography` package, the signature over the exact payload bytes, strict payload fields checked
  against the catalog, and a refusal when the local clock is behind the signed time. The app ships no
  trusted key yet (`TRUSTED_KEYS` is empty), so no document is accepted in a customer build until an
  issuer key is approved and added in a reviewed PR.
- `commercial/billing.py` is the boundary: a `LicenceSource` returns a licence document and nothing
  else. The only source in the app is `SandboxIssuer`, whose key exists in memory only and whose
  `sandbox-` key ids are never accepted from the app's trusted keys.

Paddle sits behind that boundary on the issuer side: a Paddle sandbox webhook (transaction completed,
subscription updated or cancelled) leads an issuer service to sign a licence document, which the person
downloads or the app fetches by order reference. The Paddle adapter, its webhook secret and the
signing key live with the issuer, never in this repository or the desktop app. Hosting the issuer
service is a separate cost decision: see [issuer-hosting.md](issuer-hosting.md).

Sources: [Stripe Managed Payments pricing](https://support.stripe.com/questions/managed-payments-pricing),
[MoR comparison, Sept 2026](https://alexcloudstar.com/blog/merchant-of-record-indie-saas-2026/),
[Keygen pricing](https://keygen.sh/pricing).
