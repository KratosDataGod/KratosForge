# Least-privilege workspace roles for a sales analytics team

The Sales Analytics workspace holds the team's semantic models, reports and the app the sales force uses. Everyone was added as Member when the workspace was set up. Before the app goes company-wide, the BI lead wants each person on the least role that covers their actual work.

## What you'll do

Give six people on a Power BI analytics team the least workspace role (Admin, Member, Contributor or Viewer) that covers their work, including someone whose rows row-level security must filter.

## Before you start

Read each person's needs line, then find the row of the Power BI workspace roles table that names that task. The lowest role with a tick on every row the person needs is the answer.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: your role for each person is the least of Admin, Member, Contributor and Viewer that covers their work, as the Power BI workspace roles table describes app publishing, content editing, cross-workspace reports, subscriptions and the Viewer role for row-level security, and there is exactly one Admin, checked against a model on this PC.

## What it doesn't prove

- That anyone gets these roles in the service: nothing is set in a workspace here.
- Licences: the scenario puts the workspace on a capacity, so Pro and Premium Per User rules are left out.
- Item sharing, app audiences and Build permission granted outside the workspace role, which E03 and E04 cover.
- Nadia's role in her own Pricing workspace, which is given in the scenario.

## Sources

- [Workspace roles (Power BI)](https://learn.microsoft.com/en-us/power-bi/collaborate-share/service-roles-new-workspaces)
- [Row-level security (RLS) with Power BI](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security)
- [Give users access to workspaces](https://learn.microsoft.com/en-us/fabric/fundamentals/give-access-workspaces)
