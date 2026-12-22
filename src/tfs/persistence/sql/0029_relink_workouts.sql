INSERT OR IGNORE INTO rebuild_dates
SELECT local_date FROM session_groups;
