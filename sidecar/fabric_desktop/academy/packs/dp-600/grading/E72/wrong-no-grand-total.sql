SELECT region,
       CASE WHEN GROUPING(category) = 1 THEN 'All categories' ELSE COALESCE(category, 'Uncategorized') END AS category,
       sum(amount) AS sales
FROM sales GROUP BY GROUPING SETS ((region, category), (region));
