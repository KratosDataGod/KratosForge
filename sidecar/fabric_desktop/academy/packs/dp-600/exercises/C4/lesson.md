# Capstone: audit and repair a governed analytics estate

Larkspur Home Goods' Retail analytics estate grew fast: three pipeline workspaces, a semantic model shared with three other teams, and a departed contractor still on the access list. An audit found that store managers see every region, the data science team can't reach the model through XMLA, Production changed when someone merged to main, and a column rename is planned with no warning to anyone downstream. Find every fault, repair it, and write down what you found.

## What you'll do

Audit an existing Fabric analytics estate with planted faults and repair it: least workspace roles, semantic model permissions, who labels the model and where its label lands, which workspace is in Git, the deployment pipeline's rules, and an impact analysis before a breaking change, with a findings report for each area.

## Symptoms

- Store managers see every region's sales, although row-level security is defined for their regions.
- The data science team's XMLA connection to Retail Sales is refused.
- LHG-Prod changed when a feature branch was merged into main.
- Release engineers' commits from LHG-Dev are refused.
- After a deployment, Test's Retail Sales still reads Development's lakehouse.

Not every fault has a symptom yet. Read every section of environment.json against the needs.

## The estate

- Three workspaces in one deployment pipeline: LHG-Dev, LHG-Test and LHG-Prod, each with RetailLH (lakehouse), Retail Sales (semantic model) and Churn features (notebook).
- Retail Sales reads RetailLH through the Power Query parameter RetailLHEndpoint; Churn features reads it as its default lakehouse.
- Other teams use Retail Sales from their own workspaces: Pricing Analytics (a report) and LHG Data Science (a notebook).
- facts.lineage lists every dependency. facts and needs describe the estate: don't change them.

## How to work

1. Read needs line by line, and write down the person or group each one is about.
2. Go area by area: workspace_roles, item_permissions, sensitivity_labels, git, deployment_pipeline, impact_analysis. For each value, ask which row of the Learn page it depends on.
3. Repair each fault in place, and add an entry {area, fault, fix} to findings for it.
4. Run lists every setting; Check my work grades one area per check, so a failing check tells you which area still has a fault.

## How it runs here

This capstone is a simulation of service behaviour, not Fabric. environment.json is a model of the estate's settings. Check my work reads it as data against rules taken from the Microsoft Learn pages below; nothing is set in any workspace, no label is applied and nothing deploys. Any document that ends in the right settings passes, whatever order you write lists in.

## Your portfolio

Keep your repaired environment.json. It's your record of the audit: the settings you chose for each area, and its findings section is your findings report, one entry per fault with what you changed. Check my work grades the findings on structure only (at least one entry for each of the six areas), never on wording, so write them for the next person who audits this estate.

## Common mistakes

- Lowering every role: one person here has to keep Admin, and one group's role is the reason for a symptom.
- Giving a workspace role to someone who needs one semantic model.
- Assuming a label reaches every downstream item and every export.
- Connecting Test or Production to Git as well as to the pipeline.
- Choosing a rule type without checking how the item reads its source, or letting an admin create rules on items she doesn't own.
- Running impact analysis from the semantic model instead of the item you're changing, or on Child items only.

## What this run proves

- Simulation of service behaviour: your repaired estate's workspace roles, semantic model permissions, labelling plan and label predictions, Git connections and permissions, deployment rules and impact analysis plan meet every need, as the Microsoft Learn pages cited in the lesson describe them, checked against a model on this PC.
- Simulation of service behaviour: your findings report names at least one fault and fix in each of the six areas (its structure only, not its wording).

## What it doesn't prove

- Nothing is set in Fabric: no role changes, no label is applied, no workspace is connected to Git, no pipeline deploys and no impact analysis runs.
- The wording or quality of your findings: only that each area has an entry.
- Row-level security roles inside the model, app audiences, licences beyond the labelling rule, and tenant settings: E02, E04 and E11 cover the security side.
- Branching out, pull requests and the content of the repository: E14 and E15 cover them.
- No DAX or SQL runs in this capstone.

## Sources

- [Roles in workspaces in Power BI](https://learn.microsoft.com/en-us/power-bi/collaborate-share/service-roles-new-workspaces): what each workspace role can do, and the notes on Members and RLS
- [Row-level security (RLS) with Power BI](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security): which roles RLS restricts
- [Build permission for shared semantic models](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-build-permissions): Build, Read and Reshare
- [Apply sensitivity labels to Fabric items](https://learn.microsoft.com/en-us/fabric/fundamentals/apply-sensitivity-labels): who can apply a label
- [Information protection in Microsoft Fabric](https://learn.microsoft.com/en-us/fabric/governance/information-protection): inheritance directions and export paths
- [Sensitivity label downstream inheritance](https://learn.microsoft.com/en-us/fabric/governance/service-security-sensitivity-label-downstream-inheritance): user consent mode
- [CI/CD workflow options in Fabric](https://learn.microsoft.com/en-us/fabric/cicd/manage-deployment): Git only until the dev stage with deployment pipelines
- [Basic concepts in Git integration](https://learn.microsoft.com/fabric/cicd/git-integration/git-integration-process): roles and Git permissions for each operation, and sensitivity labels
- [Create deployment rules](https://learn.microsoft.com/fabric/cicd/deployment-pipelines/create-rules): rule types per item, who creates them and when they apply
- [Impact analysis](https://learn.microsoft.com/fabric/governance/impact-analysis): permissions, tabs, Limited access and Notify contacts
