CREATE TABLE tailscale_devices (
    -- Tailscale's stable node id. It stays the same when the device is renamed.
    node_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    os TEXT,
    address TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    removed_at TEXT
);
