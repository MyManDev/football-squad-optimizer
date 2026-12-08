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
