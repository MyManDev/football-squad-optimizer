# League device plan v1

What a member's one-week plan needs, published so the member's own device can solve it.
Two documents, both inside the `provisional_league_ui_v1` envelope the league tree uses,
both in the league's tree (`data/leagues/<league id>/` under the league directory,
`data/league/` on a site from before it), and since #981 step 1 a third beside the trees,
the capture's own table (v2, below):

- `device-plan.json`, one per publication: the capture's projection table in the order the
  server's solver sees it, the server's integer objective coefficients, and the season's
  rules and the member planning policy as numbers.
- `device_plan` on `entries/<id>.json`, one per member: the fifteen, the bank after the
  spending-power rule, the free transfers under the cap, and the sale price of each held
  player. Present on every entry document a build writes, since a rendered member has
  passed the same preparation for the baseline plan; `null` is the guard for a provider
  the baseline path did not see; absent on documents from before the field.

The producer is `squadopt.application.device_plan`. The page's solver is
`web/src/features/league/device/`, which restates the server's one-week model over these
numbers and solves it with HiGHS compiled to WebAssembly (the `highs` package, its binary
served from the site's own assets) in a Web Worker:

| File | What it does |
| --- | --- |
| `types.ts` | The two documents' shapes and guards, the chips and rival strategies a request may name, and the answer. |
| `selection.ts` | Which selections the device takes from a request; anything else is the service's. |
| `computable.ts` | The device's statement for a member: the strategies, window one, the rivals it can play against, the weights. |
| `requests.ts` | Which solve answers a request, and the combinations it refuses. |
| `lp/problem.ts` | A mixed-integer program as data, and its text in the LP format the solver reads. |
| `lp/memberWeek.ts` | One member's one-week problem, with what the member path varies: a chip, the charge per paid transfer, a transfer cap, an overlap band, the points chosen on, a tie-break tier. |
| `lp/lineup.ts` | The eleven and the captain for a fifteen taken as given. |
| `solve/week.ts` | The primary solve, the three tie-break solves and the value of a fifteen. |
| `publication/rows.ts` | The server's publication rules: the move rows and their gains, the vice-captain, the bench order. |
| `strategies/chips.ts` | A chip's effect on the objective and on what the week scores, and its gain against the no-chip plan. |
| `chipCalendar/` | The chip calendar beside the plain plan: the fifteens of the coming weeks (`fifteens.ts`), a gameweek for every chip still held (`calendar.ts`), read from the table and the fixture list (`member.ts`). |
| `strategies/rival.ts` | A rival strategy: `advice._advise_against_rival` restated. |
| `strategies/top100.ts` | A Top 100 weight: `advice.advise_with_top100` and `advice_variants.advise_rival_with_top100` restated. |
| `deviceAdvice.ts` | The answer as the advice document the page already reads. |
| `useDevicePlan.ts` | Reads the documents when the member asks, holds them to the capture on screen, runs the worker. |
| `deviceSolver.worker.ts` | The solve off the page's thread: a ready signal once loaded, then one request in; an answer, a refusal or a failure out. |
| `lp/highs.ts` | The solver a worker loads once, with its binary from the site's own assets. |

## The shared document

| Field | Meaning |
| --- | --- |
| `contract_version` | Exactly `league_device_plan_v1`. |
| `league_id`, `season`, `gameweek` | The league and the deadline the plan is for. |
| `source_snapshot_id` | The capture. The page solves only when it equals the entry's; inputs from another capture are refused as a published plan from one would be. |
| `policy_id` | The member planning policy the rules below are drawn from (`member_planning_policy_v4`; a document from before it names the policy it was published under). |
| `rules.squad_size`, `rules.starting_size` | Fifteen and eleven. |
| `rules.squad_position_limits` | Squad quota per position. |
| `rules.starting_position_min`, `rules.starting_position_max` | The eleven's bounds per position. |
| `rules.max_players_per_team` | The club limit. |
| `rules.max_free_transfers` | The cap on banked free transfers. |
| `rules.hit_cost_scaled` | The planner's caution margin per paid transfer, on the objective's integer scale. |
| `rules.hit_points_charged` | What the game charges per paid transfer, in points. |
| `rules.hit_charged_scaled` | The same charge on the objective's integer scale: the rival price tag's anchor is solved at the charge, not at the margin. Absent on documents from before the field; a device then scales `hit_points_charged` itself. |
| `rules.expected_points_scale` | The integer scale; the objective divided by it is in points. |
| `rules.banked_values_scaled` | What the k-th free transfer carried into next week is worth to this week's decision, on the objective's integer scale, k = 1 to `rules.max_free_transfers`: the one-week plan adds the first n of them when the week leaves n free transfers in the bank. The first is always 0, since every week earns one transfer anyway. Under `member_planning_policy_v4` each later one is one point (`[0, 1000, 1000, 1000, 1000]` at a scale of 1000) while a decision is left in the season, and 0 at its last. Under `member_planning_policy_v3` the list was the model's (`rules.banked_values_model_scaled` below). Absent on documents from before the field, which priced a carried transfer at nothing. |
| `rules.banked_values_model_scaled` | The same list as a Bellman model of the free-transfer stock values it for this week's decision (`modelled_carried_transfer_values` in `squadopt.live.transfers`, the rows of `all_seasons_value_table` in [`component_banked_value_model.json`](../research/component_banked_value_model.json)): through most of the season `[0, 2900, 2480, 2110, 1650]`, falling over the last thirteen decisions to 0 at the last. Same scale and same length as `rules.banked_values_scaled`. No server plan is priced on it: a member may choose it on their own device in place of the policy's values. Absent on documents from before the field. |
| `rules.strategies` | Each rival strategy's overlap band on the decided week, by slug: `overlap_floor` or `overlap_ceiling` (the other null), from the strategy catalogue. Absent on documents from before the field; a device then uses the catalogue's values as it knows them (`ortak-koru` a floor of nine, `fark-yarat` a ceiling of five). |
| `rules.top100` | Present where the week has Top 100 counts: the non-zero `weights` the menu offers, the `cohort_size` the counts are out of, and the counts' source record (`cohort_snapshot_id`, `picks_snapshot_id`, `table_sha256`, `picks_gameweek`). Absent where the week has none; a device then solves no weight. |
| `players[]` | The table in solver order: `id`, `name`, `short_name`, `team`, `position`, `buy_tenths`, `expected_points`, and `coefficients` as `[squad, starter, captain]`, the server's exact integers. With `rules.top100`: `top100_count`, how many of the cohort started him, and `top100_scaled`, his weighted points on the integer scale by weight (as text keys), scaled exactly as the server scales them; the device derives the bench coefficient from the integer by the server's rounding rule. A player whose club has no match in the week being decided also carries `next_match_expected_points`, what one match of the club's next gameweek with a fixture is worth to him, decided through the same availability steps as `expected_points` (his `expected_points` are 0): the chip calendar reads a later week of such a club from it, and no plan of this week is chosen on it. Absent for every other player, from every week in which every club plays, and from documents from before the field. |
| `club_weeks` | What each club's coming gameweeks are worth to its players, for the chip calendar alone; no plan is chosen on it. `gameweeks` lists the season's weeks from the one being decided to its last, and `clubs` gives by club name (the `team` of a player row) and position (`GK`, `DEF`, `MID`, `FWD`) one share per week: 1 is an average match of the club's own, a blank week 0. A player's points in a later week are his `expected_points` times the share. A club with no match in the week being decided has its weeks in shares of one match (that week 0): its players' points in a later week are their `next_match_expected_points` times the share, and on documents from before this rule its shares are 0 throughout. Absent before gameweek 8 and where the season's results rate no club; a device then counts each club's matches in the fixture list instead. |
| `availability` | Whom the capture's availability rule reduced, and the numbers to apply it again, so a page that reads a newer status applies the capture's own steps to it before it solves (per-capture table only). `contract_version` is the rule's, `captured_availability_rule_v1`; `gameweek` is the week being decided, the only one the rule touches; `multiplier_floor` is the rule's floor (0). `players` gives, by player id as text, each reduced player's multiplier: a stated chance of playing as a share, else 0.5 for a doubtful status and 0 for an injured, suspended, unavailable or ineligible one; a player not listed kept all his points. `stated` gives, by player id, every player's points and appearance chance as the producer stated them, before the rule (`[points, chance]`, the chance null where none was modelled); a reduced player's row `expected_points` is his stated points times his multiplier. `appearance_return` says whether the table's points are also after the club appearance return (`prediction.appearance_return`): a club's goalkeepers and its outfield players are two groups, and within a group the fit players were given, by one shared step of their appearance chances, what its flagged players lost. In the opening week, which has no handoff, there is no `stated`. `stated_next_match` gives, by player id, the same pair for the next-match points of each player that carries `next_match_expected_points`, as the producer stated them before both steps, so a page that reads a newer status can take that number again through the same two steps; a key of its own, since `stated` rows are pairs. Absent wherever no player carries one. Absent from documents from before the field; a page then applies no newer status. |

`players` is sorted by id, the order the planner sorts its own table into before it
solves. The order is part of the contract: the server breaks ties between equal plans by
rank in that order, and a device that reorders the table resolves the same tie
differently. The device sorts the table by id itself before it solves, whatever order the
document arrived in. With the best value held, three more solves minimise in turn the
captain's rank, the starters' rank sum and the squad's rank sum, as the server settles a
tie; the value of a fifteen taken as given is the week's points of the eleven and captain
chosen for it on the same objective, a tie settled to the lower rank.

The bench is ordered by the goalkeeper first and then by descending expected points, the
document's order on a tie. That is what the server publishes for this plan: the one-week
member path's planning table carries no appearance chance, so the shared bench rule's
expected-points fallback is the rule in force, and the device restates that fallback. The
vice-captain is the eleven's next-highest expected points after the captain, the lower id
on a tie. The move rows are paired as the server pairs them, by position with both lists
in id order and any leftover paired in id order at the end; each row's gain is what the
value of the fifteen moves by when that swap is applied after the rows above it, so the
rows add up to the gain against holding, and every row, with the gain against holding, is
null where the chain does not end at the plan's own points.

The shares come from `squadopt.application.club_weeks`. A rating fitted on the season's own
finished results as of the week's first kickoff gives each club's expected goals and clean
sheet chance in a match. Set against the club's own average over every opponent at both
venues, the first moves midfielders and forwards and the second goalkeepers and defenders,
each by the slope [`chip_week_choice`](../research/chip_week_choice.md) measured; no match is
worth less than a quarter of an average one. A week is the sum of its matches over the number
of matches the club plays in the week being decided, which is what the forecast counts; that
week is weighed by its opponent too. A club with no match in that week counts one: its players'
forecast is the next-match number, the points of one match. The eleven and the captain of a week stay the forecast's:
the shares only say what that eleven is worth in it.

Three things the device model takes as given:

- A player not held has no sale price. The planner fills the buy price, which a one-week
  answer never uses, since a player not held cannot be sold.
- No per-week transfer cap applies under the member policy, except the one a rival strategy
  sets on itself: the member's free transfers, at most `rules.max_free_transfers` and at
  least one.
- Every held player is in the table with a sale price. The producer writes a null block
  otherwise. A held id the table does not carry would be left out of the model, and a held
  player with no sale price would be priced at the buy price.

## The per-capture table (v2)

The shared document does not depend on the league: every league a run renders gets the
same table. Since #981 step 1 the run writes it once more, once per capture, at
`data/device/<source_snapshot_id>/device-plan.json`, in the same envelope, and each line of
the league directory (`data/leagues.json`) names it under `device_plan`
(`device/<capture>/device-plan.json`, relative to `data/`) and the sha256 of the file's
bytes under `device_plan_sha256`. The path carries the capture, but the table changes when
the week is published again from the same capture, which rewrites every tree too. So the
digest, not the path, is the table's version: the page always asks for the table with the
digest as its version and checks the bytes against it, so a table a browser kept is the one
the line names. The host keeps `/data/device/*` for a year whatever the query (below), so
the bare path, opened without the digest, can still show an earlier table of the same
capture. Within a run the first league writes it and every later league finds it and
leaves it; a table already on disk with another payload (an earlier build of the same
capture with another handoff, other Top 100 inputs or other code) is refused before any
member is solved (`league_publication.check_device_plan_table`). The weekly run removes
every table at the start of its league stage, after the preview is seeded, and writes its
own capture's again (`remove_device_tables`). By hand, each caller's refusal names its own
way out. `scripts/build_league_site.py` names the weekly run's league list: removing the
table does not help it on a site with two or more leagues, because a build of one league
then refuses every other line whose table is gone (below).
`scripts/add_device_plan_inputs.py` never reads the other lines, so it names removing
`data/device/<capture>/` in the candidate and running the script again for every league of
the list. A build of one league refuses a directory line whose table is another capture's,
or is no per-capture table, as it refuses a tree rendered from another capture, and one
whose table's bytes are not the ones its digest names (`leagues_beside`). The release check
(`scripts/check_league_tree.py`), on a candidate or on the live site, fails a line that
names its table in a form the page does not read, and one whose table is missing or whose
bytes have another sha256 than the line names. The tree keeps
its own v1 copy during the transition, for pages from before the per-capture table; the
copy stops with #981 step 8, after GW20, with the owner's yes.

The producer is `squadopt.application.device_plan.device_plan_capture_table`, which the
site builder and `scripts/add_device_plan_inputs.py` share. The document is the shared
document above with these differences:

| Field | Meaning |
| --- | --- |
| `contract_version` | Exactly `league_device_plan_v2`. |
| `league_id` | Absent. The league is the directory line's; the table belongs to the capture. |
| `players[].element_id` | The game's per-season element id of the player, the id the entry endpoints name him by, beside `id`, his persistent code. Read from the capture's bootstrap; a table player the bootstrap does not name refuses the build. |
| `players[].start_tenths` | His price at the season's first deadline in tenths (`now_cost` less `cost_change_start` in the bootstrap), beside `buy_tenths`, his price at the capture. |
| `rules.chips` | The season's chip windows as the rules state them: `name`, `number`, `start_event`, `stop_event`, `chip_type`, in the source's order. The entry document's `chips` block still says which halves a member has left. |
| `rules.transfers_cap` | The game's cap on transfers in one week, or null where the rules state none, beside `rules.max_free_transfers`, the policy's cap on banked free transfers. |

Every other field, the order of `players` and the solver rules are the shared document's.
Since #981 step 2 the page reads the per-capture table where its league's directory line
names one (`web/src/features/league/data.ts`): it asks for `data/<device_plan>?v=<device_plan_sha256>`,
holds the bytes to that sha256 and the payload to this contract, and otherwise reads the
tree's v1 copy. A missing or changed table, a payload of another shape or a browser without
a digest all fall back to the copy. So does a line whose table is another capture's than the
member's page: a directory read before a later publish still names the earlier table, and a
browser may keep it, while the copy is read as the tree is now. A read that runs out of its
time does not fall back, because the copy is on the same site and a second wait would double
the member's. A document from another capture than the member's page is still refused by
the device solve. Because the address carries the digest, `web/public/_headers` lets a
browser keep `/data/device/*` for a year.

## The capture's longer windows (`horizon.json`)

Since 18 December 2026 a publication also writes, beside the capture's table, the weeks a
three- or five-week plan is solved over: `data/device/<source_snapshot_id>/horizon.json`, in
the same envelope. Only a member who asks the device for a longer window reads it, so the
table that LIVE pages and the chip calendar download stays one week long. No directory line
names the file and no digest covers it: the page holds it to the table instead (below).

The producer is `squadopt.application.device_plan.device_plan_horizon`, from the builder the
service plans its own longer windows with (`member_horizon_builder`), and
`league_publication.write_device_horizon` writes it once per capture, as it writes the player
figures. A capture without a complete calendar for three weeks writes no file, and its
members' blocks name no window. `PUBLISH_DEVICE_HORIZON` turns the file off.

| Field | Meaning |
| --- | --- |
| `contract_version` | Exactly `league_device_horizon_v1`. |
| `source_snapshot_id` | The capture the file was built from, the name of its directory. |
| `windows` | The windows it supports: `[3]` or `[3, 5]`. |
| `projection_horizon_fingerprint`, `post_processing_contract_version` | The projection the weeks were read from. |
| `rules` | The member window policy as numbers: `max_transfers_per_gameweek` (1), `free_transfer_accrual` (1), `bench_weight`, `objective_weight_scale`, `horizon_discount_factor`, `banked_transfer_value_scaled` (0) and `acquisition_sell_on_fee`. |
| `weeks[]` | One per gameweek from the capture's: `gameweek`, `discount_weight` (the week's integer weight on the objective) and `players`, one per table player in the table's order, each with `id`, `buy_tenths`, `expected_points`, `coefficients` and, where the projection states it, `appearance_probability`. Where the week has Top 100 counts, also `top100_scaled`: his points that week under each offered weight, on the integer scale, keyed by the weight as text. |

