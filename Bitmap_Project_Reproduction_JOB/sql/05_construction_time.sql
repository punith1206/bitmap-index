SYSTEM FLUSH LOGS;

SELECT
    extract(query, 'INSERT INTO ([a-zA-Z0-9_]+)') AS table_name,
    round(query_duration_ms, 2) AS duration_ms,
    event_time
FROM system.query_log
WHERE type = 'QueryFinish'
  AND event_date >= today()
  AND query LIKE 'INSERT INTO bitmap_year%'
ORDER BY event_time;
