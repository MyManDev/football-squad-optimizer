# Where the crowd's edge sits, eleven or captain, and whether it survives lagged ownership: protocol

Written on 2026-11-21, before the measurement and not changed by it. Amended once, on the
same day and before any fold was scored (Amendment 1, at the end); the sections below carry
the amended design, so the document reads as one protocol. The record that fulfils it is
`crowd_gap_two_by_two.json` with its Markdown twin `crowd_gap_two_by_two.md` in this folder,
written once by `scripts/measure_crowd_gap_two_by_two.py` from the pure functions in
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

- `phase_c_component_evaluation`: on the same 147 fold ids and under the same official
  scorer, "The component base realizes **63.1633** squad points per gameweek against
  **58.5442** for control: paired difference **+4.6190**", and "21 control plus 33 component
  solves were feasible without proof of optimality under the ten-second limit." The control
  of that record is a ridge control. It is not the `benchmark_v2` system.

No row measures whether the crowd's gap to a system sits in the eleven or in the armband,
and no row rebuilds the template from ownership read before the decision. This protocol
measures those two things, for two systems, and nothing else.

What is not new. The same-week totals were known before this protocol's amendment, from two
committed records joined on `fold_id` (`docs/benchmark_v2.json` and
`docs/phase_c_component_evaluation.json`): template 60.2721, `benchmark_v2` system 56.4014,
component base 63.1633, ridge control 58.5442. Template minus `benchmark_v2` system is
+3.871. Template minus component base is -2.891 a gameweek (by season -5.73, -4.28, +3.59,
-5.19; the template ahead in 72 folds, behind in 73, level in 2), and template minus the
ridge control is +1.728. So against the component base the template is behind on the pooled
mean, and that was known when the amendment was written. The folds of these seasons have
also been read many times: the index names 147 development folds in `baseline_bayesopt`,
`learned_benchmark_development`, `production_gate_judgement`, `benchmark_v2`,
`phase_c_component_evaluation` and `measurement_instrument`. What has not been read: every
crossed cell, every cell under lagged ownership, and therefore every estimand below except
the two same-week totals.

## 1. Population and the two system arms

The 147 paired folds of `benchmark_v2` and its scorer, with two system arms on the same
folds.

- **Component system, primary.** The Phase C component base `phase_c_control_components_v1`,
  decided per fold the way `phase_c_component_evaluation` decides it: the out-of-fold
  handoff `phase_c_component_oof_v1` is read by `read_phase_c_component_handoff` (the frozen
  v1 reader), the walk-forward ridge control folds are built on the same panel by
  `build_walk_forward_folds(panel, seasons=DEVELOPMENT_SEASONS,
  projection_builder=make_ridge_projection_builder(cross_season=CrossSeasonConfig()))`, and
  `prepare_phase_c_component_folds(handoff, controls)` composes each fold's projection: the
  handoff's `control_expected_points` on the component route and the ridge control's value
  on the 1,317 direct-control rows. That `expected_points` column goes to `optimize_squad`
  and the result is completed by `complete_optimization_decision`. The live version adds a
  bounded Top-100 uplift on this base (index header); the uplift is not measured here.
- **Form-window control system, secondary and descriptive.** The `benchmark_v2` system
  exactly as that record builds it: the deterministic form-window control of
  `build_control_residual_table`, clipped at zero. It is not a ridge model, and the ridge
  control of `phase_c_component_evaluation` is not an arm of this measurement.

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
- Solver settings, form-window control arm and template: the ones `benchmark_v2` ran under,
  `OptimizationConfig()` with no override, because the uncrossed cells have to reproduce
  that record. The ownership template refuses anything but a proven optimum, as its builder
  already does.
