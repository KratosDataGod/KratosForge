# Factless fact for promotion coverage

The sales fact only has rows when something sold, so it can't say which promoted products sold nothing. Promotions are recorded with a first and a last day, and two of them overlap.

## What you'll do

Design and build a factless fact with one row for each day, product, store and promotion that was running, including the promotion's last day, so the team can ask which promoted products didn't sell.

## Background

A factless fact records that something happened or was in effect, with no measure: here, that a product was on promotion in a store on a day. Counting its rows answers coverage questions, and comparing it with the sales fact answers 'what was promoted but didn't sell'.

Choose the grain carefully. With the promotion in the grain, overlapping promotions are two rows, so you can still tell which promotion ran.

Dates here are formatted with DuckDB's `strftime`; in a Fabric Warehouse the T-SQL is `FORMAT` or `CONVERT`, and the rest of the query is the same.

## On your own

Work out the grain, the date expansion and the key columns yourself. The final SELECT tells you the columns it reads.

## Before you start

- E45

## What this run proves

- Your SQL ran on this PC with DuckDB; the coverage fact has every promoted day at the right grain, so unsold promotions show up.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- How the fact is refreshed as promotions change, which a load process handles.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
