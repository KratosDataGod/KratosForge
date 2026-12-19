SELECT COALESCE(region, 'All regions') AS region, COALESCE(category, 'All categories') AS category, sum(amount) AS sales
FROM sales GROUP BY ROLLUP (region, category);