- Solver settings, component arm: every fold is first solved under the same
  `OptimizationConfig()`. A fold that is not proved OPTIMAL there is solved again under a
  deterministic work limit, on the ladder 5, 20, 80, 320 deterministic units (wall-clock cap
  3,600 seconds so that the work limit is the binding one, one search worker, seed 0),
  stopping at the first rung that proves it, and the proved decision is the one scored. The
  ladder reaches 320 because the index row `research/phase_c_solver_budget_cards` says
  eleven solves of a re-export of this table were still unproved at 60. A fold still
  unproved at 320 is
  scored on its 320 incumbent, flagged and counted; the record then also gives the component
  arm's estimands over the proved folds only, as a descriptive sensitivity, while the
  readings read all 147 folds. The record states every fold's status at every step it took.
  A proved decision does not depend on how busy the machine was; which step first proved it
  can.
- The component handoff must be the one the record read: the sha256 of the table, the roster
  and the manifest must equal `source.table_sha256` (`b05f10c3...`), `source.roster_sha256`
  and `source.manifest_sha256` of `docs/phase_c_component_evaluation.json`. If the files
  cannot be found with those digests the run stops; no other projection is substituted.
- Both arms decide on the same pool. In every fold the handoff roster must hold the same
  players as the `benchmark_v2` pool, with the same club, position and price, and the
  realized points and minutes of the component fold must equal the ones the form-window arm
  is scored on; otherwise the run stops. (A structural read before the amendment found the
  roster and the pool identical in all 101,447 rows.)
- No fold is excluded. A fold in which any cell cannot be built or scored under either
  timing stops the run and names the fold; the population is 147 under both timings or the
  record is not written.
- Scorer: `score_frozen_squad_decision` (`official_autosub_captain_v2`: bench order
  autosubs, vice-captain recovery, no transfer cost, no chip), against the fold's realized
  points and minutes, exactly as `measure_historical_v1_v2` calls it.

## 2. The four cells, for each system arm

Each cell is a full decision of fifteen players with a starting eleven, an ordered bench of
four, a captain and a vice-captain (`FrozenSquadDecision`). "Eleven" below is shorthand for
the squad of fifteen with its starting eleven and bench order; "captain" is shorthand for
the armband pair, captain and vice-captain. "System" is one of the two arms of section 1;
the four cells are built once per arm, and the crowd's own cell is the same decision in
both.

| Cell | Squad, eleven and bench | Captain and vice-captain |
| --- | --- | --- |
| (system eleven, system captain) | `optimize_squad` on the arm's projection for the fold, completed by `complete_optimization_decision` | the optimizer's captain and the completion's vice-captain, unchanged |
| (crowd eleven, crowd captain) | `build_constrained_ownership_template` on the fold's ownership | the template's own: its two most-owned starters |
| (system eleven, crowd captain) | the system cell's squad, eleven and bench, unchanged | its most-owned starter, vice its second most-owned starter |
| (crowd eleven, system captain) | the crowd cell's squad, eleven and bench, unchanged | the starter the arm forecasts highest, vice the next |

Tie-breaks, fixed now:

- Crowd armband on any eleven: the eleven's starters ordered by ownership descending, ties
  by `player_id` ascending. This is the order the template builder already uses for its own
  armband. Ownership is the fold's value under the timing in force (section 3), with a
  missing value read as zero as `benchmark_v2` reads it.
- System armband on the crowd eleven: the starters ordered by the arm's forecast descending,
  ties by `player_id` ascending. The forecast is the `expected_points` column handed to the
  optimizer for that arm in the same fold (the composed component projection, or the
  form-window projection clipped at zero). This is the ranking
  `complete_optimization_decision` uses for the vice-captain.
- The uncrossed cells are never re-derived by these rules. They are the existing builders'
  outputs as they stand.

A system cell does not read ownership, so it is one decision per fold and arm and is the
same under both timings.

