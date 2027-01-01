# Find the over-permissioned workspace members

An access review of the Retail BI workspace found two Admins, two Members and several Contributors, and a regional manager who reported she can see every region's sales. The review asks for least privilege. One person also says they can't do part of their job.

## What you'll do

Review a Power BI workspace's role assignments against what each person does, lower the roles that are higher than needed, and fix the one that's too low, without breaking the jobs that really need a higher role.

## Symptom

Sam, a regional manager, sees every region's rows although row-level security is defined for her region; Uma can't subscribe the leadership team to the weekly report.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: each person ends on the least of Admin, Member, Contributor and Viewer that covers their stated work, as the Power BI workspace roles table and its notes (Members can't change existing roles, Contributors can update the app when an Admin allows it, RLS applies only to Viewers) describe it, checked against a model on this PC.

## What it doesn't prove

- That any role changes in the service: nothing is set in a workspace here.
- Gateway permissions, which are managed outside workspace roles; the scenario says Rosa has them.
- Licences and capacity, which can stop a person from using a role they're given.
- When a change takes effect: the give-access page says a role change applies the next time the person signs in.

## Sources

- [Workspace roles (Power BI)](https://learn.microsoft.com/en-us/power-bi/collaborate-share/service-roles-new-workspaces)
- [Row-level security (RLS) with Power BI](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security)
- [Give users access to workspaces](https://learn.microsoft.com/en-us/fabric/fundamentals/give-access-workspaces)
