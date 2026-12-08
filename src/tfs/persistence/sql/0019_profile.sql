CREATE TABLE profile (
  id         INTEGER PRIMARY KEY CHECK (id = 1),
  first_name TEXT,
  place      TEXT,
  latitude   REAL CHECK (latitude BETWEEN -90 AND 90),
  longitude  REAL CHECK (longitude BETWEEN -180 AND 180),
  weather    INTEGER NOT NULL DEFAULT 0 CHECK (weather IN (0, 1)),
  CHECK ((latitude IS NULL) = (longitude IS NULL))
);
