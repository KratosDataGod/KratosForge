CREATE TABLE fact_inventory_snapshot AS
WITH days AS (SELECT CAST(d AS DATE) AS day FROM range(TIMESTAMP '2026-05-01', TIMESTAMP '2026-05-06', INTERVAL 1 DAY) AS t(d)),
     daily AS (SELECT movement_date AS day, product_id, sum(qty_change) AS change FROM movements GROUP BY ALL)
SELECT CAST(strftime(days.day, '%Y%m%d') AS INTEGER) AS date_key, o.product_id,
       o.on_hand + sum(COALESCE(daily.change, 0)) OVER (PARTITION BY o.product_id ORDER BY days.day) AS on_hand
FROM days CROSS JOIN opening AS o
LEFT JOIN daily ON daily.day = days.day AND daily.product_id = o.product_id;

SELECT date_key, product_id, on_hand FROM fact_inventory_snapshot ORDER BY product_id, date_key;
