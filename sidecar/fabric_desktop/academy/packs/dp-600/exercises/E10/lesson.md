# Test RLS as a role: which rows does each person see

Harbor Outfitters gives each regional manager a role that shows only their own regions. Before publishing, the BI lead wants to know exactly what Ana, Ben and Cho will each see, and how to test that in Power BI Desktop rather than waiting for complaints.

## What you'll do

Predict what a dynamic row-level security role returns for different users, and choose how to test a role as another user.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| UserEmail | Region |
| --- | --- |
| ana@harbor.example | East |
| ben@harbor.example | West |
| ben@harbor.example | North |

Sales Amount by region, all years, with no role applied: East 1,050, West 1,000, North 585.

## Notes

- The role **Region managers** filters the `Region` table: `[Region] IN CALCULATETABLE(VALUES(Security[Region]), Security[UserEmail] = USERPRINCIPALNAME())`. The filter flows from `Region` to `Sales` through the relationship.
- The role also hides the `Security` table itself (`FALSE()`), so nobody can browse who sees what.
- A person with no row in `Security` matches no region, so every Sales measure is blank for them.
- In Power BI Desktop, **Modeling > View as** lets you pick a role and **Other user** to see the report as that person. In the service, **Test as role** on the semantic model's security page does the same.
- Roles don't restrict workspace Admins, Members and Contributors in the service: they have edit rights on the model.

## Common mistakes

- Testing as yourself only: your own email usually isn't in the security table the way a manager's is.
- Forgetting that a user in two rows of the security table sees both regions.
- Assuming users who match no rows see everything: they see nothing.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict what a dynamic RLS role shows each user and how to test it as another user.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.
- That a role definition you write is correct: the graded lab will run the role in Power BI Desktop's engine as each user.

## Sources

- [Row-level security in Fabric](https://learn.microsoft.com/fabric/security/service-admin-row-level-security)
- [Row-level security guidance](https://learn.microsoft.com/power-bi/guidance/rls-guidance)
