# ADR 0012: The FPL forwarder, a separate Worker at /api/v1/fpl/*

- **Status:** accepted by İbo on 2026-11-01, under the owner's handover of the program to İbo
  (issue #978, comment 6548175771). It takes up the same-origin Worker that
  [ADR 0004](0004-cloudflare-pages-deployment.md) left as an option, and leaves ADR 0004's
  decision, a static Pages site, standing.
- **Date:** 2026-11-01
- **Decider:** İbo, who holds the decisions of #978 and its issues since 2026-10-31
- **Related:** [ADR 0003](0003-measurement-artifacts.md),
  [ADR 0004](0004-cloudflare-pages-deployment.md),
  [ADR 0005](0005-persistence-boundaries.md), [ADR 0006](0006-backend-hosting.md),
  [FPL forwarder probe](../../fpl_forwarder_probe.md),
  [live data source options](../../live_data_source_options.md),
  [official injury discovery](../../operations/official_injury_discovery.md),
  [`fpl_league_standings_v1`](../../contracts/fpl_league_standings_v1.md),
  [`fpl_entry_bundle_v1`](../../contracts/fpl_entry_bundle_v1.md),
  [`week_live_v1`](../../contracts/week_live_v1.md), issues #978, #979, #980, #983 and #1008

## Context

A visitor's browser cannot read FPL. FPL sends no `Access-Control-Allow-Origin` header and sets
`Cross-Origin-Resource-Policy: same-origin`, so a page on `squadopt.mymandev.com` gets nothing
back from `fantasy.premierleague.com`. The site therefore shows only the leagues and entries the
weekly run captured. The owner's direction is that any classic league and any entry should open,
with the plan computed on the visitor's device (#983 steps 3 and 4, #980 comment 6548150068).

ADR 0004 kept the Pages site static and named a same-origin Worker as an option for this, to be
built only if FPL answers requests that leave Cloudflare's network. The probe of #979 measured
that: its verdict was **served**, 147 of 147 scheduled standings probes in its window (#979
comment 6409696405, record #1241).

The owner said yes to #980 and to the two additions of #1008 (comment 6548150068): a trimmed live
week and the member's in-progress week in the entry bundle, both as comment 6409696721 scoped
them. İbo's decisions for the build are #980 comment 6559340452. This record states them.

## Decision

**1. A separate Worker on one route.** The forwarder is `workers/fpl-proxy/`, deployed as the
Worker `squadopt-fpl-proxy` on exactly one route, `squadopt.mymandev.com/api/v1/fpl/*` on the
`mymandev.com` zone, with no `workers.dev` address and no preview addresses. The Pages site is not
changed: its preflight still refuses `functions/` and `_worker.js`, and nothing it serves lives
under `/api/v1/fpl/`. The probe's prefix route, `/api/v1/fpl-probe*`, does not overlap this one.

**2. An allowlist of three GET routes.** Ids are positive integers written without a sign, a
leading zero or a decimal point. The query must be exactly what the route names, once.

| Route | Answers | Upstream reads |
| --- | --- | --- |
| `/api/v1/fpl/standings/{league}?page={1..1000}` | [`fpl_league_standings_v1`](../../contracts/fpl_league_standings_v1.md): one page of a classic league | `leagues-classic/{league}/standings/?page_standings={page}`; on a 404 for page 1, `leagues-h2h/{league}/standings/` once, to name a head-to-head league in the refusal, as the capture does |
| `/api/v1/fpl/entry/{entry}/bundle?gw={table gameweek}` | [`fpl_entry_bundle_v1`](../../contracts/fpl_entry_bundle_v1.md): what the device's entry readers take, and the member's current week | `entry/{entry}/`, `entry/{entry}/history/`, `entry/{entry}/transfers/`, the picks of the held week and of each week the Free Hit walk-back passes, the gameweek 1 picks when the history starts there, the current week's picks, and `fixtures/?event={current week}` |
| `/api/v1/fpl/live/{gameweek}` | [`week_live_v1`](../../contracts/week_live_v1.md) without member blocks, for the current week or an earlier one | `event/{gameweek}/live/` and `fixtures/?event={gameweek}` |
| `/api/v1/fpl/live/{gameweek}?view=activity`            | [`week_activity_v1`](../../contracts/week_activity_v1.md), the unchanged score with optional fixture-specific minutes, goals and assists | The same two live-week inputs; no additional upstream route                                                                                                                                                                                                           |
| `/api/v1/fpl/live/{gameweek}?view=matches`             | [`week_matches_v1`](../../contracts/week_matches_v1.md), the activity view whole and each fixture's score, minute and state              | The same two live-week inputs; no additional upstream route                                                                                                                                                                                                           |

Every other path answers a JSON 404; another method on one of the three paths answers a JSON
405. A bundle's table gameweek runs from 2 to the week after the latest started one, so its held
picks have been frozen at a deadline; a live week runs from 1 to the latest started one. Those
two refusals are JSON 404s too, and FPL is asked nothing for them.

**3. Trimmed, versioned documents only.** No answer is FPL's own JSON. Each document carries a
`contract_version` and only the fields its contract lists: the fields the device's readers take
(`web/src/features/league/entryState/parsers.ts` and `prices.ts`, the Python standings reader in
`src/squadopt/data/sources/fpl_live.py`) and the live inputs `week_live_v1` defines. A field FPL
adds is dropped, and an answer whose kept fields are not what the contract says is treated as
FPL failing (decision 5). `bootstrap-static` is never read: the weekly run publishes what the
device needs from it.

**4. The current week comes from the site.** The latest started gameweek and the next deadline
are read from the site's own `/data/fixtures.json` (`fixtures_v1`), kept for 5 minutes per data
centre. A deadline at the current instant has passed, as the capture's `next_open_deadline`
reads it.

**5. Short copies at the edge, and the last good one.** Each document is kept in the Cache API of
the Cloudflare data centre that served it, under a key below `/api/v1/fpl/.cache/v1/` that the
Worker itself answers with 404:

| Document | Kept for |
| --- | --- |
| A standings page | 10 minutes |
| A live week with a fixture not yet finished | 60 seconds |
| A live week whose fixtures are all finished | until the next deadline |
| A bundle while the current week has a fixture not yet finished, or its fixtures could not be read | 10 minutes, and never past the next deadline |
| A bundle once the current week's fixtures are all finished | until the next deadline |
| A league, page or entry FPL answers 404 for | 10 minutes |
| The schedule read from `/data/fixtures.json` | 5 minutes |

After the last deadline of the season, "until the next deadline" is one day, and no fresh copy
is kept longer than seven days. Beside each fresh copy a **last good copy** is kept under its own key,
for two days longer than the fresh one. When FPL answers 429 or 5xx, cannot be reached, or sends
an answer the Worker cannot read, and when the site's fixture list cannot be read, the last good
copy is served unchanged, with its original `source_time` and the header
`x-squadopt-fpl-cache: last-good`. Without one the answer is a JSON 503.

KV is not used. The Free plan allows 1,000 KV writes a day, and a fresh and a last good copy of
every document would spend that within a few hundred requests; the Cache API holds the copies
instead. Copies are per data centre, so two visitors far apart can see copies of different ages;
`source_time` says when each was read.

**6. The capture's honest user agent.** Every request to FPL sends
`squadopt/1.0 (private research; contact via repository owner)`, the `USER_AGENT` of
`src/squadopt/platform/fpl_capture.py`; a test fails if the two part. Cloudflare's own fetch
cache is bypassed (`cacheTtl: 0`), as the probe did, so the copies above are the only ones.

**7. JSON, marked, same origin only.** Every answer, refusals and errors included, is JSON with
`content-type: application/json; charset=utf-8`, `cache-control: no-store` and the header
`x-squadopt-fpl: 1`. A bypassed route falls through to the site's shell with status 200, so a
client rejects any answer without that header or with a wrong `contract_version` and falls back
to the published tree (#983 step 3). No CORS header is sent: only the site's own pages read it.

**8. Limits.** The zone's rate-limiting rule, `starts_with(http.request.uri.path, "/api/v1/")`
with 50 requests per 10 s per IP ([backend free hosting](../../backend_free_hosting.md)), is
written on the path alone, so it counts these routes too, together with the backend's: one
budget per visitor address. The Free plan allows 100,000 Worker requests a day, and every request
counts whether a copy answers it or FPL does. #980 is finished only when one week's count is
recorded under 10 percent of that.
The site's client keeps one tab under the rule: its reads start while fewer than 35 started in
the last 10 seconds, and the scoreboard's season reads, one per member of a standings page, while
fewer than 25 did and no page read waits (`web/src/features/league/forwarder/requestBudget.ts`).
The rest of the 50 is the backend's. Other tabs, other devices behind the same address and the
usage events count against the same 50, so the rule can still refuse a read with its 429. The
client then waits out the block (`Retry-After`, else 10 s, at most 30 s), holds every read of the
tab for that long, and sends the read again, at most twice, before it says `rate_limited`.

**9. Deployment.** `.github/workflows/deploy-fpl-proxy.yml` is dispatched by hand from the
default branch (`develop`) only, into the `cloudflare-workers` environment with its two secrets,
with the probe's pinned `wrangler-action` and wrangler 4.123.0. It deploys or deletes. Its smoke
asks `/api/v1/fpl/smoke`, which is none of the three routes, and passes only on the Worker's JSON
404 with the marker header, so the smoke asks FPL nothing. The node tests run in the CI web job
and again before a deploy. The first deploy follows İbo's yes after a preview of the routes'
answers, and needs the Workers token renewed before it expires on 2026-11-05.

## Terms note (D4)

**What was read.** Two readings of the Premier League terms are recorded in this repository:

- [Live data source options](../../live_data_source_options.md), checked on 2026-08-13. The terms
  permit downloading and printing "as is reasonable for your own private and personal use", and
  say the website and app "must not be used in any other way, including for commercial purposes,
  and you may not otherwise reproduce, re-utilise or redistribute it", naming the creation of a
  database as an example. That reading set the posture the capture keeps: local snapshots, a
  private and non-commercial project, nothing published or redistributed.
- [Official injury discovery](../../operations/official_injury_discovery.md), checked on
  2026-10-02. The terms restrict reuse, database extraction, redistribution and deep links
  without written approval, and the repository owner confirmed that no redistribution permission
  is held.

**What it means here.** On a strict reading, answering a visitor with data the Worker read from
FPL is redistribution, and no permission for it is held. This is a factual reading, not legal
advice.

**What the forwarder does to keep within as little of it as it can.**

- It relays, per request, only what that visitor asked for: one league page, one entry, or one
  week's live points. It reads nothing on a schedule and nothing nobody asked for.
- It serves trimmed, versioned documents holding the fields the device reads, never FPL's own
  JSON, and never `bootstrap-static`. The trimmed live data, `week_live_v1`, is covered by this
  note, as #1008's coordination (#980 comment 6046267275) required.
- It keeps no database: no KV, no D1, no other store. The only copies are the short ones of
  decision 5, in each data centre's cache, which expire by themselves.
- It records no visitor's request: the Worker's invocation logs are off, and its own log lines
  name a route's kind, a failure's kind and an HTTP status, never a league or entry id.
- The project stays private and non-commercial.

**Who accepted the risk.** İbo accepted this risk on 2026-11-01, before the first release, under
the owner's handover of the program (#978 comment 6548175771). If permission is refused, FPL
objects, or the project stops being private and non-commercial, the forwarder is deleted with
its workflow and the site falls back to the published tree.

## Consequences

- A visitor's device can read any classic league of up to 20 pages, any entry, and the live
  week, which #983 steps 3 and 4 and #1008's source A build on. Neither is wired by this record.
- A third deployment surface exists beside Pages and the backend. The site must keep working
  from the published tree when the forwarder is absent, down or refusing.
- The Free plan limits the CPU time of each request. The live route parses FPL's whole live
  document for a week, whose size and parse time this repository has not measured; the preview
  before the first release reads it.
- FPL's behaviour that no capture here records is read defensively: a 404 for a classic page 1
  is named head-to-head only when FPL's head-to-head table declares the league (as
  `classic_standings` in `src/squadopt/platform/fpl_capture.py` assumes), and the `fixtures`
  answer is filtered by `event` even though it is asked for one week.

## Rollback

Dispatch the workflow with `delete`. The route stops answering as the Worker within a minute or
so, the client rejects the site's shell that answers instead, and every page falls back to the
published tree. The Worker owns no data.

## When to revisit

If one week's request count approaches 10 percent of the Free plan's daily allowance; if FPL
starts refusing the forwarder's requests in a way the last good copy cannot cover; if permission
to redistribute is obtained or refused; or if the device needs a field the contracts do not
carry, which is a new contract version, not an edit.

From 2026-11-11 a member page in view reads the live week once a minute while one of its
member's players' matches is played (`week_live_v1`, "Read on page open"), so the request count
grows with viewers and match minutes: about 60 requests an hour for each followed page, each
counted by the Worker even when its cache answers. That is the growth to watch against the
first trigger above.

## 2026-11-06: country leagues

The owner requested Turkey (league 239) live this week. The forwarded standings limit is
now 1,000 pages, covering its 20,300 members. A request still fetches exactly one page,
and the browser renders only that page. Page jumps never fetch intervening pages.
This does not enroll country leagues in the weekly capture or baseline scheduler.

## 2026-11-07: the season and events routes

The owner's direction of 7 November is that every league works as the published one does:
a league the site does not publish gets a scoreboard, a race and a member history too, built
on the device from FPL's own data. Two GET routes join the allowlist, under the same rules
(decision 2's ids and queries, decision 3's trimmed documents, decision 5's last good copy):

| Route | Answers | Upstream reads |
| --- | --- | --- |
| `/api/v1/fpl/entry/{entry}/season` | [`fpl_entry_season_v1`](../../contracts/fpl_entry_season_v1.md): each played week's points, running total, ranks, transfers, hit, bank and value, and the chips played | `entry/{entry}/history/`; kept as a bundle is (until the next deadline once the current week is finished, ten minutes while it is played) |
| `/api/v1/fpl/events` | [`fpl_events_v1`](../../contracts/fpl_events_v1.md): each gameweek's `finished` and `data_checked` state, the game's average and highest score | `bootstrap-static/`, trimmed to the events; kept for one hour |

The season route reads the same history the bundle reads but keeps the week's points the
bundle leaves out, so a plan request and a scoreboard read stay two documents with two
cache lives. The events route is the one exception to "bootstrap-static is never read"
(decision 3): FPL publishes the game average and the highest score nowhere else. Only the
events' five fields leave the Worker; the bootstrap's players, clubs and prices stay with
the weekly run. The bootstrap is FPL's largest document, so the copy lives an hour, and the
Free plan's CPU limit is watched on the first live deploy as it was for the live route.
The terms note (D4) is unchanged: both documents are relayed per request and never stored
beyond the cache, and no league or entry id is logged.

## 2026-11-07: head-to-head leagues

The same direction brings head-to-head leagues in. Two more GET routes join the allowlist
under the same rules; the classic standings route still refuses a head-to-head league by
name, and these refuse a classic one (`classic_league`), so a page asks for one table or
the other, never both:

| Route | Answers | Upstream reads |
| --- | --- | --- |
| `/api/v1/fpl/h2h/{league}/standings?page={1..1000}` | [`fpl_h2h_standings_v1`](../../contracts/fpl_h2h_standings_v1.md): each team's record, head-to-head points and points for | `leagues-h2h/{league}/standings/?page_standings={page}`; on a 404 for page 1, `leagues-classic/{league}/standings/?page_standings=1` once, to name a classic league in the refusal; kept ten minutes |
| `/api/v1/fpl/h2h/{league}/matches?gw={1..38}&page={1..1000}` | [`fpl_h2h_matches_v1`](../../contracts/fpl_h2h_matches_v1.md): the week's pairings, both sides' points and the winner | `leagues-h2h-matches/league/{league}/?page={page}&event={gw}`, for the current week or an earlier one; kept ten minutes |

The pairings are what makes a head-to-head league's member page its own: the opponent of
the week is the rival a rival strategy is played against unless the member names another.
The terms note (D4) is unchanged.

## 2026-12-18: the players route

The owner chose live injury news and prices as the next job on 2026-12-18, after the
next-job survey listed both among the things the site shows too late. The weekly run publishes
the device's table once a day, half an hour after FPL's daily price change, so a player ruled
out at a press conference that afternoon kept his points on the page until the next morning,
and no page showed FPL's flag at all. One GET route joins the allowlist under the same rules:

| Route | Answers | Upstream reads |
| --- | --- | --- |
| `/api/v1/fpl/players` | [`fpl_players_v1`](../../contracts/fpl_players_v1.md): for every player, his status, the chance of playing FPL states for the next round, FPL's news line and when it was written, his price and its move this gameweek | `bootstrap-static/`, trimmed to those eight fields per player; kept ten minutes |

This is the second exception to "bootstrap-static is never read" (decision 3) and it ends the
2026-11-07 line that the bootstrap's players and prices stay with the weekly run: their status,
news and price now leave the Worker, and nothing else of them (names, clubs, positions, points,
ownership). The document names no league and no entry, so it is the same for every visitor and
its copy is shared by all of them. FPL rewrites its news on the hour and the half hour, so a
copy lives ten minutes. The terms note (D4) is unchanged in kind: the document is relayed per
request, kept only as decision 5's short copies, and logged by route kind only. What it relays
is more of FPL's own words: the news line goes out as FPL writes it, and the site turns it into
its own words before it shows it. The site keeps working without the route: a page with no
answer shows the published tree's numbers, as it does when the forwarder is absent.

## 2026-12-20: several seasons in one read

A league the site does not publish builds its board on the device from one season per member
(2026-11-07 above). On a full standings page that is fifty reads, and the zone's rate rule lets a
browser start only part of them in ten seconds, so a large public league waited about twenty
seconds for its board on 2026-12-06. One GET route joins the allowlist under the same rules:

| Route | Answers | Upstream reads |
| --- | --- | --- |
| `/api/v1/fpl/seasons?entries={1 to 10 ids}` | [`fpl_entry_seasons_v1`](../../contracts/fpl_entry_seasons_v1.md): the season route's own document for each entry, or that FPL has no such entry, or that it could not be read | `entry/{entry}/history/` for each entry whose copy is not held, and the current week's fixtures once |

The browser names the entries, from the standings page it already read, instead of asking for a
page's members: the answer can then never mix two standings, no cursor or roster check is
needed, and the copies it fills are the season route's own, shared with every other page. Ten
entries cost at most 44 of the 50 subrequests a Free plan request may make, counted by the node
tests. Trimming ten histories is under a millisecond of work on a developer machine; the
Worker's CPU for the route is watched after its first deploy, and `MAX_SEASONS_PER_READ` is the
one number to lower if it comes near the plan's 10 ms.

The zone's rule counts requests, not what they ask for, so one address may now have up to ten
histories read per request where a season read had one; a bundle already reads several documents
for one request. The entries' copies and the Worker's daily allowance bound it as before.

The site's reader, a change of its own, takes this route where the Worker serves it and reads
seasons one by one where an older Worker answers 404, so the two can be released in either
order. The terms note (D4) is unchanged: every document is relayed per request and kept
only as long as before, and no entry id is logged.

## 2026-12-22: several squads of one week in one read

Lig Röntgeni draws a league's squads for the week shown and the week before. A league the site
does not publish reads each member's fifteen from a bundle (2026-11-07 above): two bundles per
member, each six or more of FPL's documents, and on a full standings page a hundred requests
that the zone's rate rule spreads over several of its ten-second windows, so a fifty-team league
waited about twelve seconds for the page on 2026-12-06. The page needs only the fifteen of each
week, so one GET route joins the allowlist under the same rules:

| Route | Answers | Upstream reads |
| --- | --- | --- |
| `/api/v1/fpl/squads?gw={started week}&entries={1 to 10 ids}` | [`fpl_week_squads_v1`](../../contracts/fpl_week_squads_v1.md): each entry's picks of that week, trimmed as a bundle trims them, or that FPL has none, or that they could not be read | `entry/{entry}/event/{gw}/picks/` for each entry whose copy is not held, and the week's fixtures once when it is the week being played |

As with seasons, the browser names the entries from the standings page it already read. Each
entry's picks of a week are kept under a copy of their own (`picks/{entry}/{gw}`), with the
bundle's lifetimes: until the next deadline once the week is settled, ten minutes while it is
played, since FPL moves automatic substitutions into the picks until its fixtures are finished.
A week that has not started is refused as a whole with `week_not_started`, a word of its own so
the site never takes it for an older Worker's 404 for the route, and nothing is kept for it.
FPL's 404 for a picks read is read defensively: the entry is read then, and only an entry FPL
does not have, or one that joined after the week, is kept as having no squad; a 404 for a week
the entry played is FPL failing, served from the last good copy or marked unavailable. Ten entries cost
at most 44 of the 50 subrequests a Free plan request may make, counted by the node tests, and
`MAX_SQUADS_PER_READ` is the one number to lower if the route's CPU comes near the plan's
10 ms after its first deploy.

A league of fifty then reads its two weeks of squads in ten requests instead of a hundred, all
inside one window of the rule. The site's reader, a change of its own, takes the route where
the Worker serves it and reads bundles one by one where an older Worker answers 404, so the two
can be released in either order. The terms note (D4) is unchanged: every document is relayed
per request and kept only as long as before, and no entry id is logged.
