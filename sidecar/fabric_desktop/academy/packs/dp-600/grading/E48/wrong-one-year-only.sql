        CREATE VIEW dim_order_date AS SELECT date_key AS order_date_key, date AS order_date, month_label AS order_month
            FROM dim_date WHERE year(date) = 2026;
        CREATE VIEW dim_ship_date AS SELECT date_key AS ship_date_key, date AS ship_date, month_label AS ship_month FROM dim_date;
        CREATE VIEW dim_due_date AS SELECT date_key AS due_date_key, date AS due_date, month_label AS due_month FROM dim_date;
        SELECT od.order_month, sd.ship_month, count(*) AS orders, sum(f.amount) AS amount,
       sum(CASE WHEN sd.ship_date > dd.due_date THEN 1 ELSE 0 END) AS late
FROM fact_orders AS f
JOIN dim_order_date AS od ON od.order_date_key = f.order_date_key
JOIN dim_ship_date AS sd ON sd.ship_date_key = f.ship_date_key
JOIN dim_due_date AS dd ON dd.due_date_key = f.due_date_key
GROUP BY ALL ORDER BY od.order_month, sd.ship_month;
