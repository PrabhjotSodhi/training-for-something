ALTER TABLE coach_runs ADD COLUMN item_id TEXT REFERENCES plan_items(id);
ALTER TABLE coach_runs ADD COLUMN item_version INTEGER;
CREATE UNIQUE INDEX coach_runs_item ON coach_runs (item_id, item_version);

CREATE TABLE pending_proposals (
  coach_run_id   INTEGER PRIMARY KEY REFERENCES coach_runs(id),
  item_id        TEXT NOT NULL REFERENCES plan_items(id),
  item_version   INTEGER NOT NULL,
  proposal_json  TEXT NOT NULL CHECK (json_valid(proposal_json)),
  preview_json   TEXT NOT NULL CHECK (json_valid(preview_json)),
  created_at     TEXT NOT NULL
);
