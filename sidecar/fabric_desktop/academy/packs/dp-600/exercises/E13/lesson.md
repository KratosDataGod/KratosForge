# Promote, certify or mark as master data: choose for each item

The Retail domain is cleaning up its catalogue so people find trustworthy items first. Five items need a decision: a customer lakehouse, a reviewed finance model, a team's new model, the executive dashboard and a pipeline. The Fabric admin has named one certifier and one master data endorser, but has only switched certification on so far.

## What you'll do

Choose the right endorsement (Promoted, Certified, Master data or none) for five items from their purpose, name a person allowed to apply each, and turn on the admin setting the plan needs.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: each item's badge fits its purpose and item type, each badge is applied by someone the endorsement overview allows (write permission to promote, admin-specified users to certify or mark master data), and the admin settings enable what the plan uses, checked against a model on this PC.

## What it doesn't prove

- That any badge is applied: nothing runs here and no tenant setting is read.
- How endorsed items are ranked in search and lists, and the request-certification workflow.
- Domain-level delegation of certification settings, which the scenario leaves out.

## Sources

- [Endorsement overview](https://learn.microsoft.com/en-us/fabric/governance/endorsement-overview)
