    -- March sales versus target by store. The totals are too high: fix the query.
    SELECT f.store_id, sum(f.amount) AS sales, sum(t.target) AS target
FROM fact_sales AS f
JOIN store_targets AS t ON t.store_id = f.store_id
GROUP BY f.store_id ORDER BY f.store_id;
