# T08 Many-to-many bridge pattern

Objective 3.1.3 (Implement relationships, such as bridge tables and many-to-many relationships). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## The pattern

Customers can hold several accounts and accounts can have several holders. Model each entity as a dimension with an ID, add a bridging table with one row per customer-account pair, and relate the three tables with one-to-many relationships. Set one relationship (bridge to Account) to filter in both directions so a Customer filter reaches the Transaction fact table.

The sample rows are the ones in the many-to-many guidance: Account-01 balance 75, Account-02 balance 200, total 275. By customer: Customer-91 shows 75 and Customer-92 shows 275, and the total is still 275, because customer balances are non-additive (a joint account counts for each holder).

## What the files do, per the guidance

- The bridging table AccountCustomer is hidden, and so are all the ID columns.
- ID columns have Is Nullable turned off, so a refresh fails rather than silently dropping rows with missing IDs.
- Only one relationship is bi-directional.
- The two dimensions aren't related directly with many-to-many cardinality, which the guidance doesn't recommend.

## Files

- `tables/Account.tmdl`, `tables/Customer.tmdl`, `tables/AccountCustomer.tmdl`, `tables/Transaction.tmdl`
- `relationships.tmdl`

## Check after you paste

- [ ] Grouped by account: 75, 200, total 275.
- [ ] Grouped by customer: 75, 275, total 275.
- [ ] A text box or tooltip tells report users why the customer total isn't the sum of the rows.

## Sources

- [Many-to-many relationship guidance](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-many-to-many)
- [Understand star schema: factless fact tables](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
