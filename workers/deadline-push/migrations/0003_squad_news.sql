-- Whether the member asked for squad news as well, and what was last told of the squad.
ALTER TABLE subscriptions ADD COLUMN squad_news INTEGER NOT NULL DEFAULT 0;

-- What was last told of each player of a subscription's squad: one row per subscription, a
-- JSON object from FPL's player code to the notification's status and detail as it read in the
-- member's language, so each change is told once.
CREATE TABLE IF NOT EXISTS squad_news_told (
  subscription_id TEXT PRIMARY KEY,
  told TEXT NOT NULL
);

-- The newest copy of the forwarder's players a run has read, by its source time, so an older
-- copy (another data centre's, or a last-good one) is never read as news.
CREATE TABLE IF NOT EXISTS squad_news_source (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  source_time TEXT NOT NULL
);
