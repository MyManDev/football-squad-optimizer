# Position levels and squad selection

Registered on 6 December 2026 before computing a candidate outcome. The regret
decomposition found that changing the fifteen accounted for 12,067 of 13,720
hindsight points on the historical drafts and 8,624 of 10,272 on the live advice.
This reading asks whether a specific change in the relative price of performance
across positions helps choose the fifteen. [Regret decomposition](https://github.com/MyManDev/football-squad-optimizer/pull/1602).

## Candidate

Multiply unconditional expected points for forwards by 1.091 and goalkeepers by
1.033. Keep every other player's expected points and all appearance probabilities
as supplied. The two constants are the published scored-to-expected ratios for
those positions after the level repair on inspected 2026-27 weeks. The effect
must come from the selected players, formation or armband. This change preserves
the ranking within each position. The reading tests this single pair of constants.
[Forecast level repair](forecast_level_repair.md).

## Population and pairing

Use every one of the 147 development decision folds across 2021-22, 2022-23,
2023-24 and 2024-25. Use the same digest-pinned component handoff, roster, and
four-season direct-control fallback as the decomposition. Each pair starts with a
fresh 1,000-tenths budget, the same clubs, prices, eligible players and scoring
rules. The population contains 37, 36, 37 and 37 decisions respectively.
Treat 2026-27 as descriptive only. Open only the four named seasons for this
candidate measurement.

Pass both handoffs through the live recommendation path's own `project`.
The historical fold roster carries no captured availability status or deadline
chance. Pass an empty availability table in both arms, which invokes the live
path's existing rule for a missing observation. Do not infer historical injury
flags or chances from that week's outcomes. Use the original forecast for the
control. Historical weeks use their original scoring rules and awards.

Solve the complete historical decision planner's objective, including its existing
bench weight, scaled coefficients and tie-break, with `optimize_squad`. Require a
proof of the primary objective and a completed tie-break for both arms on all
147 folds. Set the same search configuration on both arms, using linearization
level 2, seed 0 and sufficient work for the proofs. An incomplete pair must be
retried at a larger budget. An unproved pair leaves the reading incomplete.
Score both decisions with the official autosub, card-participation and
captain/vice rules, including the original bench order.

## One decision-level reading

The estimator is the arithmetic mean across the 147 paired differences in realized
net squad points, candidate minus served control. Draw 10,000 whole gameweeks with
replacement, stratifying by season and preserving each season's fold count. Take
the fifth and ninety-fifth percentiles of the paired mean with linear interpolation.

A pass requires a mean of at least +1.5 points per gameweek and a positive lower
90% bound. Use seed 20261206. Before calling a pass, repeat the interval on
seeds 104729 and 130363 and require a positive lower bound on each draw. Report
each season's mean, player-level scored-to-expected ratio, weekly mean squared
error, and within-week, within-position rank agreement as secondary readings.

## Decision

A fail closes this fixed position adjustment. Record its result, retain the served
version, and stop this candidate line. A pass licenses a separately reviewed,
versioned serving change and the local captured-tree checks in Brief 09. A
calibration improvement alone cannot license promotion.
