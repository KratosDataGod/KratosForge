SELECT m.month_start, count(e.event_id) AS events
FROM month_ranges AS m
LEFT JOIN events AS e ON e.event_ts >= m.month_start AND e.event_ts <= m.next_month_start - INTERVAL 1 SECOND
GROUP BY m.month_start ORDER BY m.month_start;
