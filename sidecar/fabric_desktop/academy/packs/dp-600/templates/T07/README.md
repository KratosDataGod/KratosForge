# T07 Role-playing date dimensions

Objective 3.1.3 (Implement relationships, such as bridge tables and many-to-many relationships). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## The problem

A Sales table has an order date and a ship date, and reports need to filter by either. Between two tables only one relationship can be active, so one Date table can't filter by both dates at once.

## Two ways, both in these files

- **Option A, one Date table:** an active relationship on OrderDate and an inactive one on ShipDate, plus a measure that turns the inactive one on with USERELATIONSHIP. Every ship-date measure needs its own version, and a visual can't filter by order date and ship date at the same time.
- **Option B, one table per role (recommended in the star schema guidance):** a separate Ship Date table with its own active relationship. No extra measures, and both dates can filter together. The price is a duplicated date table, which is rarely a concern because date tables are small.

Pick one: keep the files for that option and delete the other option's relationship and measure. Both date tables load from the shared `CalendarRows` query, so they stay identical; the columns in Ship Date are renamed (Ship Year, Ship Month Number) so visual titles explain themselves.

## Files

- `expressions.tmdl`: the shared CalendarRows query (two years from 2025-01-01).
- `tables/Date.tmdl`, `tables/Ship Date.tmdl`, `tables/Sales.tmdl`: the tables, with three sample sales rows.
- `relationships.tmdl`: Sales[OrderDate] to Date (active), Sales[ShipDate] to Ship Date (active), Sales[ShipDate] to Date (inactive, option A).

## Check after you paste

- [ ] Only one option's ship-date relationship is left.
- [ ] Each date table's description says which date it filters.
- [ ] Sales Amount by Ship Date matches the inactive-relationship measure for the same dates (if you tried both).

## Sources

- [Understand star schema: role-playing dimensions](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Active vs inactive relationship guidance](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-active-inactive)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
