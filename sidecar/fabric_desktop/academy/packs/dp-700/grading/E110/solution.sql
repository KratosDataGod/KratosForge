WITH b AS (SELECT batch_id, row_count AS bronze_rows FROM monitor.layer_counts WHERE layer = 'bronze'),
     s AS (SELECT batch_id, row_count AS silver_rows FROM monitor.layer_counts WHERE layer = 'silver'),
     r AS (
        SELECT b.batch_id, b.bronze_rows,
               COALESCE(d.duplicates_removed, 0) AS duplicates_removed,
               COALESCE(s.silver_rows, 0) AS silver_rows
        FROM b
        LEFT JOIN s ON s.batch_id = b.batch_id
        LEFT JOIN monitor.silver_dedupe AS d ON d.batch_id = b.batch_id
     )
SELECT batch_id, bronze_rows, duplicates_removed, silver_rows,
       bronze_rows - duplicates_removed - silver_rows AS unexplained_rows
FROM r
WHERE bronze_rows - duplicates_removed - silver_rows <> 0
ORDER BY batch_id;
