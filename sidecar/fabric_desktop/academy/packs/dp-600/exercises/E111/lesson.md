# Read a Performance Analyzer recording and pick the fix

Cindercone Coffee's Store performance page feels slow, and three people have three different fixes in mind. The analyst recorded the page three times with Performance Analyzer. Before anyone changes a measure, the BI lead wants the numbers averaged per visual and a fix for each slow one that matches where its time actually goes.

## What you'll do

Average three Performance Analyzer recordings of a report page per visual and step, find where each slow visual spends its time, and pick the fix that matches: tune the DAX, simplify the visual or cut the visuals on the page.

## How it runs here

Your script runs on this PC with Python, Polars and DuckDB, on seeded data in the exercise folder. Check my work reads the files it writes. Nothing connects to a service.

## Notes

- **Recording.** In Power BI Desktop: View > Performance analyzer, Start recording, then Refresh visuals. Each visual gets a line per step; Export saves the recording as a .json file.
- **DAX query** is the time from the visual sending its query until results return. A long DAX query points at the measure, the model or the number of tables and relationships involved.
- **Visual display** is the time to draw the visual, including web images and geocoding. A long display points at the visual: too many data points, or an expensive visual type.
- **Other** is query preparation, waiting for other visuals and background work. When a visual's query and display are quick but Other is long, the page has too many visuals; Microsoft's guidance is to keep a page to the visuals it needs.
- **Direct query** shows for DirectQuery sources; this page is Import, so it has none.

## Common mistakes

- Rewriting a card's measure when its DAX query takes 30 ms and it waits 1.5 s in Other.
- Judging from one recording, or adding the runs instead of averaging them.
- Acting on every visual, including ones that are already fast.

## What this run proves

- Your script ran on this PC, averaged the three recordings per visual and step, and wrote the right total, biggest step and fix for each of the eight visuals.

## What it doesn't prove

- That you can record with Performance Analyzer in Power BI Desktop: perf_runs.csv is a simplified, seeded copy of three recordings, not the .json file Export saves.
- That the fixes make the page faster: no report, model or DAX runs here.

## Sources

- [Use Performance Analyzer to examine report element performance](https://learn.microsoft.com/power-bi/create-reports/desktop-performance-analyzer)
- [Optimization guide for Power BI](https://learn.microsoft.com/power-bi/guidance/power-bi-optimization)
