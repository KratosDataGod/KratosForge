# Flatten a snowflaked product hierarchy

The product hierarchy comes from the source in four tables. Report authors have to join all four every time, and products with no subcategory disappear. You'll flatten it into dim_product_flat.

## What you'll do

Denormalize a product, subcategory, category and department chain into one product dimension, keeping products whose subcategory is missing or unknown and labeling their levels Unknown.

## Background

A snowflake keeps each level of a hierarchy in its own table. A star schema flattens the levels into the dimension, so a report reads one table and filters by any level. Power BI models work best with flattened dimensions.

Each level is a LEFT JOIN from the level below, so a product with a missing parent is kept. COALESCE labels the missing levels.

## Steps

1. LEFT JOIN product to subcategory, subcategory to category, and category to department.
2. Label missing levels Unknown.
3. Create dim_product_flat with one row per product.

## What this run proves

- Your SQL ran on this PC with DuckDB; dim_product_flat has one row per product with every level, and missing levels say Unknown.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Hierarchies defined in a Power BI model, which build on the flattened columns.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
