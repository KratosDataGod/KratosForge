# Large semantic model storage format: when and how

Harbor Lane Insurance's BI team has five semantic models in two workspaces. Claims history will pass 10 GB within a few months, a KPI model is deployed with XMLA tools, and the broker portal needs read-only replicas at month end. The team lead wants each model in the right storage format and every new model in Claims Analytics to start in the large format.

## What you'll do

Decide which semantic models need the large semantic model storage format, which can't have it, and how to turn it on for one model, as a workspace default and with PowerShell.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- **What it lifts.** With the large format a model can grow beyond 10 GB in the service, up to the capacity's size or a lower maximum the capacity admin sets.
- **When else.** Microsoft recommends it for models that XMLA tools write to, even small ones, and query scale-out requires it.
- **Where it's offered.** Fabric F SKUs, Premium P SKUs, Embedded A SKUs and Premium Per User. Not ordinary Pro workspaces, where a model is limited to 1 GB.
- **Turning it on.** For one model: the model's settings in the service, Large semantic model storage format, On, Apply. For new models: workspace Settings > Premium > Default storage format.
- **PowerShell.** `Set-PowerBIDataset -Id <id> -TargetStorageMode PremiumFiles` (MicrosoftPowerBIMgmt) converts an existing model.
- **Publishing.** A file published from Power BI Desktop is still limited to 10 GB; the model grows past that by refreshing in the service, for example with incremental refresh.
- **On-demand load** is on by default for large models: data pages load into memory as queries need them.

## Common mistakes

- Choosing by today's size alone: XMLA writes and query scale-out are reasons too.
- Expecting a Pro workspace to offer the large format.
- Looking for the workspace default in Desktop options: it's a workspace setting in the service.
- Trying to publish a 14 GB .pbix: Desktop publishing stays at 10 GB.

## What this run proves

- You chose the large format for the models that grow past 10 GB, take XMLA writes or need query scale-out, and the small format where the workspace doesn't offer it, checked against a model on this PC.
- You know where the workspace default is set, the PowerShell value that converts a model, and the Desktop publish limit.

## What it doesn't prove

- That any setting changed in Power BI or Fabric: nothing connects to a service.
- Capacity memory limits, eviction and on-demand load timings, which only a capacity shows.

## Sources

- [Large semantic models in Power BI Premium](https://learn.microsoft.com/fabric/enterprise/powerbi/service-premium-large-models)
- [Power BI semantic model scale-out](https://learn.microsoft.com/fabric/enterprise/powerbi/service-premium-scale-out)
