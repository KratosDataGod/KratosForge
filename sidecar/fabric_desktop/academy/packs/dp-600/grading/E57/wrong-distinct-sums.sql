SELECT f.store_id, sum(DISTINCT f.amount) AS sales, sum(DISTINCT t.target) AS target
FROM fact_sales AS f JOIN store_targets AS t ON t.store_id = f.store_id AND t.month = '2026-03'
GROUP BY f.store_id ORDER BY f.store_id;
