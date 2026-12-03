CREATE TABLE coach_runs (
  id              INTEGER PRIMARY KEY,
  question        TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('running', 'done', 'failed')),
  started_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  finished_at     TEXT,
  tool            TEXT NOT NULL,
  answer          TEXT,
  tool_calls_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tool_calls_json)),
  error_kind      TEXT,
  error_message   TEXT
);
