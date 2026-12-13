CREATE INDEX heart_rate_by_day
ON source_records (local_date, start_utc, json_extract(values_json, '$.value'))
WHERE kind = 'measurement' AND metric = 'heart_rate' AND deleted_at IS NULL;