The first week is the table's own week: its points and coefficients are the table's, player
for player, and every week's `buy_tenths` is the table's. A page refuses a file that breaks
either, or that names another capture, and asks the service instead.

Since 31 December 2026 a longer window under a Top 100 weight is the device's too. The
weighted points of a week are its points by the factor the service's weighted window uses
(`advice_variants.weighted_horizon`): one factor per player in every week, so the first
week's `top100_scaled` is the table's own. The device derives each week's coefficients from
those integers by the server's bench rounding, solves the same problem on them, and states
the plan on the base points: every week's total, the first week's rows and the gain against
holding. It solves the member's own window first; the price is that window's total less the
weighted one's, both net of hits over all the weeks and floored at zero, and a first-week
move both windows make keeps the window's reason (`advise_window_with_top100`).

Since 31 December 2026 a longer window with a chip played in its first week is the device's
too, for a chip the member can still play this gameweek, and the weeks file needs nothing
new for it: a chip changes the rules of its week, not the points. The model is the planner's
(`planning/optimizer.py`). A Bench Boost or a Triple Captain changes the first week's
coefficients as the one-week chip does. A Wildcard or a Free Hit lifts that week's limit on
moves to the whole squad, charges no hit and leaves the free transfers as it found them,
which is the planner's rule and is written into the device's model, not stated in the file.
After a Free Hit the squad, its sale prices and the bank go back to what they were before
it, so the second week starts from the member's own state. The device refuses a Wildcard or
a Free Hit window for a squad that holds more of one club than the limit. The document is
the service's for a chip the member named (`advise_chip_strategy`): the first week's rows,
gain and points on the chip week's basis, the chip named in `plan_weeks[]` and in a
`chip_strategy` block in the manual mode, and no price. A chip beside a Top 100 weight over
a longer window is still the service's.

