-- Whether the member asked for squad news as well, and what was last told of each player of the
-- member's squad, so a news line is told once: one row per subscription and player, keyed by
-- FPL's player code, holding the player's status, FPL's chance and the time of its news line.
ALTER TABLE subscriptions ADD COLUMN squad_news INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS squad_news_told (
  subscription_id TEXT NOT NULL,
  player_code INTEGER NOT NULL,
  told TEXT NOT NULL,
  PRIMARY KEY (subscription_id, player_code)
);
