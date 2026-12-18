# Choosing a chip's week by opponent and venue

Protocol: [chip_week_choice_prereg](chip_week_choice_prereg.md). Contract `chip_week_choice_v1`, code `ac248af72732`, [record](chip_week_choice.json).

**The site's chip calendar may value weeks with the opponent arm.** The signal gate passes and the calendar gate passes.

## The two gates

| Reading | Pooled | 90% interval | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Passes |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| G1: slope of realized points on the opponent arm's value, within a player's four weeks | +0.87 | [+0.71, +1.00] | +1.07 | +0.73 | +1.05 | +0.81 | yes |
| G2: realized points of the opponent calendar minus the served one, a window | +0.75 | [-0.54, +1.56] | +1.55 | +2.33 | -1.48 | +0.58 | yes |

A slope of one means the arm's differences between weeks are the right size. G2's smallest detectable difference, read at the interval's own standard error, is 1.77 points a window, so its mean is a check of sign and certifies no size.

## Reported beside the gates

| Reading, points a window | Mean | 90% interval | 2021-22 | 2022-23 | 2023-24 | 2024-25 |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Triple Captain alone, in its arm's best week | -0.03 | [-0.49, +0.53] | +1.01 | -0.22 | -0.38 | -0.52 |
| Bench Boost alone, in its arm's best week | +0.42 | [+0.17, +0.56] | +0.17 | +0.64 | +0.66 | +0.21 |
| Free Hit alone, in its arm's best week | +0.60 | [-0.49, +1.06] | +1.27 | +1.60 | -1.35 | +0.86 |
| The calendar, windows with one match for every club in each week (25 of 112) | +0.51 | [-1.38, +1.38] | -3.75 | +1.26 | -1.48 | +3.12 |
| Neutral arm, the decision week valued by its opponent too | +0.94 | [-0.31, +1.59] | +1.39 | +2.10 | -0.64 | +0.91 |
| Venue arm, every club equal | +0.43 | [-0.54, +1.00] | -0.42 | +1.37 | +0.40 | +0.37 |
| Five-week windows (108 folds) | +1.23 | [-0.20, +2.12] | +1.16 | +3.61 | -1.83 | +1.97 |
| What the opponent arm promised | +1.76 | [+1.47, +1.99] | +1.35 | +1.92 | +1.87 | +1.92 |

The opponent arm changed 89% of the calendars. A served calendar that ties over several weeks counts as changed when the opponent arm names one of them. The slope of G1 read on the venue arm is +1.00 [+0.49, +1.47].

## Coefficients

The slope of a player's points on his match signal, by position. Attack is the club's expected goals over its own average, defence its clean sheet probability minus its own average.

| Arm | Position | without 2021-22 | without 2022-23 | without 2023-24 | without 2024-25 | all four |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| opponent | GK | +0.883 | +0.997 | +1.028 | +1.072 | +0.998 |
| opponent | DEF | +1.548 | +1.756 | +1.639 | +1.648 | +1.644 |
| opponent | MID | +0.312 | +0.339 | +0.282 | +0.341 | +0.318 |
| opponent | FWD | +0.425 | +0.397 | +0.310 | +0.349 | +0.368 |
| venue | GK | +0.900 | +0.904 | +0.674 | +0.986 | +0.867 |
| venue | DEF | +1.678 | +1.515 | +1.438 | +1.580 | +1.560 |
| venue | MID | +0.343 | +0.413 | +0.239 | +0.365 | +0.334 |
| venue | FWD | +0.453 | +0.527 | +0.424 | +0.406 | +0.442 |

## Population

112 decisions (28 in 2021-22, 28 in 2022-23, 28 in 2023-24, 28 in 2024-25), 11 squads each. 25 windows give every club one match in each of the four weeks. G1 reads 15,383 player windows. 1,446 squad solves: 42 FEASIBLE, 1404 OPTIMAL. The 2025-26 season was not read.

## Limits

The calendar is the one that was played. The plan is made once and held. A coefficient reads the other three seasons, later ones included. The squads are fresh optima and a free hit has their budget. The Wildcard is not measured. The reading orders weeks inside a window and does not say that a chip should be played there.