**Identity precondition, form-window arm and template.** Before any other number is
computed, the form-window arm's uncrossed cell and the crowd's own cell under the same-week
timing are scored and compared, fold by fold, with `system_v2` and `template_v2` in the rows
of `docs/benchmark_v2.json`. The maximum absolute difference must be 0 for both, over all
147 folds. If it is not, the run stops, prints the number of folds that differ in each cell
and their fold ids, writes no record, and reads nothing else. The record names the sha256 of
the `docs/benchmark_v2.json` it compared against, taken over the file's bytes with line
endings normalized to LF so that every checkout computes the same digest. Because the crowd
cells are shared, this is also the component arm's check that the template reproduces
`template_v2`.

**Component arm, reported comparison.** The fold ids must equal the 147 of
`docs/phase_c_component_evaluation.json` and the handoff digests must match (section 1), or
the run stops. The component arm's uncrossed cell is then compared per fold with that
record's `component_realized_score`, and the record reports the number of folds that differ
and the maximum absolute difference. This comparison does not stop the run: the earlier
record scored 33 unproved incumbents, and this protocol scores proved decisions where the
ladder proves them, so exact identity is not a fair gate.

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

Every estimand is computed for each system arm. The timing loss does not depend on the arm,
because it involves only the crowd's own cell.

**Primary estimands, two:** the lagged captain effect and the lagged eleven effect of the
**component arm**. Everything else is descriptive: every number of the form-window arm,
every same-week number, the totals, the interaction, the single contrasts and the timing
loss, except where section 6 names a component-arm contrast or total as a clause.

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

Selection optimism, per arm and descriptive: the arm's forecast minus the realized points,
as a mean per starter over the eleven of the arm's uncrossed cell and for its captain (one
copy of the captain, not the doubled score), so the record shows whether the component base
carries the post-selection shortfall `selection_optimism` measured on the older control.
Solver statuses per arm and step, and the component arm's comparison with its earlier record
(section 2), are reported here too.

Transfers and hits are not part of this measurement. Both sides are scored as one-gameweek
squads built fresh in every fold, with no squad carried between folds, under the primary
score of `benchmark_v2`, which excludes transfer costs and chips. A rule that leaned to the
crowd inside a season would pay for the moves it makes, and nothing here prices that.

## 6. Readings, fixed before any fold was scored

All readings are on the component arm under the lagged timing. Two numbers are used.

- **1.5 points a gameweek**: the noise floor the index states for a paired decision-side
  comparison (`research/rank_conditional_shrinkage`, `mean_reversion_discount`). Below it no
  effect is worth a protocol.
- **3.488499 points a gameweek**: the minimum detectable effect the index states for a
  paired decision comparison on these 147 folds (`measurement_instrument`). A mean below it
  **ranks and does not certify**, whatever its interval, and the record says so in those
  words for every estimand it applies to.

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

**(c) The crowd holds no edge over the component system on these folds** when neither (a)
nor (b) holds and the mean lagged total (crowd minus component system) is below +1.5. The
clause reads the mean alone, as the review decided; the record prints the total's intervals
beside it so a reader sees how far above the bar they reach.

Reading (c) closes the line for a crowd anchor motivated by these folds: no protocol for a
captain rule or a template-distance term may cite them as its motivation. Two things would
reopen it: prospectively captured pre-deadline ownership, since the lagged value here is a
full round old, or a served model that falls behind the template.

**(d) Otherwise inconclusive.** The record states the numbers and their ranking, licenses
nothing and closes nothing. A negative captain or eleven effect has no reading of its own:
no rule that leans away from the crowd is contemplated, and it is reported under (c) or (d)
as the clauses fall. The timing loss is a descriptive number and enters no clause.

Said plainly:

- There are two primary estimands, both on the component arm, and each is read at 90%. No
  correction for reading two is applied. That is one reason a reading licenses a protocol
  and never a change.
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
  and that record's own `repository_commit`, the three handoff digests and whether each
  equals the one `docs/phase_c_component_evaluation.json` names, the solver settings, the
  ladder and the status of every fold at every step, the three bootstrap seeds, start and
  finish times, `measurement_only: true`, `promotes_anything: false` and
  `locked_holdout_accessed: false`.
