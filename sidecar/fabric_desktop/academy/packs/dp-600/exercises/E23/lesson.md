# XMLA read-write: what you can deploy and what breaks Desktop download

Lumen Freight's BI team wants to move its semantic models from 'publish from Desktop' to deployments with professional tools over the XMLA endpoint. Before switching, the team lead wants everyone to know what has to be turned on, who can do what, and which habits will break, such as downloading a model as a .pbix to make a quick fix.

## What you'll do

Decide what the XMLA endpoint's read-write setting enables, which tools need it, which permission each kind of access takes, and what an XMLA write does to a model authored in Power BI Desktop.

## Notes

- **Read-only by default.** The XMLA endpoint is read-only for the semantic models workload on a capacity. An admin sets **XMLA Endpoint** to **Read Write** in the capacity's workload settings, and it then applies to every workspace and semantic model on that capacity.
- **Read or write.** Querying and browsing are read operations. Deploying, changing metadata and running management scripts are write operations and need read-write. Visual Studio deployment, the Deployment Wizard and PowerShell need read-write; SQL Server Management Studio needs only read-only to query.
- **Permissions.** Build on a semantic model is like an Analysis Services database reader, and it's required for read access through the endpoint. Workspace Contributors and above have Write, like a database admin.
- **Credentials.** XMLA metadata can create data source connections but can't set credentials. Set them in the semantic model's settings in the service, or the first refresh fails.
- **Desktop download.** After an XMLA write, a model authored in Desktop can't be downloaded back as a .pbix. Keep the original file (or, better, a Power BI project in Git).
- **Large models.** For XMLA write operations, Microsoft recommends enabling the model for large models: writes have less overhead and run faster.
- **Address.** `powerbi://api.powerbi.com/v1.0/myorg/Workspace%20Name`, with the workspace name URI-encoded.

## Common mistakes

- Expecting a fresh capacity to accept deployments: the endpoint starts read-only.
- Treating Build as enough to deploy: it's a read permission.
- Planning on 'download the .pbix and fix it in Desktop' after tools have written to the model.
- Assuming a successful metadata deployment means the model can refresh: credentials come separately.

## How it runs here

This is a knowledge check. Your answers are scored against the key on this PC; nothing connects to a service.

## What this run proves

- KNOWLEDGE ONLY: you can choose the right setting, permission, tool requirement and consequence for each scenario, with the reason and source page shown afterwards.

## What it doesn't prove

- That you can connect to or deploy over an XMLA endpoint: nothing connects, deploys or runs here. A real endpoint needs a workspace on a capacity.
- Tool-specific steps in Visual Studio, Tabular Editor or SQL Server Management Studio.

## Sources

- [Semantic model connectivity and management with the XMLA endpoint](https://learn.microsoft.com/fabric/enterprise/powerbi/service-premium-connect-tools)
