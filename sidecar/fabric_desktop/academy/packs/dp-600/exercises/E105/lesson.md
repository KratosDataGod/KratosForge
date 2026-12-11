# Dynamic format strings for currency

Harbor Outfitters reports sales in the currency a reader picks in a slicer. Converted Sales was written with FORMAT so it shows €, £ or $, but FORMAT returns text: the line chart is empty and the totals sort as words. The Currency table already holds each currency's format string.

## What you'll do

Keep a currency measure numeric and move its currency symbol into a dynamic format string that reads the selected currency's format, with a fallback.

## What the change set must hold

- Converted Sales returns a number: Total Sales times the selected currency's rate, or 1 when no single currency is picked.
- No FORMAT in the measure's expression.
- A dynamic format string expression that returns the selected currency's Format, falling back to US dollars when no single currency is selected.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E104

## What this run proves

- Your change set makes Converted Sales an expression over [Total Sales] and Currency[Rate] without FORMAT, with a format string expression that uses SELECTEDVALUE ( Currency[Format], fallback ) with a fallback format, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- The text a visual would show for each currency. The format string expression is read, not evaluated.
- Display units on visuals, which can change how a dynamic format looks.

## Read on Microsoft Learn

- [Create dynamic format strings for measures](https://learn.microsoft.com/power-bi/create-reports/desktop-dynamic-format-strings)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
