# A slow report page: too many visuals, too much detail

Saltmarsh Retail's Overview page takes about nine seconds to settle every time a manager changes a slicer. It holds 23 visuals, including 14 KPI cards and a table of every transaction. The BI lead ran Performance Analyzer and wants the page under the team's standard of ten visuals, with nothing the business uses lost.

## What you'll do

Read Performance Analyzer's times for a slow report page, see that most visuals are waiting on each other and one table pulls every row, and fix the page by moving visuals to drillthrough and tooltip pages, filtering the detail table and reducing the queries slicers send.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- **Performance Analyzer** (View > Performance analyzer, Start recording, Refresh visuals) lists each visual with its times: **DAX query** from sending the query to getting results, **Direct query** for DirectQuery sources, **Visual display** to draw it (including images and geocoding), and **Other**: query preparation, waiting for other visuals and background work.
- **Many visuals, long Other.** When a visual's DAX query and display are quick but Other is long, it's waiting its turn. The fix is fewer visuals on the page.
- **Move, don't delete.** Microsoft's guidance is to limit a page to the visuals it needs and put detail on drillthrough pages and report page tooltips.
- **Restrictive filters.** A table that lists every row makes its query and display slow; apply the most restrictive filter it can take, such as Top N.
- **Query reduction.** Optimize > Query reduction can add Apply buttons to slicers and the filter pane, so a selection sends its queries once.

## Common mistakes

- Tuning the cards' measures when their DAX query time is already milliseconds.
- Deleting visuals to meet a limit instead of moving them.
- Buying more capacity for a page design problem.

## What this run proves

- Your fixed page meets the team's standard: at most ten visuals on Overview, the rest moved to drillthrough or tooltip pages rather than deleted, the transactions table filtered to at most 10,000 rows, and Apply buttons on slicers and the filter pane, checked against a model on this PC.

## What it doesn't prove

- That the page is faster: no report renders and no DAX runs here.
- DAX or model changes, such as rewriting measures or reducing column cardinality, which other exercises cover.
- Which visuals a real business needs on its first page; the scenario's standard stands in for that.

## Sources

- [Use Performance Analyzer to examine report element performance](https://learn.microsoft.com/power-bi/create-reports/desktop-performance-analyzer)
- [Optimization guide for Power BI](https://learn.microsoft.com/power-bi/guidance/power-bi-optimization)
- [Optimize ribbon in Power BI Desktop](https://learn.microsoft.com/power-bi/create-reports/desktop-optimize-ribbon)
