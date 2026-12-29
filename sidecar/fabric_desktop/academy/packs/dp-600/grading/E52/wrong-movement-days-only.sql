CREATE TABLE fact_inventory_snapshot AS
WITH days AS (SELECT CAST(d AS DATE) AS day FROM range(TIMESTAMP '2026-05-01', TIMESTAMP '2026-05-06', INTERVAL 1 DAY) AS t(d)),
 daily AS (SELECT movement_date AS day, product_id, sum(qty_change) AS change FROM movements GROUP BY ALL)
SELECT CAST(strftime(daily.day, '%Y%m%d') AS INTEGER) AS date_key, o.product_id,
       o.on_hand + sum(daily.change) OVER (PARTITION BY o.product_id ORDER BY daily.day) AS on_hand
FROM daily JOIN opening AS o ON o.product_id = daily.product_id;
SELECT date_key, product_id, on_hand FROM fact_inventory_snapshot ORDER BY product_id, date_key;
