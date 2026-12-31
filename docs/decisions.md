# Product and operations decisions

This file is maintained by hand and versioned in Git. Record each decision with its date,
reason and issue or PR. The website does not write to this file.

## 2026-09-14 — An unlisted admin entry point

Decision: keep the member navigation focused on the league entry page. The measurement
archive remains at `/analysis`, reached through `/admin` or a direct link.

The admin page is unlisted, not protected. No password or authentication is provided.
Operational state remains on `/status`; the admin page links to that existing view.
Decision records stay in this file, with no browser editor or local storage for decisions.

Reason: give research and administration their own entry point while preserving shared
analysis URLs and the production smoke path. This changes no measurement content or rules.

Source: [Issue #550](https://github.com/MyManDev/football-squad-optimizer/issues/550).

## 2026-09-26: The measurement archive page is removed

Decision: the site has no measurement archive. `/analysis` is not a route, `/admin` does not
link to it, and the page, its copy and the script that built its index are deleted. This
replaces what the 2026-09-14 entry says about `/analysis`. Its admin entry point stands: the
admin page is unlisted, not protected, and links to `/status` and to this file.

The measurement records themselves do not change. They stay in `docs/`, listed by
`docs/measurements_index.md`.

Reason: #716 took the route and the admin link off the member site, because the archive
served copies of the laboratory's records, and some of them carry wording the member site
does not allow. #815 then removed `/analysis` from both deployment smoke lists. The page stayed
in the tree without a route, tested but never shipped, until #854 deleted it.

Source: [PR #716](https://github.com/MyManDev/football-squad-optimizer/pull/716),
[PR #815](https://github.com/MyManDev/football-squad-optimizer/pull/815) and
[PR #854](https://github.com/MyManDev/football-squad-optimizer/pull/854).

## 2026-10-12: An enterprise system with a research arm

Decision: the project is treated as an enterprise and academic system, not an experimental
one, and the codebase is to read that way. From this date, new work follows clean-architecture
and scalable-architecture principles. Experimental code whose study has concluded leaves
develop, and research that continues stays clearly separated from the product.

Reason: the system is now documented and reported on as a whole, so its layout, names and
enforced boundaries are part of how it is judged.

What follows from it: #1080 removes dead code and the runners of concluded studies. The
repository map, the folder guides and the named rings arrive with
[ADR 0010](architecture/decisions/0010-clean-architecture-rings-and-repository-layout.md),
which the owner accepted on 2026-10-13: the named rings, their enforcement, the ratchet rule and
the deferred moves with their triggers.

Source: the owner's direction to the maintainers on 2026-10-12, and
[PR #1080](https://github.com/MyManDev/football-squad-optimizer/pull/1080).

## 2026-10-13: The Phase 2 moves of ADR 0010 land now

Decision: the Phase 2 moves of
[ADR 0010](architecture/decisions/0010-clean-architecture-rings-and-repository-layout.md) are
not held for their triggers. The six laboratory modules leave `application`, `integration.py`
folds into `application`, `live`, `data`, `prediction` and `features` get their guides, the
record tests read `docs/research`, the ratchets come into force, and the tests that keep the
script catalogue, the package guides and the documentation complete are added. They are made
together on one branch rather than each in its own pull request after the GW7 publish. The
accepted record is not edited; this entry is where its timing changed.

What still holds is every condition that is not about time:

- The completeness tests fail pull requests in flight, so they are announced on issues #1012
  and #978 before they merge.
- The guides of `data`, `prediction` and `features` are in the data owner's zone and need his
  agreement.
- The change touches `live/` and `prediction/`, so it does not merge inside the
  [live-path freeze window](architecture/ownership.md#live-path-freeze-window), and it does not
  merge while a weekly publish run is in progress: a merge during a run stops that run's
  publication.

Reason: on 2026-10-13, after accepting ADR 0010, the owner asked for Phase 2 to be done now and
said that fixing the architecture directly is the top priority.

Source: the owner's direction to the maintainers on 2026-10-13.

## 2026-10-13: ADR 0011 accepted

Decision: the architecture is fixed directly, and this is the first priority. The owner
accepted [ADR 0011](architecture/decisions/0011-storage-ports-and-platform-split.md): storage
ports declared in the ring that consumes them, with file adapters in `platform`; the vocabulary
half of `data` in named modules, with `data` kept as one package; `platform` split into seven
subpackages by deployment unit, which supersedes the deferral of that split in ADR 0008; no file
IO in `contracts` or the decision core; a public CP-SAT driver; one resolver for schema paths;
a shim policy with permanent operator entry points and names frozen until the planner chain's
final reading; and merge discipline around deadlines and runs. It amends two triggers of ADR
0010's deferred moves and answers its open questions 1, 2 and 4; question 3 (version 2.0.0)
stays open.

Reason: ADR 0010 listed the known violations with remedies but deferred most of them behind
triggers or open questions. The owner's direction of 2026-10-13 makes the fixes the next work,
so the remedies needed one record that decides them and the order they land in.

Source: the owner's acceptance of 2026-10-13, and
[ADR 0011](architecture/decisions/0011-storage-ports-and-platform-split.md).

## 2026-10-07: Weekly operation and the next development steps

Decision:

1. The owner runs the Tuesday settle and the Friday publish through GW20. Each
   delegated stage requires his approval for that run. Until the owner says
   otherwise, the PC1 decide step and the C2 pair check run the same way. After
   GW20 the weekly run moves off his PC (#1010).
2. League 352490 keeps the full server menu through GW20. The price honesty
   readings at GW9 and GW15 and the Top 100 plan readings at GW12 and GW20 retain
   their records; #981 step 8 waits until then.
3. İbo reviews and agrees to changes under `src/squadopt/planning/`, following
   Astra's departure (#984 step 3).
4. The second league for #981 is a classic league in which the owner or İbo plays,
   with about 20 to 50 members. It must be named on #981.
5. The manager's word stays as it is until #524 widens club-news coverage. There
   is no weekly club-news stage; #930 items 4 and 10 (steps 7 and 8 of #1006)
   wait until #524 closes as done.
6. Price changes are measured before entering the planner internally. Members
   see no price forecast. #1013 fixes the measurement and the two pass conditions.
7. The forum is out of scope this season. The terminal value duplicate, copula
   and opening two-part research debts are closed. The rival behaviour model is
   closed and reopens when, in a listed league, the gap between a member and the
   default rival passes the strategy band edge re-measured in #1002. For league
   352490 this is expected around GW30.
8. The strategy names are `En çok puan` / `Most points`, `Farkı koru` / `Hold the gap`
   and `Farkı kapat` / `Close the gap`. The window label is `Plan süresi` / `Plan length`.
   The named instruction is `En çok puanı seçin` / `Select most points`. The slugs
   `saf-puan`, `ortak-koru` and `fark-yarat` remain unchanged.

Reason: preserve the owner's 7 October decisions in one versioned record, including
the work that is closed and the conditions for later development.

Source: [Issue #1005](https://github.com/MyManDev/football-squad-optimizer/issues/1005),
[the owner's names](https://github.com/MyManDev/football-squad-optimizer/issues/1005#issuecomment-6044633550)
and [the program](https://github.com/MyManDev/football-squad-optimizer/issues/1012).

## 2026-11-01: The second league goes live at GW11, and 352490 follows at GW12

Decision:

1. League 755941 (77 members, rehearsed on #981 in comment 6327708004) is the second
   league. It goes live with `menu: device` in the GW11 run. This replaces the 20 to 50
   members of decision 4 of 2026-10-07.
2. League 352490 moves to the device menu in the GW12 run, one week after 755941. This
   replaces decision 2 of 2026-10-07, and #981 step 8 lands with it. The server keeps
   one baseline record per entry (#982).
3. The readings that read 352490's full-menu advice records keep their dates and lose
   the weeks from GW12 on. The price honesty reading at GW9 is unchanged, and the one at
   GW15 pools GW4 to GW11 and lists GW12 to GW15 as not read. The Top 100 readings at
   GW12 and GW20 read the player level as registered, and their plan level ends at GW11.
   The protocols stay as written; each record states its shortened input.

Reason: the owner handed the program to İbo on 31 October, and İbo brought step 8 forward
on 1 November so that 352490 stops being solved on the server once a second league has
run a live week on the device.

Source: [the handover](https://github.com/MyManDev/football-squad-optimizer/issues/978#issuecomment-6548175771),
[the decisions on #981](https://github.com/MyManDev/football-squad-optimizer/issues/981#issuecomment-6559338892)
and [the readings calendar](https://github.com/MyManDev/football-squad-optimizer/issues/1122).

## 2026-11-02: The /gw, /moves, /status, /admin and /rivals pages are removed

Decision: `/gw/:season/:gameweek`, `/moves`, `/status`, `/admin` and `/rivals` (with
`/rivals/:season/:gameweek`) are not routes, and their pages and copy are deleted. This replaces
what the 2026-09-14 and 2026-09-26 entries say about `/admin` and `/status`. The documents those
pages read stay published.

Reason: the owner went through the site's words row by row and took these pages off the site.
`/rivals` had no link anywhere and still showed week 5.

Source: the owner's review of 2 November, #1298.

## 2026-11-03: A waiting job shows how much is solved as a percentage

Decision: while a job at the service runs, the member page shows the share of its documents
solved as a percentage ("%33") beside a bar. A job of one document shows no percentage, because
nothing inside a solve is counted. The service still serves a count, and the device run's card
still shows one ("2/7").

Reason: the owner asked for a percentage on 1 November, saw the count on #1303 and chose the
percentage. It is a share of work and no chance of anything, so the standing rule against
publishing a probability stands. This narrows the rule on #978 and #954 against a percentage on
a member page for this one display.

Source: the owner's answer of 3 November, [the shape on #978](https://github.com/MyManDev/football-squad-optimizer/issues/978#issuecomment-6570843186), #1303.

## 2026-11-03: /fixtures lists no played gameweek

Decision: `/fixtures` lists no played gameweek and no week by itself. It opens on the general
fixtures, a matrix of every club over the next five gameweeks that rolls on as the weeks pass;
a match already played in the open week stays in its cell. Beside it, it offers team fixtures:
one club's matches to the end of the season, as a grid of weeks. Apart from its empty states and
the postponed-fixture note, the page prints no sentence.

Reason: the owner wants the page to serve looking ahead. The results of played weeks are not what
a manager reads it for.

Source: the owner's message of 3 November, #1302.

## 2026-11-06: Members request calculations on the server or their device

Decision: publish league 352490 with the device menu from the next new run. The weekly
publication prepares shared projections and member inputs without solving every member's
advice. A member explicitly requests a server-queue or device calculation. Turkey and
other forwarded leagues fetch only the requested team's inputs and do not join the weekly
registry. Opening a team does not start a solve.

This brings forward the 352490 transition scheduled for GW12 above. Existing immutable
advice records remain intact; this menu writes no new baseline records. The independent
baseline/history work remains outside this release. Historical research readings are not
claimed complete, and their original records are retained.

Source: the owner's 6 November instruction to calculate on demand and deploy now; #1326
tracks the Turkey/server/device launch and #978 tracks the existing league's transition.

## 2026-12-18: The pages are made plainer by the owner's survey

Decision: the owner answered fifty questions, each on a picture of a part of the site, and the
site follows his answers.

- Every page: the phone bar has no Fikstür button, since Fikstür is in the menu, and so a phone
  no longer draws the member page's fixture panel. The figures behind the page are fainter, each
  colour halfway to the page's. The menu opens with Bu hafta, then DecisionOPT, then LIVE while
  the live week is played, then Lig, VS SQUADOPT, Haftalık geçmiş, Rakiple yan yana, Lig
  Röntgeni, Çip takvimi and Fikstür. The top bar's LIVE is there only on match days, from the
  live week's first kickoff until its last match's window ends.
- Bu hafta: the last week's card keeps the net, the suggestion's score, the rank's movement
  (only when the rank moved) and the league's mean; the difference from the mean, the game's
  average and the card's link to the history go, and so does the link under the bench. The Top
  100 setting's explanation is one short sentence.
- Lig: the race chart has no member choice and no week arrows and shows the last eight weeks;
  the list of changed ranks and the week-by-week rank table go; the weekly scoreboard moves to
  the bottom of the League page and has no page of its own.
- Lig Röntgeni: a player shows his price and the game's ownership only.
- Rakiple yan yana: the rival is chosen from a list.
- Haftalık geçmiş: a week opens from its row of the overview table, with no separate week list;
  a week shows the net points and the difference only, and its suggested players are closed
  until opened.
- VS SQUADOPT: the member's transfers are closed when there are more than three, and SquadOpt's
  squad table is closed until opened.
- DecisionOPT: in the menu right under Bu hafta. Its rule area becomes a choice of ready rules;
  that waits for the owner to approve a drawing of it first.
- Kept as they are, by his answer: the team strip, the move card's settings line, two decimals
  on a plate's expected points, the plate's opponent and venue, the bench's prices, the plan
  settings card, the seven Top 100 weights, the manager's word and the chip choice in the
  advanced settings, the player window, the podium, the rank arrows, the chip badges, the
  managers' names, the chaser line, the scoreboard's columns, the X-ray's tabs and filters,
  the duel's two elevens and its words, the played chips, the season report, the VS week bars
  and its breakdown chart, the fixtures cells and the calendar button, and the reminder page's
  drawings.

Reason: the owner wants the pages plainer and asked to see each part before choosing.

Source: the owner's survey answers of 18 December.

## 2026-12-18: FPL's stated chance of playing shows as a percentage

Decision: where a page quotes the chance of playing FPL states for a player (the information
review of a plan and the FPL information card), it names and writes it as a percentage, "FPL
oynama yüzdesi: %75" in Turkish and "FPL Playing Percentage: 75%" in English, instead of "FPL
oynama değeri: 75/100".

Reason: the owner asked for it on 18 December. The figure is the game's own, as an ownership
share is, so quoting it is a fact rather than a claim of ours. The honesty guard
(`web/src/testSupport/honesty.ts`) names this label as the one place beside ownership where the
words "yüzde" and "percentage" and a per cent sign may stand. The standing rule against
publishing a chance of our own stands.

Source: the owner's message of 18 December.

## 2026-12-18: The member's device solves the three- and five-week plans

Decision: a member who asks for the plain pure-points plan over three or five weeks has it
solved on their own device, phones included, from the capture's weeks published beside its
table (`data/device/<capture>/horizon.json`). The device gets 60 seconds for three weeks and
90 for five; a device that does not prove the plan within that, or finds no weeks for the
capture, hands the request to the service at once, and the page says the plan is coming from
the server. A chip, a Top 100 weight, the club's word or the football model over a longer
window stays the service's.

Reason: the owner chose both windows on the device, with the service as the fallback, and
chose to open phones at once rather than after a trial on his own phone. The three-week reading
on a slowed desktop finished 90 runs of 90 under 60 seconds
(`docs/research/device_window_admission_w3.md`); five weeks and phones were not measured, and
the fallback covers a device that is too slow.

Source: the owner's answers of 18 December.

## 2026-12-23: Lig Röntgeni lists the points expected of a player

Decision: the Sahiplik list also shows the points the capture's table expects of a player in the
table's own gameweek, before his price and the game's ownership. This changes the line of 18
December that a player shows those two only. The points he scored stay off the list. While that
gameweek's deadline is ahead his price is FPL's newest one, as before a member's plan is solved,
and no longer the morning's.

Reason: the members are to see the forecast beside who holds whom, and make up their own minds.

Source: the frontend owner's message of 23 December.

## 2026-12-23: Every player has a row beside the league

Decision: Oyuncular (`/league/{id}/players`) is a new page of every league. It lists every player
of the capture's table with his expected points, his price, his expected points for each million
of the price, how many of the league's teams hold him, how many of the game's top hundred started
him and his club's next three matches. In the menu it stands between Lig Röntgeni and Çip takvimi,
a new item in the order of 18 December.

The points for each million are the page's own figure: no document publishes them. The page
divides the expected points by the price and prints two decimals. The rule on which forecast
figures a page may show (`web/src/testSupport/honesty.ts`) does not name it, so the pull request
puts it to the owner; if he objects, that column goes and the rest stands.

Reason: twenty-one of the fifty players with the most expected points on 23 December were in
nobody's squad in the league, and no page listed players by the points expected of them next.

Source: the frontend owner's messages of 23 December and his choice of the columns.

## 2026-12-31: The device tries a longer plan for longer

Decision: the device gets 120 seconds for a three-week plan and 240 for a five-week one, in
place of the 60 and 90 of 18 December. A device that does not prove the plan within that still
hands the request to the service, which stays the last resort.

Reason: the owner wants the longer plans computed on the member's device so that the service's
one worker is not what limits how many members can ask. He chose the longer ceilings with the
fallback kept, and did not choose to remove the fallback.

Source: the owner's answers of 31 December.

## 2026-12-31: Every league has the three- and five-week plans

Decision: a team of a league the site does not publish, opened from the league's table or by
its ID, is offered the plain pure-points plan over three or five weeks too, solved on the
member's own device from the capture's weeks as a published member's is. The windows offered
are those whose every gameweek the calendar states. No service stands behind these teams: a
longer plan the device does not prove within its ceiling is not shown.

Reason: the owner wants any league to work as his own does, and the longer plans to cost the
service nothing however many leagues ask for them.

Source: the owner's answers of 31 December.

## 2026-12-31: A Top 100 weight over three or five weeks is solved on the device

Decision: a three- or five-week plan under a Top 100 weight is solved on the member's own
device, in every league. The capture's weeks state each player's points under each weight,
and the device returns the service's document for the same window and weight: the plan
chosen on the weighted points, stated on the base ones, and priced against the member's own
window. The device's ceilings cover both solves, and the service still answers where a
device does not finish and a service exists. A chip over a longer window stays the
service's until the device returns the service's answer for it too.

Reason: the owner asked for the longer plans with a chip and with Top 100 on the device.
The bar for moving one is the service's own answer, reproduced.

Source: the owner's answers of 31 December; `tests/unit/test_device_plan_horizon_top100.py`.

## 2026-12-31: A chip over three or five weeks is solved on the device

Decision: a three- or five-week plan with a chip played in its first week is solved on the
member's own device, in every league, for a chip the member can still play. The device
models the chip week as the planner does and returns the service's document for a chip the
member named. The weeks file is unchanged. A chip beside a Top 100 weight over a longer
window stays the service's, as it is over one week on the device. The device's ceilings
cover the solve, and the service still answers where a device does not finish and a service
exists.

Reason: the owner asked for the longer plans with a chip on the device. The bar is the
service's own answer, reproduced: sixteen recorded windows, every chip over three and five
weeks for a member with no free transfer and one with one.

Source: the owner's answers of 31 December; `tests/unit/test_device_plan_horizon_chip.py`.
