# Forecast record

`forecast_record_v1` is one document per season, `data/<season>/forecast-record.json`. For
every gameweek it records and every player in the game it holds the expected points the
site published before that gameweek's deadline, and the points the player scored. The
schema is `forecast_record_v1.schema.json`, written by `forecast_record_schema()` in
`src/squadopt/application/forecast_record.py` and shipped as
`data/schema/forecast_record_v1.schema.json`.

The published tree keeps one forecast table, the coming gameweek's device-plan table, and
every weekly publication replaces it. This document is what keeps a played week's forecast
on the site. It is a page document: the season ledger is not read or written for it, and
no measurement reads it.

## Shape

The document is columnar, so that 677 players over 38 gameweeks stay small enough to ship
to a phone.

- `season` and `points_scale`. The scale is 1000, the scale the device-plan table states
  its objective on (`expected_points_scale`), and a figure is rounded by the same rule
  (`scale_expected_points`, half up).
- `players`: every player a recorded forecast has named, each with `id` (the persistent
  player code), `element_id` (the season's element id, which the live week names a player
  by; null until a table or a capture states it), `name` (the short name the game shows),
  `team` and `position` (`GK`, `DEF`, `MID`, `FWD`). A player joins at the end of the list
  and never moves. His name, club and position are the latest table's.
- `gameweeks`, in order, one row per recorded gameweek:
  - `gameweek`, `deadline_utc`;
  - `forecast_snapshot_id` and `forecast_generated_at_utc`: the capture the forecast was
    made from and the stamp of the publication that carried it;
  - `expected_scaled`: one integer per player, in the order of `players`;
  - `actual`: one integer per player in the same order, or null while the week has no
    finished column;
  - `actual_snapshot_id` and `actual_captured_at_utc`: the capture the actual column was
    read from, null with it;
  - `actual_checked`: whether that capture's event list called the week finished and
    checked.

Absent is not zero. A player the week's table did not hold has a null expected figure. A
player the week's live document does not list has a null actual figure. A player who was
listed and did not play has the zero the game gave him.

The file is written without indentation, with one line per player and three per gameweek,
so a publication changes only the lines of the weeks it wrote.

## What a publication writes

`build_site` extends the record the tree already carries; it never rebuilds it. The weekly
run's site stage therefore extends it on every run, after the league stage has written the
capture's device-plan table into the same tree (`data/device/<capture>/device-plan.json`).

- **Expected.** The table's gameweek takes its expected column from the table when the
  table's `generated_at_utc` is before that gameweek's deadline, as the capture's own event
  list states it. A later run before the deadline replaces the column, so the column that
  stays is the last forecast published before the deadline. A table stamped at or after
  the deadline writes nothing, whether or not the week already has a column, and an older
  table never replaces a later one.
- **Actual.** Every recorded gameweek the capture shows over takes its actual column from
  the week's live document, read by player code (`live_event_outcomes`). A week is over
  when its event is finished and checked, or when every match of it is finished in the
  capture's fixture list (`gameweek_is_over`), which is the rule the published points and
  the league table move by. Every later publication reads the column again, so a figure
  the game's check corrects is corrected here. A checked column is not replaced by an
  unchecked reading, and no column by an older capture's.
- A gameweek enters the record with its expected column. A week no forecast was recorded
  for takes no actual column either.
- A capture of another season, a record that fails `check_forecast_record`, or a table that
  does not read changes nothing: the build says so on stdout and leaves the file as it is.
  A build with no capture keeps the record and lists it in `index.json`.

A settled publication carries the record with the rest of the season directory and holds it
to the schema the accepted tree froze.

## Backfill

`python -m scripts.backfill_forecast_record --league <id>` fills the expected columns of
the gameweeks the site published before this document existed. Its only source is the git
history of the published tree: every commit that changed the league's device-plan table,
read oldest first through the rule above, with the deadline the same commit's
`fixtures.json` states. For 2026-27 that is gameweeks 6 to 14; the first full table was
published for gameweek 6, so gameweeks 1 to 5 have no expected column and stay out of the
record. No commit carries what every player scored, so the backfill writes no actual
column: the first weekly run after it fills the played weeks from its capture, which holds
every played week's live document.

## The page that reads it

The forecast tab of Lig Röntgeni (`web/src/features/league/xray/`) reads the record with
`readForecastRecord` in `forecastRecord.ts`, which takes the envelope, the scale, the players
and each gameweek's two columns and refuses a document whose columns are not as long as the
player list. A gameweek counts for a player where both figures are known. For a gameweek whose
deadline has passed and whose `actual` is still null, the page reads the points from the FPL
forwarder's live week by `element_id` (ADR 0012), again once a minute while one of the live
gameweek's matches is played, so the tab is complete before the next publication writes the
column.

## Tests

`tests/unit/test_application_forecast_record.py` holds the committed schema to the function,
the two rules above, and the site build. `tests/unit/test_backfill_forecast_record.py` runs
the backfill on a small git history and holds the committed record to the contract.
`web/src/features/league/xray/forecastRecord.test.ts` reads the committed record with the
page's reader.
