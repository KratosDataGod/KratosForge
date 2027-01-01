# T39 Workspace architecture

Objectives 1.1.1 (workspace-level access controls) and 1.2.3 (deployment pipelines). Native local: a planning document. Nothing is created in Fabric.

## 1. Workspaces

| Workspace | Purpose | Layer or domain | Capacity | Deployment stage | Git branch (if connected) |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

## 2. Deployment pipeline

A deployment pipeline has 2 to 10 stages. The default is three (Development, Test, Production). The number of stages and their names are permanent once the pipeline is created, so decide them here first.

| Stage | Workspace | Who deploys into it | Public stage? |
| --- | --- | --- | --- |
| | | | |

## 3. Deployment rules per stage

Rules are set in the target stage. Semantic models take data source and parameter rules, and notebooks take a default lakehouse rule. A data source rule can only change to a data source of the same type.

| Stage | Item | Rule type | Value in this stage |
| --- | --- | --- | --- |
| | | | |

## 4. Access per workspace

Fill in T38 section 1 for each workspace listed above.

## 5. Decisions

| Decision | Options considered | Chosen because |
| --- | --- | --- |
| One workspace per layer, or per domain | | |
| Who may connect a workspace to Git (Admin only) | | |

## Sources

- [Introduction to deployment pipelines](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/intro-to-deployment-pipelines)
- [Get started with deployment pipelines](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/get-started-with-deployment-pipelines)
- [Create deployment rules](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/create-rules)
- [Roles in workspaces in Microsoft Fabric](https://learn.microsoft.com/en-us/fabric/fundamentals/roles-workspaces)
