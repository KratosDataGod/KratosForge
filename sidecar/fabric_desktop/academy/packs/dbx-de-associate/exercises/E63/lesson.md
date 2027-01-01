# Row filters and column masks by group

HR keeps one employees table. HR admins see everything, payroll sees every row but not SSNs, and the EMEA HR team sees only EMEA rows with SSN and salary masked. Anyone else sees no rows.

## What you'll do

Model the row filter and the two column masks in uc.json. The SQL you'd run in Databricks is below.

## Row filters

A row filter is a SQL function in Unity Catalog that returns a BOOLEAN. Rows where it returns FALSE are left out. Group checks use is_account_group_member.

```sql
CREATE FUNCTION hr.people.region_filter(region STRING)
RETURNS BOOLEAN
RETURN CASE
  WHEN is_account_group_member('hr_admins') THEN TRUE
  WHEN is_account_group_member('payroll')   THEN TRUE
  WHEN is_account_group_member('emea_hr')   THEN region = 'EMEA'
  ELSE FALSE
END;

ALTER TABLE hr.people.employees SET ROW FILTER hr.people.region_filter ON (region);
-- To remove it: ALTER TABLE hr.people.employees DROP ROW FILTER;
```

## Column masks

A column mask takes the column's value and returns it or a masked value of the same type. Each column can have one mask.

```sql
CREATE FUNCTION hr.people.ssn_mask(ssn STRING)
RETURN CASE WHEN is_account_group_member('hr_admins') THEN ssn ELSE '***-**-****' END;

CREATE FUNCTION hr.people.salary_mask(salary DECIMAL(10,2))
RETURN CASE
  WHEN is_account_group_member('hr_admins') OR is_account_group_member('payroll') THEN salary
  ELSE CAST(NULL AS DECIMAL(10,2))
END;

ALTER TABLE hr.people.employees ALTER COLUMN ssn SET MASK hr.people.ssn_mask;
ALTER TABLE hr.people.employees ALTER COLUMN salary SET MASK hr.people.salary_mask;
-- To remove one: ALTER TABLE hr.people.employees ALTER COLUMN ssn DROP MASK;
```

## Rules to remember

- Apply filters and masks to tables. They can't be applied to views.
- To apply one you must own the table, or have MANAGE and SELECT on it, and have EXECUTE on the function with USE CATALOG and USE SCHEMA on its parents.
- Filters and masks only narrow what a principal can already read. Readers still need SELECT.
- For the same rules across many tables, Databricks recommends ABAC policies instead (exercise E64).

## What this run proves

- Your row filter is applied to the table, returns BOOLEAN and keeps the right rows for each group and none for anyone else; your SSN and salary masks return the column's type and show real values only to the right groups; and the readers keep their SELECT, as the Unity Catalog row filter and column mask docs describe, checked against a model on this PC.

## What it doesn't prove

- That the SQL functions compile or return the right rows: nothing runs here, and group membership isn't known on this PC.
- ABAC policies, which apply filters and masks by tags across many tables (exercise E64).
