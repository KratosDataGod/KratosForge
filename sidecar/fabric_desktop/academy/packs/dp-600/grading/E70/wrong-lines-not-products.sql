WITH ranked AS (SELECT *, row_number() OVER (PARTITION BY category ORDER BY revenue DESC, product_name) AS rank_in_category
                FROM sales)
SELECT category, product_name, revenue, rank_in_category FROM ranked
WHERE rank_in_category <= 2 ORDER BY category, rank_in_category;
