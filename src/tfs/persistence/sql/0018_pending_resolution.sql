ALTER TABLE pending_proposals ADD COLUMN resolution TEXT CHECK (resolution IN ('saved', 'dismissed', 'stale'));
ALTER TABLE pending_proposals ADD COLUMN resolved_at TEXT;
