CREATE SCHEMA monitor;
CREATE TABLE monitor.layer_counts AS SELECT * FROM (VALUES
  (1, 'bronze', 1000), (1, 'silver', 990),
  (2, 'bronze', 1200), (2, 'silver', 1150),
  (3, 'bronze', 800),
  (4, 'bronze', 500), (4, 'silver', 480),
  (5, 'bronze', 700), (5, 'silver', 690)
) AS t(batch_id, layer, row_count);
CREATE TABLE monitor.silver_dedupe AS SELECT * FROM (VALUES
  (1, 10), (3, 5), (4, 20), (5, 15)
) AS t(batch_id, duplicates_removed);
