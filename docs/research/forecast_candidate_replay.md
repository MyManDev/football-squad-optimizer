# Forecast candidates on the settled league weeks

League 352490, 2026-27, GW4 to GW14: 165 member-weeks per arm. Report commit `d1ae662df40c`, solves at `bf12b7f6d39e`, week files from a prepare that stamped no commit; the numbers are in [the JSON record](forecast_candidate_replay.json).

Every arm is decided from the bare base retained for the week's published decision capture, for every member from the recorded starting state. The control goes through today's recipe: the declared defensive contribution term, the availability rule and the club appearance return. The candidates `position_level`, `defcon_sharp`, `boosted_points`, `boosted_appearance` and `boosted_pair` go through the same recipe with the one change the Arms list names; `pre_repair` is the pre-repair reference, and the hindsight arms are built as the Arms list says. The one-week plan with transfers is the decision the live card makes; the fixed fifteen keeps the recorded squad and chooses only the eleven, bench order and captains. Both are scored with the official scorer on the settled week. These weeks were already read by the regret decomposition, the eleven-loss study, the price replay and the level repair, so this record is descriptive: a ranking here is a reason to register a candidate on unplayed weeks, never evidence of its own.

## Verdict

The qualification rule was fixed before the first solve was read: on the one-week plan with transfers, a mean gain of at least 0.10 points per decision with a 90% lower endpoint above zero at every seed, and decisions that do not depend on the seed.

No candidate meets it. No candidate is shown to beat the served forecast on these weeks, and nothing here earns a pre-registered prospective reading.

Ranked by the lower endpoint on the plan with transfers (seed 0): defcon_sharp +0.152 [−0.067, +0.352]; position_level +0.188 [−0.261, +0.636]; boosted_appearance +0.030 [−0.339, +0.382]; boosted_points +0.242 [−2.000, +2.558]; boosted_pair −0.042 [−2.061, +1.879]. `defcon_sharp` was added after the diagnosis and the hindsight arms were seen, so its reading carries that selection as well.

Hindsight on defensive contribution would have been worth +4.133 [+2.673, +5.564] per decision with transfers, against +0.358 for knowing who plays and +0.333 for knowing each position's level. Knowing the points of those who play is almost all of the room: +59.0 of +65.6.

## Candidates against the control, one-week plan with transfers

Mean gain per decision with the whole-gameweek 90% interval, by solver seed. With 11 weekly clusters the percentile interval is about 0.865 of the t half-width, a two-sided coverage near 85% if the weekly means were normal, so the 90% t interval on the 11 weekly means (10 degrees of freedom) stands beside it. The rule fixed before the first solve reads the bootstrap interval, and the verdict stays on it.

| Arm | Seed 0 | Seed 17 | Seed 29 | t interval, seed 0 | Changed squads | Wins / ties / losses | Qualifies |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pre_repair | −0.176 [−0.758, +0.400] | −0.176 [−0.758, +0.400] | −0.176 [−0.758, +0.400] | [−0.843, +0.492] | 40 | 27 / 110 / 28 | no |
| position_level | +0.188 [−0.261, +0.636] | +0.188 [−0.261, +0.636] | +0.188 [−0.261, +0.636] | [−0.329, +0.704] | 18 | 19 / 131 / 15 | no |
| defcon_sharp | +0.152 [−0.067, +0.352] | +0.152 [−0.067, +0.352] | +0.152 [−0.067, +0.352] | [−0.093, +0.396] | 21 | 19 / 133 / 13 | no |
| boosted_points | +0.242 [−2.000, +2.558] | +0.242 [−2.000, +2.558] | +0.242 [−2.000, +2.558] | [−2.376, +2.861] | 94 | 69 / 37 / 59 | no |
| boosted_appearance | +0.030 [−0.339, +0.382] | +0.030 [−0.339, +0.382] | +0.030 [−0.339, +0.382] | [−0.383, +0.444] | 20 | 15 / 134 / 16 | no |
| boosted_pair | −0.042 [−2.061, +1.879] | −0.042 [−2.061, +1.879] | −0.042 [−2.061, +1.879] | [−2.311, +2.226] | 95 | 65 / 36 / 64 | no |

## Candidates against the control, fixed fifteen

