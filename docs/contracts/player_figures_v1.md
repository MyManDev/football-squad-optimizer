# Player figures (`player_figures_v1`)

What the game states about each player of a capture beside his price: his points over the
season so far and the share of all the game's teams that hold him. The league pages draw
both next to the league's own counts (Lig Röntgeni). The device-plan table
(`league_device_plan_v1.md`) names the same players with their club, position and price and
is not changed by this document.

## Where it is

`data/device/<capture>/player-figures.json`, beside the capture's device-plan table
(`player_figures_path` in `src/squadopt/contracts/league_tree.py`). The weekly publication
writes it once per capture, after the table (`write_player_figures` in
`src/squadopt/application/league_publication.py`). No directory line names it: a page finds
it from the table's own path, with the table's digest as the address's version.

The document is optional. A capture whose bootstrap yields no row publishes without it, and a
page draws these figures only where the document is there and is the capture's own.

## Shape

The file is the league views' envelope (`contract_version`, `generated_at_utc`,
`source_kind`) around this payload (`player_figures_v1.schema.json`):

| Field | Meaning |
| --- | --- |
| `contract_version` | `player_figures_v1` |
| `season` | The season of the capture, as `2026-27` |
| `source_snapshot_id` | The capture the figures were read from |
| `players` | One row per element, in element id order |

A row:

| Field | Meaning |
| --- | --- |
| `element_id` | The season's element id, as the picks and the live points name the player |
| `total_points` | The game's `total_points` at the capture: his points over the season so far |
| `selected_by_tenths` | The game's `selected_by_percent` at the capture, in tenths of a per cent (`123` is 12.3) |

An element whose bootstrap record lacks its id, its points or a share between 0 and 100 has no
row. A reader treats a player without a row as a player without these figures.

## What the figures are

Both are the game's own statements at the capture, copied without arithmetic. The share is a
share of teams that hold the player. It is not a chance of anything, and nothing in this
document is a forecast.

## Written and held by

- Written by `player_figures` in `src/squadopt/application/player_figures.py`.
- Read by `web/src/features/league/xray/playerFigures.ts`.
- Held by `tests/unit/test_player_figures.py` and `web/src/features/league/xray/playerFigures.test.ts`.
