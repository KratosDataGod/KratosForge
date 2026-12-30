# A deployment failed: diagnose unpaired and changed items

The Ops BI release went from Test to Production and failed. Since the stages were assigned in March, a model was renamed, a parameter was renamed, two new items arrived in Development, and another team made a report in Production with the same name as one in Test. You have the history of each item and the attempt that failed; work out what the Production stage's comparison shows, why the deployment failed, and what to deploy instead.

## What you'll do

Read a deployment pipeline's comparison of two stages, tell paired from unpaired items and changed from new ones, find the two reasons a Test-to-Production deployment failed, and fix the selection and the deployment rule.

## Symptom

Deploying Fleet model, Fleet report and Driver report from Test to Production failed.

## What to know

- **Pairing.** When a workspace is assigned to a stage, items are paired by name and type, with the folder as a tie-breaker for duplicates. A deployment that creates an item in the next stage pairs the copy with its source.
- An item added to a workspace that's already in a pipeline isn't paired automatically, even if the next stage has an item with the same name and type. There's no way to pair items by hand.
- Renaming a paired item doesn't unpair it, so paired items can have different names.
- **Compare labels** in the target stage: *Same as source*; *Different from source* (a schema change, a property change such as a name, or rules not yet applied); *Only in source* (new, will be cloned); *Not in source* (exists only in the target, can't be selected and isn't affected).
- Unpaired items in the target stage aren't overwritten by a deployment.
- A deployment fails when an item depends on another that isn't deployed with it and isn't already in the target stage, and when a deployment rule points at a parameter or data source that was changed or removed in the source.

## How it runs here

This lab is a simulation of service behaviour, not Fabric or Power BI. settings.json holds the situation (facts, needs) and the settings you choose; fields you fill start as null or empty. Check my work reads the document as data against a model built from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Any document that ends in the right settings passes, whatever order you write them in.

## Common mistakes

- Assuming two items with the same name are paired: only assignment or a deployment pairs them.
- Thinking a rename broke the pairing.
- Deploying a report without the new semantic model it's built on.
- Leaving a rule on a parameter that was renamed, or adding a second rule next to the stale one.
- Pulling another team's item into your release to 'fix' a name clash.

## In practice

Before deploying, open the comparison and read every Only in source and Not in source item; deploy new reports together with their models; and when someone renames a parameter, update the rules in every later stage in the same change.

## What this run proves

- Simulation of service behaviour: your comparison labels and pairing for each item, the deployment selection and Production rule that fix the failure, and your answers about pairing match the deployment pipeline pages on Microsoft Learn, checked as data on this PC.

## What it doesn't prove

- That the deployment succeeds: nothing is compared or deployed in Fabric here, and the model doesn't reproduce Fabric's error messages.
- What deploying an unpaired item next to a same-name item does in the target stage: Microsoft's pages describe it in more than one way, so this lab keeps Fuel KPIs out of the release and doesn't grade it.
- Folders, selective deployment of dependencies and deployment history.

## Sources

- [Assign a workspace to a deployment pipeline stage](https://learn.microsoft.com/fabric/cicd/deployment-pipelines/assign-pipeline): the pairing rules, new items, renames, manual pairing and unpaired items
- [Compare content in different stages](https://learn.microsoft.com/fabric/cicd/deployment-pipelines/compare-pipeline-content): what each comparison label means
- [The deployment pipelines process](https://learn.microsoft.com/fabric/cicd/deployment-pipelines/understand-the-deployment-process): why a deployment fails on a missing dependency
- [Create deployment rules](https://learn.microsoft.com/fabric/cicd/deployment-pipelines/create-rules): a rule on a removed parameter makes the deployment fail
