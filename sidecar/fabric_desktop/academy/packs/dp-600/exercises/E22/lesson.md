# Plan a breaking change and who to tell

Lee is about to drop a column from dim_customer in the RetailLH lakehouse. Models, a dataflow and reports in four other workspaces sit downstream, and one of them, Finance Analytics, is a workspace Lee can't open. Mo, a Viewer, has offered to run the impact analysis. Plan it so nobody downstream is surprised on Friday.

## What you'll do

Before a breaking change to a lakehouse table, decide who can run impact analysis and from which item, work out from the lineage which items and workspaces are affected directly and downstream, and plan who gets told, including workspaces you can't see into.

## What to know

- Impact analysis shows the workspaces and items that **might** be affected by a change to an item, by type or by workspace. To run it on an item you need **write** permission on that item.
- **Child items** shows only direct children, one step down; **All downstream items** shows everything downstream. (For a data source, only direct children are shown.)
- Items you can't access are listed as **Limited access** instead of by name, because item names can contain personal information.
- **Notify contacts** sends an email, with your name on it, to the contact lists of **all** the impacted workspaces, including workspaces you don't have access to.
- Impact analysis lists what is downstream of the changed item; what feeds it (upstream) isn't in the list.

## How it runs here

This lab is a simulation of service behaviour, not Fabric or Power BI. settings.json holds the situation (facts, needs) and the settings you choose; fields you fill start as null or empty. Check my work reads the document as data against a model built from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Any document that ends in the right settings passes, whatever order you write them in.

## Common mistakes

- Letting someone without write permission run the analysis.
- Stopping at Child items and missing reports two steps away.
- Counting upstream items or unconnected workspaces as affected.
- Leaving out a workspace because you can't see its items' names.
- Assuming people in workspaces you can't access won't get the notification.

## In practice

Run impact analysis well before the change, send the notification with the date, what changes and what to do, give people time to adapt, and keep each workspace's contact list current so the email reaches someone who can act.

## What this run proves

- Simulation of service behaviour: who runs the analysis, the item and view it starts from, the direct and downstream counts and workspaces you derived from the lineage, and your notification plan match the impact analysis page on Microsoft Learn, checked as data on this PC.

## What it doesn't prove

- That impact analysis runs or an email is sent: nothing runs in Fabric here, and the lineage is synthetic.
- Which items really use the dropped column: impact analysis shows items that might be affected; checking each one's use of the column is the next step (E21 practises that with a local dependency graph).
- Workspace contact lists themselves: who is on each list is set per workspace.

## Sources

- [Impact analysis](https://learn.microsoft.com/fabric/governance/impact-analysis): what the pane shows, the two views, the write permission it needs, Limited access items and Notify contacts
