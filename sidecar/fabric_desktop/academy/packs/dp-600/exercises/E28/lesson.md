# Authentication and privacy levels for three sources

Harbourline Logistics combines driver pay rates, depot targets and a public bank-holiday file in one dataflow to plan holiday cover. To stop a privacy error, the first draft set every source to None, turned on Fast Combine and signed in to everything with OAuth or a work account, and the two-hour nightly load now fails part way through.

## What you'll do

Record a privacy level and authentication method for each source, decide whether privacy levels may be ignored, and predict four folding directions.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- Privacy levels: Private for highly sensitive or confidential data, which can't fold into any other source, not even another Private one. Organizational data is visible to a trusted group and can fold into Private and Organizational sources, never Public ones. Public is for files, internet sources and workbook data that everyone can see; it can fold into other sources. None means no privacy settings and suits a controlled development environment only (privacy levels page).
- Ignore the Privacy levels and potentially improve performance (Fast Combine) is off by default. Turning it on could expose sensitive or confidential data; leave it off unless no source holds such data. It also doesn't carry over to semantic models published from Power BI Desktop (privacy levels page).
- In Manage connections and gateways, a cloud connection's authentication method is Basic, OAuth2 or Service Principal, and long-running queries might fail if they exceed the OAuth token's expiration. The privacy level is set on the same connection, under General (data source management page).
- A service that isn't authenticated is normally reached with Anonymous; an authentication method set for an address also applies to its sub-addresses (connector authentication page).

## Common mistakes

- Setting every source to None or turning on Fast Combine to make a privacy error go away: the error is Power Query protecting confidential data.
- Marking company-wide data Private 'to be safe': Private data can't fold anywhere, so combining it with other sources gets blocked or slower for no gain.
- Signing in to a public open-data file with a work account: it's an unauthenticated service, so Anonymous is enough.
- Using OAuth2 for a load that runs for hours: the token can expire while the query is still running.
- Reading the folding rules backwards: Organizational can fold into Private, but Private never folds into Organizational.

## What this run proves

- Your privacy level for each source matches what it holds, Fast Combine stays off, and each authentication method fits its source, as the privacy levels, connector authentication and data source management pages describe, checked against a model on this PC.
- You can predict which privacy levels may fold into which.

## What it doesn't prove

- That any connection is created, signed in or refreshed: nothing connects here.
- Gateway and personal gateway behaviour, and how a published semantic model treats these settings.
- Which authentication methods a particular connector offers beyond the ones named here.

## Sources

- [Set privacy levels (Power Query)](https://learn.microsoft.com/en-us/power-query/privacy-levels)
- [Connectors and authentication (Power Query)](https://learn.microsoft.com/en-us/power-query/connector-authentication)
- [Data source management (Fabric)](https://learn.microsoft.com/en-us/fabric/data-factory/data-source-management)
