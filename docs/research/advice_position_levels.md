# Position levels and squad selection

**Failed.** The paired change was -11 realized squad points across 147 decisions, or -0.075 per gameweek. This closes the fixed position adjustment. The served forecast stays in place.

The registered pass requires at least +1.5 points per gameweek and a positive lower 90% bound for each of three seeds. Each interval uses 10,000 resamples of paired whole gameweeks within seasons and linearly interpolated percentiles. [Preregistration](https://github.com/MyManDev/football-squad-optimizer/pull/1603).

| Seed | Lower 90% | Upper 90% |
| ---: | ---: | ---: |
| 20261206 | -0.939 | +0.782 |
| 104729 | -0.939 | +0.769 |
| 130363 | -0.946 | +0.789 |

## Scored squads

| Season | Decisions | Control total | Candidate total | Mean paired gain |
| --- | ---: | ---: | ---: | ---: |
| 2021-22 | 37 | 2345 | 2340 | -0.135 |
| 2022-23 | 36 | 2433 | 2412 | -0.583 |
| 2023-24 | 37 | 2110 | 2178 | +1.838 |
| 2024-25 | 37 | 2376 | 2323 | -1.432 |
| All seasons | 147 | 9264 | 9253 | -0.075 |

The candidate changed the fifteen in 72 decisions, the eleven's membership in 71, the ordered bench in 70, the captain in 40 and the vice-captain in 63. It won 41 weeks, tied 66 and lost 40.

## Player readings

| Forecast | Player-weeks | Expected | Scored | Scored per expected | Weekly MSE | GK rank | DEF rank | MID rank | FWD rank |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Control | 101447 | 122253.16 | 122421 | 1.001 | 4.2625 | 0.673 | 0.601 | 0.713 | 0.705 |
| Candidate | 101447 | 124155.96 | 122421 | 0.986 | 4.2683 | 0.673 | 0.601 | 0.713 | 0.705 |

Level divides total scored by total expected points. Squared error gives each gameweek equal weight. Rank is Spearman agreement inside each week and position, weighted by the number of paired players with a defined correlation.

Both arms pass through the live projection path with the same missing historical availability observations and the original player appearance probabilities. Those probabilities are available to the bench-order rule. Both solver objectives were proved on every fold. The descriptive decomposition used the historical decision search budget and its original bench inputs, so its chosen total is a separate reading. [Decomposition](https://github.com/MyManDev/football-squad-optimizer/pull/1602).

## Reproduction

Run the measurement with the bounded historical archive, the frozen component handoff directory and a local working directory.

```shell
python -m scripts.measure_advice_position_levels --data <data-root> --handoff <handoff-dir> --work <work-dir>
```

The combined fold input digest is `c4e9bfbde86f88e9e825e5d1edf0068c327496cd20e9d812906a7838e6ac3262`. The companion JSON contains each input digest, both proved decisions, their scoring and their search budgets.
