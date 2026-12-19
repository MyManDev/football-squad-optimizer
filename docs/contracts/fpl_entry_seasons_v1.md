# FPL entry seasons v1

Contract: `fpl_entry_seasons_v1`. The schema is
[`fpl_entry_seasons_v1.schema.json`](fpl_entry_seasons_v1.schema.json) and the synthetic example is
[`fpl_entry_seasons_v1.examples.json`](fpl_entry_seasons_v1.examples.json).

The FPL forwarder ([ADR 0012](../architecture/decisions/0012-fpl-forwarder.md)) answers
`GET /api/v1/fpl/seasons?entries={1 to 10 entry ids, comma separated}` with this document: the
season to date of each entry asked for. Each one is that entry's own
[`fpl_entry_season_v1`](fpl_entry_season_v1.md), so a league's board reads its members ten at a
time instead of one request each.

## Fields

| Field | Meaning |
| --- | --- |
| `contract_version` | Exactly `fpl_entry_seasons_v1`. |
| `source_time` | When this answer was put together (UTC, ISO 8601, ending in `Z`). Each season carries its own `source_time`, when FPL was read for it. |
| `seasons` | One row per entry asked, in the order asked. |

Each row:

| Field | Meaning |
| --- | --- |
| `entry` | The entry asked for. |
| `status` | `ok` with a season; `not_found` where FPL has no such entry; `unavailable` where FPL could not answer and no copy is held. |
| `copy` | For an `ok` row, `miss` (read from FPL just now), `hit` (this data centre's copy) or `last-good` (FPL failed, and the last good copy is served with its own `source_time`). `null` otherwise. |
| `season` | The `fpl_entry_season_v1` document, or `null`. |

The answer is `200` when at least one row is not `unavailable`, and the forwarder's `503`
otherwise. `x-squadopt-fpl-cache` is `miss` when any season was read from FPL just now, else `hit`.
An id list that is empty, longer than ten, repeated or not positive integers is a `404`.

## Why ten, and where the copies are

A request may make 50 subrequests on the Worker's Free plan. For ten entries with no copy held,
each costs a cache lookup, FPL's history and the two copies it keeps, and the whole answer one
schedule read (a lookup, the site's fixture list and its copy) and the current week's fixtures:
44 operations. `workers/fpl-proxy/test/worker.test.mjs` counts them for a cold, a held, a failing
and an unknown list.

The answer keeps no copy of its own. It reads and writes the season route's copies, so an entry
read here is held for the single route and the other way round, and one copy lives as long as
`fpl_entry_season_v1` says.
