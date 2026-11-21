# Where the crowd's edge sits, eleven or captain, and whether it survives lagged ownership: protocol

Written on 2026-11-21, before the measurement and not changed by it. The record that fulfils
it is `crowd_gap_two_by_two.json` with its Markdown twin `crowd_gap_two_by_two.md` in this
folder, written once by `scripts/measure_crowd_gap_two_by_two.py` from the pure functions in
`src/squadopt/experiments/crowd_gap_two_by_two.py`. Nothing here promotes anything, changes
an optimizer default or changes a product default. Measurement only.

## What the index already says

Read from `docs/measurements_index.md` and the documents its rows name, before this protocol
was written.

- `benchmark_v2`: "Across the same 147 development folds, the mean template-minus-system gap
  falls from **+5.796 under V1 to +3.871 under V2**". The row adds: "The result is
  season-dependent rather than a universal repair" and "Historical ownership timing is
  unverified, so these numbers are descriptive and promote nothing." The V2 gap by season in
  `docs/benchmark_v2.md` is -0.865 (2021-22, 37 folds), +6.056 (2022-23, 36), +6.973
  (2023-24, 37) and +3.378 (2024-25, 37).
- `template_rival_strength` (2024-25, older scoring without autosubs, pre-#631 budget): the
  ownership template "beats the control's risk-neutral squad by **+7.19 realized points a
  week** [+2.35, +11.97] over 37 folds of 2024-25, finishing ahead **70%** of weeks, sharing
  only 3.4 starters and agreeing on the captain 38% of the time."
- `template_rival_strength_2021-22`, `_2022-23`, `_2023-24`: "means +3.49 / +5.89 / +6.62
  (2024-25 was +7.19 - the crowd is ahead in every season), weekly sd 17.3 / 20.1 / 20.3
  (remarkably stable), lag-1 autocorrelation -0.07 / -0.30 / -0.29 (no persistence
  anywhere)."
- `selection_optimism`: "Winner's curse located: roster residuals unbiased (-0.004), selected
  starters -2.96, captains -3.86, top-5 ranked -3.53".
- `residual_signal_scan`: over 101,447 strictly lagged rows, "ownership ~nothing (0.10)".
  That is a spread over the whole roster. It does not say what lagged ownership is worth
  inside the selected eleven or on the armband, which is the question here.
- `shrinkage_grid`: the row states its question, "Does decision-side position-mean shrinkage
  improve realized squads?", and no number.
- `research/rank_conditional_shrinkage`: "**Measured, not certified**", "-0.847 points a
  gameweek", "90% season-aware moving-block interval [-1.591, -0.022] (repository helper,
  blocks of four, 2,000 resamples, seed 0)", "the noise floor is 1.5 points a gameweek".
- `member_policy_hit_cost_grid`: the form of a pre-declared rule this protocol follows,
  "beats 4 in pooled mean, interval clear of zero, worse in at most one season", read with a
  "season-aware moving-block bootstrap, 90%".
- `measurement_instrument`: on 147 development folds (the same fold ids as `benchmark_v2`)
  a paired decision comparison, Phase C component base minus historical ridge control under
  the official scorer, has an unconditional 90% half-width of 2.048151 points and a minimum
  detectable effect of 3.488499 points at alpha 0.05 and power 0.8
  (`docs/measurement_instrument.md`, "Measured result, 13 September 2026"). This is the
  detectable effect this protocol reads its thresholds against. It belongs to that
  comparison's spread; the estimands here have their own, reported in section 4.

No row measures whether the +3.871 sits in the eleven or in the armband, and no row rebuilds
the template from ownership read before the decision. This protocol measures those two
things and nothing else.

What is not new: the same-week total gap and its per-fold values are already in
`docs/benchmark_v2.json`, and the folds of these seasons have been read many times: the
index names 147 development folds in `baseline_bayesopt`, `learned_benchmark_development`,
`production_gate_judgement`, `benchmark_v2` and `measurement_instrument`, and the fold ids
of the last two are the same 147. What has not been read: the two crossed cells under
same-week ownership and the three ownership-dependent cells under lagged ownership, and
therefore every estimand below except the same-week total.

## 1. Population

The 147 paired folds of `benchmark_v2` and its scorer.

- Seasons: exactly `DEVELOPMENT_SEASONS` of `src/squadopt/experiments/benchmark_v2.py`,
  2021-22, 2022-23, 2023-24 and 2024-25. The panel is built for 2020-21 plus those four, as
  the `benchmark_v2` runner builds it; 2020-21 supplies history and produces no fold.
- Folds: the rows of `build_control_residual_table(panel,
  PolicyObjectiveConfig(development_seasons=DEVELOPMENT_SEASONS))`, grouped by `fold_id`. A
  fold id is the season and the zero-padded gameweek, `2021-22-gw02` to `2024-25-gw38`.
  `docs/benchmark_v2.json` lists 37, 36, 37 and 37 folds by season; 2022-23 has no gameweek
  7 fold because the archive has no round 7 in that season.
- The fold ids built by the runner must equal the fold ids of `docs/benchmark_v2.json`
  exactly, or the run stops.
- 2025-26 is the locked holdout and is not read. The loader accepts exactly the four
  development seasons and refuses any other request before it opens a file; the record
  carries `locked_holdout_accessed: false`. The live season 2026-27 is not read either.
- Solver settings are the ones `benchmark_v2` ran under, `OptimizationConfig()` with no
  override, because the uncrossed cells have to reproduce that record. The record reports
  the solver status of every system solve. The ownership template refuses anything but a
  proven optimum, as its builder already does.
- No fold is excluded. A fold in which any cell cannot be built or scored under either
  timing stops the run and names the fold; the population is 147 under both timings or the
  record is not written.
- Scorer: `score_frozen_squad_decision` (`official_autosub_captain_v2`: bench order
  autosubs, vice-captain recovery, no transfer cost, no chip), against the fold's realized
  points and minutes, exactly as `measure_historical_v1_v2` calls it.

## 2. The four cells

Each cell is a full decision of fifteen players with a starting eleven, an ordered bench of
four, a captain and a vice-captain (`FrozenSquadDecision`). "Eleven" below is shorthand for
the squad of fifteen with its starting eleven and bench order; "captain" is shorthand for
the armband pair, captain and vice-captain.

| Cell | Squad, eleven and bench | Captain and vice-captain |
| --- | --- | --- |
| (system eleven, system captain) | `optimize_squad` on the fold's control projection clipped at zero, completed by `complete_optimization_decision` | the optimizer's captain and the completion's vice-captain, unchanged |
| (crowd eleven, crowd captain) | `build_constrained_ownership_template` on the fold's ownership | the template's own: its two most-owned starters |
| (system eleven, crowd captain) | the system cell's squad, eleven and bench, unchanged | its most-owned starter, vice its second most-owned starter |
| (crowd eleven, system captain) | the crowd cell's squad, eleven and bench, unchanged | the starter the system forecasts highest, vice the next |

Tie-breaks, fixed now:

- Crowd armband on any eleven: the eleven's starters ordered by ownership descending, ties
  by `player_id` ascending. This is the order the template builder already uses for its own
  armband. Ownership is the fold's value under the timing in force (section 3), with a
  missing value read as zero as `benchmark_v2` reads it.
- System armband on the crowd eleven: the starters ordered by the system's forecast
  descending, ties by `player_id` ascending. The forecast is the `expected_points` column
  handed to the optimizer in the same fold (the control projection clipped at zero). This is
  the ranking `complete_optimization_decision` uses for the vice-captain.
- The uncrossed cells are never re-derived by these rules. They are the existing builders'
  outputs as they stand.

The system cell does not read ownership, so it is one decision per fold and is the same
under both timings.

**Identity precondition.** Before any other number is computed, the two uncrossed cells
under the same-week timing are scored and compared, fold by fold, with `system_v2` and
`template_v2` in the rows of `docs/benchmark_v2.json`. The maximum absolute difference must
be 0 for both, over all 147 folds. If it is not, the run stops, prints the number of folds
that differ in each cell and their fold ids, writes no record, and reads nothing else. The
record names the sha256 of the `docs/benchmark_v2.json` it compared against, taken over the
file's bytes with line endings normalized to LF so that every checkout computes the same
digest.

## 3. Two ownership timings

**Same-week timing** (what `benchmark_v2` used). The column is `selected` of the archive's
`gws/merged_gw.csv`, read by `load_enrichment_rows`
(`src/squadopt/experiments/residual_signal_scan.py`), which keeps one value per player and
round (the first across the fixtures of a double round) and joins it to the fold on season,
target gameweek and player. A player with no value is given ownership zero.

What the archive shows about that column's timing, from a structural read made before this
protocol (the four development seasons only; columns `element`, `round`, `fixture`,
`kickoff_time`, `selected`, `transfers_in`, `transfers_out`, `transfers_balance`; no points
column was loaded):

- over consecutive rounds of one player, the change in `selected` from round t-1 to round t
  has correlation 0.950, 0.961, 0.933 and 0.952 (2021-22 to 2024-25) with the round t
  `transfers_balance`, against 0.24 to 0.31 with the round t-1 balance and 0.28 to 0.35 with
  the round t+1 balance;
- `selected` and `transfers_balance` take one value per player and round: none of the 5,122
  player-rounds with two fixtures carries two distinct values of either;
- every round 1 row has a `transfers_balance` of zero.

So the round t value moves with the transfers made for round t and not with the transfers
that follow round t's results. That is consistent with a count taken at the round t
deadline. It is a reading of the columns, not a capture timestamp: the archive carries none,
and the `benchmark_v2` sentence that historical ownership timing is unverified stands. A
deadline count also contains the last moves before the deadline, which a rule that must
decide before the deadline cannot fully see.

**Lagged timing, primary.** For a fold of season s and gameweek t, a player's ownership is
the `selected` value of the same player in the same season at the latest round strictly
before t that carries a recorded value for that player.

- The target round t and every later round are never read for ownership.
- "Latest earlier round" and not "round t-1" because a player whose club had no fixture in
  round t-1 has no row there, and 2022-23 has no round 7 at all, so its gameweek 8 fold
  would otherwise have no ownership for anyone. The record counts the pool players whose
  lagged value is older than one round.
- A player with no earlier recorded value in the season (a new arrival) is given ownership
  zero, the convention `benchmark_v2` uses for a missing value, and is counted.
- The lag never crosses a season. The first fold of every season is gameweek 2 and reads
  round 1. A fold for which no pool player has a lagged value stops the run.
- Under the lagged timing the crowd eleven and the crowd captain are both rebuilt from
  lagged ownership: the template is solved again on lagged values, and the crowd armband on
  the system eleven is chosen by lagged values. Prices, positions, clubs and the player pool
  are the fold's own rows, the same ones the system decides on under either timing.

The lagged timing is primary because it is the one a live rule could certainly use: the
count of the round before exists before the next deadline. It is a floor on what a live rule
can know, since ownership read shortly before a deadline is fresher than one round old. The
same-week timing is the other end and is descriptive.

## 4. Estimands

Write Y(e, c) for the official score of the cell with eleven e and captain c, each S (system)
or C (crowd), in one fold under one timing. All differences are crowd minus system, so a
positive value means the crowd's choice scored more. Per fold:

```
total       = Y(C,C) - Y(S,S)
captain     = ( [Y(S,C) - Y(S,S)] + [Y(C,C) - Y(C,S)] ) / 2
eleven      = ( [Y(C,S) - Y(S,S)] + [Y(C,C) - Y(S,C)] ) / 2
interaction =   [Y(C,C) - Y(C,S)] - [Y(S,C) - Y(S,S)]
```

`captain + eleven = total` in every fold by construction: each is the average of its effect
over the two orders in which the 2x2 can be walked. The interaction is reported separately
and is descriptive. The four single contrasts in square brackets are reported too. Between
timings, per fold:

```
timing loss = total(same-week) - total(lagged) = Y(C,C | same-week) - Y(C,C | lagged)
```

Each estimand is the mean of its per-fold values over the 147 folds. The clauses of section
6 read those same means and intervals on those same means, so the quantity estimated and the
quantity gated are one functional.

**Primary estimands, two:** the lagged captain effect and the lagged eleven effect.
Everything else, including every same-week number, the totals, the interaction, the single
contrasts and the timing loss, is descriptive, except where section 6 names it as a guard
that can withhold a reading and never grant one.

**Intervals.** `squadopt.evaluation.statistics.season_aware_moving_block_interval`, the
helper the recent decision-side records use, with the settings of
`research/rank_conditional_shrinkage`: `PromotionPolicy(confidence_level=0.90,
bootstrap_resamples=2_000, moving_block_length=4)`, blocks of four consecutive folds inside
a season. The candidate id is `crowd_gap_two_by_two_v1` for every estimand, so every
estimand is resampled on the same blocks at a given seed. The base seed is 0. Every interval
is computed again at base seeds 1 and 2, and all three are reported. A clause about an
interval holds only if it holds at all three seeds; a clause that holds at seed 0 and fails
at another is recorded as seed-fragile and does not hold.

**Per season.** The mean of every estimand by season, and its sign. A season mean is
"negative" when it is below zero.

**Detectable effect, reported.** For each estimand the record reports
`detectable_effect(sd, 147)` from `src/squadopt/evaluation/live_series.py` under its default
`DetectionPolicy` (confidence 0.95, power 0.80), with the estimand's own standard deviation
and the folds treated as independent. No clause reads it.

## 5. Descriptive counts, no gate

Per timing: the share of folds in which the two uncrossed cells have the same captain; the
share in which the crowd's captain is in the system's eleven; the share in which the system
eleven's crowd armband falls on the system's own captain, and the same for the crowd eleven
(folds where a single captain contrast can differ only through the vice-captain); the mean
number of shared
starters and of shared squad players; the captain effect averaged over only the folds where
the captains differ, beside the all-fold mean; zero-minute starters, autosub points and
vice-captain recoveries per cell. Between timings: shared starters and the share of folds
with the same captain between the same-week and the lagged template; the number of pool
players per fold with no lagged value and with a lagged value older than one round.

Transfers and hits are not part of this measurement. Both sides are scored as one-gameweek
squads built fresh in every fold, with no squad carried between folds, under the primary
score of `benchmark_v2`, which excludes transfer costs and chips. A rule that leaned to the
crowd inside a season would pay for the moves it makes, and nothing here prices that.

## 6. Readings, fixed before any number

All readings are on the lagged timing. Three numbers are used.

- **1.5 points a gameweek**: the noise floor the index states for a paired decision-side
  comparison (`research/rank_conditional_shrinkage`, `mean_reversion_discount`). Below it no
  effect is worth a protocol.
- **3.488499 points a gameweek**: the minimum detectable effect the index states for a
  paired decision comparison on these 147 folds (`measurement_instrument`). A mean below it
  **ranks and does not certify**, whatever its interval, and the record says so in those
  words for every estimand it applies to. The whole same-week gap is +3.871, so a share of
  it is expected to sit below this line.
- **One half**: "mostly" in reading (c) means more than half of the same-week total.

**(a) A later protocol for a captain rule that leans to the crowd's captain** is licensed
when all of these hold:

1. the lagged captain effect has a mean of at least +1.5;
2. its 90% interval has a lower end above zero at seeds 0, 1 and 2;
3. its season mean is negative in at most one of the four seasons;
4. guard: the single contrast Y(S,C) - Y(S,S) under lagged ownership has a mean of at least
   +1.5. That contrast is what a captain rule applied to the system's own eleven would
   collect; the averaged effect also contains the armband's value inside the crowd's eleven,
   which such a rule never fields.

**(b) A later protocol for an objective term that prices distance from the template** is
licensed when all of these hold:

1. the lagged eleven effect has a mean of at least +1.5;
2. its 90% interval has a lower end above zero at seeds 0, 1 and 2;
3. its season mean is negative in at most one of the four seasons;
4. guard: the single contrast Y(C,S) - Y(S,S) under lagged ownership has a mean of at least
   +1.5. That contrast is the crowd's eleven under the system's own captaincy, the far end
   of what a distance term could move the squad to without also changing the armband.

(a) and (b) are read independently and both may hold.

**(c) The crowd's edge is mostly a timing artefact of same-week ownership** when neither (a)
nor (b) holds and all of these hold:

1. the mean lagged total is below one half of the mean same-week total of the same run
   (that total equals the record's +3.871 once the identity precondition has passed, so the
   bar is +1.9355; the runner computes it from the run, not from this sentence);
2. the timing loss has a 90% interval with a lower end above zero at seeds 0, 1 and 2;
3. the season mean of the timing loss is negative in at most one of the four seasons.

Reading (c) closes the line for live use on archive evidence: no protocol for a captain rule
or a template-distance term may cite these folds as its motivation. It does not show that
ownership read minutes before a deadline is worthless, because the lagged value is a full
round old; only prospectively captured pre-deadline ownership could reopen the question.

**(d) Otherwise inconclusive.** The record states the numbers and their ranking, licenses
nothing and closes nothing. A negative captain or eleven effect has no reading of its own:
no rule that leans away from the crowd is contemplated, and it is reported under (c) or (d)
as the clauses fall.

Said plainly:

- There are two primary estimands and each is read at 90%. No correction for reading two is
  applied. That is one reason a reading licenses a protocol and never a change.
- An effect below 3.488499 ranks and does not certify. A reading (a) or (b) reached with a
  mean between 1.5 and 3.488499 licenses a protocol whose own evidence has to come from
  folds or weeks not read here.
- Nothing here is a promotion, a certification or a change to any default. The most a
  reading can do is permit a separate protocol to be written and reviewed.
- The mean clauses read all 147 folds, including the folds where the two captains are the
  same player and a captain contrast is zero or close to it, because a rule's value over a
  season includes the weeks in which it changes nothing. The share of such folds and the
  mean over the others are reported beside the all-fold mean (section 5) so a reader can see
  what the mean is made of. No clause orders folds or players.
- The readings are predicates over the numbers in the record. The runner derives them from
  the computed values and stores each clause's truth value; none is a literal.
- No threshold, seed, lag, tie-break, cell definition or population changes after the run.
  There is no re-run on a failed reading.

## 7. Outputs

- `docs/research/crowd_gap_two_by_two.json` and `docs/research/crowd_gap_two_by_two.md`,
  written once from a clean tree; the runner refuses a dirty tree and refuses to replace an
  existing record.
- One row in `docs/measurements_index.md` linking the record, its twin and this protocol.
- Provenance as other records carry it: `repository_commit` and `working_tree_dirty` (false),
  the archive repository and `archive_commit`, the archive manifest sha256, the history
  seasons and row count, platform and dependency versions (through `artifact_metadata`), the
  LF-normalized sha256 of the `docs/benchmark_v2.json` used for the identity precondition
  and that record's own `repository_commit`, the solver settings and status counts, the
  three bootstrap seeds, start and finish times, `measurement_only: true`,
  `promotes_anything: false` and `locked_holdout_accessed: false`.
- The per-fold values of all cells under both timings are stored in the JSON record, so
  every mean and interval can be recomputed from it.

## What was run before this protocol, and what was not

Two things, neither of which reads a point.

1. One structural read of the archive's ownership and transfer columns (section 3).
2. One execution of the runner's `--dry-run` mode on the archive, on 2026-11-21, before this
   protocol was committed. The dry run drops the realized columns of the fold table, builds
   every cell and prints structural counts only; it never calls the scorer and writes
   nothing. It printed: 147 folds (37, 36, 37, 37 by season); every cell a squad of 15 with
   an eleven of 11 and a bench of 4; all 147 system solves proved OPTIMAL under the
   `benchmark_v2` solver settings; 101,447 pool player-folds, of which none lacks a
   same-week ownership value, 763 have no lagged value (at most 33 in one fold) and 4,101
   have a lagged value older than one round; one fold, `2022-23-gw08`, has every lagged
   value older than one round, as section 3 expects.

No fold of the archive was scored by the new code, and no gap, effect, mean or interval was
computed from it. The unit tests score synthetic folds only.

## What is not measured

Any lag other than the one declared; ownership from any other source; captaincy shares,
which the archive does not carry; real managers or the Top-100 cohort; transfers, hits,
chips and multi-week plans; any other projection than the control's; 2025-26; the live
season; any rule, objective term or default.
