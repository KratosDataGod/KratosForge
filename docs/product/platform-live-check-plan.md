# Central platform live check: dry-run plan (PB-052)

PB-052 asks for a live check of setup, join, key issue, requests and domain import on a non-production
tenant before anyone moves real keys. This page is the plan for that run. It lists what has already
been proved with Fabric faked, what only a tenant can show, and the order of the live run.

The live run itself needs Chris's go on its own decision card. It runs only in the test workspace
`kf_tenant_test`, never in production.

## What the dry run proves

`sidecar/tests/test_platform_dry_run.py` runs the five steps through the app's own code: `Service`,
`central/setup.py` and `core.py`. Two PCs share one fake tenant. The central team's admin is also a
Fabric administrator. The team member has no admin role anywhere.

- **Fabric's REST API** is an in-memory tenant. It refuses an item definition the way Fabric did on
  earlier live runs (`tests/fabric_refusals.py`), and it answers 403 on the admin API to someone who
  isn't a Fabric administrator.
- **UDF_Platform** is `core.py` over one SQLite file per platform. The caller is the person whose token
  the call carries, as in Fabric.

| Step | What the dry run checks |
| --- | --- |
| 1. Setup | Dev, Test and Prod each get LH_Meta, LH_Landing, SQL_Platform, UDF_Platform and VL_Platform. The person who sets it up becomes its first admin. Running it again creates nothing: it only updates the functions and the variable library. A second person who runs Finish or repair doesn't become an admin. |
| 2. Join | A team joins each environment by workspace id and gets the same item ids as the admin. A workspace that isn't a complete platform is refused, the refusal names what's missing, and nothing changes on the PC. Joining gives no admin rights. |
| 3. Key issue | Once its request is approved, a key table exists in every environment. Keys issued on one PC are the same keys on the other. Each environment numbers its own keys. |
| 4. Requests | A team member can ask but can't decide. The admin approves, declines, or the asker withdraws. A closed request stays closed, and a declined or withdrawn key table is never made. |
| 5. Domain import | Fabric's domains and subdomains come in, and a hand-made domain with the same name gets linked. A third level is skipped and the owners stay the platform's. Running it again changes nothing. A domain removed from Fabric is reported, never deleted. Only a Fabric administrator who is also a platform admin can import. |
| Live harness | The smoke test's platform flows 11 to 15 (`platformtest.py`) run on the **real** `setup()`, not a stand-in. They pass, and the test workspace is left with exactly the items it had. |

Every UDF definition that setup sends passes all four refusals Fabric gave on live runs 2 to 7 (no
functions, an unknown artifactType, parameter names with underscores, and default values for `dict`
parameters).

## What only a tenant can show

The dry run can't stand in for these, so they are the reason for the live run:

1. **SQL_Platform's T-SQL.** `core.py` runs on SQLite in every test. On Fabric it runs as T-SQL in a
   Fabric SQL database, which includes identity columns, `IDENTITY_INSERT` and the schema-creation
   statements.
2. **The UDF's caller.** `udf.py` takes the caller from `ctx.executing_user` (PreferredUsername, else
   Oid). The dry run assumes Fabric fills this in. PB-052's acceptance criterion is "UDF caller
   identity confirmed or the design changed".
3. **Two key requests at once.** On SQLite, `test_platform.py` shows that four runs at once never give
   one business key two keys. The criterion asks for the same proof on a Fabric SQL database.
4. **The UDF connection.** Fabric has no API to connect UDF_Platform to SQL_Platform. It is a step by
   hand (see the [smoke test](smoke-test/README.md#the-platform-flows-11-to-16)).
5. **The admin domain API's real shape**: `GET /v1/admin/domains` and its role assignments, as a
   Fabric administrator with Tenant.Read.All.

## What the live harness adds for this run

Flows 11 to 16 covered setup, keys, a product and a policy exception. For PB-052 the harness also:

| Check | Where |
| --- | --- |
| The UDF names its caller: `whoami` returns the signed-in person, who is the new platform's one admin | Flow 11 |
| Four runs issue the same 200 business keys at once and all get the same keys, none shared | Flow 14 |
| Join: `setup.join()` on the test workspace finds the same items setup made (read only) | Flow 18 |
| Domain import: read Fabric's domains as a Fabric administrator, import them into the run's SQL_Platform, import again and see nothing change. Skipped, not failed, for someone who isn't one | Flow 19 |

## The live run, in order

The live run uses the smoke test: `fabric-desktop smoke-test --workspace <kf_tenant_test id> --platform`.
It runs on Chris's PC through Remote Control, after a dry run with
`--dry-run --platform` that shows the plan and writes nothing.

1. **Guards.** The workspace description contains `fabric-desktop-live-test`. A name that looks like
   production, or a Platform workspace named in the policy file, is refused. The workspace must hold
   no platform items.
2. **Setup (flows 11 and 12).** Finish or repair from empty, then again. If asked, add the UDF
   connection by hand: alias `platform` to SQL_Platform, then publish.
3. **Keys (flow 14).** Make a key table, issue keys twice and look one up, then issue keys from four
   threads at once.
4. **Requests (flow 15, plus flow 13's product).** Ask for a policy exception, approve it, see it
   active, then end it.
5. **Join (flow 18).** Join the platform the run just made, and check the ids match.
6. **Domain import (flow 19).** Read and import Fabric's domains as a Fabric administrator. This makes no
   change in Fabric.
7. **Cleanup.** Every item id is in `platform/platform-ledger.json` before it is used. Items are
   deleted by id, and anything left behind fails the run. Afterwards `kf_tenant_test` holds exactly
   the items it had before.

**Stop conditions.** Stop the run when any guard refuses, or when setup creates an item a second time.
Also stop when a UDF call is refused with a new error, and record the refusal in
`tests/fabric_refusals.py`, as runs 2 to 7 did. Also stop when cleanup leaves anything behind.

**Keep off.** Live runs leave `--platform-keep` off, so nothing the run copies, such as Fabric's
domain names in flow 19, stays in the test workspace. Flow 19 sends only each domain's id, name and
parent: no descriptions and no admins.

**Reports are private.** The run's results and report files name the tenant's workspace, items and
domains, and the people who ran it (masked, such as `c***@contoso.com`). They stay on Chris's PC and in
the project's files, and are never pasted into GitHub.

**The card.** Chris's card for the run states: kf_tenant_test only, the capacity it uses, a
Tenant.Read.All read of Fabric's domains for flow 19 (which may show a consent prompt, and is skipped
for someone who isn't a Fabric administrator), and that every item it makes is deleted afterwards.

**Capacity.** The run creates five items and calls UDF_Platform a few dozen times on the test
workspace's capacity. It creates no other cloud resources.

**Still separate.** Security's 401 check (a call with no token) and 403 check (a signed-in user with
no workspace role) need a role-less account. Nobody creates one or changes roles without Chris's
say, so they are not part of this run.
