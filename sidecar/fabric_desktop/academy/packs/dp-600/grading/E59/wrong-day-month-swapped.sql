CREATE TABLE all_sales AS
SELECT 'East' AS source, order_no AS order_id, sold_on AS sale_date, total AS amount FROM east_sales
UNION ALL
SELECT 'West', CAST(id AS VARCHAR), CAST(try_strptime(date_text, '%d/%m/%Y') AS DATE), CAST(amount_cents / 100 AS DECIMAL(10,2))
FROM west_sales;
SELECT source, order_id, sale_date, amount FROM all_sales ORDER BY sale_date, order_id;
