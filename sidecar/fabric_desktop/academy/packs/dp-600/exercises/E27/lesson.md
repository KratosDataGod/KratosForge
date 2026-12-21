# Shared semantic model with thin reports

The fleet team publishes a signed-off semantic model, Fleet Operations, yet three analysts still import the same tables into their own .pbix files, each with its own Fuel cost measure, and the board sees three different numbers. Turn their reports into thin reports on the shared model, without giving anyone more access than they need. Eli needs one measure only his report uses, and Faye wants to add the board's targets from Excel.

## What you'll do

Replace report-by-report copies of a model with one shared semantic model and thin reports: connect each report live to the shared model from its team's own workspace, give authors the least access that allows it, and decide where report-only measures and extra data belong.

## What to know

- A **shared semantic model** is published once; people then connect to it live from Power BI Desktop and build many reports on that one model.
- Only users with **Build** permission on a semantic model can connect to it with a live connection. Sharing an item always grants Read; Build lets the recipient build new content on the model; Share lets them re-share it.
- Item sharing gives access to people who have no role in the workspace, so report authors don't need a role in the modelling team's workspace.
- Team members can save reports built on the shared model in their own workspaces.
- In live connection mode you can't modify the model (for example, add tables), but you can create **report measures**.
- Composite models make it possible to combine the shared model with data from other sources.

## How it runs here

This lab is a simulation of service behaviour, not Fabric or Power BI. settings.json holds the situation (facts, needs) and the settings you choose; fields you fill start as null or empty. Check my work reads the document as data against a model built from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Any document that ends in the right settings passes, whatever order you write them in.

## Common mistakes

- Leaving one report on its own imported copy 'just for now', which keeps two versions of the truth.
- Giving authors a workspace role in the model's workspace instead of Build on the model.
- Sharing with Read only: authors can open the model but can't build reports on it.
- Moving everyone's reports into the modelling team's workspace.
- Trying to add a table to a live-connected report, or putting a report-only measure into the shared model.

## In practice

Keep the shared model in its own workspace owned by the modelling team, endorse it so authors find it, use a Power BI template or a thin-report starter for new reports, and review report measures that several teams copy: they're candidates for the shared model.

## What this run proves

- Simulation of service behaviour: each report's connection, model and workspace, each author's role and permissions, the number of models left and your answers about extra measures and data match the Microsoft Learn pages cited in the lesson, checked as data on this PC.

## What it doesn't prove

- That reports connect or publish: nothing runs in Power BI Desktop or the service here.
- Composite model details (DirectQuery to the shared model, its limits), which E110 covers.
- Row-level security on the shared model, and endorsement to make it easy to find.

## Sources

- [Connect to semantic models in the Power BI service from Power BI Desktop](https://learn.microsoft.com/power-bi/connect-data/desktop-report-lifecycle-datasets): live connections to a shared model, the Build permission they need, reports in other workspaces, report measures, and what can't change in live connection mode
- [Share items in Microsoft Fabric](https://learn.microsoft.com/fabric/fundamentals/share-items): what Read, Build and Share give, and sharing with people who have no workspace role
