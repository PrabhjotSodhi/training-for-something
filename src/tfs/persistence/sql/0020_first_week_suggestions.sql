-- The first-week plan from the welcome screen is a suggestion with no missed item behind it.
CREATE TEMP TABLE pending_proposals_old AS SELECT * FROM pending_proposals;
DROP TABLE pending_proposals;
CREATE TABLE pending_proposals (
  coach_run_id   INTEGER PRIMARY KEY REFERENCES coach_runs(id),
  item_id        TEXT REFERENCES plan_items(id),
  item_version   INTEGER,
  proposal_json  TEXT NOT NULL CHECK (json_valid(proposal_json)),
  preview_json   TEXT NOT NULL CHECK (json_valid(preview_json)),
  created_at     TEXT NOT NULL,
  resolution     TEXT CHECK (resolution IN ('saved', 'dismissed', 'stale')),
  resolved_at    TEXT,
  CHECK ((item_id IS NULL) = (item_version IS NULL))
);
INSERT INTO pending_proposals
SELECT coach_run_id, item_id, item_version, proposal_json, preview_json, created_at,
       resolution, resolved_at
FROM temp.pending_proposals_old;
DROP TABLE temp.pending_proposals_old;
