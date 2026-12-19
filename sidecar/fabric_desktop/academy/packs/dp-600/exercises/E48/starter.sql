    -- Create three views over dim_date:
    --   dim_order_date (order_date_key, order_date, order_month)
    --   dim_ship_date  (ship_date_key, ship_date, ship_month)
    --   dim_due_date   (due_date_key, due_date, due_month)
    -- month is dim_date.month_label.


    SELECT od.order_month, sd.ship_month, count(*) AS orders, sum(f.amount) AS amount,
       sum(CASE WHEN sd.ship_date > dd.due_date THEN 1 ELSE 0 END) AS late
FROM fact_orders AS f
JOIN dim_order_date AS od ON od.order_date_key = f.order_date_key
JOIN dim_ship_date AS sd ON sd.ship_date_key = f.ship_date_key
JOIN dim_due_date AS dd ON dd.due_date_key = f.due_date_key
GROUP BY ALL ORDER BY od.order_month, sd.ship_month;
