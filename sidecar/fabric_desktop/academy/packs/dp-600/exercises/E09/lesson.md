# OneLake security roles on lakehouse folders

MarketingLH holds campaign files by year, brand assets, an agency drop folder and finance budgets. Brand and analysts are workspace Viewers, an outside agency reaches the lakehouse through a share, and engineers are Contributors. Each group should reach only its folders, and the setup must survive next January's new campaign folder.

## What you'll do

Design OneLake security roles on lakehouse Files folders for three groups, using folder inheritance and ReadWrite where it applies, and predict traversal, union and workspace-role effects.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: each group's role has the permission and the folders its work needs (inheritance used for future subfolders, ReadWrite only where it applies, no role where it has no effect), and your predictions follow the OneLake security pages on traversal, union of roles and workspace roles, checked against a model on this PC.

## What it doesn't prove

- That any role exists in OneLake: nothing is set on a lakehouse here.
- Table-level, row-level and column-level rules inside roles, shortcuts and the DefaultReader role, which this exercise leaves out.
- How the SQL analytics endpoint mode or a semantic model's identity changes what users see through those engines.
- Role propagation time (the pages give about five minutes for role changes).

## Sources

- [Get started with OneLake security](https://learn.microsoft.com/en-us/fabric/onelake/security/get-started-security)
- [OneLake security access control model](https://learn.microsoft.com/en-us/fabric/onelake/security/data-access-control-model)
