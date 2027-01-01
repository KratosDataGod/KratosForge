CREATE SCHEMA events;
CREATE TABLE events.file_events AS SELECT * FROM (VALUES
  (1, 'FileCreated', 'Files/landing/sales/2026-12-01.parquet', 1000, TIMESTAMP '2026-12-01 06:00:00'),
  (2, 'FileDeleted', 'Files/landing/sales/2026-11-01.parquet', 0, TIMESTAMP '2026-12-01 06:00:30'),
  (3, 'FileCreated', 'Files/landing/sales/2026-12-01.parquet', 1000, TIMESTAMP '2026-12-01 06:00:01'),
  (4, 'FileCreated', 'Files/landing/salesforce/accounts.parquet', 5000, TIMESTAMP '2026-12-01 06:10:00'),
  (5, 'FileCreated', 'Files/landing/sales/2026-12-02.csv', 800, TIMESTAMP '2026-12-02 06:00:00'),
  (6, 'FileCreated', 'Files/landing/sales/2026-12-02.parquet', 0, TIMESTAMP '2026-12-02 06:01:00'),
  (7, 'FileCreated', 'Files/landing/sales/2026-12-02.parquet', 2048, TIMESTAMP '2026-12-02 06:01:20')
) AS t(event_id, event_type, path, size_bytes, event_time);
