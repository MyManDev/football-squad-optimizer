# Development decisions from an inherited squad

Across 143 decisions after four opening drafts, the control chain scored 8,350 net points including its openers. Drafting from the opening budget every week scored 9,304 on the same weeks. Holding a squad under the same forecast cost 954 points compared with weekly redrafting.

| Season | Weeks | Opening GW | Opening points, both | Chain net | Fresh draft | Difference | Transfers | Hit points | Held players absent from the week's market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021-22 | 37 | 2 | 43 | 1995 | 2343 | -348 | 36 | 0 | 39 |
| 2022-23 | 36 | 2 | 41 | 2229 | 2424 | -195 | 35 | 0 | 24 |
| 2023-24 | 37 | 2 | 26 | 2036 | 2159 | -123 | 36 | 0 | 16 |
| 2024-25 | 37 | 2 | 73 | 2090 | 2378 | -288 | 36 | 0 | 11 |

## Two decision populations

In the free chain every arm starts from the same archived control draft and carries its bank, free transfers and purchase prices into later weeks. It measures the season return of following that policy. In paired mode every arm receives the same seed-zero control ledger each week. The experiment scores that decision once and discards its outgoing ledger. It measures the immediate effect of changing the forecast at a weekly deadline. A forecast receives only the decision market, season and gameweek. Settlement reaches only the scorer.

There is no GW1 forecast in this frozen population. The first decision in each season is GW2. The four opening squads and all 147 fresh-draft scores reconstruct the [opening-budget regret decisions](advice_regret_decomposition.md). That record also documents differences from the older Phase C solve. Its first 2021-22 draft scored 66, compared with 43 for the decision held fixed here. The other three opener scores agree. All fixtures of 2022-23 GW7 were outside the population. The chain carries the squad and bank through that deadline and applies the product free-transfer accrual, with no scored decision.

## Transfer and lineup rules

