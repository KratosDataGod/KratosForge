-- E07 practice data: the clicks the gateway has written to bronze so far (arrival 1), and the late batch
-- it delivers between the two runs (arrival 2). Deterministic; nothing random.
CREATE SCHEMA bronze;
CREATE SCHEMA landing;
CREATE TABLE bronze.clicks AS SELECT click_id, user_id, page, user_agent, CAST(clicked_at AS TIMESTAMP) AS clicked_at,
  arrival FROM (VALUES
  (1, 10, '/home', 'Mozilla/5.0',    '2026-03-04 05:10:00', 1),
  (2, 11, '/cart', 'Googlebot/2.1',  '2026-03-04 05:20:00', 1),
  (3, 12, '/home', NULL,             '2026-03-04 05:31:00', 1),
  (4, 10, '/pay',  'Mozilla/5.0',    '2026-03-04 05:45:00', 1)
) AS t(click_id, user_id, page, user_agent, clicked_at, arrival);
CREATE TABLE landing.clicks_late AS SELECT click_id, user_id, page, user_agent, CAST(clicked_at AS TIMESTAMP) AS clicked_at,
  arrival FROM (VALUES
  (5, 13, '/home', 'Mozilla/5.0',    '2026-03-04 06:05:00', 2),
  (6, 14, '/home', 'AhrefsBot/7.0',  '2026-03-04 06:12:00', 2),
  (7, 11, '/cart', 'Safari/17.0',    '2026-03-04 06:40:00', 2)
) AS t(click_id, user_id, page, user_agent, clicked_at, arrival);
