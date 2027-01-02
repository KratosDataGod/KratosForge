# ABAC: governed tags and policies that mask PII across a catalog

The crm catalog holds SSNs and emails in several schemas, with more tables coming. Tag the data once and let ABAC policies on the catalog mask PII and hide EU rows from US analysts.

## What you'll do

In uc.json, tag the new SSN column, write the three policies, keep the backup job working, remove what would conflict, and leave the grants alone.

## How ABAC works

- Governed tags are key-value pairs defined at the account level, such as pii = ssn.
- A policy is attached to a catalog, schema or table and applies to every table below it whose tags match.
- Databricks recommends attaching policies at the highest applicable level, usually the catalog.
- Tables and schemas inherit tags from their parents. Columns don't: tag each column directly.
- TO names who the policy applies to. EXCEPT names who is exempt and sees real values.
- Policies only restrict tables users can already read. They still need SELECT.
- Only one distinct mask can resolve for a column and user, and one row filter for a table and user. If two apply, Databricks blocks access with an error. A hand-applied mask on the same column counts.
- Deep clones aren't supported on tables protected by a policy unless the principal running them is exempt.

## Tag a column

```sql
ALTER TABLE crm.support.tickets
ALTER COLUMN caller_ssn
SET TAGS ('pii' = 'ssn');
```

Tagging needs APPLY TAG on the object, and ASSIGN on a governed tag.

## Column mask policy

```sql
CREATE POLICY mask_ssn
ON CATALOG crm
COLUMN MASK crm.governance.mask_last4
TO crm_readers EXCEPT privacy_officers, `3b9e1c74-0d2a-4f6b-8e15-a7c4d2f90b68`
FOR TABLES
MATCH COLUMNS has_tag_value('pii', 'ssn') AS col
ON COLUMN col;
```

## Row filter policy

```sql
CREATE POLICY hide_eu_rows
ON CATALOG crm
ROW FILTER crm.governance.non_eu
TO us_analysts EXCEPT `3b9e1c74-0d2a-4f6b-8e15-a7c4d2f90b68`
FOR TABLES
WHEN has_tag_value('sensitivity', 'high')
MATCH COLUMNS has_tag('geo_region') AS region
USING COLUMNS (region);
```

Creating a policy needs MANAGE on the securable (or owning it) and EXECUTE on the function. Write mask_email yourself, and drop the old hand-applied mask:

```sql
ALTER TABLE crm.sales.customers ALTER COLUMN ssn DROP MASK;
SHOW EFFECTIVE POLICIES ON TABLE crm.sales.customers;
```

## What this run proves

- Your model tags the new SSN column, attaches mask_ssn, mask_email and hide_eu_rows to the crm catalog with the right functions, principals, exceptions and tag conditions, exempts the backup service principal, removes the conflicting hand-applied mask, and keeps the readers' grants, as the Unity Catalog ABAC docs describe, checked against a model on this PC.

## What it doesn't prove

- That the policies, tags or functions are created or enforced: no Unity Catalog metastore is used here, and nothing is masked or filtered on this PC.
- Who may create and assign governed tags (account-level tag permissions and ASSIGN), compute requirements, and policy quotas.
