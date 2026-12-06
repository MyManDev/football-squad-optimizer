# Forecast level repair

Gameweeks 6 to 13 of 2026-27, 5,362 player-weeks: every player of each decision capture, decided through the live path, against the points in `fpl-live-20261205T030227Z-750d418e1ffd`. Produced by `scripts/measure_forecast_level_repair.py` at commit `51c65eabc18c`; the numbers are in [forecast_level_repair.json](forecast_level_repair.json).

These weeks were inspected when the repairs were designed, so this record measures how far they close the gap found there. It is not a prospective test. The term's constants are those of [the declaration](../defcon_component_prereg.md), frozen before these weeks; its single declared reading was never taken. The appearance return has no fitted constant.

## The gap

The served forecast expected 6,286 points and the players scored 7,242, 1.152 scored for each one expected.

- The game awarded 626 defensive contribution points. The component model is fitted on seasons that awarded none.
- Before the availability rule the base summed to 6,820. The rule changed 1,581 player-weeks: 717 expected before it, 194 after it, 243 scored. It is right about them.
- The 3,781 player-weeks it left alone were expected 6,092 and scored 6,999, 6,397 of it without the new award.
- Over every player the model stated a chance for, 2,131 appearances were stated after the rule and 2,437 were made.

## The four arms

| Arm | Expected | Scored per expected | Weekly squared error | Absolute error |
| --- | ---: | ---: | ---: | ---: |
| Served base | 6,286 | 1.152 | 4.2243 | 1.0708 |
| Term only | 6,763 | 1.071 | 4.1914 | 1.0908 |
| Return only | 6,779 | 1.068 | 4.1620 | 1.0954 |
| Both (published from now on) | 7,305 | 0.991 | 4.1513 | 1.1225 |

Absolute error rises as the level is repaired, as it must: most player-weeks score nothing, so a forecast that is too low everywhere sits nearer the median. The mean is what a plan adds up, and squared error is the measure of a mean.

Weekly squared error, one arm less another, with a 90 percent interval from 10,000 resamples of whole gameweeks:

| Arm | Against | Change | Interval | Weeks lower |
| --- | --- | ---: | --- | ---: |
| Term only | Served base | -0.0329 | -0.0476 to -0.0177 | 7 of 8 |
| Return only | Served base | -0.0623 | -0.0736 to -0.0512 | 8 of 8 |
| Both (published from now on) | Served base | -0.0730 | -0.0961 to -0.0498 | 8 of 8 |
| Both (published from now on) | Term only | -0.0401 | -0.0527 to -0.0282 | 8 of 8 |

Rank agreement with the points scored, within gameweek and position:

| Arm | GK | DEF | MID | FWD |
| --- | ---: | ---: | ---: | ---: |
| Served base | 0.7441 | 0.6665 | 0.7284 | 0.7956 |
| Term only | 0.7441 | 0.6681 | 0.7301 | 0.7958 |
| Return only | 0.7431 | 0.6690 | 0.7327 | 0.7984 |
| Both (published from now on) | 0.7431 | 0.6697 | 0.7347 | 0.7984 |

## Appearances

| | Stated | Made | Log loss | Brier score |
| --- | ---: | ---: | ---: | ---: |
| Served | 2,131 | 2,437 | 0.3405 | 0.0961 |
| Repaired | 2,355 | 2,437 | 0.3214 | 0.0891 |

Players the availability rule left alone, by mean minutes over the three gameweeks before:

| Prior minutes | Players | Made | Stated, served | Stated, repaired | Points gap a player, served | Repaired |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 60 and above | 1,357 | 1,286 | 1,227 | 1,273 | +0.322 | -0.019 |
| 30 to 60 | 526 | 435 | 382 | 424 | +0.354 | -0.003 |
| under 30 | 791 | 502 | 378 | 466 | +0.424 | +0.113 |
| none | 965 | 114 | 75 | 123 | +0.065 | -0.042 |

## By position and by gameweek

| Position | Scored | Served | Repaired | Scored per expected, served | Repaired | Term, decided | Awarded |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GK | 547 | 507 | 529 | 1.079 | 1.033 | 0 | 0 |
| DEF | 2,446 | 1,979 | 2,485 | 1.236 | 0.984 | 338 | 404 |
| MID | 3,362 | 3,039 | 3,478 | 1.106 | 0.967 | 186 | 222 |
| FWD | 887 | 761 | 813 | 1.166 | 1.091 | 2 | 0 |

| Gameweek | Scored | Served | Repaired | Scored per expected, served | Repaired |
| --- | ---: | ---: | ---: | ---: | ---: |
| 6 | 899 | 796 | 931 | 1.130 | 0.966 |
| 7 | 885 | 809 | 927 | 1.094 | 0.955 |
| 8 | 928 | 775 | 906 | 1.197 | 1.024 |
| 9 | 878 | 778 | 907 | 1.129 | 0.968 |
| 10 | 916 | 774 | 899 | 1.183 | 1.019 |
| 11 | 944 | 785 | 909 | 1.203 | 1.038 |
| 12 | 883 | 785 | 911 | 1.126 | 0.969 |
| 13 | 909 | 786 | 914 | 1.157 | 0.994 |

## What is not repaired

- Players with partial minutes are still stated fewer appearances than they make, and players with none slightly more. The base model has that shape on its own training seasons.
- Forwards and goalkeepers stay under after the repair; the base has no position input.
- Rank agreement moves in the third decimal. The repairs change the level a plan adds up, the cost of a hit against it and the size of a captain's forecast, and they are not evidence of a better squad.
