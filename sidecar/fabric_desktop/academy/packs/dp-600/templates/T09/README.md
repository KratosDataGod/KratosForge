# T09 Dynamic RLS configuration

Objective 1.1.3 (Implement row-level, column-level, object-level and file-level access control). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here. Role members are assigned in the Power BI service, and the rule only filters there or in Power BI Desktop's View as.

## The pattern

One role, `Region Manager`, whose rule filters the Region table to rows where `[ManagerUPN] = USERPRINCIPALNAME()`. The filter flows from Region to Sales through the relationship, so each manager sees only their region's sales. One role definition filters differently for each user.

## Things to know

- USERPRINCIPALNAME() returns the user's UPN (it looks like an email address). In the service, USERNAME() returns the UPN too, but in Power BI Desktop USERNAME() returns DOMAIN\User. Store UPNs in the mapping column.
- Users can't be assigned to roles in Desktop. After publishing, assign members in the service, preferably security groups.
- RLS applies to workspace Viewers. Admins, Members and Contributors can edit the semantic model, so RLS doesn't apply to them.
- For guest (B2B) users the UPN format can differ. The `Signed-in UPN` measure is a test helper: show it in a card to see what the rule compares, then remove it.
- Test as role in the service evaluates the rule with your own identity, so it can't show what another specific user sees. In Desktop, View as with Other user and a UPN does show it.
- This sample has one manager per region. If a region can have several managers, use a separate mapping table instead of a column.

## Files

- `tables/Region.tmdl`, `tables/Sales.tmdl`, `relationships.tmdl`
- `roles/Region Manager.tmdl`

## Check after you paste

- [ ] View as: Region Manager + Other user ana@contoso.com shows West only (sales 150).
- [ ] View as with a UPN that isn't in the table shows no rows.
- [ ] The test measure is removed before publishing.

## Sources

- [Row-level security (RLS) with Power BI](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security)
- [Row-level security (RLS) guidance in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/guidance/rls-guidance)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
