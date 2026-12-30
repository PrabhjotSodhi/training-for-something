-- The messages each phone wants.
ALTER TABLE message_phones ADD COLUMN morning INTEGER NOT NULL DEFAULT 1 CHECK (morning IN (0, 1));
ALTER TABLE message_phones ADD COLUMN workouts INTEGER NOT NULL DEFAULT 1 CHECK (workouts IN (0, 1));
ALTER TABLE message_phones ADD COLUMN problems INTEGER NOT NULL DEFAULT 1 CHECK (problems IN (0, 1));
-- What phones were already told: a workout's record, or a connection and when it last worked.
CREATE TABLE sent_messages (
  key      TEXT PRIMARY KEY NOT NULL,
  sent_at  TEXT NOT NULL
);
-- The person's own name for a device, in place of the one it came with.
ALTER TABLE tailscale_devices ADD COLUMN given_name TEXT;
ALTER TABLE phone_pairings ADD COLUMN given_name TEXT;
