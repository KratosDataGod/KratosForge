# Mapping table to enrich product categories

Source systems type categories by hand: Bikes, bike , HELMETS. Merchandising keeps category_map with the clean name for each spelling. Reports need one category per product.

## What you'll do

Enrich products with a clean category from a mapping table, matching despite case and stray spaces, and label anything the map doesn't know as Unmapped instead of losing it.

## Background

A mapping table turns messy source values into the names the business uses. It's data, so the business can add a spelling without a code change.

Join on a normalized key, such as lower and trimmed text, so 'bike ' and 'Bikes' find their row. Keep every product with a LEFT JOIN and label the ones the map doesn't cover, so they show up in reports and someone adds them to the map.

## Steps

1. LEFT JOIN products to category_map on lower(trim(source_category)).
2. Label products the map doesn't cover as Unmapped.
3. Create products_enriched with product_id, product_name and category.

## What this run proves

- Your SQL ran on this PC with DuckDB; every product has one category, matched whatever its case and spaces, and unknown ones say Unmapped.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Keeping the map up to date, which is a business process.

## Microsoft Learn

- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
