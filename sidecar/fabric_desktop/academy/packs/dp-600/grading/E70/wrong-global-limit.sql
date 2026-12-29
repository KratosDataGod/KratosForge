SELECT category, product_name, sum(revenue) AS revenue,
       row_number() OVER (ORDER BY sum(revenue) DESC, product_name) AS rank_in_category
FROM sales GROUP BY ALL ORDER BY revenue DESC, product_name LIMIT 2;
