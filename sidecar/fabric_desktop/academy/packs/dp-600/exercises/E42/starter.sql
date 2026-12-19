-- Create sales_enriched: every column of sales, plus
--   margin, margin_pct (1 decimal, NULL when revenue is 0), age_band, fiscal_year, fiscal_quarter ('Q1'..'Q4').
-- The fiscal year starts on 1 July and is named for the year it ends in.


SELECT order_id, margin, margin_pct, age_band, fiscal_year, fiscal_quarter FROM sales_enriched ORDER BY order_id;
