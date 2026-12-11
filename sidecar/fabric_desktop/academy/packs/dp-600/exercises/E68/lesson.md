# Read a visual query's steps and predict its result

At Saltmarsh Gardens, a merchandiser built a visual query on the warehouse to total shipped sales by region and says the 300 order from the new pop-up store is missing from the totals. Before anyone changes the query, you trace what each step does with the eight sample orders.

## What you'll do

Predict the rows after each step, which order the merge drops, the grouped result, the row count if the merge were left outer, and two things the editor does.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- The visual query editor is a no-code way to query a warehouse: drag tables onto the canvas and apply Power Query steps such as Merge queries as new. Only read-only SELECT statements run; DDL and DML aren't supported. View SQL shows the T-SQL behind the applied steps, and the query can be saved as a view or as a table (visual query editor).
- Join kinds: inner keeps only matching rows from both tables; left outer keeps all rows from the left table and the matching rows from the right; left anti keeps only the left rows with no match (merge queries overview).
- Group by groups rows by the values in one or more columns and adds aggregate columns: Sum adds up a column's values, Count rows counts the rows in each group, Count distinct rows counts the distinct rows (Group by).

## Common mistakes

- Counting the rows the filter removes as if they were still there: o4 and o8 never reach the merge.
- Expecting an inner merge to keep every order: the order for a store that isn't in Stores disappears.
- Adding a row for a region with no orders, such as East: an inner merge only produces matching rows.
- Treating Count rows as Count distinct rows: two identical-looking orders are still two rows.
- Expecting a visual query to update data: it only reads.

## What this run proves

- Your row counts, dropped rows and grouped result follow the filter, inner merge and group-by steps the way the visual query editor, merge queries and group by pages describe them, checked against a model on this PC.

## What it doesn't prove

- That you can build the query in the visual query editor: nothing runs here, and no warehouse is queried.
- How null keys, data types or query folding change a merge.
- Sorting, Keep top rows and the other Power Query steps.

## Sources

- [Query using the visual query editor](https://learn.microsoft.com/en-us/fabric/data-warehouse/visual-query-editor)
- [Merge queries overview (join kinds)](https://learn.microsoft.com/en-us/power-query/merge-queries-overview)
- [Group by (Power Query)](https://learn.microsoft.com/en-us/power-query/group-by)
