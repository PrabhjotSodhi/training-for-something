-- One look at the day's numbers each morning, and the coach run it started if something stood out.
CREATE TABLE morning_checks (
  local_date    TEXT PRIMARY KEY NOT NULL,
  created_at    TEXT NOT NULL,
  signals_json  TEXT NOT NULL CHECK (json_valid(signals_json)),
  coach_run_id  INTEGER REFERENCES coach_runs(id),
  sent_at       TEXT
);
-- Phones that asked for the morning message. The browser gives each its own address and keys.
CREATE TABLE message_phones (
  endpoint    TEXT PRIMARY KEY NOT NULL,
  p256dh      TEXT NOT NULL,
  auth        TEXT NOT NULL,
  created_at  TEXT NOT NULL
);
