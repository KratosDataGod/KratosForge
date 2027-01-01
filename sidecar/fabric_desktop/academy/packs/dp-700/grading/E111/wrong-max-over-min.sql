WITH s AS (
    SELECT stage_id, COUNT(*) AS tasks,
           MIN(duration_ms) AS median_ms,
           MAX(duration_ms) AS max_ms,
           ROUND(MAX(duration_ms) * 1.0 / MIN(duration_ms), 1) AS skew_ratio
    FROM spark.tasks
    GROUP BY stage_id
)
SELECT stage_id, tasks, median_ms, max_ms, skew_ratio, skew_ratio >= 5 AS skewed
FROM s
ORDER BY stage_id;
