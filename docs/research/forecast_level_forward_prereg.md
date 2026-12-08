# Forecast level after the repair, GW15 to GW18

## Population and timing

Take one reading after gameweek 18 of 2026-27 is settled. Include every
player with a published expected score in each of gameweeks 15 through 18,
including a forecast of zero. Require checked official points for each of
those players. Use the public record's integer forecasts divided by its points
scale. Bind each week to the decision capture named in that record and the
handoff issued for that capture. The GW15 deadline in the published calendar
is **12 December 2026 at 13:30 UTC**.
[Forecast record](https://squadopt.mymandev.com/data/2026-27/forecast-record.json)
and [fixture calendar](https://squadopt.mymandev.com/data/fixtures.json).

Read the version from the retained handoff. A week served with any version
other than `phase_c_control_components_defcon_return_2026_v1`, or without
the recorded defensive contribution status `added`, is void. Record the
week and the observed version and status. A void week leaves the four-week
classification unavailable. Missing evidence blocks the reading until the
reviewer supplies it. Report GW14 separately as the last old-version week
after verifying its handoff. It has zero weight in the registered reading.

## Reading and level band

Sum official points over all four weeks and divide by the sum of their
published forecasts. A ratio of one means the total forecast matched the
total scored. Report its central 90% interval by enumerating the 256 ordered
resamples of four whole gameweeks with replacement. Recompute the ratio of
sums in each draw and take the 5th and 95th percentiles with linear
interpolation. Four gameweeks give just four distinct resampling groups.
One unusual week can materially shift both the estimate and its interval.

Call the level within band when the pooled point estimate is between
**0.968 and 1.032**, inclusive. Report the interval alongside that decision.
This evaluates the level of the points forecast. Squad selection and the
points a planner earns require a separate decision-level measurement.

The band uses the week-to-week spread of the old served version on the
already inspected GW6 to GW13. Each row below comes from the public record.

| GW | Forecast points | Official points | Official / forecast |
| ---: | ---: | ---: | ---: |
| 6 | 795.881 | 899 | 1.129566 |
| 7 | 808.700 | 885 | 1.094349 |
| 8 | 774.960 | 928 | 1.197481 |
| 9 | 777.835 | 878 | 1.128774 |
| 10 | 774.067 | 916 | 1.183360 |
| 11 | 784.629 | 944 | 1.203116 |
| 12 | 784.537 | 883 | 1.125505 |
| 13 | 785.494 | 909 | 1.157234 |
| All eight | 6,286.103 | 7,242 | 1.152065 |

Enumerate the 4,096 ordered draws of four whole weeks with replacement from
these eight, using the same ratio of sums. The linear 90th percentile of the
absolute distance from the historical pooled ratio is 0.0311306821. Round
up to the next 0.001 for a half-width of 0.032 around one. This uses the
measured spread at the planned four-week horizon while centring the band on
equal scored and expected points. The registered limits stay fixed.

## Descriptive readings

Report scored and forecast points and their ratio by the player's position in
the decision capture (GK, DEF, MID, FWD), and by mean minutes across the
three preceding gameweeks. Add minutes across fixtures within each week and
divide by three. The four groups are at least 60, at least 30 and below 60,
above zero and below 30, and zero. Give the counts and both totals so an empty
group or a zero denominator is visible.

Compare awarded defensive contribution points with the contribution term in
the served points, after the captured availability and club appearance rules.
Count appearances on rows with a stated chance and an availability multiplier
of one. Compare the number playing positive minutes with the sum of their
final served appearance probabilities, including the club return. All these
readings are descriptive.

## Historical qualification

The historical replay of GW6 through GW13 covers 5,362 player-weeks. All
eight decision captures and handoffs were available locally. The live
projection path reproduces every public forecast at its published precision.
Unrounded projections sum to 6,286.103668 points. The public record stores
each player's points to the nearest thousandth and sums to 6,286.103.
Both reproduce the recorded 6,286 expected, 7,242 scored and 1.152 ratio.
The official fixture explanations award 626 defensive contribution points
on these player-weeks. The old version carried a zero contribution term.
[Earlier repair record](forecast_level_repair.md).

After GW18 is checked, the reviewer supplies the public record, the named
decision and official outcome captures, and the retained handoffs. Run the
forward mode of [the level repair script](../../scripts/measure_forecast_level_repair.py)
locally. Its final outputs are `docs/research/forecast_level_forward.json`
and `docs/research/forecast_level_forward.md`.

```sh
python -m scripts.measure_forecast_level_repair --forward final --forecast-record PUBLIC_2026_27_RECORD --snapshot-root DATA/snapshots --handoff-root DATA/handoffs
```

## Publication receipt

GitHub recorded the first push of the declaration, executable and tests at
**6 December 2026, 12:15:13 UTC**, activity `53395049206`. This was
6 days, 1 hour, 14 minutes and 47 seconds before the GW15 deadline on
12 December at 13:30 UTC. The SHA-256 of the declaration in that commit
is `3c53e7cba5fd880ad6a1a7c84aa52c36156ab6aa9943314b893b718dd6f85a4b`.
[Frozen declaration and runner](https://github.com/MyManDev/football-squad-optimizer/commit/c1c95e640f799324780ed373791062da39a00da1).
