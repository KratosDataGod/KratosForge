# T40 Deployment validation checklist

Objective 1.2.3 (Create and configure deployment pipelines). Native local: a checklist you complete before and after a deployment. Nothing deploys from here.

Deployment: from stage ________ to stage ________ on ________ (date)

## Before you deploy

- [ ] The items to deploy are listed below, with related items picked too. Relationships between items aren't kept, so deploying a report alone doesn't deploy its semantic model (use Select related).
- [ ] Paired items in the target stage are expected to be overwritten. Items that don't exist in the source stage stay as they are.
- [ ] Deployment rules for the target stage are set and valid (data sources, parameters, default lakehouse for notebooks).
- [ ] Changes were tested in the source stage.
- [ ] Anyone using the target stage knows its content can't be used while the deployment runs.

| Item | Type | Paired item in target | Related items included? |
| --- | --- | --- | --- |
| | | | |

## After you deploy

- [ ] Each semantic model in the target points at the target's data source (rule applied).
- [ ] Each notebook's default lakehouse is the target's.
- [ ] A refresh (or framing) of each semantic model succeeds.
- [ ] Spot checks: these numbers match the expected values.

| Check | Expected | Actual | OK? |
| --- | --- | --- | --- |
| | | | |

- [ ] Security spot check: a test member of each role sees only their rows (see T38 test plan).

## If something is wrong

| Problem | Action | Owner |
| --- | --- | --- |
| | | |

## Sources

- [Deploy content using deployment pipelines](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/deploy-content)
- [The deployment pipelines process](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/understand-the-deployment-process)
- [Create deployment rules](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/create-rules)
