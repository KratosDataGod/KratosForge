SELECT month_start, sales, sum(sales) OVER (PARTITION BY year(month_start) ORDER BY month_start) AS ytd,
       lag(sales, 3) OVER (ORDER BY month_start) AS prior_year_sales,
       round((sales - lag(sales, 3) OVER (ORDER BY month_start)) * 100 / lag(sales, 3) OVER (ORDER BY month_start), 1) AS yoy_pct
FROM monthly_sales ORDER BY month_start;
