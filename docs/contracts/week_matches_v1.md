# Live matches

`GET /api/v1/fpl/live/{gw}?view=matches` returns `week_matches_v1`: the
[activity view](week_activity_v1.md) whole, its unchanged `week_live_v1` document in `week` and
its `activity`, plus `matches`, each of the week's fixtures as it stands at the read. The view
reads the same two FPL documents as the other two (`event/{gw}/live/` and
`fixtures/?event={gw}`), asks FPL nothing more, and keeps its own fresh and last-good cache
copies. The plain route and `?view=activity` answer as before, so a page that reads them is not
touched by this view.

The schema is [`week_matches_v1.schema.json`](week_matches_v1.schema.json) and the synthetic
examples are [`week_matches_v1.examples.json`](week_matches_v1.examples.json).

## A match

One row per fixture of the week, in fixture id order, for exactly the fixtures `week.fixtures`
lists:

| Field | Meaning |
| --- | --- |
| `id` | FPL's fixture id, as in `week.fixtures`. |
| `started` | Whether the match has kicked off (FPL's `started`; none given reads as not started). |
| `full_time` | Whether the final whistle has gone (FPL's `finished_provisional`). The fixture's `finished` in `week` waits for FPL's confirmed bonus and can come hours later. |
| `minute` | The match minute FPL gives (`minutes`), a whole number from 0. |
| `home_score`, `away_score` | The score once the match has started, `null` before it. |

A match that has not started has no score and is not over. One side's score without the other,
a negative value, a missing field or a row for another fixture makes the fixture list
unreadable as matches. `matches` is then `null`, while `week` and `activity` stay as the
activity view would answer them: a view without matches never loses the score.

## Reading it

The LIVE page reads this view first and falls back to the activity view, then to the plain
route, where the forwarder answers 404 for it. A row of the page names its match by the clubs'
short names and the score, the player's own club first in weight, and the match minute while it
is played; without matches it shows what it showed before.
