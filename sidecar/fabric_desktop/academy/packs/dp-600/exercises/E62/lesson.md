# Impute or flag missing values with Polars

Temperature readings arrive with gaps when a sensor misses a poll, and one row came in with no sensor at all. The dashboard needs a value for every reading, but quality engineers must be able to see which ones were filled in.

## What you'll do

Clean sensor readings with Polars: drop rows with no sensor, fill missing temperatures with that sensor's median and flag every filled row, so analysts can tell measured values from imputed ones.

## Background

Missing values need a decision per column. A row with no key (here, no sensor) can't be placed, so drop it and count it. A missing measurement can be imputed, but the choice of value matters: the median of that sensor's readings resists outliers better than the mean, and a global value ignores that sensors read differently. Zero is almost never right for a temperature.

Always flag imputed values in their own column, so they can be excluded or explained later.

## Steps

1. Drop rows whose sensor_id is empty, and count them.
2. Compute each sensor's median temperature from its known readings.
3. Fill missing temperatures with their sensor's median, add imputed (true for filled rows), and write the outputs.

## What this run proves

- Your script ran on this PC and wrote clean readings: no sensorless rows, gaps filled with each sensor's median, and every filled row flagged.

## What it doesn't prove

- Whether imputing is right for your use case, which is a decision for the data's owners.
- Power Query's fill and replace steps, which do the same in a dataflow.

## Microsoft Learn

- [Using the data profiling tools](https://learn.microsoft.com/power-query/data-profiling-tools)
- [Polars user guide: missing data](https://docs.pola.rs/user-guide/expressions/missing-data/)
