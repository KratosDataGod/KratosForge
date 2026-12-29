CREATE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key,
       CAST(d AS DATE) AS date,
       year(d) AS year, month(d) AS month, monthname(d) AS month_name,
       year(d) + CASE WHEN month(d) >= 7 THEN 1 ELSE 0 END AS fiscal_year,
       (month(d) + 5) % 12 + 1 AS fiscal_month,
       dayofweek(d) IN (0, 6) AS is_weekend
FROM range(TIMESTAMP '2025-07-01', TIMESTAMP '2026-07-01', INTERVAL 1 DAY) AS t(d);

SELECT fiscal_year, fiscal_month, month_name, count(*) AS days, sum(CAST(is_weekend AS INTEGER)) AS weekend_days,
       min(date_key) AS first_key
FROM dim_date GROUP BY ALL ORDER BY fiscal_year, fiscal_month;
