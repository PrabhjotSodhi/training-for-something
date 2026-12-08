CREATE TABLE meals (
  id              TEXT PRIMARY KEY,
  local_date      TEXT NOT NULL,
  eaten_at        TEXT NOT NULL,
  utc_offset_min  INTEGER NOT NULL,
  title           TEXT NOT NULL,
  source          TEXT NOT NULL CHECK (source IN ('photo', 'text', 'manual')),
  upload_id       INTEGER REFERENCES uploads(id),
  created_at      TEXT NOT NULL,
  deleted_at      TEXT
);
CREATE INDEX meals_by_date ON meals(local_date) WHERE deleted_at IS NULL;

CREATE TABLE meal_items (
  meal_id     TEXT NOT NULL REFERENCES meals(id),
  seq         INTEGER NOT NULL,
  name        TEXT NOT NULL,
  portion     TEXT NOT NULL,
  grams       INTEGER CHECK (grams >= 0),
  kcal        INTEGER NOT NULL CHECK (kcal >= 0),
  protein_g   REAL NOT NULL CHECK (protein_g >= 0),
  carbs_g     REAL NOT NULL CHECK (carbs_g >= 0),
  fat_g       REAL NOT NULL CHECK (fat_g >= 0),
  confidence  TEXT CHECK (confidence IN ('high', 'medium', 'low')),
  basis       TEXT,
  PRIMARY KEY (meal_id, seq)
);
