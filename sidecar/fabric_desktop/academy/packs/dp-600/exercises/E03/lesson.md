# Share a semantic model with Build permission, not workspace access

Retail Sales is the company's curated semantic model, in the Retail BI workspace. Five people from other teams asked for access, and someone has pencilled them all in as workspace Contributors. The workspace also holds drafts and other models they mustn't touch. Give each person exactly what their work needs on this one model.

## What you'll do

Grant five people from other teams item permissions on one semantic model (Read, Build, Reshare) instead of a workspace role, giving Build only to those who build content, query through XMLA or export underlying data.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: each person has no workspace role and a set of semantic model permissions that covers their work and no more, as the Build permission page describes Build (new content, XMLA, export underlying data), Read (summarized export) and passing Build on when sharing with Reshare and Build, checked against a model on this PC.

## What it doesn't prove

- That anything is shared in the service: nothing is set on a semantic model here.
- How the report Kim opens reaches her (a report share or an app), and licences or capacity for report authors.
- Row-level security on the model, which still applies to people with only item permissions; E11 covers that.
- Whether XMLA endpoint access is turned on for the capacity.

## Sources

- [Build permission for shared semantic models](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-build-permissions)
- [Manage semantic model access permissions](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-manage-access-permissions)
- [Share items in Microsoft Fabric](https://learn.microsoft.com/en-us/fabric/fundamentals/share-items)
