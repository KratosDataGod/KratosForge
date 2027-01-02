# Cut model size: high-cardinality columns and split date-times

Harbor Outfitters' Sales table is about 300 million rows and the model no longer fits its capacity. Nobody reports on Row GUID or Order Comment. Reports group by day and, for the operations team, by hour of the day, but never by minute or second, yet OrderDateTime is stored to the second. Amount is a floating-point number.

## What you'll do

Shrink an imported fact table by removing columns no report uses, splitting a date-time into a date key and an hour, and storing money as a fixed decimal.

## What the change set must hold

- Row GUID and Order Comment removed from Sales.
- OrderDateTime replaced by OrderDateKey (a whole number, hidden) related to Date, and Order Hour (0 to 23).
- Amount stored as decimal, not double.
- The model passes the rules for integer keys, no floating-point columns and hidden foreign keys.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set removes Row GUID, Order Comment and OrderDateTime from Sales, adds OrderDateKey related to Date and Order Hour, and leaves no floating-point column, non-integer key or visible foreign key, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- How much smaller the model gets. No data is loaded, so sizes aren't measured.
- The Power Query steps that would compute OrderDateKey and Order Hour from the source.

## Read on Microsoft Learn

- [Data reduction techniques for Import modeling](https://learn.microsoft.com/power-bi/guidance/import-modeling-data-reduction)