The decision market uses the frozen four-season component-base handoff and its historical direct-control fallback. The in-season product [project](../../src/squadopt/live/recommendation.py) applies the availability rule. The archive has no historical deadline flags. Unlike the earlier position study (#1606), the member planner here receives no appearance probabilities for the control chain or either paired arm. Expected points determine bench order.

The reconstructable market is the frozen historical roster for each week. Prices come from the previous observation when available. The first row for a newcomer uses that week's price. The archive does not independently timestamp it before the deadline. This affects 0 of the four opening squads' 60 player slots and 0 of the control chain's later purchases. The weekly records identify each affected player.

The one-week [member plan](../../src/squadopt/application/advice.py) uses [plan_transfers and MEMBER_PLANNING_POLICY](../../src/squadopt/live/transfers.py) for the hit margin and the banked-transfer schedule at that deadline. The ledger charges the game's [transfer hit](../../src/squadopt/live/rules.py), retains each acquisition price and uses the [sale-price rule](../../src/squadopt/planning/pricing.py). The product reads the bank cap and sale fraction from captured SeasonRules. The historical adapter takes the five-transfer cap from the current-rules [cap study](../../src/squadopt/experiments/component_banked_transfer_value.py) and the half-rise sale fee from the [window study](../../scripts/measure_window_solver_highs.py). Product chips require an operator's selection. The chain supplies none. The historical draft at opening pays no hit and receives a first free transfer for the next deadline.

For an owned player absent from a decision roster the archive adapter retains the last decision-time club, position and price and assigns zero expected points. A missing-row player can be held or sold. They are unavailable to a squad that does not own them. Realized outcomes use points, minutes and card participation from the four season folders. The [official scorer](../../src/squadopt/evaluation/scoring.py) handles legal automatic substitutions, participation and captain succession. The [planner adapter](../../experiments/inherited_planning.py) names the product sources for cap, fee, solver effort and role order.

## Control against itself

The transfer reading prices each seed's proposed fifteen at its actual hit and gives it the same seed-zero control lineup policy. The eleven-and-bench reading fixes the control's post-transfer fifteen, optimizes its roles under each seed and counts the official final eleven once, excluding the extra captain points. The full reading scores the original plan, hit and captain included. The opening drafts have no inherited transfer decision and are excluded from all three noise readings.

Solver seeds 0, 17, 29. Each of 10,000 draws resamples whole gameweeks within season, preserving each season's size. The noise envelope is the largest absolute endpoint of the central 90% intervals for the three signed seed comparisons. The first whole-point mean strictly above that envelope is reported beside it, in points per inherited decision. Empirical solver noise does not supply the sampling uncertainty of an unmeasured candidate.

| Population | Decisions | Transfer envelope | First mean above | XI/bench envelope | First mean above | Full plan envelope | First mean above |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021-22 | 36 | 0.000000 | 0.027778 | 0.000000 | 0.027778 | 0.000000 | 0.027778 |
| 2022-23 | 35 | 0.000000 | 0.028571 | 0.000000 | 0.028571 | 0.000000 | 0.028571 |
| 2023-24 | 36 | 0.000000 | 0.027778 | 0.000000 | 0.027778 | 0.000000 | 0.027778 |
| 2024-25 | 36 | 0.000000 | 0.027778 | 0.000000 | 0.027778 | 0.000000 | 0.027778 |
| Pooled | 143 | 0.000000 | 0.006993 | 0.000000 | 0.006993 | 0.000000 | 0.006993 |

The smallest nonzero pooled change is one point across all decisions. A positive lower bound also depends on how the gain is distributed. The table applies the same whole-week resampling to a synthetic gain of one point on each of the first one, two or three inherited deadlines of 2021-22. Every other week gains zero.

| Changed deadlines | Mean points | Pooled 90% interval |
| ---: | ---: | ---: |
| 1 | 0.006993 | [0.000000, 0.020979] |
| 2 | 0.013986 | [0.000000, 0.027972] |
| 3 | 0.020979 | [0.006993, 0.041958] |

## Spread from a previously measured forecast adjustment

The [closed position-level adjustment](advice_position_levels.md) multiplies forward expected points by 1.091 and goalkeeper expected points by 1.033 (#1606). At each of the 143 inherited deadlines we replayed that one decision on the identical control state, with seed 0 and the original projection function. We used 4 season workers. The adjustment changed 65 full plans, counting transfers, starters, bench order and both armbands even when points tied.

| Reading | Nonzero weeks | Sample SD of weekly differences (points) | Half-width of 90% interval on the mean (points/decision) |
| --- | ---: | ---: | ---: |
| Transfers | 15 | 3.506898 | 0.472028 |
| Eleven and bench | 4 | 0.775054 | 0.104895 |
| Full plan | 38 | 4.871267 | 0.661014 |

SD uses 142 degrees of freedom. The half-width is half the distance between quantiles 0.05 and 0.95 of 10,000 bootstrap means with linear interpolation. The resampling unit is a whole gameweek within season and the seed is 20261206. Control-seed noise above measures reproducibility. This replay measures the variability of different weekly decisions on those same states. The original verdict stands.

The measurement inputs retain `closed-position-differences.json`. Its rows contain season, gameweek and the transfer, eleven-and-bench and full-plan differences (position adjustment minus control). Sort by season and gameweek and serialize the array as compact JSON without a trailing newline. Its SHA-256 must match `closed_position_spread.differences_sha256` in the record.

## Reproduction and cost

The independent replay at 2021-22 GW3 reconstructed entry picks from the previous decisions and acquisition prices, then invoked the normal member control. It scored 41 net, with the same transfers, roles, bank, free transfers and purchase ledger as the chain. The full decision and ledger are included in the JSON.

Both complete runs used 4 season workers. Inputs, every decision, purchase ledger, score and proof status match across the two passes. The two runs' common data digests, all decisions, all seed intervals and both passes' timings are in the [machine-readable record](inherited_squad_folds.json). Timing starts separately for input assembly, the free chain and each same-state paired arm. Paired timing includes the fixed-role probes for the two isolated readings.

| Season | Free chain, s | Paired seed 0, s | Paired seed 17, s | Paired seed 29, s |
| --- | ---: | ---: | ---: | ---: |
| 2021-22 | 72.20 | 71.92 | 74.08 | 73.15 |
| 2022-23 | 68.90 | 68.35 | 70.93 | 70.74 |
| 2023-24 | 77.59 | 77.09 | 78.62 | 75.26 |
| 2024-25 | 69.82 | 69.17 | 70.68 | 69.19 |

The two four-season passes took 312.26 and 310.70 wall seconds including startup and reads.

Start with a clean checkout and set FOLDS and SCRATCH outside it. Prepare the decision tables from the original hash-pinned four-season handoff. The default plan witnesses are the tracked development prefix of the eleven-loss record. The input digest checks precede the first solve.

```sh
python -m scripts._advice_regret_folds --archive "$ARCHIVE" --directory "$FROZEN_HANDOFF" --output "$FOLDS"
python -m scripts.measure_inherited_squad_folds --development "$FOLDS" --archive "$ARCHIVE" --scratch "$SCRATCH" --output "$SCRATCH/record"
python -m scripts.measure_inherited_squad_folds --development "$FOLDS" --archive "$ARCHIVE" --scratch "$SCRATCH" --output "$SCRATCH/record" --position-spread
```

## Registering a future experiment

Register the 143 inherited development decisions before inspecting candidate outcomes. Name one channel, its same-state counterfactual, its per-week points difference and its smallest meaningful gain. Fix a minimum mean above that channel's measured pooled noise and a positive lower paired 90% bound on each declared seed. Publish the candidate-specific interval from whole weeks. A season-policy question requires its own free-chain registration because arms can inherit different squads. This harness spends no candidate slot.
