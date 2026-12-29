CREATE MACRO sales_between(start_date, end_date) AS TABLE
    SELECT store_name, sum(amount) AS sales FROM sales
    WHERE sale_date >= DATE '2026-02-01' AND sale_date < DATE '2026-03-01' GROUP BY store_name;
SELECT 'Feb' AS period, * FROM sales_between(DATE '2026-02-01', DATE '2026-03-01')
UNION ALL
SELECT 'Mar' AS period, * FROM sales_between(DATE '2026-03-01', DATE '2026-04-01')
ORDER BY period, store_name;
