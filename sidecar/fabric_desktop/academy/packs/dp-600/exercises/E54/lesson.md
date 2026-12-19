# When not to denormalize

Harrow Supply's analyst flattened everything into one wide sales table because 'one table is always faster'. Some reports are now wrong and the model keeps growing. The data lead asks which flattening steps to keep and which to undo before the next release.

## What you'll do

Decide when flattening related tables into one makes analysis simpler and faster, and when it doesn't: dimension attributes copied into facts, mixed grains, many-to-many links, rapidly changing values and order numbers.

## Notes

- A fact table is normalized when it stores only keys, like ProductKey. If it also stores product details such as category, colour and size, it's denormalized; aim for normalized fact and dimension tables ([star schema](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)).
- The exception: a snowflake dimension (product, subcategory, category in three tables) is usually best combined into one model table. That gives a hierarchy across the levels and shorter filter chains, at the cost of some redundant storage for large dimensions ([star schema](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)).
- Avoid mixing dimension and fact in one table, and load each fact table at one consistent grain ([star schema](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)).
- When a salesperson can belong to one or more regions, a bridging (factless fact) table of salesperson key and region key is the recommended way to relate the two dimensions ([star schema](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema), [many-to-many guidance](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-many-to-many)).
- An attribute that changes often, like a stock's market price, is usually stored as a fact table measure, not as a dimension column ([star schema](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)).
- A lone order number needed for filtering can stay on the fact table as a degenerate dimension; with order number and order line number both needed, a degenerate dimension table is a good design ([star schema](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)).

## Common mistakes

- Copying product attributes onto every sales row because the export arrived that way.
- Appending monthly targets into a daily sales table so it all sits in one place.
- Flattening a many-to-many link into the fact table, which repeats fact rows.
- Keeping a snowflake of one-column tables when a single dimension would give a hierarchy.

## What this run proves

- KNOWLEDGE ONLY: you can say for each scenario whether to flatten tables or keep them apart, with the reason and source page shown afterwards.

## What it doesn't prove

- That you can reshape the tables: nothing is loaded, merged or run here. This is knowledge only.
- Measuring the size or speed of a real model before and after the change.

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Many-to-many relationship guidance](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-many-to-many)
