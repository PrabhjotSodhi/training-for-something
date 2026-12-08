CREATE TABLE lab_reports (
  id TEXT PRIMARY KEY NOT NULL,
  upload_id INTEGER NOT NULL UNIQUE REFERENCES uploads(id),
  collected_on TEXT NOT NULL,
  lab_name TEXT,
  saved_at TEXT NOT NULL,
  deleted_at TEXT
);

CREATE TABLE lab_results (
  report_id TEXT NOT NULL REFERENCES lab_reports(id),
  seq INTEGER NOT NULL,
  marker TEXT NOT NULL,
  panel TEXT,
  value REAL,
  value_text TEXT NOT NULL,
  unit TEXT,
  range_low REAL,
  range_high REAL,
  range_text TEXT,
  page INTEGER NOT NULL CHECK (page >= 1),
  PRIMARY KEY (report_id, seq)
);
CREATE INDEX lab_results_marker ON lab_results(marker);
