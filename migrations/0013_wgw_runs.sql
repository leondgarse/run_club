-- WGW's runs for the Pace vs heart rate chart, pushed each morning by WGW's private hook (POST /api/wgwruns).
-- Behind the passcode like TJH/SJH's own logs; never in the public wgw.json. Only these fields, no other health data.
CREATE TABLE IF NOT EXISTS wgw_runs (
  date     TEXT NOT NULL,      -- YYYY-MM-DD (local)
  start    TEXT NOT NULL,      -- HH:MM, so two runs on one day stay apart
  km       REAL NOT NULL,
  duration TEXT NOT NULL,      -- moving time, h:mm:ss or m:ss
  hr       INTEGER,            -- average HR
  max_hr   INTEGER,            -- the run's max HR (sets the easy ceiling like TJH/SJH's "Max HR" field)
  PRIMARY KEY (date, start)
);