| Arm | Seed 0 | Seed 17 | Seed 29 | t interval, seed 0 | Changed decisions |
| --- | --- | --- | --- | --- | --- |
| pre_repair | −0.079 [−0.618, +0.448] | −0.079 [−0.618, +0.448] | −0.079 [−0.618, +0.448] | [−0.685, +0.528] | 71 |
| position_level | +0.024 [−0.188, +0.248] | +0.024 [−0.188, +0.248] | +0.024 [−0.188, +0.248] | [−0.230, +0.278] | 60 |
| defcon_sharp | +0.006 [−0.146, +0.152] | +0.006 [−0.146, +0.152] | +0.006 [−0.146, +0.152] | [−0.167, +0.180] | 36 |
| boosted_points | −0.818 [−2.225, +0.473] | −0.818 [−2.225, +0.473] | −0.818 [−2.225, +0.473] | [−2.385, +0.749] | 138 |
| boosted_appearance | +0.024 [−0.309, +0.345] | +0.024 [−0.309, +0.345] | +0.024 [−0.309, +0.345] | [−0.348, +0.397] | 54 |
| boosted_pair | −0.921 [−2.285, +0.406] | −0.921 [−2.285, +0.406] | −0.921 [−2.285, +0.406] | [−2.478, +0.636] | 148 |

## Room left by one kind of perfect information (seed 0)

| Oracle | Transfers | t interval | Fixed fifteen | t interval |
| --- | --- | --- | --- | --- |
| oracle_points | +65.570 [+59.030, +71.995] | [+58.078, +73.062] | +9.545 [+8.624, +10.491] | [+8.468, +10.623] |
| oracle_appearance | +0.358 [−0.224, +1.000] | [−0.347, +1.062] | +0.218 [−0.036, +0.521] | [−0.108, +0.544] |
| oracle_position_level | +0.333 [−0.127, +0.855] | [−0.237, +0.904] | +0.370 [+0.109, +0.636] | [+0.066, +0.673] |
| oracle_defcon | +4.133 [+2.673, +5.564] | [+2.474, +5.793] | +0.679 [+0.327, +1.042] | [+0.269, +1.089] |
| oracle_conditional | +59.006 [+51.842, +66.018] | [+50.790, +67.222] | +9.424 [+8.448, +10.418] | [+8.281, +10.568] |

## What the decisions see

Both decisions read expected points alone. The one-week planner drops the appearance chance before it builds its horizon and orders the bench by expected points, and the fixed fifteen does the same, so an arm that changes only the chance reaches a decision through the chance times the points if the player appears and through the defensive contribution term, which is linear in the chance. Minutes never reach either decision. The development folds of the [regret decomposition](advice_regret_decomposition.md) see one channel too: `scripts/_advice_regret_development.py` hands `optimize_squad` the market columns with expected points as the only forecast.

## What a 10-week prospective reading could detect

The smallest mean gain a one-sided z test would detect with 80% power over 10 weeks of 15 members, taking each candidate's spread of weekly mean differences here (seed 0) as known. That spread comes from 11 weeks and can fall below the floor that 15 independent member differences would leave: their standard deviation over the square root of 15. The conservative columns use a one-sided t test with 9 degrees of freedom and the larger of the spread and the floor.

| Arm | Decision | Weekly spread | Floor | At 5% | At 2.5% | Conservative at 5% | Conservative at 2.5% |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pre_repair | transfers | 1.221 | 1.035 | 0.960 | 1.082 | 1.049 | 1.215 |
| pre_repair | fixed | 1.110 | 0.712 | 0.873 | 0.983 | 0.953 | 1.104 |
| position_level | transfers | 0.945 | 0.789 | 0.743 | 0.837 | 0.812 | 0.940 |
| position_level | fixed | 0.465 | 0.414 | 0.366 | 0.412 | 0.399 | 0.463 |
| defcon_sharp | transfers | 0.447 | 0.551 | 0.352 | 0.396 | 0.473 | 0.548 |
| defcon_sharp | fixed | 0.318 | 0.279 | 0.250 | 0.281 | 0.273 | 0.316 |
| boosted_points | transfers | 4.791 | 2.101 | 3.767 | 4.245 | 4.116 | 4.766 |
| boosted_points | fixed | 2.867 | 1.246 | 2.254 | 2.540 | 2.463 | 2.852 |
| boosted_appearance | transfers | 0.756 | 0.882 | 0.595 | 0.670 | 0.758 | 0.878 |
| boosted_appearance | fixed | 0.682 | 0.622 | 0.536 | 0.604 | 0.586 | 0.678 |
| boosted_pair | transfers | 4.151 | 1.993 | 3.264 | 3.678 | 3.566 | 4.129 |
| boosted_pair | fixed | 2.849 | 1.296 | 2.240 | 2.524 | 2.448 | 2.834 |

