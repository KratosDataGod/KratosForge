SELECT m.month_start, m.sales,
       sum(m.sales) OVER (PARTITION BY year(m.month_start) ORDER BY m.month_start) AS ytd,
       p.sales AS prior_year_sales,
       round((m.sales - p.sales) * 100 / p.sales, 1) AS yoy_pct
FROM monthly_sales AS m
LEFT JOIN monthly_sales AS p ON p.month_start = m.month_start - INTERVAL 1 YEAR
ORDER BY m.month_start;
