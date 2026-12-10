# Crowd choices and an exact planner, 2026-27 GW15 to GW38

## Registration

The question is whether the crowd's choices, read before a deadline, add realized points
to an exact squad planner whose own forecast shows no measurable selection optimism. The
registered population is season 2026-27, gameweeks 15 through 38 inclusive. The published
fixture calendar on 8 December 2026 gave the GW15 deadline as
**2026-12-12 13:30:00 UTC**. The question, the arms, the threshold, the reading and the
runner are fixed before that deadline. Before the first push of this declaration no point
total was computed, on any week, development or live, for a forecast that adds the crowd's
terms; what was already known is listed under Prior evidence. The publication receipt below
will name that push.

**Question.** For single-gameweek squads chosen afresh from the opening budget by the exact
planner, does adding the share of managers holding each player and the week's net
transfers into him raise realized official points by at least **1.5 points a gameweek**?

## Decisions and arms

Every decision is a fresh fifteen from a budget of 100.0 at the prices in the week's
decision capture, under the game's squad, formation, club and captaincy rules. No transfer,
chip or hit enters. The planner is the repository's exact squad programme with its default
settings: bench weight 0.1, expected points scaled to integers at 1,000 and solver seed 0.

The base forecast is the registered version `phase_c_control_components_defcon_return_2026_v1`
with the defensive contribution term recorded as `added`. Three forecast columns are built
for each week:

| Arm | Forecast column |
| --- | --- |
| `base` | The base forecast as served. |
| `calibrated` | `alpha_g + beta * m`: one intercept per position and one slope on the base `m`. |
| `crowd_calibrated` | `alpha_g + beta * m + gamma_1 * z_own + gamma_2 * z_flow`. |

The two refits are ordinary least squares of official points on the terms shown, fitted on
the rows of every earlier settled week of the population with a positive base forecast. No
other term, weight or shrinkage enters. A player whose base forecast is zero keeps zero in
every arm, so availability is the base's everywhere, and a refit value below zero is held
at zero. The crowd terms are:

- `z_own`, the log-odds of the share of managers holding the player, the share first held
  inside [0.0005, 0.9995];
- `z_flow`, the inverse hyperbolic sine of the week's transfers in minus transfers out, in
  percentage points of all managers.

Both come from the game's public player list in the decision capture: `selected_by_percent`,
`transfers_in_event`, `transfers_out_event` and `total_players`. Captaincy is not public
before a deadline and does not enter.

Beside the three columns the crowd's most-owned legal squad is built from the same shares,
its captain and vice the two most-owned starters. It is descriptive and scores no gate.

Each column is solved under one deterministic ladder: work limits of 5, 20, 80 and 320
units on one search worker at seed 0, stopping at the first rung that proves the objective.
The budget is the work limit, so which columns prove does not depend on the machine. A
wall-clock guard of 3,600 seconds a rung only stops a runaway solve: a column any of whose
rungs reaches it counts as unproved. A column never proved keeps the top rung's incumbent
and is flagged. The template is built at the top rung and only as a proved optimum. The
same ladder serves every arm and every week, and the record names, for each column of each
week, the rung that proved it, and the longest wall time of any solve.

The primary contrast is `crowd_calibrated` minus `calibrated`. The two arms share the refit
form, the rows and the solver and differ only in the crowd terms. The base arm is the
secondary comparator: it shows what the refit alone does.

## Weeks, inputs and timing