## Where the control forecast missed

Every market row of every week, control forecast against official points.

| Position | Rows | Forecast | Realized | Ratio | Rows forecast 2+ | Ratio there |
| --- | --- | --- | --- | --- | --- | --- |
| GK | 813 | 728.4 | 794 | 1.090 | 211 | 1.233 |
| DEF | 2393 | 3451.9 | 3459 | 1.002 | 874 | 0.995 |
| MID | 3281 | 4808.7 | 4591 | 0.955 | 1191 | 0.959 |
| FWD | 867 | 1117.8 | 1199 | 1.073 | 253 | 1.063 |

| Forecast band | Rows | Forecast | Realized | Ratio |
| --- | --- | --- | --- | --- |
| 0-1 | 3776 | 647.5 | 761 | 1.175 |
| 1-2 | 1049 | 1575.0 | 1365 | 0.867 |
| 2-3 | 1239 | 3164.3 | 3254 | 1.028 |
| 3-4 | 1040 | 3542.2 | 3521 | 0.994 |
| 4-5 | 199 | 869.1 | 917 | 1.055 |
| 5-6 | 35 | 187.4 | 132 | 0.705 |
| 6+ | 16 | 121.3 | 93 | 0.767 |

Recent history is the newcomer proxy: no minutes in the five weeks before the decision, read from the capture alone.

| History class | Rows | Forecast | Realized | Ratio | Hauls of 10+ |
| --- | --- | --- | --- | --- | --- |
| unprojected | 0 | 0.0 | 0 | n/a | 0 |
| direct_control | 244 | 330.5 | 182 | 0.551 | 0 |
| component_no_recent_minutes | 2702 | 222.2 | 128 | 0.576 | 0 |
| component_recent_minutes | 4408 | 9554.1 | 9733 | 1.019 | 146 |

The availability rule removed 209 modelled rows with a base forecast above 0.5; 4 of them played and scored 12 points in all.

| Position | Declared defensive contribution term | Points awarded for it |
| --- | --- | --- |
| DEF | 462.3 | 516 |
| FWD | 2.2 | 2 |
| GK | 0.0 | 0 |
| MID | 250.6 | 290 |

Defenders and midfielders with a chance above 0.8, in fifths of the declared term:

| Position | Fifth | Rows | Mean declared term | Mean awarded |
| --- | --- | --- | --- | --- |
| DEF | 1 | 167 | 0.253 | 0.132 |
| DEF | 2 | 166 | 0.295 | 0.133 |
| DEF | 3 | 166 | 0.355 | 0.325 |
| DEF | 4 | 166 | 0.447 | 0.759 |
| DEF | 5 | 166 | 0.591 | 0.904 |
| MID | 1 | 247 | 0.092 | 0.057 |
| MID | 2 | 246 | 0.104 | 0.114 |
| MID | 3 | 246 | 0.112 | 0.081 |
| MID | 4 | 246 | 0.152 | 0.211 |
| MID | 5 | 247 | 0.270 | 0.502 |

Players the control's own plans with transfers chose, seed 0:

| Role | Players | Mean forecast | Mean realized | Played |
| --- | --- | --- | --- | --- |
| bought | 115 | 4.797 | 4.626 | 0.983 |
| sold | 115 | 1.385 | 1.722 | 0.504 |
| eleven | 1815 | 4.350 | 4.256 | 0.959 |
| captain | 165 | 7.823 | 6.139 | 1.000 |

## Checks

