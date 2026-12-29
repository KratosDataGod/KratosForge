SELECT COALESCE(region, 'No region') AS region,
       count(*) AS customers,
       count(email) AS with_email,
       avg(rating) AS avg_rating,
       count(*) FILTER (WHERE tier IS DISTINCT FROM 'Gold') AS not_gold
FROM customers
GROUP BY 1 ORDER BY region;
