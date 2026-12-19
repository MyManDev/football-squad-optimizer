# half_time_report_v1

A league's half-time report, `half-time.json` in the league's published tree: what each member's
first half was, in a few figures, and the league's awards. `scripts/build_half_time_report.py`
writes it once a season, after the game has finished and checked the half's last gameweek, and no
weekly run builds or removes it. The page that draws it is reached only by its own address.

The file has the league tree's envelope. Its payload names this contract, the season, the league
(`league_id`, `league_name`) and the `gameweeks` it covers, and holds `members`, the highest
place first, and `awards`.

## A member

A week's points are net of what its transfers cost. A place is 1 plus the number of members who
did better, so equals share one.

| Field | Meaning |
| --- | --- |
| `entry_id`, `team_name`, `manager_name` | Who it is |
| `total_points`, `place` | The table at the end of the half |
| `places`, `points` | One value for each of `gameweeks`: the place in the league after it and its net points; null before the member joined |
| `best_week`, `worst_week` | `gameweek`, `points`, the `place` those points had in the league that week, and `over_average`, the points above the league's mean, rounded. The earliest of equals |
| `captain` | `points`, what the armband's players brought with the armband counted, after the game's own substitutions; `place` by it; `best`, the one week that brought most (`gameweek`, `name`, `points`); `big_weeks`, the weeks that brought 20 or more |
| `transfers` | `count`, and the `best` and `worst` one (`gameweek`, `sold`, `bought`, `points`, `weeks`), or null with none |
| `bench` | `points` left on the bench after substitutions, a Bench Boost's week left out; `most`, the week with the most; `place`, where the fewest points are first |
| `chips` | Each chip played, in order: `name`, `gameweek` and `points`, the week's score less what it would have been without the chip by the game's own rules. A Free Hit is set against the squad of the week before; a Wildcard has null |

A transfer's points are those of the player bought less those of the one sold, over the weeks the
new one stayed in the squad. A Free Hit's week counts for neither. The weeks of a Wildcard and of a
Free Hit hold no transfer: they change a squad and not a player. Moves that pass through a place
more than once before one deadline are one change.

## An award

`award` is one of `captain`, `week`, `climb`, `fall`, `best_transfer`, `worst_transfer` and
`bench` (the most points left on one). `holders` lists everyone who shares it: `entry_id` and the
figures that won it, `points` (with `gameweek` for a week), `from` and `to` for a climb or a fall
in places from the first gameweek to the last, or the transfer itself. An award nobody earned is
absent: nobody climbed, nobody fell, no transfer was made or none cost points.
