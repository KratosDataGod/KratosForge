CREATE TABLE sales_enriched AS
SELECT *, revenue - cost AS margin, round((revenue - cost) * 100 / NULLIF(revenue, 0), 1) AS margin_pct,
       CASE WHEN date_part('year', age(order_date, customer_birth)) < 25 THEN 'Under 25'
            WHEN date_part('year', age(order_date, customer_birth)) < 45 THEN '25-44'
            WHEN date_part('year', age(order_date, customer_birth)) < 65 THEN '45-64' ELSE '65+' END AS age_band,
       CAST(year(order_date) AS INTEGER) AS fiscal_year,
       'Q' || CAST(quarter(order_date) AS VARCHAR) AS fiscal_quarter
FROM sales;
SELECT order_id, margin, margin_pct, age_band, fiscal_year, fiscal_quarter FROM sales_enriched ORDER BY order_id;
