PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS facts (
  user_id    TEXT NOT NULL,
  fact_key   TEXT NOT NULL,   -- name | city | pet | hobby | caregiver_name | caregiver_phone
  fact_value TEXT,
  created_at TEXT,
  PRIMARY KEY (user_id, fact_key)
);

CREATE TABLE IF NOT EXISTS messages (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    TEXT,
  role       TEXT,            -- 'user' | 'assistant'
  content    TEXT,
  created_at TEXT
);

CREATE TABLE IF NOT EXISTS mood_log (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    TEXT,
  score      REAL,            -- VADER compound (-1..1)
  label      TEXT,            -- 'low' | 'neutral' | 'high'
  created_at TEXT
);

-- NEW: simple reminders list (no scheduling)
CREATE TABLE IF NOT EXISTS reminders (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id    TEXT,
  text       TEXT,
  created_at TEXT
);
