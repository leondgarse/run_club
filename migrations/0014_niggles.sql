-- Niggles: a pain a runner (TJH/SJH) reports on the site, tracked until they mark it gone (functions/api/niggle.js).
-- Each day's one-tap check (better / same / worse / gone, optional pain 0-10) is a row in niggle_checks.
-- The daily suggestion reads them (public/rehab.js: stage, allowed calls, rehab). WGW's health data stays off the site.
CREATE TABLE IF NOT EXISTS niggles (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  person      TEXT NOT NULL,
  part        TEXT NOT NULL,      -- a key of NIGGLE_PARTS (public/rehab.js)
  side        TEXT,               -- left / right / both, or NULL
  started     TEXT NOT NULL,      -- YYYY-MM-DD
  pain        INTEGER,            -- 0-10 when reported, or NULL
  status      TEXT NOT NULL DEFAULT 'active',  -- active / gone
  resolved_on TEXT,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS niggles_person ON niggles (person, status);
CREATE TABLE IF NOT EXISTS niggle_checks (
  niggle_id INTEGER NOT NULL,
  date      TEXT NOT NULL,        -- one check per day; a second tap the same day replaces it
  trend     TEXT NOT NULL,        -- better / same / worse / gone
  pain      INTEGER,
  PRIMARY KEY (niggle_id, date)
);
