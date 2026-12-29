SELECT CASE WHEN GROUPING(region) = 1 THEN 'All regions' ELSE region END AS region,
       CASE WHEN GROUPING(category) = 1 THEN 'All categories' ELSE COALESCE(category, 'Uncategorized') END AS category,
       sum(amount) AS sales
FROM sales
GROUP BY ROLLUP (region, category);
