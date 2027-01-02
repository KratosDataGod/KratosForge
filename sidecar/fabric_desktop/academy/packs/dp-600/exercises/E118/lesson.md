# Framing and refresh: when do new rows appear

Driftwood Telecom loads new customers and then their first orders into a lakehouse every night, and its Direct Lake model feeds the morning sales report. Last week a manager saw new customers with no orders at 01:10, and on another night the 03:00 report had no new rows at all. The BI lead wants to know what each setup shows at each time and which one to use.

## What you'll do

Predict when a Direct Lake model's reports see newly loaded rows under automatic updates, a scheduled refresh or a refresh at the end of the load, and choose the setup that never shows tables out of step.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- **Framing** is a Direct Lake refresh: it analyzes the latest Delta table metadata and points the model at the current Parquet files. It takes seconds and copies no rows.
- **What queries see.** Direct Lake queries read the versions fixed at the last framing. New Parquet files aren't visible until the next framing.
- **Keep your Direct Lake data up to date** (automatic updates) is on by default. It reframes when Delta changes are detected, table by table.
- **Turning it off.** Many teams turn automatic updates off and refresh the model as the pipeline's last step, after loading and maintaining every table, so reports never see one table ahead of another.
- **After reframing**, resident columns whose data changed can be evicted, so the next query may load (transcode) them again.

## Common mistakes

- Assuming every query reads the newest files: framing decides which files are read.
- Leaving automatic updates on for a load that must change several tables together.
- Thinking a Direct Lake refresh reimports the data like an Import refresh.

## What this run proves

- Your predictions match how framing works: Direct Lake queries see the table versions fixed at the last framing, automatic updates reframe changed tables as they change, and a refresh as the pipeline's last step shows all tables at once, checked against a model on this PC.
- You know a refresh reads Delta metadata only, and that changed columns may be loaded again after reframing.

## What it doesn't prove

- That a model reframed or any query ran: nothing connects to Fabric here.
- How long automatic updates take to reframe, which this model leaves out by querying well after each step.
- Fallback to DirectQuery, which returns the latest data whatever was framed.

## Sources

- [How Direct Lake works](https://learn.microsoft.com/fabric/fundamentals/direct-lake-how-it-works)
- [Direct Lake overview](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview)
