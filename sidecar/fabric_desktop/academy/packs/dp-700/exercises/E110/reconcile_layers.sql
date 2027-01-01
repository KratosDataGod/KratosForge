-- E110: list the batches whose rows don't add up between bronze and silver.
-- Columns: batch_id, bronze_rows, duplicates_removed, silver_rows, unexplained_rows; ordered by batch_id.
SELECT * FROM monitor.layer_counts;
SELECT * FROM monitor.silver_dedupe;
