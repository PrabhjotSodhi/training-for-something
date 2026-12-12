CREATE TABLE session_streams (
  record_id  TEXT NOT NULL REFERENCES source_records (id) ON DELETE CASCADE,
  metric     TEXT NOT NULL,
  data_json  TEXT NOT NULL,
  PRIMARY KEY (record_id, metric)
);
