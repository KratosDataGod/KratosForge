# Apply sensitivity labels and predict downstream inheritance

The Store Sales semantic model now holds store-level margins, and governance asked Priya to label it Confidential and apply the label downstream. Before she does, the BI lead wants to know who else could have labelled it, which reports and dashboards will carry Confidential afterwards, and what happens to the files people export.

## What you'll do

Decide who can apply a sensitivity label to Power BI items, and predict which reports, dashboards, Fabric items and exports end up with a semantic model's new label under user consent downstream inheritance.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: your answers follow the apply-labels and information protection pages (edit permission and a Pro or Premium Per User licence to label; supported and unsupported inheritance directions; export paths that keep the label) and the downstream inheritance page (user consent needs edit permission on each downstream item; manual and more restrictive labels are kept), checked against a model on this PC.

## What it doesn't prove

- That any label is applied: nothing runs and no label policy is read here.
- Fully automated downstream inheritance, inheritance from data sources, and default or mandatory labelling.
- Label protection settings such as encryption, and what a label does to access after export.

## Sources

- [Apply sensitivity labels to Fabric items](https://learn.microsoft.com/en-us/fabric/fundamentals/apply-sensitivity-labels)
- [Information protection in Microsoft Fabric](https://learn.microsoft.com/en-us/fabric/governance/information-protection)
- [Sensitivity label downstream inheritance](https://learn.microsoft.com/en-us/fabric/governance/service-security-sensitivity-label-downstream-inheritance)
