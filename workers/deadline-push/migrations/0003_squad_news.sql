-- Whether the member asked for squad news as well, and what was last told of the squad.
ALTER TABLE subscriptions ADD COLUMN squad_news INTEGER NOT NULL DEFAULT 0;

-- What was last told of each player of a subscription's squad: one row per subscription, a
-- JSON object from FPL's player code to the notification's language, status and detail as they
-- read, so each change is told once.
CREATE TABLE IF NOT EXISTS squad_news_told (
  subscription_id TEXT PRIMARY KEY,
  told TEXT NOT NULL
);

-- One row: the source time of the newest copy of the forwarder's players a run has read, so an
-- older copy (another data centre's, or a last-good one) is never read as news; and the last
-- subscription a run went through, so the next run starts after it and every member has a turn.
CREATE TABLE IF NOT EXISTS squad_news_source (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  source_time TEXT NOT NULL,
  cursor_created_at TEXT,
  cursor_id TEXT
);
