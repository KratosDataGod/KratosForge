SELECT s.region, sum(s.amount) AS total, count(*) AS orders FROM sales AS s
LEFT JOIN products AS p ON p.product_id = s.product_id WHERE p.category = 'Bikes'
GROUP BY s.region ORDER BY total DESC LIMIT 3;
