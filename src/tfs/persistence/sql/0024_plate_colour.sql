ALTER TABLE profile ADD COLUMN plate_colour TEXT
  CHECK (plate_colour IN ('orange', 'blue', 'green', 'purple'));
