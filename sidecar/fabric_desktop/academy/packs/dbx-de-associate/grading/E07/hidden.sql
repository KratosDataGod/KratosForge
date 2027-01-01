-- E07 grading data the learner never sees: other ids, a crawler in capitals, more clicks with no user
-- agent, and a late batch bigger than the first.
CREATE SCHEMA bronze;
CREATE SCHEMA landing;
CREATE TABLE bronze.clicks AS SELECT click_id, user_id, page, user_agent, CAST(clicked_at AS TIMESTAMP) AS clicked_at,
  arrival FROM (VALUES
  (40, 1, '/a', 'BINGBOT/2.0',  '2026-05-01 00:01:00', 1),
  (41, 2, '/b', NULL,           '2026-05-01 00:02:00', 1)
) AS t(click_id, user_id, page, user_agent, clicked_at, arrival);
CREATE TABLE landing.clicks_late AS SELECT click_id, user_id, page, user_agent, CAST(clicked_at AS TIMESTAMP) AS clicked_at,
  arrival FROM (VALUES
  (42, 3, '/a', 'Edge/120',        '2026-05-01 01:00:00', 2),
  (43, 4, '/c', NULL,              '2026-05-01 01:01:00', 2),
  (44, 5, '/c', 'slurp-bot',       '2026-05-01 01:02:00', 2),
  (45, 1, '/b', 'Firefox/121',     '2026-05-01 01:03:00', 2)
) AS t(click_id, user_id, page, user_agent, clicked_at, arrival);