- Solves: 8580; OPTIMAL, tie-break proved: 8580. Unproved solves: 0, each listed in the JSON record and left out of every reading. Every solve ran with 1 search worker (read from the configured solver) under a deterministic limit of 5 with a wall clock of 600 seconds far above it, so a proved decision does not depend on the machine's speed.
- Member-weeks whose decision differs between seeds 0, 17 and 29: pre_repair transfers 0, pre_repair fixed 0, position_level transfers 0, position_level fixed 0, defcon_sharp transfers 0, defcon_sharp fixed 0, boosted_points transfers 0, boosted_points fixed 0, boosted_appearance transfers 0, boosted_appearance fixed 0, boosted_pair transfers 0, boosted_pair fixed 0; control transfers 0, fixed 0.
- The bare base decided by today's planner gave the published points in 41 of 165 member-weeks, the published fifteen in 36 and the published captain in 159. Equal points by gameweek: GW4 0 of 15, GW5 2 of 15, GW6 1 of 15, GW7 0 of 15, GW8 2 of 15, GW9 3 of 15, GW10 0 of 15, GW11 1 of 15, GW12 2 of 15, GW13 15 of 15, GW14 15 of 15. Of the 124 with other points, 124 had another fifteen, 0 the same fifteen with another captain and 0 the same fifteen and captain. No published suggestion played a chip. This record does not establish why the rest differ.
- An earlier, independent solve run at `665f8b8caa50` wrote 489 of these tasks; 0 differ in any decision, point or proof status. It did not write the other 83 (pre_repair 1, position_level 1, defcon_sharp 66, oracle_points 15), so every task of `defcon_sharp` rests on one run.
- 15 member-weeks (GW4 15) record neither purchase prices nor a squad selling value, which the held-squad reader refuses; every arm plans those states on the capture's prices, and each such decision is labelled in its result row.
- The retained handoffs of GW4 and GW5 state no chances, so the chances were restored from the linear refit; composed, the refit gives back every served number of the 1,220 player-weeks it models there to within 2.5e-14.
- On the weeks whose handoff states its chances, the linear refit gives them back to within 1.4e-14 and every served number of the 5,890 player-weeks it models to within 3.5e-14.
- At the declared prior weight, the sharper term's arithmetic gives back the served defensive contribution term exactly every week.
- The boosted pair's points model and the boosted points model, fitted to the same rows under the same declared settings, give the same conditional points exactly for every modelled player of every week.
- No modelled player of any week has a stated chance of zero, so no arm reads an unrecoverable conditional mean.
- The week files came from a prepare that stamped no commit. Set against the solving commit `bf12b7f6d39e`, the modules that build the arm tables are, at this record's commit: prepare and defcon byte-identical, arms and weeks identical apart from docstrings.
- The JSON holds a digest of every week file, of the training frame and the three fitted models, and of every arm table of every week.
- None of the 572 result files names the week file it was solved from: the solve stage wrote no such link at the solving commit.

## Arms

- `control`: Today's recipe: served base, declared defensive contribution term, availability rule and club appearance return.
- `pre_repair`: The bare base as it was decided before the repair: availability only, no term and no club return. Reference, not a candidate.
- `position_level`: Control times a walk-forward level per position: (realized + 100) / (forecast + 100) over the settled replay weeks before the decision.
- `defcon_sharp`: Control with the defensive contribution term's prior weight estimated each week from the season's spread of player award rates (beta-binomial moments per position, bounded 1 to 20 appearances) instead of the declared 20. Added after the diagnosis and the defensive contribution oracle were seen.
- `boosted_points`: Served appearance chance times the declared boosted conditional points (phase_c_control_components_gbm_points_v1 constants), then today's recipe.
- `boosted_appearance`: Declared boosted appearance chance (phase_c_control_components_gbm_v1 classifier) times the served linear conditional points; the term uses the boosted chance. A reopening of the line the owner closed with #1130.
- `boosted_pair`: Both boosted (phase_c_control_components_gbm_v1). The closed pin of #1130, shown for reference.
- `oracle_points`: Hindsight: every player's forecast is his realized points, floored at zero because the planner takes no negative number.
- `oracle_appearance`: Hindsight on who plays: chance 1 for a player who appeared, 0 otherwise, times the served conditional points, with the term at that chance and no availability rule.
- `oracle_position_level`: Hindsight on each position's level in the week: control times realized over forecast for the position.
- `oracle_defcon`: Hindsight on defensive contribution: the served base without the term plus the points each player was awarded for it.
- `oracle_conditional`: Hindsight on points when playing: the served chance times the realized points of every modelled player who appeared; everyone else keeps the served number.