- The per-fold values of all cells of both arms under both timings are stored in the JSON
  record, so every mean and interval can be recomputed from it.

## What was run before this protocol, and what was not

Three things. None of them scores a fold with the new code.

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

3. For Amendment 1: a join of two committed records on `fold_id`, which gives the same-week
   totals quoted in the first section, and a structural comparison of the handoff roster
   with the `benchmark_v2` pool (players, club, position, price, name: identical in all
   101,447 rows; no outcome column was read).

No fold of the archive was scored by the new code before Amendment 1 was committed, and no
gap, effect, mean or interval was computed by it. The unit tests score synthetic folds only.
After the amendment the dry run also builds the component arm and prints its solver statuses
by step. The existing fold builder attaches realized outcomes to the component folds, so
they are in memory during a dry run; the dry run reads none of them and never calls the
scorer.

## What is not measured

Any lag other than the one declared; ownership from any other source; captaincy shares,
which the archive does not carry; real managers or the Top-100 cohort; transfers, hits,
chips and multi-week plans; any projection other than the two arms', including the ridge
control and the Top-100 uplift the live version adds; 2025-26; the live season; any rule,
objective term or default.

## Amendment 1, 2026-11-21, before any fold was scored

Made after the protocol's review and before the measurement. At the time of the amendment
the new code had built cells in one dry run and had scored no fold of the archive. The
sections above were edited in place; this section says what changed and why.

**Why.** The `benchmark_v2` system is an older control. The model that decides live squads
is built on the Phase C component base, and two committed records already showed, on the
same 147 fold ids and under the same scorer, that the template is behind that base on the
pooled mean (-2.891 a gameweek; first section). A two-by-two against the older control
alone would have answered a question about a system nobody is served.

**What changed.**

1. Two system arms (section 1). The component base is primary. The `benchmark_v2` system is
   kept exactly as first written, as a secondary and descriptive arm, with its identity
   precondition unchanged.
2. The four cells are built for each arm; the crowd's own cell is shared (section 2).
3. Component-arm preconditions: handoff digests, fold ids, the same pool and the same
   outcomes as the other arm are refusals; the comparison of its uncrossed cell with the
   earlier record is reported and does not stop the run (sections 1 and 2).
4. Component-arm solver ladder: `OptimizationConfig()` first, then 5, 20, 80, 320
   deterministic units for a fold not yet proved, with a declared treatment of a fold still
   unproved at 320 (section 1).
5. The two primary estimands are the lagged captain effect and the lagged eleven effect of
   the component arm (section 4).
6. Readings (a) and (b) keep their form and are read on the component arm. Reading (c) is
   replaced: its first form compared the lagged total with half of the same-week total,
   which means nothing when that total is negative. The timing loss stays as a descriptive
   number (section 6).
7. Selection optimism per arm is added as a descriptive figure (section 5).

**What did not change.** The population, the scorer, the two ownership timings and the lag
rule, the tie-breaks, the split of the gap, the bootstrap and its three seeds, the +1.5
floor, the 3.488499 line, the season clause and the guards.

**Decisions taken in review, recorded here.** The guards are accepted. The +1.5 bar is
accepted as a licence for a protocol only. No correction for two primary estimands, as
stated. A new arrival gets zero lagged ownership and is counted. The index row is added by
hand when the record is committed. The dry run made before the protocol's first commit is
accepted as disclosed.

**A correction to the review's wording.** The review called the `benchmark_v2` system the
historical ridge control. The code says otherwise: `build_control_residual_table` projects
with the deterministic form-window baseline (form window 5, no training), and its pooled
mean of 56.4014 is not the 58.5442 of the ridge control in `phase_c_component_evaluation`.
The secondary arm is the `benchmark_v2` system under its own name. The ridge control enters
this measurement only as the fallback projection of the handoff's 1,317 direct-control rows,
as in the component record.

**Known before the amendment.** The same-week totals of both arms (first section). Nothing
else: no crossed cell, no lagged cell, no captain or eleven effect of either arm.
