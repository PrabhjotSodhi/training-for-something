CREATE TABLE uploads (
  id            INTEGER PRIMARY KEY,
  kind          TEXT NOT NULL CHECK (kind IN ('food', 'lab')),
  path          TEXT,
  sha256        TEXT,
  content_type  TEXT NOT NULL,
  bytes         INTEGER NOT NULL,
  text          TEXT,
  received_at   TEXT NOT NULL,
  coach_run_id  INTEGER NOT NULL REFERENCES coach_runs(id),
  result_json   TEXT CHECK (json_valid(result_json)),
  closed_as     TEXT CHECK (closed_as IN ('confirmed', 'discarded')),
  closed_at     TEXT,
  CHECK ((path IS NULL) = (text IS NOT NULL))
);
