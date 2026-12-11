        CREATE TABLE fact_promo_coverage AS
        SELECT CAST(strftime(first_day, '%Y%m%d') AS INTEGER) AS date_key, product_id, store_id, promo_id FROM promotions;
        SELECT c.date_key, c.product_id, c.store_id, count(*) AS promotions,
       EXISTS (SELECT 1 FROM fact_sales AS s WHERE s.date_key = c.date_key AND s.product_id = c.product_id
               AND s.store_id = c.store_id) AS sold
FROM fact_promo_coverage AS c GROUP BY ALL ORDER BY c.date_key, c.product_id, c.store_id;