## Live entry inputs through the forwarder

Since #983 step 3 the page has a client of the FPL forwarder
([ADR 0012](../architecture/decisions/0012-fpl-forwarder.md)),
`web/src/features/league/forwarder/client.ts`, so an entry's inputs can come from its bundle,
`GET /api/v1/fpl/entry/{entry}/bundle?gw={table gameweek}`
([`fpl_entry_bundle_v1`](fpl_entry_bundle_v1.md)), as well as from the entry document. The
client takes an answer only when it is JSON marked `x-squadopt-fpl: 1`, with the bundle's
`contract_version` and the entry and table gameweek it asked for. The site's HTML shell (which
a path the Worker does not answer falls through to with status 200), another version, one of
the Worker's JSON refusals and no answer at all are each a typed refusal, never an exception,
and the page then reads the published tree as before.

A bundle is combined with a table (the per-capture table above, or the tree's copy) only when
it holds the squad that table plans from. The table plans gameweek N from the picks frozen at
deadline N - 1, so the rule is that the picks gameweek equals the table gameweek minus 1 and
the history covers it (`bundleMatchesTable` in `web/src/features/league/forwarder/identity.ts`):

| Check | Refusal |
| --- | --- |
| The bundle's `entry_id` and its `entry.id` are the member's. | `entry_mismatch` |
| The bundle's `gameweek` is the table's `gameweek`. | `table_gameweek_mismatch` |
| The picks gameweek, the week of the newest document in `picks`, is the table gameweek minus 1, and no document is later. | `picks_gameweek_mismatch` |
| The history covers that week: `history.current` has a row for it. | `history_missing_week` |

A history with later weeks still covers it: FPL lists a week in the history once its deadline
has passed, so the bundle for a table whose deadline has passed carries the week after too.
The earlier documents in `picks` are the Free Hit walk-back and the gameweek 1 picks, which
the bundle's contract names.

A bundle that passes is read through the entry-state readers unchanged (`bundleEntryState` in
`web/src/features/league/forwarder/entryState.ts`): `readEntry`, `readHistory`,
`readTransfers`, `readPicks` for each week it holds, and the held squad from `heldSquadBasis`
over those weeks, so a Free Hit week's basis is the week before it. A part a reader refuses
makes the whole bundle unreadable.

Since #983 step 4 a bundle that passes builds the member's entry document on the device
(`forwardedMemberSquad` in `web/src/features/league/forwarded/memberSquad.ts`) for a team the
site does not publish: one opened from a forwarded league's standings, or at `/entry/<id>`. The
table is the newest capture table any directory line names (the latest season and gameweek,
the later capture on a tie), and the bundle is asked for that table's gameweek. The document is
built as the weekly run builds it from a capture: the squad, armbands and bank of the held
week (the week before a Free Hit), the free transfers from the history under
`rules.max_free_transfers`, the purchase prices replayed from the transfers where the replay
holds (`rebuildPurchasePrices`, with each gameweek's deadline from the site's
`/data/fixtures.json`), else the current prices capped by the picks' stated worth, and the
device block after the spending-power rule. The table does not carry the season's squad budget
or sell-on fee, so the device holds them by season (`SEASON_TERMS`, 1000 and 0.5 for 2026-27,
as the capture's bootstrap states them); a season it does not name replays nothing and takes
that fallback. A bundle the identity rule refuses, or a held player the table does not price,
builds nothing, and the page says the plan cannot be computed for that team this week.

Since 31 December 2026 that block also names the longer windows (`longerWindows`): three
weeks, five weeks, each where the same calendar states a deadline for every gameweek of the
window, which is the rule the publication names them by for its own members. So a team the
site does not publish asks its device for a three- or five-week plan as a published member
does, on the capture's `horizon.json`. No service plans for such a team: where the capture
wrote no weeks, or the device does not prove the plan within its ceiling, the longer plan is
not shown and the one-week plan stands.

## What the device answers

Window one only, for a member whose entry document carries the block, on the capture the
shared document is from:

| Selection | What the device solves |
| --- | --- |
| The pure-points plan (`saf-puan`) | The one-week model above. |
| A chip: `wildcard`, `freehit`, `bboost`, `3xc` | The same week with the chip played. The page offers a chip only where the entry document's chip block shows it with a half still available whose window holds the decided gameweek; the solver itself does not check that. In the objective, a Bench Boost adds the bench and a Triple Captain counts the captain once more, each only where the coefficient is positive. The points stated count all fifteen under a Bench Boost and the captain three times under a Triple Captain. A Wildcard or a Free Hit pays no hits. The move rows and the gain against holding are on the chip week's basis, holding meaning the held fifteen with the chip played. Beside it the member's own no-chip plan, and `gain_vs_no_chip`: the chip week net of hits less that plan net of hits. |
| A rival strategy: `ortak-koru`, `fark-yarat` | The section below, against a rival whose entry document is on the same capture and marks a captain in their eleven. |
| A Top 100 weight | The pure-points plan chosen on `top100_scaled` at a weight the member block names: the captain's coefficient is that integer, the bench's a tenth of it rounded half up and the starter's the rest. Everything stated (the points, the rows, the gain against holding) is on the base points with the eleven the weighted choice fields. The price is the member's own pure-points plan net of hits less the weighted plan net of hits, floored at zero; `changed` says whether a move, the eleven or the captain differs from that plan. A row is `points_gain` where that plan also sells the row's outgoing player and buys its incoming one and the base points do not score it below zero, and `top100_preference` otherwise. A weight of zero is the plain plan; the server publishes no document of its own for it. |

## A rival strategy on the device

A rival strategy needs one more published input: the rival's eleven and captain, read from
the rival's own entry document (`starting_xi` and the player it marks `is_captain`). The
band is the strategy's in `rules.strategies`, or the catalogue's. The device then restates
`advice._advise_against_rival`: two candidates under the band, the strictest level a cap
of the member's free transfers (at most `rules.max_free_transfers`, at least one) reaches, a floor relaxed downward to one and
a ceiling upward to eleven, and the declared target with no cap and hits allowed; the one
with the higher net expected points is the plan (the capped one on a tie) and the other the
alternative. The price is the member's own pure-points plan solved at the game's charge,
floored at the best plan solved, less the banded plan, both net of hits; every solve is
proved, so the ceiling is the price. The gap against the rival is the two elevens on the
same table, each captain doubled, net of the plan's hits.

## What the device refuses

At a Top 100 weight, both rival candidates are chosen on the weighted integer coefficients
and compared on the unrounded weighted eleven's points net of hits, as
`advice_variants.advise_rival_with_top100` does. Every published number stays on base points,
including the price against the base pricing control and the alternative's price. `changed`
compares the answer to the same rival strategy at zero. A move shared with that reference
keeps `mode_tradeoff`; a new move or a row with a negative base gain is `top100_preference`.

`requests.ts` refuses a Top 100 weight beside a chip, and a chip beside a rival strategy.
The server's one-week chip combines with neither.

A solve that ends other than optimal, at the plan, the tie-break or the hold stage, is
refused, so a plan that was not proved is never shown. Only a rival candidate may prove
infeasible: a capped level then tries the next level, and an infeasible uncapped target
drops out of the comparison. So are a rival whose eleven names a
player the table does not carry or whose captain is not in it, a strategy with no band, a
band neither candidate can meet, a pricing plan with no solution, a weight the shared
document does not carry and a player with no weighted points at it. Each is a
`DevicePlanRefused` naming its stage, which the worker replies as a refusal.

The page asks the device only for what `selection.ts` takes: window one, without the
manager's word, on the current model and without preferences; a chip only as above; a
rival strategy only against a named rival, without a chip, and only against a rival the
statement names; a weight on either one-week strategy and only one the member block
names. It answers without a plan where the shared document is not published, where it or
the rival's entry document is from another capture, and where the rival's eleven marks no
captain. It fails where the shared document is not the expected shape or the rival's entry
document cannot be read. The manager's word, preferences, the football model, the windows beyond one week,
the multi-week model and the lineup expectation step stay with the service.

## A newer status and a newer price

FPL's flags and prices move between two weekly runs, and the FPL forwarder's players route
(`fpl_players_v1`, ADR 0012's amendment of 2026-12-18) carries them. Before a page solves the week it reads
that document and changes the shared table in two ways, and nothing else:

- In each group (a club's goalkeepers, or its outfield players) where a player's newer status
  gives another multiplier than the capture's, every player's points are taken again from
  `stated` through the capture's own two steps with the newer multipliers: the rule, and,
  where `appearance_return` is true, the return of what the flagged players lose to the
  group's fit players. A group no newer status changes keeps its published points. Each
  changed player's `coefficients` and `top100_scaled` are derived from his new points by the
  server's scaling and rounding. Without `stated` (the opening week) a changed player's
  points are scaled by the ratio of the two multipliers, and a player the capture ruled out
  stays at 0. A player whose club has no match this week has his `next_match_expected_points`
  taken again the same way from `stated_next_match`, in the groups a newer status changes; his
  points this week stay 0, and he is not counted among the week's changed players.
- A player's `buy_tenths` becomes his newer price, and a held player's sale price is the
  game's selling rule on `purchase_tenths` at that price where the block carries them.

A players document older than the capture is not applied, and a table no newer document
changes is solved exactly as published, so every parity test above holds for it.

The longer windows' file takes the same changes before a three- or five-week solve: its first
week's points and coefficients become the changed table's, and every week's `buy_tenths` the
newer price. Its later weeks keep their published points.

## The member block

| Field | Meaning |
| --- | --- |
| `held` | The fifteen player ids. |
| `bank_tenths` | The bank the live path plans with. Where the member's purchase prices were rebuilt from the transfers list (`purchase_prices_known` on the entry), the raw bank; otherwise the spending power computed from the stated squad sale value, the bank less any shortfall it covers. |
| `free_transfers` | The free transfers under the cap. |
| `sell_tenths` | Each held player's sale price in tenths, keyed by player id as text. Where the purchase prices were rebuilt, the game's selling rule on each player's purchase price at the capture's price; otherwise the current price less any per-player deduction the spending power takes. |
| `purchase_tenths` | Present only where the purchase prices were rebuilt: what was paid for each held player, in tenths, keyed by player id as text. A page that reads a newer price applies the game's selling rule to it; at the capture's price the rule gives `sell_tenths`. Absent where the prices paid are not known, so no rule is applied to a fallback. |
| `top100_weights` | Present where the shared document carries `rules.top100`: the weights it carries, so a page can offer them before it reads the document. |
| `horizon` | Present where the publication wrote the capture's `horizon.json`: `{"windows": [3, 5]}`, the longer windows a page may ask the device for, with `"top100": true` where those weeks state the weighted points, so a page can offer a weight over them. A block built on the device from a forwarder bundle names the windows from the calendar instead (above), and the weighted points where its table carries the weights. |

## What holds the two solvers together

`scripts/export_device_plan_fixture.py` writes `web/src/fixtures/device-plan/instances.json`:
synthetic instances solved by the repository's planner under the member planning policy,
with the squad, eleven, captain, vice-captain, bench order, transfers, hit, the plan's and
the held squad's points on the published basis, and the move rows with their attributed
gains; the `chips` instances, each chip forced on two of the fifteens; and the `rivals`
world, whose document the real producer writes with the bands, the charge and the Top 100
inputs, answered by `advise_entry` under each rival strategy against each rival and by
`advise_with_top100` and `advise_rival_with_top100` at two weights. The drift test requires the
recorded answers to still be the planner's and the service's; in
`web/src/features/league/device/`, `planModel.parity.test.ts` requires the device to return
the plain and chip answers, `rival.parity.test.ts` the rival answers and the refusal, and
`top100.parity.test.ts` the weighted pure-points answers and the refused combinations, and
`rivalTop100.parity.test.ts` the combined rival answers, prices, move reasons and refusals.
`tests/unit/test_device_plan_horizon_top100.py` records the service's documents for a longer
window under a weight in `horizons-top100.json`, and `horizonTop100.parity.test.ts` requires
the device to return their objective, weeks, price and rows.
`tests/unit/test_device_plan_horizon_chip.py` records the service's documents for a longer
window with each chip in `horizons-chip.json`, and `horizonChip.parity.test.ts` requires the
device to return their objective, tie-break tiers, weeks and stated fields, on the reduced
pool and on the whole one.
`tests/unit/test_device_plan.py` rebuilds the problem from the two published documents
alone and gets the plan the same build published. `planModel.chips.shipped.test.ts` solves
every chip document of the committed tree on the device and requires what the tree
publishes; `planModel.shipped.test.ts` does the same, player by player, for every human
member's pure-points plan and every rival and Top 100 document of one week the member's
index names, and lists by name each named document the device declines by contract.
