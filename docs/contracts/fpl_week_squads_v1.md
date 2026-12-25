# FPL week squads v1

Contract: `fpl_week_squads_v1`. The schema is
[`fpl_week_squads_v1.schema.json`](fpl_week_squads_v1.schema.json) and the synthetic example is
[`fpl_week_squads_v1.examples.json`](fpl_week_squads_v1.examples.json).

The FPL forwarder ([ADR 0012](../architecture/decisions/0012-fpl-forwarder.md)) answers
`GET /api/v1/fpl/squads?gw={gameweek}&entries={1 to 10 entry ids, comma separated}` with this
document: the fifteen each entry asked for held at one started week's deadline. Lig Röntgeni and
Oyuncular read a league's squads ten to a request with it, instead of one bundle per member and
week.

## Fields

| Field | Meaning |
| --- | --- |
| `contract_version` | Exactly `fpl_week_squads_v1`. |
| `gameweek` | The week asked for, one that has started. |
| `source_time` | When this answer was put together (UTC, ISO 8601, ending in `Z`). |
| `squads` | One row per entry asked, in the order asked. |

Each row:

| Field | Meaning |
| --- | --- |
| `entry` | The entry asked for. |
| `status` | `ok` with picks; `not_found` where FPL has no such entry, or the entry joined after that week; `unavailable` where FPL could not answer and no copy is held. |
| `copy` | For an `ok` row, `miss` (read from FPL just now), `hit` (this data centre's copy) or `last-good` (FPL failed, and the last good copy is served). `null` otherwise. |
| `picks` | The entry's picks of the week trimmed exactly as an item of [`fpl_entry_bundle_v1`](fpl_entry_bundle_v1.md)'s `picks` (chip, automatic substitutions, bank and value, and the fifteen in FPL's order with multiplier, captain and vice), or `null`. |

The answer is `200` when at least one row is not `unavailable`, and the forwarder's `503`
otherwise. `x-squadopt-fpl-cache` is `miss` when any row was read from FPL just now, else `hit`.
A week that has not started is a `404` whose `error` is `week_not_started`, a word of its own so
a reader never takes it for an older Worker's `not_found` for the whole route, and nothing is
kept for it. A missing or repeated parameter, a `gw` outside 1 to 38, or an id list that is
empty, longer than ten, repeated or not positive integers is a `404` (`not_found`).

FPL answers `404` for the picks of an entry it does not have, of a week before the entry joined,
and of a week it has not opened yet although the site's schedule says the week has started.
Only the entry tells them apart, so the forwarder reads the entry then, and only then: the first
two are an entry without a squad that week (`not_found`, kept as a copy), the last is FPL
failing, as a picks `404` is in a bundle, and the row is served from the last good copy or
`unavailable`, with nothing kept.

## Why ten, and where the copies are

A request may make 50 subrequests on the Worker's Free plan. For ten entries with no copy held,
each costs a cache lookup, FPL's picks for the week and the two copies it keeps, and the whole
answer one schedule read (a lookup, the site's fixture list and its copy) and, for the week
being played, that week's fixtures: 44 operations. An entry FPL answers `404` for costs no more:
its entry read takes the place of one of the two copies.
`workers/fpl-proxy/test/worker.test.mjs` counts them for a cold, a held, a failing and an unknown
list.

Each entry's picks of a week are kept under a copy of their own, so a squad read once is not
asked of FPL again while its copy lives; the answer itself keeps none. A week before the one
being played is settled, and its copy lives until the next deadline. The week being played
lives ten minutes until all its fixtures are finished, because FPL moves its automatic
substitutions into the picks until then, and until the next deadline after that.
