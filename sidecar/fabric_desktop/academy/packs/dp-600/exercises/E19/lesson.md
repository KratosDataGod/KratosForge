# Deployment rules: parameters and data sources per stage

The Retail BI pipeline promotes three semantic models and a paginated report from Development to Test and Production, and every stage has to read its own SQL servers and its own web API. The first draft has a rule in Development, a data source rule on a web API, and Kai, the pipeline admin who owns none of the items, creating the rules for everyone.

## What you'll do

Choose, for three semantic models and a paginated report, whether each stage's sources are set by a data source rule or a parameter rule, put the rules on the right stages, have the right person create them, and say when they take effect and what breaks them.

## What to know

- Semantic models take **data source rules** and **parameter rules**. Paginated reports take data source rules only (for direct connections, not Power Query ones), never parameter rules.
- A data source rule changes a source to another of the **same type**, only for listed source types (SQL Server, Azure SQL Server, Oracle, OData feed, SharePoint, Teradata and a few others). For anything else, use parameters.
- Data source rules aren't supported on a data source that's parameterised: set the parameter with a parameter rule instead.
- Only the **owner** of an item can create its rules. Rules can't be created in the development stage.
- Rules take effect on the **next deployment** to that stage (a comparison already uses them).
- If the parameter or data source a rule points at is changed or removed in the source stage, the rule is no longer valid and the deployment fails.

## How it runs here

This lab is a simulation of service behaviour, not Fabric or Power BI. settings.json holds the situation (facts, needs) and the settings you choose; fields you fill start as null or empty. Check my work reads the document as data against a model built from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Any document that ends in the right settings passes, whatever order you write them in.

## Common mistakes

- Creating a rule in Development to 'set the default'.
- Using a data source rule where the server comes from a parameter.
- Trying a data source rule on a source type that isn't supported, such as a web API.
- Adding a parameter rule to a paginated report.
- Letting an admin who doesn't own the item create the rules.

## In practice

Decide per item, before the first deployment, which values differ per stage, and make them parameters in the model so every stage is set the same way. Keep item ownership with the team that maintains the rules, and recheck the rules whenever someone renames a parameter.

## What this run proves

- Simulation of service behaviour: each rule's stage, item, type, value and creator, and your answers on when rules take effect and what breaks them, match the deployment rules page on Microsoft Learn, checked as data on this PC.

## What it doesn't prove

- That a rule is accepted or a deployment runs: nothing is created or deployed in Fabric here.
- Data source credentials in each stage, which a deployment doesn't copy and someone has to set.
- Rules for dataflows Gen1, mirrored databases and notebooks (DP-700's pipeline exercises cover notebooks and mirrored databases).

## Sources

- [Create deployment rules](https://learn.microsoft.com/fabric/cicd/deployment-pipelines/create-rules): which items take which rules, who can create them, the supported data sources and unsupported scenarios, when rules apply and when they make a deployment fail
