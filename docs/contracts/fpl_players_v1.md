# FPL players v1

Contract: `fpl_players_v1`. The schema is
[`fpl_players_v1.schema.json`](fpl_players_v1.schema.json) and the synthetic example is
[`fpl_players_v1.examples.json`](fpl_players_v1.examples.json).

The FPL forwarder ([ADR 0012](../architecture/decisions/0012-fpl-forwarder.md), amendment of
2026-12-18) answers `GET /api/v1/fpl/players` with this document: for every player FPL lists,
his status, the chance of playing FPL states for the next round, FPL's news line and when it
was written, his price and how far the price moved this gameweek. It is read from FPL's
`bootstrap-static/` on the visitor's request and trimmed to the fields below; names, clubs,
positions, points and ownership stay with the weekly run.

The weekly run publishes the device's table once a day, shortly after FPL's daily price change.
This document carries what moves between two runs: a player ruled out at a Friday press
conference, a doubt cleared, a price that rose on a day the run did not publish. The site joins
it to the published table by `code` (the table's player ids are FPL's codes), draws each
player's flag and price from it, and applies the capture's own availability rule to the newest
status before the device solves (`league_device_plan_v2`'s `availability` block).

## Fields

| Field | Meaning |
| --- | --- |
| `contract_version` | Exactly `fpl_players_v1`. |
| `source_time` | When the forwarder read the bootstrap (UTC, ISO 8601, ending in `Z`). A last good copy keeps its original time. |
| `players` | One row per player FPL lists, in `id` order, no `id` and no `code` twice. |

Each player keeps eight of FPL's fields under FPL's names:

| Field | Meaning |
| --- | --- |
| `id` | FPL's element id for this season. |
| `code` | FPL's player code, the id the weekly run's tables use. |
| `status` | `a` available, `d` doubtful, `i` injured, `s` suspended, `u` unavailable (left the club or on loan), `n` not eligible to play. Any other value makes FPL's answer unreadable, as it stops the weekly run. |
| `chance_of_playing_next_round` | The chance FPL states, a whole percentage in steps of 25, or `null` where FPL states none. |
| `news` | FPL's news line as FPL writes it, empty when there is none. |
| `news_added` | When FPL wrote the news line (UTC, ISO 8601, ending in `Z`), or `null` for a player never flagged. A time FPL writes in another form is restated in this one, and one that reads as no time is `null`: the field is only shown, so it never makes FPL's answer unreadable. |
| `now_cost` | The price in tenths of a million. |
| `cost_change_event` | How far the price moved since the start of the current gameweek, in tenths, negative for a fall. |

## The availability rule the site applies

The rule is the capture's (`src/squadopt/prediction/availability.py`,
`captured_availability_rule_v1`): a stated chance takes precedence and is read as that share of
the player's points; with no stated chance, `a` keeps them all, `d` keeps half, and `i`, `s`, `u`
and `n` keep none. The site applies it to this document's status for the gameweek being decided
and to nothing later.

## How long a copy lives

Ten minutes. FPL rewrites its news on the hour and the half hour and changes prices once a day,
so a page shows news at most a few minutes behind FPL's. The bootstrap is FPL's largest
document; the events route reads the same bootstrap and keeps its own copy for an hour.
