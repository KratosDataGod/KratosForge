# Licence issuer hosting (WR-1240)

Status: a proposal for the product owner's decision. Nothing is created until he approves. Free limits
were read from each provider's own pricing page on 2026-12-27; check them again before signing up.

## What the issuer does

A small service outside the desktop app:

1. Receives Paddle sandbox webhooks (transaction completed, subscription updated or cancelled,
   refunds) and checks Paddle's `Paddle-Signature` header (HMAC-SHA256 over `ts:raw body`).
2. Signs a licence document (`kratosforge-licence@1`, Ed25519) for that order, the same format the app
   verifies offline (WR-913).
3. Hands it out by order reference: the person downloads it, or the app fetches it.

The Ed25519 signing key and the Paddle webhook secret live only in the host's secret store. They are
never in this repository, a build, or the desktop app. The app holds the public key only.

Expected sandbox volume is a few hundred requests a month: far inside every free limit below.

## Options

| | Azure Functions, Flex Consumption | AWS Lambda | Cloudflare Workers, Free |
|---|---|---|---|
| Free allowance | 250,000 executions and 100,000 GB-s a month per subscription | 1 million requests and 400,000 GB-seconds a month | 100,000 requests a day, 10 ms CPU per invocation |
| Idle cost | Scales to zero; no free grant if always-ready instances are turned on (keep them off) | None | None |
| Secret store | Azure Key Vault (billed per 10,000 operations) | Systems Manager Parameter Store or Secrets Manager | Worker secrets (encrypted, hidden after they are set) |
| Other pieces | A storage account for host metadata and deployment (billed by usage) | A function URL for the webhook | Workers KV for idempotency: 100,000 reads and 1,000 writes a day, 1 GB stored |
| Language | Python 3.10 to 3.15, the same as the engine | Python | JavaScript first; Python Workers have no `cryptography` package, so the signer would be rewritten |
| Fit | Microsoft-aligned, like the rest of KratosForge; issuer code is Python and tested in this repo | Neutral | Truly $0 for this volume, but a second language |

Notes:

- The older Azure Functions Consumption plan (1 million executions, 400,000 GB-s free) is legacy:
  Linux Consumption retires on 30 September 2028, and Microsoft recommends Flex Consumption for new
  apps. It is not proposed.
- Azure and AWS both ask for a payment card at sign-up even when usage stays in the free allowance.
  Azure's storage account and Key Vault are billed by usage (cents a month at sandbox volume). The
  pricing page doesn't list Key Vault's per-operation price, so use the Azure pricing calculator for the
  exact figure.

## Recommendation

Azure Functions on the Flex Consumption plan, Python, with the signing key and webhook secret in Azure
Key Vault, always-ready instances off. It keeps the issuer in the engine's language, so the issuer core
(webhook check, idempotency, signing) is the same tested Python code as WR-1241. It also sits with the
Microsoft stack KratosForge already serves. The cost at sandbox volume is the storage account and Key
Vault operations, expected to be cents a month.

If the requirement is strictly $0 with no payment card, choose Cloudflare Workers Free. The trade-off is
porting the signer to JavaScript and using KV for idempotency.

## What the product owner approves on the card

- The host (recommended: Azure Functions Flex Consumption in his own subscription).
- That small usage-based charges (storage, Key Vault) are acceptable, or choose Cloudflare for $0.
- Nothing goes live: Paddle sandbox only. A live Paddle account, live keys and published prices each
  need a new decision.

## Before the issuer takes live payments

The sandbox issuer is fine as it stands. These must be done before it is pointed at a live Paddle account:

- `GET /api/licence/{txn}` takes no sign-in, so a transaction id works as a bearer credential for that one licence file. Keep transaction ids private (they appear only on the buyer's receipt), and put a rate limit in front of the route (Azure Front Door or API Management) before production.
- Pin exact package versions in `deploy/issuer/requirements.txt`, with hashes.
- Add `"type": "licence"` inside the signed licence payload on both the issue and verify sides, as certificates already do, in the same change that ships the production public key.

Sources: [Azure Functions pricing](https://azure.microsoft.com/en-us/pricing/details/functions/),
[Flex Consumption plan](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan),
[Consumption plan (legacy)](https://learn.microsoft.com/en-us/azure/azure-functions/consumption-plan),
[AWS Lambda pricing](https://aws.amazon.com/lambda/pricing/),
[Cloudflare Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/),
[Workers secrets](https://developers.cloudflare.com/workers/configuration/secrets/),
[Paddle webhook signatures](https://developer.paddle.com/webhooks/about/signature-verification/).
