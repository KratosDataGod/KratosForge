SELECT m.month_start, count(e.event_id) AS events
FROM month_ranges AS m LEFT JOIN events AS e ON date_trunc('month', e.event_ts) = m.month_start
WHERE date_trunc('month', e.event_ts) < TIMESTAMP '2026-03-01'
GROUP BY m.month_start ORDER BY m.month_start;
