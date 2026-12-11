        CREATE TABLE fact_promo_coverage AS
        SELECT DISTINCT CAST(strftime(d.day, '%Y%m%d') AS INTEGER) AS date_key, p.product_id, p.store_id, min(p.promo_id) OVER () AS promo_id
        FROM promotions AS p,
             LATERAL (SELECT CAST(x AS DATE) AS day
                      FROM range(CAST(p.first_day AS TIMESTAMP), CAST(p.last_day AS TIMESTAMP) + INTERVAL 1 DAY, INTERVAL 1 DAY) AS t(x)) AS d;
        SELECT c.date_key, c.product_id, c.store_id, count(*) AS promotions,
       EXISTS (SELECT 1 FROM fact_sales AS s WHERE s.date_key = c.date_key AND s.product_id = c.product_id
               AND s.store_id = c.store_id) AS sold
FROM fact_promo_coverage AS c GROUP BY ALL ORDER BY c.date_key, c.product_id, c.store_id;
