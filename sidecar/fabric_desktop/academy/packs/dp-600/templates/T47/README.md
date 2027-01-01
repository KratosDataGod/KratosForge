# T47 Field parameter measure picker

Objective 3.1.5 (Implement calculation groups, dynamic format strings and field parameters). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

- **Sales**: three sample rows and three base measures (Sales Amount, Units and Order Count).
- **Measure Picker**: a field parameter. It's a calculated table whose DAX is a list of tuples, one per field:

```dax
{
    ("Sales Amount", NAMEOF('Sales'[Sales Amount]), 0),
    ("Units", NAMEOF('Sales'[Units]), 1),
    ("Order Count", NAMEOF('Sales'[Order Count]), 2)
}
```

Each tuple has three values, and they become three columns:

| Column | From | Role |
| --- | --- | --- |
| Measure Picker | Value1 | The display name. It's the one you put in a slicer and a visual. Sorted by the order column. |
| Measure Picker Fields | Value2 | The NAMEOF reference, hidden. It carries `extendedProperty ParameterMetadata = {"version":3,"kind":2}`, the marker that makes this table a field parameter. |
| Measure Picker Order | Value3 | The order the fields appear in, hidden. |

The display name column also has `relatedColumnDetails` with `groupByColumn: 'Measure Picker Fields'`. This layout follows the field parameter in the TMDL script on Microsoft Learn's chart conditional formatting page.

## Sample totals to check

| Selected in the picker | Expected |
| --- | --- |
| Sales Amount | 110.00 |
| Units | 6 |
| Order Count | 2 |

SO-3002 has two lines, so it counts once in Order Count.

## Things to know

- Use three columns per field with unique values in each. Extra columns in the tuples aren't supported and can give unexpected results.
- To add a field, add a tuple with the next order number. NAMEOF keeps the reference valid if the measure is renamed in Desktop.
- A field parameter can mix measures and columns. This one uses measures only.
- Without the ParameterMetadata extended property the table is an ordinary calculated table, and the slicer won't switch fields.
- The easiest way to start one is Modeling > New parameter > Fields in Power BI Desktop. Then compare what Desktop saved with these files.

## Files

- `tables/Sales.tmdl`
- `tables/Measure Picker.tmdl`

## Next steps when you adapt it

- Swap the Sales sample rows for your source and list your own measures in the tuples.
- Add a slicer on Measure Picker and a visual that uses Measure Picker, then switch between the measures.
- Rename the display names in the first value of each tuple to the words your readers use.

## Sources

- [Use field parameters to let report readers change visuals](https://learn.microsoft.com/en-us/power-bi/create-reports/power-bi-field-parameters)
- [Apply conditional formatting to chart lines and legends in Power BI](https://learn.microsoft.com/en-us/power-bi/visuals/power-bi-visualization-conditional-formatting-chart-line-legends)
- [Work with TMDL view](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-tmdl-view)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
