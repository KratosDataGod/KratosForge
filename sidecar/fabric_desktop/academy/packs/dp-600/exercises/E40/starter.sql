-- Create a table macro sales_between(start_date, end_date) that returns store_name and sales
-- (the total amount) for sale_date from start_date up to, but not including, end_date.


SELECT 'Feb' AS period, * FROM sales_between(DATE '2026-02-01', DATE '2026-03-01')
UNION ALL
SELECT 'Mar' AS period, * FROM sales_between(DATE '2026-03-01', DATE '2026-04-01')
ORDER BY period, store_name;
