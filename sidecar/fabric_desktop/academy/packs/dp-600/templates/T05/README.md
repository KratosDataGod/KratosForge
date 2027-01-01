# T05 Manufacturing analytics semantic model

Objectives 3.1.2 (Implement a star schema for a semantic model) and 3.1.7 (Choose a storage mode). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A small manufacturing star schema that is also a composite model:

- **Production** (fact, Import): one row per machine, shift, product and day. It holds units produced, scrap units and machine minutes, plus the four keys.
- **Machine** (dimension, DirectQuery): reads the machine register live from a SQL source. The server and database are placeholders (your-server.database.windows.net and your-database).
- **Shift**, **Product**, **Date** (dimensions, Import): sample rows in M, like the fact.
- Seven measures in display folders: Units, Scrap Units, Good Units, Machine Hours, Scrap Rate, Yield and Units per Machine Hour. Scrap Rate and Yield use DIVIDE, so no output gives blank, not an error.
- Yield is good units divided by all units started. That's the quality part of an OEE-style score. Availability and performance need planned time and ideal cycle time, which this model doesn't hold.
- Key columns and the numeric fact columns are hidden, so reports summarize through the measures.

### Storage modes in this model

Each table has a storage mode, set on its partition with `mode:`. Import stores a snapshot of the data in the model, so you refresh it to get new rows. DirectQuery stores no data and sends a query to the source each time a visual loads. A model with tables in more than one storage mode is a composite model. Here four tables are Import and Machine is DirectQuery.

### Source groups and limited relationships

All Import tables form one source group. Each DirectQuery source forms its own source group. A relationship inside one source group is regular (unless it's many-to-many). A relationship from one source group to another is always limited. So Production to Machine is limited, and the other three relationships are regular.

A limited relationship behaves differently:

- Joins use inner join semantics. A production row whose machine key has no match in Machine drops out when you group by a Machine column. It doesn't show under a blank row.
- RELATED can't fetch a Machine column from Production.
- Row-level security has topology restrictions across it.

If Machine came from the same source as the fact, Dual mode on Machine would keep the relationship regular. Here the fact is sample data in M, so Dual doesn't apply.

A query sent to one source can carry values from another. For example, a visual that groups by a Production column and filters Machine can send those values to the SQL source in its query. Think about that if any of the data is confidential.

### The DirectQuery part needs a real source

The Machine partition points at a placeholder server. It won't load until you point it at a real SQL source with a dbo.Machine table that has MachineKey, Machine, Line and Plant columns, and MachineKey values 1, 2 and 3 to match the sample fact. Until then, only the Import tables have data.

## Sample totals to check

These don't use Machine, so they hold before you connect the DirectQuery source.

| Measure | Expected |
| --- | --- |
| Units | 2,000 |
| Scrap Units | 60 |
| Good Units | 1,940 |
| Machine Hours | 32.0 |
| Scrap Rate | 3.0% |
| Yield | 97.0% |
| Units per Machine Hour | 62.5 |

By shift:

| Shift | Units | Scrap Units | Scrap Rate | Yield |
| --- | --- | --- | --- | --- |
| Day | 1,200 | 28 | 2.3% | 97.7% |
| Night | 800 | 32 | 4.0% | 96.0% |

By product:

| Product | Units | Scrap Units | Scrap Rate |
| --- | --- | --- | --- |
| Steel Bracket | 950 | 28 | 2.9% |
| Alloy Hinge | 650 | 20 | 3.1% |
| Brass Hinge | 400 | 12 | 3.0% |

Machine minutes add up to 1,920, which is 32 hours.

## Files

- `tables/Production.tmdl`, `tables/Machine.tmdl`, `tables/Shift.tmdl`, `tables/Product.tmdl`, `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Point the Machine partition at your SQL source, or switch it to Import if the register changes rarely.
- Swap each Import partition's sample rows for your source (a lakehouse or warehouse table).
- If the fact and Machine come from one source, consider DirectQuery for the fact and Dual for the dimensions, as in T49.
- Mark Date as the date table in Power BI Desktop.
- Check Power BI Desktop's security warning about combining sources before you publish.

## Sources

- [Use composite models in Power BI](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-composite-models)
- [Table storage mode in Power BI semantic models](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-storage-mode)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-relationships-understand)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
