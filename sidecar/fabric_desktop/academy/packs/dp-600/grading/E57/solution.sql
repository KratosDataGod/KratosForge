WITH s AS (SELECT store_id, sum(amount) AS sales FROM fact_sales GROUP BY store_id),
     t AS (SELECT store_id, target FROM store_targets WHERE month = '2026-03')
SELECT s.store_id, s.sales, t.target
FROM s JOIN t ON t.store_id = s.store_id
ORDER BY s.store_id;
