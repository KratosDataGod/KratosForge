# Conformed product dimension for sales and inventory

Sales uses codes like SKU-001 and category names; the warehouse system uses 001 and one-letter category codes, and it stocks a product that hasn't sold yet. Merchandising wants units sold next to stock on hand by category.

## What you'll do

Build one product dimension that both the sales fact and the inventory fact use, from two systems that spell product codes and categories differently, so sales and stock line up by category.

## Background

A conformed dimension has the same keys and the same attribute values for every fact that uses it. Then two facts can be compared side by side (drilling across): aggregate each fact by the shared attribute, then join the results.

Build it from every source that has products, translate codes to one spelling, and keep one row per product. A product that only one system knows still needs a row, or its facts fall out of the comparison.

## Steps

1. Take products from sales_products, and from inventory_items with sku 'SKU-' || item_code and the category translated with category_codes.
2. Keep one row per sku; prefer the sales system's name and category when both have the product.
3. Create dim_product(sku, product_name, category) and run the final SELECT.

## What this run proves

- Your SQL ran on this PC with DuckDB; dim_product has one row per product from both systems, so sales and stock agree by category.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Keeping the two systems' codes in sync over time, which a master data process owns.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
