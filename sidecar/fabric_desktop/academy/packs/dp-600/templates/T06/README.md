# T06 HR analytics semantic model

Objectives 3.1.2 (Implement a star schema for a semantic model) and 1.1.3 (Implement row-level, column-level, object-level and file-level access control). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A small HR model with headcount measures and object-level security (OLS) on salary:

- **Employee**: one row per person, with Department, HireDate, TerminationDate (blank for current staff) and a sensitive Salary column.
- **Department** and **Date** (dimensions). Department relates to Employee with an active relationship.
- Date has two inactive relationships to Employee, one on HireDate and one on TerminationDate. Hires and Terminations each turn one on with USERELATIONSHIP.
- **Headcount** counts people active on the last day in the filter context. A person counts from their HireDate and stops counting on their TerminationDate. **Opening Headcount** does the same for the day before the first day in context.
- **Attrition %** is Terminations divided by average headcount, which is opening plus closing headcount, halved. DIVIDE returns blank when there's nothing to divide.
- **Average Salary** uses the secured Salary column, so OLS restricts it for HR Viewer too.
- Two roles in `roles/`:
  - **HR Viewer**: read access, with `columnPermission Salary` set to `metadataPermission: none`. For this role the column and its name are hidden, as if they didn't exist.
  - **HR Admin**: read access with no row filter and no OLS, so Salary is visible.

Headcount here is computed from hire and termination dates. That keeps the model small. A monthly snapshot fact (one row per employee per month) is the other common design, and it suits a large or slowly changing workforce history.

## Sample totals to check

With the Date table filtered to the year 2025, as HR Admin:

| Department | Opening Headcount | Hires | Terminations | Headcount | Attrition % |
| --- | --- | --- | --- | --- | --- |
| Sales | 1 | 1 | 1 | 1 | 100.0% |
| Finance | 1 | 1 | (blank) | 2 | (blank) |
| Engineering | 1 | 1 | 1 | 1 | 100.0% |
| Total | 3 | 3 | 2 | 4 | 57.1% |

The total Attrition % is 2 / ((3 + 4) / 2) = 2 / 3.5. Opening plus hires minus terminations gives the closing headcount (3 + 3 - 2 = 4). For 2026 Headcount is 4 and there are no hires or terminations.

Average Salary is 72,500 for HR Admin (435,000 over six people). For HR Viewer, a visual that uses Salary or Average Salary shows an error that the field can't be found.

## Things to know

- OLS is set in TMDL, for example in TMDL view in Power BI Desktop, in these files or with Tabular Editor. The roles only take effect in the service, and role members are assigned there on the semantic model's Security page.
- OLS only applies to workspace Viewers. Admins, Members and Contributors have edit permission on the semantic model, so OLS doesn't apply to them.
- You can't secure a measure directly. A measure that references a secured column is restricted automatically, as Average Salary is here.
- Row-level security and OLS can't be combined from different roles. A user who is a member of such a combination gets an error at query time. Keep RLS rules and OLS rules in the same role, and don't give one person both HR roles.
- Models with OLS don't support Q&A, Quick insights and Smart narrative visuals or the Excel Data Types gallery.
- Hiding a column isn't security. A hidden column can still be queried. OLS is what keeps Salary away from HR Viewer.

## Files

- `tables/Employee.tmdl`, `tables/Department.tmdl`, `tables/Date.tmdl`
- `relationships.tmdl`
- `roles/HR Viewer.tmdl`, `roles/HR Admin.tmdl`

## Next steps when you adapt it

- Swap each partition's sample rows for your HR source.
- Mark Date as the date table in Power BI Desktop, and widen it to cover your earliest hire date.
- Publish, then add members (preferably security groups) to HR Viewer and HR Admin in the service.
- Check what HR Viewer sees by viewing as that role before you share the report.

## Sources

- [Object-level security (OLS)](https://learn.microsoft.com/en-us/fabric/security/service-admin-object-level-security)
- [Object-level security (Analysis Services)](https://learn.microsoft.com/en-us/analysis-services/tabular-models/object-level-security)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
