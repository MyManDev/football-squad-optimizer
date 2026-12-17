-- The chip the member's calendar plays and the gameweek it plays it in, for that week's
-- notification to name; null where the calendar plays none or has not been opened.
ALTER TABLE subscriptions ADD COLUMN chip_gameweek INTEGER;
ALTER TABLE subscriptions ADD COLUMN chip_name TEXT;