Each week is bound as the forecast-level study binds it
([forecast level protocol](forecast_level_forward_prereg.md)). The
[public forecast record](https://squadopt.mymandev.com/data/2026-27/forecast-record.json)
names the decision capture of each week, the last forecast published before the deadline.
That publication, from the morning or the final weekly run, is the deciding run. The
capture time must precede the publication time, and both the deadline. The issued handoff
is the one stored for that capture whose forecast reproduces every published value at the
record's precision; exactly one must exist.

- A week issued under the registered version is used as issued.
- A week issued under its base, `phase_c_control_components_v1`, is rebuilt: the
  registered term is added to the issued handoff from the same capture, as the weekly
  builder does from GW15. This covers GW6 to GW14.
- A week whose deciding run served another model is bound through the handoff of the
  registered version, or else of its base, that the same run stored for the same capture,
  and is then used or rebuilt as above. Either is a function of the capture and the frozen
  training seasons alone.
- A week the registered version cannot be bound to in one of these ways is void. It
  neither trains nor scores, and the record lists it with the version it carried.

The refits for a scored week use every earlier non-void week from GW6, so GW15 trains on
nine weeks and GW38 on up to thirty-two. The outcome of a scored week reaches its own
decisions in no way.

Official points are the public record's checked values for each player and week. Minutes
come from the capture the record names for that week's outcome, and every captured point
total must equal the record's. The official scorer applies automatic substitutions and
captain succession; card-only participation is not used.

## Reading and decision

For each scored week `t`, `D_t` is the official points of the `crowd_calibrated` squad
minus those of the `calibrated` squad. The reading takes the mean of `D_t` over every
scored week and its central 90% interval from the repository's moving-block bootstrap,
blocks of four weeks, 2,000 draws, at seeds 0, 1 and 2.

| Reading | Rule |
| --- | --- |
| `crowd_adds_at_least_delta` | The mean is at least 1.5 and the lower end is above zero at all three seeds. |
| `crowd_adds_less_than_delta` | The upper end is below 1.5 at all three seeds. |
| `undetermined` | Anything else. |

The registered reading uses every scored week. It stands only if the weeks whose three
forecast columns were all proved read the same; otherwise it is `undetermined` for that
reason. Fewer than 16 scored weeks read as `undetermined`.

Read **once, after GW38 is settled and checked** in the public record. There is no interim
reading. Every number for one quantity comes from that one run.

Reported beside the reading and scoring no gate: `crowd_calibrated` minus `base`,
`calibrated` minus `base` and the template minus `base`, each with the same intervals; each
arm's selection optimism, its forecast minus realized points over its own starters and over
its captain; how many starters and captains the crowd terms changed; the two refits'
coefficients each week; and each week's capture time before the deadline.

## The threshold

A gain of 1.5 points a gameweek is 57 points over a season. It is the floor the
repository's planner studies already apply before a change to a served planner counts: the
[hit-margin gate](component_hit_margin_prereg.md) and the crowd two-by-two study's licence
both use it, and this reading takes it unchanged. In captaincy terms it equals six extra
points from the armband one week in four.

## Power, from a dry run without outcomes

The dry run built every decision of GW7 to GW14 from decision-time inputs, each refit on the
weeks before it from GW6, and every decision of the 139 development folds after an
eight-fold burn-in. It never called the scorer. For each week it records how many starters
and captains the crowd terms changed, and the variance their points difference would have
if the crowd added nothing: players independent given the forecasts, starters weighing one,
captains two, each player's variance read from the earlier weeks' realized points in his
position and forecast band. The threshold was fixed in the runner before the dry run, and
the dry run fixes nothing.

| Quantity | 2026-27 season weeks | Development folds |
| --- | ---: | ---: |
| Weeks decided | 8 | 139 |
| Weeks where the crowd terms changed a starter | 8 | 128 |
| Weeks where they changed the captain | 0 | 13 |
| Starters changed, mean a week | 4.50 | 2.91 |
| Squad players changed, mean a week | 6.62 | 4.50 |
| Spread of `D_t` if the crowd adds nothing, points | 10.37 | 9.93 |
| Every column proved | yes | no |
| Chance of `crowd_adds_less_than_delta` over 24 weeks if the crowd adds nothing | 0.17 | 0.18 |
| Scored weeks that chance needs to reach 0.80 | 296 | 271 |

The season columns are 2026-27-gw07 to 2026-27-gw14; their captures were taken between
6.2 and 28.0 hours before each deadline.

The rule's chance of reading `crowd_adds_less_than_delta` when the crowd adds nothing is a
normal approximation: the probability that the mean plus 1.645 standard errors falls below
1.5, at the spread above and 24 scored weeks.

In the eight weeks already played, the crowd terms changed at least one starter every week,
4.5 on average, and never the captain; on the development folds they changed a starter in
128 of 139 folds and the captain in 13. Every season column proved, at the 5- or 20-unit
rung; on the development folds the base and calibrated columns of 2024-25 GW5 did not prove
at the top rung. Each changed starter brings a whole week's points variance into `D_t`, so
its null spread is about 10 points a week in both populations, and at that spread the
reading is a test for a large gain. If the crowd adds nothing, the rule reads
`crowd_adds_less_than_delta` with probability 0.17 over 24 scored weeks and would need
about 296 scored weeks to reach 0.80. With 24 weeks the upper end falls below 1.5 only when
the mean is below about -2, and `crowd_adds_at_least_delta` needs a mean of about 3.5 or
more, so the most likely registered reading is `undetermined`. The population, the
threshold and the rule stay as declared: the dry run fixes nothing, and an undetermined
reading will be reported as one, with its interval. The dry run's record is
[crowd_transfer_dry_run.json](crowd_transfer_dry_run.json), made at `f20f13142`, the commit
that holds this runner, on 2026-12-08 from 10:05 to 11:20 UTC.

## Development reading

The 147 development folds of 2021-22 to 2024-25 carry no timestamp for the crowd's fields,
and the data audit found none of them verifiable as pre-deadline
([data audit](../crowd_signal_data_audit.md)). They are therefore exploratory and decide
nothing. The same runner reads them with the frozen component handoff as the base, the
holding share and net transfers of the latest earlier round as the crowd terms, an
eight-fold burn-in and 139 scored folds. A round's manager count is its holdings over
fifteen, as a running maximum through the season so a blank round does not understate it.
A player with no earlier round holds a zero share and zero transfers.

Beside the arms the development reading solves two reference planners on all 147 folds,
the ridge control and the form-window control, and the template. For each planner it
reports its selection optimism and the template's gap to it. The template is also built on
the same round's recorded share; that share already holds the round's own transfers, so it
was recorded after the deadline and bounds what fresher crowd data could be worth. It
enters no arm. The reading also reports, per season, the correlation between a player's
change in holdings from one round to the next and the later round's net transfers, which
is what dates the archive's shares. Intervals are given at seeds 0, 1 and 2.

For each planner and each share timing the reading also crosses the planner's eleven and
the crowd's with the planner's armband rule and the crowd's: the planner's eleven under the
crowd's rule takes its two most-held starters, the crowd's eleven under the planner's rule
the two starters the planner rates highest. The gap between the crowd's squad and the
planner's then splits into an eleven part and a captain part, each the average of its
effect over the two orders, so the parts add up to the gap in every fold. This repeats the
crowd two-by-two study under this ladder; that study's first solve was bounded by the
clock.

## A secondary arm that waits on a decision

A fourth column would add two terms built from the Top 100 managers' previous gameweek: the
share of them holding the player in their eleven and the share captaining him. Those picks
identify private managers, so the column is read only if the counts are aggregated per
player on the host, with no manager identifier leaving it, for every week from GW6. Its code
then arrives as a dated amendment before the reading; it is reported beside the reading and
never enters it.

## Prior evidence

Three earlier measurements bear on the expected answer, and none scored a forecast with the
crowd's terms.

- The crowd two-by-two study (21 November 2026, recorded in #1648) crossed
  the planner's eleven and captain with the crowd's on the 147 development folds. The
  template built from the previous round's shares scored 5.15 points a week fewer than the
  component base, 90% interval [-7.62, -2.83] at seed 0, nearly all of it in the eleven;
  from the same round's shares the gap was -2.93. Against the form-window control the
  template was ahead by +1.65 and +3.87. The component base showed no selection optimism
  (-0.03 a starter, -0.25 a captain); the form-window control showed +3.28 and +4.53.
- The residual signal scan (`residual_signal_scan` in the measurements index) found the
  lagged holding share worth about 0.10 points of residual spread against an older control.
- The crowd data audit found no development fold whose crowd fields can be dated before
  its deadline.

On this evidence the expected reading is `crowd_adds_less_than_delta` or `undetermined`.
The reading is registered so that the season answers the question either way.

## Relation to other registered readings

The price-prior reading for GW15 to GW24 scores the league's inherited squads; the forecast
level reading for GW15 to GW18 scores the level of the public forecast; the Top 100 effect
reading scores the served Top 100 setting for the league's members. This reading uses fresh
squads, public data only and no member's squad, so it shares no estimand with any of them.

## Scope

The decision is one gameweek from the opening budget, the case in which a forecast column
reaches every one of fifteen choices with no path behind it. A season of carried squads
spends the same information only through one or two transfers a week and the eleven, with
a bank and chips in play; this reading does not speak to that problem. The template is a
description of the crowd, not a strategy under test.

## Data and privacy

The captures hold the game's public player list and, for the league's own pages, member
entries. The runner reads the public list, the issued handoffs and the public forecast
record and nothing else. The game's terms allow private use of its data, so the captures
are not shared; a supplementary package can carry the derived weekly values, the runner and
checksums.

## Execution

```sh
python -m scripts.measure_crowd_transfer dry-run --data DATA --forecast-record RECORD --archive-root ARCHIVE --handoff-dir FROZEN --json-output OUT.json --markdown-output OUT.md
python -m scripts.measure_crowd_transfer development --archive-root ARCHIVE --handoff-dir FROZEN --json-output OUT.json --markdown-output OUT.md
python -m scripts.measure_crowd_transfer prospective --data DATA --forecast-record RECORD --json-output docs/research/crowd_transfer.json --markdown-output docs/research/crowd_transfer.md
```

The prospective mode refuses to run before GW38 is settled and checked, binds and validates
every week before the first solve, and writes its record once.

## Publication receipt

GitHub recorded the first push of the declaration, runner and tests at
**2026-12-08 11:24:32 UTC** as repository activity `53698849342`, a branch creation at
commit `69046236beef83e633db2adffdcc7c2346d70e95`, opened as #1650. This precedes the GW15
deadline of **2026-12-12 13:30:00 UTC** by 4 days, 2 hours, 5 minutes and 28 seconds. The
SHA-256 of the declaration in that commit, with LF line endings, is
`956b82e89425fe086866b4eb14f0a4ea1b7157e3710cd7b92286587b9af01e14`.
[Frozen declaration and runner](https://github.com/MyManDev/football-squad-optimizer/commit/69046236beef83e633db2adffdcc7c2346d70e95).

## Amendment 1, 8 December 2026

This amendment was written on 8 December 2026, after the outcomes of the development reading
were seen (that run ended at 13:26:36 UTC) and before the GW15 deadline. It changes neither
the question, the arms, the crowd terms, the population, the solver ladder, the margin of
1.5 points nor the reading's rule. It says what happens to a week that cannot be bound or
settled, adds a duty on the weekly run, and fixes the code that makes the reading.

### Weeks that cannot be bound or settled

A void week neither trains nor scores, and the record lists it with the reason, which names
the version its deciding run issued when that is the cause. Each failure below voids its week
and none stops the reading.

| Failure | Consequence |
| --- | --- |
| The public forecast record has no row for the week | void |
| The record names no decision capture, publication time or deadline for the week | void |
| The decision capture is missing or fails its checksums | void |
| The capture or the publication is not before the deadline | void |
| An archived handoff stored for the capture fails its content address | void |
| Not exactly one issued handoff reproduces every published value | void |
| The deciding run served another model and stored neither the registered version nor its base for the capture, or stored two handoffs of one of them | void |
| The bound version does not record the registered term as `added` | void |
| The capture states no managers, or a projected player is missing from it | void |
| The week's outcome is not checked in the record | void |
| The outcome capture is missing or fails its checksums, or a captured point total differs from the record | void |

A week from GW15 whose earlier weeks are all void has nothing to refit on: it trains the
later weeks, is not scored, and the record lists it as unscored. Only scored weeks count
toward the 16 the rule needs; with fewer, the reading is `undetermined`, as declared.

Three conditions stop the run instead, before the first solve and with no record written:
the forecast record given is not the 2026-27 record at its published scale, GW38 is not yet
settled and checked, or the runner's tree is not committed. Any other error also stops the
run; its cause is then fixed, the fix is listed here as a further amendment, and the run is
repeated from the start.

### A duty on the weekly run

Through GW38 the weekly run stores, for every capture that decides a week, the handoff of the
registered version, or failing that of its base, beside whatever model it serves. A week for
which neither is stored is void under the table above.

### The code that makes the reading

The reading runs with these files, each given by the SHA-256 of its bytes with LF line
endings:

| File | SHA-256 |
| --- | --- |
| `scripts/measure_crowd_transfer.py` | `85208b9256ca8115e5955f8d8cfc70f132b1fcffddcb0e65d0b34d52fb163a75` |
| `src/squadopt/experiments/crowd_transfer.py` | `84f2f3b7c0b33999d943dc6dad6a58c379b5e089c22ece69e5296685fb3d88bd` |
| `constraints.txt` | `dfc2963862d91cbc8eeb5bb0492d0022da997a26b994bb616eda34d3fbf79b87` |

The registered version stays `phase_c_control_components_defcon_return_2026_v1` over its base
`phase_c_control_components_v1`. A repository test fails when one of these files differs
from its digest or the registered version from that name. If a file, or a module it imports,
has to change before the reading, the change is listed here as a further dated amendment
before the reading runs.

Since the first push these files changed three times, and no change touched an arm, a term,
the ladder, the interval or the rule:

- The `verify` mode was added. It recomputes a dry-run or development record's summaries
  from its stored rows without a solve. It was first committed as `24b4dc32e` at 11:26 UTC,
  the commit the development run used from 11:28 UTC, and pushed at 13:32 UTC, after that
  run ended; this branch carries it as `da9fc2abc`.
- The reader of the frozen component handoff moved into the repository's platform package
  (#1634), so the study takes it as an argument (`3340c72ad`). Read with the old and the new
  reader, the frozen handoff gives the same rows, roster, digests and versions.
- This amendment: the failures in the table above void their week instead of stopping the
  run, and tests pin the reading's settings, the registered version and these digests.

### Receipt of Amendment 1

GitHub recorded the push that carried this amendment at **2026-12-08 15:27:26 UTC** as
repository activity `53731548148`, a push of branch `paper/crowd-transfer-prereg` from
`3340c72ad` to `f010366a1` on #1650, with the amendment in commit
`7f2cd84dfb323768fd7595402543f350605a2c44`. This precedes the GW15 deadline of
**2026-12-12 13:30:00 UTC** by 3 days, 22 hours, 2 minutes and 34 seconds. The SHA-256 of the
declaration in that commit, with LF line endings, is
`eca0f86835f51bf58d234369aea0da3a1bd280c2c508c5428c3143dffb799c5c`.
[Amended declaration and pinned code](https://github.com/MyManDev/football-squad-optimizer/commit/7f2cd84dfb323768fd7595402543f350605a2c44).

## Amendment 2, 8 December 2026

This amendment was written on 8 December 2026, after the outcomes of the development reading
were seen and before the GW15 deadline. It changes neither the question, the arms, the crowd
terms, the population, the solver ladder, the margin of 1.5 points nor the reading's rule. It
restores two stops that Amendment 1 turned into void weeks, matches the void reasons to the
code, names the tree the reading runs at, and corrects what the power section says of the dry
run's commit.

### Two stops restored

Amendment 1 voids every week that fails to bind or settle. Two such failures are errors of the
setup or the code, not of a week: a run in which no week can be scored, which a wrong data
path produces by voiding every week, and replay that fails in every week served under one
model version, which replay code that has moved produces. Under Amendment 1 either would spend
the one reading on an `undetermined` record. Both stop the run again.

The run stops, before the first solve and with no record written, when:

- the forecast record given is not the 2026-27 record at its published scale;
- GW38 is not yet settled and checked;
- the runner's tree is not committed, a module of the repository loads from outside that
  tree, or the repository does not hold the commit of Amendment 1;
- a week is void because none of the handoffs stored for its capture reproduces its published
  values, and a model version stored for that week reproduces the published values of no
  week;
- no week can be scored, because every week is void or no week from GW15 is left with an
  earlier week to refit on.

Any other error also stops the run, as Amendment 1 says: its cause is fixed, the fix is listed
here as a further amendment, and the run is repeated from the start.

### Weeks that cannot be bound or settled

This table replaces the table of Amendment 1. Each failure voids its week. A void week neither
trains nor scores, and the record and the report list it with its reason.

| Failure | Consequence |
| --- | --- |
| The public forecast record has no row for the week | void |
| The record names no decision capture, publication time or deadline for the week | void |
| The decision capture is missing or fails its checksums | void |
| The capture's deadline differs from the deadline the record states | void |
| The capture was taken after the publication | void |
| The publication is not before the deadline | void |
| An archived handoff stored for the capture fails its content address | void |
| Not exactly one stored handoff reproduces every published value | void |
| The deciding run served another model and stored neither the registered version nor its base for the capture | void |
| The deciding run served another model and stored more than one handoff of the registered version, or none of it and more than one of its base | void |
| The bound version does not record the registered term as `added` | void |
| The capture states no managers, or a projected player is missing from it | void |
| The week's outcome is not checked in the record | void |
| The outcome capture is missing or fails its checksums, or a captured point total differs from the record | void |

A week bound through a companion takes the registered version when the run stored exactly one
handoff of it, however many handoffs of its base the run stored. A week from GW15 whose
earlier weeks are all void trains the later weeks and is not scored, as Amendment 1 says; the
record and the report list it as unscored.

### The tree the reading runs at

The reading also depends on code the three digests do not pin: `optimize_squad`,
`score_frozen_squad_decision`, `build_constrained_ownership_template`,
`season_aware_moving_block_interval`, `project` and `read_inputs`, `served_handoff` and
`week_outcomes`, and the modules they import. Therefore:

- the reading runs at a commit whose three pinned files match the digests below;
- the record names that commit and the three files' digests;
- the record lists every change since `7f2cd84df` to a module the runner imports, directly or
  not: the files that differ between that commit and the reading's, and each commit after it
  that changed one of them. The runner reads the list from git when the reading runs.

A change to one of the three files is also listed here, as a further dated amendment, before
the reading runs.

### The dry run's commit

The power section says the dry run's record was made at `f20f13142`, the commit that holds
this runner. That commit holds the runner and the study module as first pushed, whose SHA-256
with LF line endings are `5987ef10dc846302d92185852a6b7b7a9ec1a8dc996e254b7daf465ecd1377b7`
and `4b6d3bc1ae7ddbb5b9b06fb17b78b7adafc0a46cca01c3813e104a49f23a7389`. The registered code
differs from them in the verify mode, the reader's import and the void handling of Amendment
1, and in the changes of this amendment. None of these changes a dry-run number: the dry run
stops at any void week, and the stops, the void reasons, the list of the reading's code and
the report's lists act only in the registered reading. The dry run's record is the one first
pushed, SHA-256 `75604d107ad6c4c7f2e04d4726775c23be9f2b4e50c284ac1c9661024bc72480` with LF
line endings, and the registered runner's verify mode recomputes every one of its summaries
from its rows.

### The code that makes the reading

The reading runs with these files, each given by the SHA-256 of its bytes with LF line
endings:

| File | SHA-256 |
| --- | --- |
| `scripts/measure_crowd_transfer.py` | `812a46d9fb7cecd33f4db829f384eef1dd051bbd53f5efa2e40050712396d0a3` |
| `src/squadopt/experiments/crowd_transfer.py` | `84f2f3b7c0b33999d943dc6dad6a58c379b5e089c22ece69e5296685fb3d88bd` |
| `constraints.txt` | `dfc2963862d91cbc8eeb5bb0492d0022da997a26b994bb616eda34d3fbf79b87` |

The registered version stays `phase_c_control_components_defcon_return_2026_v1` over its base
`phase_c_control_components_v1`. Since Amendment 1 only the runner has changed, in this
amendment: the two stops, the void reasons as the table states them, the list of the
reading's code in its record, and the void and unscored weeks in its report. The repository
test checks these digests; it stops checking `constraints.txt` once the reading's record
exists, since a later change of a dependency cannot touch a reading already made.

### Receipt of Amendment 2

GitHub recorded the push that carried this amendment at **2026-12-08 18:29:34 UTC** as
repository activity `53756464910`, a push of branch `paper/crowd-transfer-prereg` from
`54aecebfe` to `4f5d272b2` on #1650, with the amendment in commit
`4f5d272b2324cdf606fc7fc7d676169e1e03edfe`. This precedes the GW15 deadline of
**2026-12-12 13:30:00 UTC** by 3 days, 19 hours, 0 minutes and 26 seconds. The SHA-256 of the
declaration in that commit, with LF line endings, is
`1ed003c11dbdcb5f425a138eac39cf46f0a84349c37ec018cc9e65ef9b4a417e`.
[Declaration and pinned code at Amendment 2](https://github.com/MyManDev/football-squad-optimizer/commit/4f5d272b2324cdf606fc7fc7d676169e1e03edfe).

## Amendment 3, 10 December 2026

This amendment was written on 10 December 2026, after the outcomes of the development reading
were seen and before the GW15 deadline. It changes neither the question, the arms, the crowd
terms, the population, the solver ladder, the margin of 1.5 points nor the reading's rule. It
narrows the stop on replay to what only the code or the data can cause, turns three setup
errors that Amendment 2 left as void weeks into stops, checks the tree and the pinned code
more strictly, and says how GW38 is checked.

### Words

A handoff is **stored** for a capture when the data folder holds it, under the capture's name
or as the week's current handoff for that capture. A handoff is **served** when the weekly run
published the forecast it gives. The weekly run keeps every handoff it builds for a capture,
so a capture can store handoffs that were never served; such a handoff reproduces no week's
published values, by construction.

### Stops

This list replaces the list of Amendment 2. The run stops, with no record written, when:

- the forecast record given is not the 2026-27 record at its published scale;
- GW38 is not yet settled and checked;
- the repository is shallow, the runner's tree is not committed, a module of the repository's
  `scripts` or `squadopt` packages, or the module run as the program, loads from a file that
  git does not track in that tree, the module run is not that tree's
  `scripts/measure_crowd_transfer.py`, or the repository does not hold the commit of
  Amendment 1;
- the three pinned files do not have exactly the digests of the latest table of the code that
  makes the reading in this declaration;
- a capture the public record names for a week from GW6 is missing from the data folder or
  fails its checksums, a handoff archived for a decision capture it names fails its content
  address, no handoff is stored for such a capture, or the outcome of a week from GW15 is not
  checked in the record;
- a week is void because none of the handoffs stored for its capture reproduces its published
  values, every handoff stored for that week is of one model version, and that version
  reproduces the published values of no week;
- a week the dry run bound, GW6 to GW14, is void, or its decision capture, its issued handoff
  or its registered version differs from the one the dry run bound;
- no week can be scored, because every week is void or no week from GW15 is left with an
  earlier week to refit on;
- once every week is decided and before anything is written, HEAD has moved, the tree is no
  longer clean or no longer passes the checks above, or a file that loaded as a module has
  changed.

Every stop but the last comes before the first solve. A stop on a missing file lists every
file and week that is missing. A failed week that stores handoffs of more than one version,
one of them built and never served, is void and does not stop the run. A week from GW6 to
GW14 that is void for any reason in the table below stops the run under the dry-run stop.

The dry run's record holds a row for every week it bound from GW7; it bound GW6 only to train
on and holds no row for it. For GW6 the runner holds the binding that this amendment's runner
gave on the data the dry run used: decision capture `fpl-live-20261010T035732Z-c77d032165af`,
issued handoff `7371ed36dcaf977bb5eceb07da98b3263105bd98916a84e2e209bf8c5989e1eb` and
registered version `1ea466ff4c428f3946bee5a17ef971d29f3f2f603c85a0d7c731ec35462795fb`. The
runner reads the dry run's record only when its SHA-256 with LF line endings is the one
Amendment 2 states.

Any other error also stops the run, as Amendment 1 says: its cause is fixed, the fix is listed
here as a further amendment, and the run is repeated from the start. A file that is lost for
good cannot be fetched again; a further dated amendment then names the file and voids its
week, before the reading runs. If a stop cannot be cleared without changing the question, the
forecasts, the crowd's terms, the population, the ladder, the margin or the rule, no reading
is made, and what is reported is that there is no reading, with the stop's reason.

### Weeks that cannot be bound or settled

This table replaces the table of Amendment 2. Each failure voids its week. A void week neither
trains nor scores, and the record and the report list it with its reason.

| Failure | Consequence |
| --- | --- |
| The public forecast record has no row for the week | void |
| The record names no decision capture, publication time or deadline for the week | void |
| The record names no outcome capture for the week | void |
| The capture's deadline differs from the deadline the record states | void |
| The capture was taken after the publication | void |
| The publication is not before the deadline | void |
| Not exactly one stored handoff reproduces every published value | void, unless the stop on one model version applies |
| The deciding run served another model and stored neither the registered version nor its base for the capture | void |
| The deciding run served another model and stored more than one handoff of the registered version, or none of it and more than one of its base | void |
| The bound version does not record the registered term as `added` | void |
| The capture states no managers, or a projected player is missing from it | void |
| A captured point total differs from the record | void |

A missing or broken capture, a broken handoff, a capture with no stored handoff and an
unchecked week from GW15, which Amendment 2 voided, now stop the run. A week bound through a
companion takes the registered version as Amendment 2 says, and a week from GW15 whose earlier
weeks are all void trains the later weeks and is not scored, as Amendment 1 says.

### How GW38 is checked

The reading waits for GW38 to be checked in the public record. The weekly capture cannot give
that: it reads the live documents of the weeks before the next open deadline only, and it
refuses to run once every deadline of the season has closed. GW38 is therefore checked by a
capture taken after the game has checked the season's last fixtures, which reads every week's
live document; the public record takes GW38's outcome from that capture by the same rule as
every other week's, and names it as GW38's outcome capture. That capture and the step that
writes the record are code the reading does not pin, added to the weekly tooling before the
end of the season.

### The code the record names

The record lists, besides the commit and the three pinned digests, the SHA-256 with LF line
endings of every tracked file that loaded as a module during the run. Its `changed_files` are
the files among them that differ between the tree of `7f2cd84df` and the reading's tree. Its
commit list holds every commit after `7f2cd84df` that changed one of them, and can also name
commits whose change `7f2cd84df` already holds, when the same change reached the history by
another branch; the squash commit of the pull request that carries this declaration will be
one.

### The check of this amendment

On 10 December 2026, from 08:30:15 to 08:30:28 UTC, this amendment's runner bound GW6 to GW14
on the data folder that holds the captures, against the public record generated at 02:08:55
UTC and fetched at 08:24 UTC, whose SHA-256 is
`def3c3e295d901b55a0d3a774c867cde8abc859bdf7067aec42de5f2e7f3f57b`. The tree checks passed,
with the runner's module standing in for the check script as the program run. Every week
bound; the base's stored handoff reproduced the published
values of each of the nine weeks; no version stop fired; and GW7 to GW14 gave exactly the
decision captures, issued handoffs and registered versions of the dry run's record. The one
file missing was the outcome capture the record names for these weeks, taken on 10 December
and not yet copied to that data folder; the stop on missing files listed it, as it will list
any file the reading machine lacks.

### The code that makes the reading

The reading runs with these files, each given by the SHA-256 of its bytes with LF line
endings:

| File | SHA-256 |
| --- | --- |
| `scripts/measure_crowd_transfer.py` | `aee391a48822164077d8ebb46c957487f54804ba944ca2daba9dcd2e3eece2bd` |
| `src/squadopt/experiments/crowd_transfer.py` | `84f2f3b7c0b33999d943dc6dad6a58c379b5e089c22ece69e5296685fb3d88bd` |
| `constraints.txt` | `dfc2963862d91cbc8eeb5bb0492d0022da997a26b994bb616eda34d3fbf79b87` |

The registered version stays `phase_c_control_components_defcon_return_2026_v1` over its base
`phase_c_control_components_v1`. Since Amendment 2 only the runner has changed, in this
amendment: the stops above, the check of the stored files, the comparison with the dry run,
the stricter tree check, the comparison of the pinned digests with this table, the digests of
the loaded files in the record, and the checks once every week is decided. The study module
and `constraints.txt` keep their digests.

### Receipt of Amendment 3

GitHub recorded the push that carried this amendment at **2026-12-10 08:32:16 UTC** as
repository activity `54021195069`, a push of branch `paper/crowd-transfer-prereg` from
`c7fe279a4` to `cc638e677` on #1650, with the amendment in commit
`cc638e677c73a296609090648389360db836c896`. This precedes the GW15 deadline of
**2026-12-12 13:30:00 UTC** by 2 days, 4 hours, 57 minutes and 44 seconds. The SHA-256 of the
declaration in that commit, with LF line endings, is
`0073fa7e24fe08d7b64a96360f3016b5631f2831692844d91f003c6efb74a0c3`.
[Declaration and pinned code at Amendment 3](https://github.com/MyManDev/football-squad-optimizer/commit/cc638e677c73a296609090648389360db836c896).

## Amendment 4, 10 December 2026

This amendment was written on 10 December 2026, after the outcomes of the development reading
were seen and before the GW15 deadline. It changes only the declaration's text: neither the
question, the arms, the crowd terms, the population, the solver ladder, the margin of 1.5
points, the reading's rule nor the code. It replaces the rule for a file that is lost with a
rule that leaves no choice to the author, and it reports the settling of GW6 to GW14.

### A file that is lost

This section replaces the sentence of Amendment 3 under which a further dated amendment could
name a file lost for good and void its week. Before the run, every file the public record
names for a week from GW6 to GW38 that the reading machine's data folder lacks, or holds
failing its check, is searched for in three copies: the reading machine's data folder, the
weekly run's data folder on the host that runs it, and every snapshot of the nightly backup of
that folder in Cloudflare R2. A capture passes its check when it passes its checksums, and a
handoff when the SHA-256 of its bytes is its content address. A file that passes its check in
any copy is copied, unchanged, into the reading machine's data folder before the run. A file
that is absent from all three copies, or fails its check in all three, is lost.

If any file is lost, the run stops and no reading is made. What is reported is that there is
no reading, with its reason and, for each lost file, the result of the search in each of the
three copies. No week is voided by an amendment, so a week from GW6 to GW14 can no longer be
voided for a lost file and then stop the run under the dry-run stop; the two rules no longer
meet. The runner's stop on missing files, which Amendment 3 lists, still fires on any file the
data folder lacks when the run starts.

No week's difference between the arms, nor any other contrast the reading uses, is computed
for any week before the full run.

### The settling of GW6 to GW14

The check of Amendment 3, on 10 December 2026 from 08:30:15 to 08:30:28 UTC, bound GW6 to GW14
and compared the bound fields with the dry run's, but did not settle their outcomes, because
the outcome capture `fpl-live-20261210T020105Z-c57b90825af0` was not yet on the checking
machine. That capture was then copied from the weekly run's data folder on the host into a
scratch copy of the data folder; its 93 files had the same SHA-256 on both machines. On the
same day from 09:37:21 to 09:37:32 UTC, the runner of Amendment 3, at commit `5e5f8c1e3`, ran
on that copy against the same public record, whose SHA-256 is
`def3c3e295d901b55a0d3a774c867cde8abc859bdf7067aec42de5f2e7f3f57b`. The tree and digest
checks passed; no file was missing for GW6 to GW14; all nine weeks bound and settled, with no
void week; no version stop fired; and the dry-run stop found no difference from the dry run's
record, GW6 included. No decision was solved and no contrast between the arms was computed.

### The code

This amendment changes no code. The table of the code that makes the reading in Amendment 3
stays the latest table in this declaration, and the runner's check of the pinned digests
reads it unchanged.

### Receipt of Amendment 4

GitHub recorded the push that carried this amendment at **2026-12-10 09:38:53 UTC** as
repository activity `54029549708`, a push of branch `paper/crowd-transfer-prereg` from
`5e5f8c1e3` to `ae3656a4b` on #1650, with the amendment in commit
`ae3656a4bf0518b83a4026b5617b6752af45d7d3`. This precedes the GW15 deadline of
**2026-12-12 13:30:00 UTC** by 2 days, 3 hours, 51 minutes and 7 seconds. The SHA-256 of the
declaration in that commit, with LF line endings, is
`3afd3d48176388da140138f2a95b723bf812c545ebbc12b1e0d8691059818fcf`.
[Declaration at Amendment 4](https://github.com/MyManDev/football-squad-optimizer/commit/ae3656a4bf0518b83a4026b5617b6752af45d7d3).
